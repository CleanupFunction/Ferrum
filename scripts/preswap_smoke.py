#!/usr/bin/env python3
"""Pre-swap smoke test: drive a local Ferrum on a copy of a T3 database, with no link and no real
provider, before swapping it in for the live server.

The database is copied read-only (SQLite's backup API, from a `mode=ro` connection) into a fresh
temporary home, so the source, which may be the live server's own `statev2.sqlite`, is never
written. Ferrum then starts on that home with a fake Claude Code on its PATH, no provider CLIs,
and the harness's refusing proxy, and the script checks, each with its wall time:

- over HTTP and WebSocket RPC: the shell's thread list, a projection read of the most recently
  updated threads, and a message search;
- through the agent tools a thread's CLI calls (a fake Claude driver in a new sandbox project):
  t3_thread_list, t3_thread_search, t3_thread_launch with a first message, t3_thread_wait and
  t3_thread_read on the launched thread, then schedule_task, run_scheduled_task_now,
  list_scheduled_tasks and delete_scheduled_task.

These are the live acceptance checks that need no real provider (listing and search, launching
and reading a thread, scheduled tasks). It exits non-zero if any check fails. See
docs/preswap-smoke.md.
"""
import argparse
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time

from websockets.sync.client import connect

sys.path.insert(0, str(Path(__file__).parent))
from client_thread_parity import (FIXTURES, GIT_ISOLATION, THREAD, http, seed_turn,  # noqa: E402
                                  write_fake_clis)
from link_request_parity import Server  # noqa: E402
from parity_harness import PROVIDER_CLIS, RELAY_TOOLS, isolated_git_env, path_without  # noqa: E402

PROJECT = "project:github"
# What a client sends for the shell snapshot (as shared_store_parity.py does).
from shared_store_parity import HEADERS as SHELL_HEADERS  # noqa: E402
MODEL = {"instanceId": "claudeAgent", "model": "claude-sonnet-5"}
SCENARIO = {"name": "preswap smoke", "instance": "claudeAgent", "model": MODEL["model"]}
USAGE = {"input_tokens": 4, "output_tokens": 3}


def uuid(turn, n):
    return f"00000000-0000-{turn:04x}-0000-{n:012x}"


def reply(turn, text, before=()):
    """One fake Claude Code turn: the prompt, the session's init, `before`, then `text`."""
    msg = f"msg_{turn:04x}"
    stream = lambda event, n: {"send": {"type": "stream_event", "event": event, "session_id": "$session",
                                        "parent_tool_use_id": None, "uuid": uuid(turn, n), "api_message_id": msg}}
    message = {"model": MODEL["model"], "id": msg, "type": "message", "role": "assistant", "content": [],
               "stop_reason": None, "stop_sequence": None, "usage": USAGE}
    return [
        {"expect": "user"},
        {"send": {"type": "system", "subtype": "init", "session_id": "$session", "model": MODEL["model"],
                  "cwd": "/workspace", "permissionMode": "bypassPermissions", "uuid": uuid(turn, 0),
                  "tools": ["Bash", "Read"]}},
        stream({"type": "message_start", "message": message}, 1),
        stream({"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}, 2),
        *before,
        stream({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}, 3),
        {"send": {"type": "assistant", "message": {**message, "content": [{"type": "text", "text": text}]},
                  "parent_tool_use_id": None, "session_id": "$session", "uuid": uuid(turn, 4)}},
        stream({"type": "content_block_stop", "index": 0}, 5),
        stream({"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": USAGE}, 6),
        stream({"type": "message_stop"}, 7),
        {"send": {"type": "result", "subtype": "success", "is_error": False, "duration_ms": 1000, "num_turns": 1,
                  "result": text, "stop_reason": "end_turn", "session_id": "$session", "usage": USAGE,
                  "uuid": uuid(turn, 8)}},
    ]


def call(tool, arguments, name=None):
    step = {"tool": tool, "arguments": arguments}
    if name:
        step["as"] = name
    return {"mcp": step}


# The agent-tool checks, in order: (label, tool, arguments, name the answer is kept as).
TOOL_CHECKS = [
    ("thread list", "t3_thread_list", {"allProjects": True, "limit": 5}, None),
    ("thread search", "t3_thread_search", {"query": "the"}, None),
    ("launch", "t3_thread_launch", {"projectId": PROJECT, "title": "Smoke launch", "message": "Reply LAUNCH-OK.",
                                    "modelSelection": MODEL}, "launched"),
    ("wait for the launched thread", "t3_thread_wait", {"threadId": "$mcp.launched.threadId", "timeoutMs": 60000}, None),
    ("read the launched thread", "t3_thread_read", {"threadId": "$mcp.launched.threadId", "limit": 5}, None),
    ("schedule", "schedule_task", {"projectId": PROJECT, "title": "Smoke", "prompt": "Reply SCHEDULED-OK",
                                   "schedule": {"type": "interval", "everyMs": 3600000},
                                   "bindToCurrentThread": False}, "task"),
    ("run now", "run_scheduled_task_now", {"taskId": "$mcp.task.scheduledTaskId"}, None),
    ("list scheduled tasks", "list_scheduled_tasks", {"projectId": PROJECT}, None),
    ("delete the scheduled task", "delete_scheduled_task", {"scheduledTaskId": "$mcp.task.scheduledTaskId"}, None),
]


def fixture():
    """The driver (the seeded thread) calls each agent tool; every other thread just replies."""
    driver = reply(1, "SMOKE-DONE", before=[call(tool, args, name) for _, tool, args, name in TOOL_CHECKS])
    return {"toolGap": 0, "variants": [
        {"envContains": {"T3CODE_THREAD_ID": THREAD}, "steps": driver},
        {"repeat": True, "steps": reply(2, "OK")},
    ]}


def copy_database(source, home):
    """`source` copied read-only into `home`'s userdata, as SQLite's backup takes a consistent copy
    of a database another process is writing."""
    target = home / "userdata" / "statev2.sqlite"
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)) as src, \
            closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    return target


class Checks:
    def __init__(self):
        self.results = []

    def run(self, label, check):
        started = time.monotonic()
        try:
            detail = check()
            ok = True
        except Exception as error:  # noqa: BLE001 - every failure is reported, then the next check runs
            detail, ok = f"{type(error).__name__}: {error}", False
        self.results.append((label, ok, time.monotonic() - started, detail))
        print(f"{'PASS' if ok else 'FAIL'} {label} ({time.monotonic() - started:.1f} s){'' if ok else ': ' + str(detail)[:600]}",
              flush=True)
        return detail if ok else None


def success(exit, label):
    if exit.get("_tag") != "Success":
        raise AssertionError(f"{label} answered {json.dumps(exit)[:400]}")
    return exit["value"]


def tool_answers(log):
    """Each agent-tool call the fake CLI made, with the answer's text and whether it is an error."""
    path = Path(f"{log}.mcp")
    out = []
    for line in path.read_text().splitlines() if path.exists() else []:
        record = json.loads(line)
        tool = (record.get("request") or {}).get("tool")
        if not tool:
            continue
        answer = record.get("answer") or {}
        result = answer.get("result") or {}
        text = "".join(part.get("text", "") for part in result.get("content", []))
        failed = "error" in answer or result.get("isError") is True
        out.append((tool, failed, text or json.dumps(answer.get("error"))))
    return out


def driver_failure(server):
    """The error that ended the driver's turn, if its run failed."""
    view = server.rpc("orchestration.getThreadProjection", {"threadId": THREAD}).get("value") or {}
    if not any(run.get("status") == "failed" for run in view.get("runs", [])):
        return None
    errors = [item.get("failure") or {} for item in view.get("turnItems", []) if item.get("type") == "error"]
    return (errors[-1].get("message") if errors else None) or "no error item"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--database", type=Path, required=True,
                        help="the statev2.sqlite to copy (read-only; it may be a live server's)")
    parser.add_argument("--rust-command", required=True, help="the Ferrum server to start (a binary path)")
    parser.add_argument("--work-dir", type=Path, help="where the copy goes (default: a temporary directory)")
    parser.add_argument("--keep", action="store_true", help="keep the copied home afterwards")
    parser.add_argument("--timeout", type=float, default=120, help="seconds the agent-tool checks may take")
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error(f"{args.database} is not a file")
    size = args.database.stat().st_size
    work = args.work_dir or Path(os.environ.get("TMPDIR", "/tmp"))
    work.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(work).free
    if free < 2 * size + (1 << 30):
        print(f"Not enough space in {work}: the copy needs about {2 * size >> 30} GiB, {free >> 30} GiB free.",
              file=sys.stderr)
        return 2
    checks = Checks()
    # The fake CLI, its fixture and its log go in the system temporary directory whatever --work-dir
    # is: the harness keeps a provider program on the server's PATH only when its real file is there
    # (or in the fixtures), and hides any other as the host's own, real CLI.
    with TemporaryDirectory(dir=work, prefix="preswap-smoke-") as tmp, \
            TemporaryDirectory(prefix="preswap-smoke-fakes-") as fakes:
        tmp, fakes = Path(tmp), Path(fakes)
        GIT_ISOLATION.update(isolated_git_env(tmp / "git"))
        home = tmp / "home"
        if checks.run(f"copy the database ({size >> 20} MiB)", lambda: str(copy_database(args.database, home))) is None:
            return 1
        scenario = fakes / "fixture.json"
        scenario.write_text(json.dumps(fixture()))
        fake_bin = fakes / "bin"
        write_fake_clis(fake_bin, {"claude"})
        log = fakes / "provider.log"
        env = {**GIT_ISOLATION, "FAKE_PROVIDER_CLI": str(FIXTURES / "fake_cli.py"), "FAKE_PROVIDER_LOG": str(log),
               "FAKE_PROVIDER_SCENARIO": str(scenario),
               "PATH": os.pathsep.join([str(fake_bin), path_without(PROVIDER_CLIS | RELAY_TOOLS, fakes / "hidden")])}
        with ExitStack() as stack:
            server = checks.run("start Ferrum on the copy", lambda: Server(
                stack, args.rust_command, home, secrets.token_urlsafe(32), secrets.token_bytes(32), env))
            if server is None:
                return 1
            # A real database's projections can be tens of MiB, as clients accept: no frame limit.
            server.socket.close()
            server.socket = stack.enter_context(connect(
                server.url.replace("http", "ws", 1) + "/ws?orchestrationProtocol=2",
                additional_headers={"Cookie": server.cookie}, compression=None, proxy=None, max_size=None))

            def shell():
                status, _, body = http(server.url, "GET", "/api/orchestration/shell",
                                       headers={"Cookie": server.cookie, **SHELL_HEADERS})
                assert status == 200, (status, body[:300])
                return json.loads(body)

            snapshot = checks.run("shell: the thread list", shell) or {}
            threads = sorted(snapshot.get("threads", []), key=lambda t: t.get("updatedAt") or "", reverse=True)
            print(f"  {len(snapshot.get('projects', []))} projects, {len(threads)} threads listed")
            for thread in threads[:3]:
                checks.run(f"read thread {thread['id']}", lambda thread=thread: len(success(server.rpc(
                    "orchestration.getThreadProjection", {"threadId": thread["id"]}), "getThreadProjection")
                    .get("turnItems", [])))
            checks.run("search messages", lambda: len(success(server.rpc(
                "orchestration.searchThreads", {"query": "the"}), "searchThreads").get("matches", [])))

            def drive():
                seeded = seed_turn(server.url, server.cookie, tmp / "checkouts", SCENARIO)
                success(server.rpc("orchestration.dispatchCommand", seeded["dispatch"]), "the driver's message")
                deadline = time.monotonic() + args.timeout
                while time.monotonic() < deadline and len(tool_answers(log)) < len(TOOL_CHECKS):
                    if (failure := driver_failure(server)) is not None:
                        raise AssertionError(f"the driver's turn failed: {failure}")
                    time.sleep(0.5)
                return tool_answers(log)

            answers = checks.run("drive the agent tools (a fake Claude driver)", drive) or []
            for index, (label, tool, _, _) in enumerate(TOOL_CHECKS):
                def check(index=index, tool=tool):
                    if index >= len(answers):
                        raise AssertionError("never called: the driver stopped before this call (see above)")
                    called, failed, text = answers[index]
                    assert called == tool, f"called {called}"
                    if failed:
                        raise AssertionError(text[:600])
                    print(f"    {text[:160]}")
                    return text[:200]
                checks.run(f"agent tool: {label} ({tool})", check)
        if args.keep:
            kept = work / f"preswap-smoke-home-{int(time.time())}"
            shutil.move(str(home), kept)
            print(f"kept the copied home at {kept}")
    failed = [label for label, ok, _, _ in checks.results if not ok]
    print(f"{len(checks.results) - len(failed)}/{len(checks.results)} pre-swap smoke checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
