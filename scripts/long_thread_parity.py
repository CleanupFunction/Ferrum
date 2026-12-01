#!/usr/bin/env python3
"""Compare the windows the reference and the Rust server give of one long thread, read from the
same database.

The reference runs a thread of `--turns` fake Codex turns (`codex_long_turns.json`): each turn
updates a todo list, runs a command, changes a file and answers, so the thread holds plans,
nodes, provider turns, checkpoints and messages for every turn. The reference then stops, and its
database is copied to a fresh home for the Rust server. The reference starts again on its own home
and the Rust server on the copy: both read the same thread back from the same rows.

Each server's answers are then compared whole (sequences included, which both read from the same
rows):

- `orchestration.subscribeThread`'s bounded snapshot, for every combination of the client's
  options (`acceptDeferredWork`, `acceptCompactTurnItems`, `acceptDedupedBodies`,
  `acceptCompactIds`);
- `orchestration.getThreadProjection`;
- `GET /api/orchestration/threads/:id/bounded`, for every combination of its query
  (`deferWork`, `compactTurnItems`, `dedupeBodies`, `compactIds`).

A window keeps only the records its rows name and the live ones, so on a thread longer than its
window these show what each server keeps of every collection.

All data is fake. Nothing may leave loopback: every server runs behind the harness's loopback
proxy, which forwards nothing (parity_harness.assert_nothing_escaped).
"""
import argparse
from contextlib import ExitStack
import itertools
import json
from pathlib import Path
import secrets
import shlex
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import quote, urlencode

from websockets.sync.client import connect

import parity_harness
from client_initial_sync_parity import rpc
from client_thread_parity import FIXTURES, make_checkout, write_fake_clis
from parity_harness import (PROVIDER_CLIS, RELAY_TOOLS, encode, http, isolated_git_env, managed_server, path_without,
                            recv_frame)

THREAD = "thread:long-thread"
PROJECT = "project:long-thread"
SUBSCRIBE_OPTIONS = ("acceptDeferredWork", "acceptCompactTurnItems", "acceptDedupedBodies", "acceptCompactIds")
BOUNDED_QUERY = ("deferWork", "compactTurnItems", "dedupeBodies", "compactIds")
# Differences this suite knows of, by check name part: each must still differ (strict).
XFAIL = {
    "acceptCompactIds": "Rust does not compact ids (`acceptCompactIds`): its snapshot names every id in full",
    "compactIds": "Rust does not compact ids (`compactIds`): its snapshot names every id in full",
}
ACTIVE = {"queued", "preparing", "starting", "running", "waiting"}


def server_env(temporary, name):
    fake_bin = temporary / f"{name}-fake-bin"
    write_fake_clis(fake_bin, {"codex"})
    return {**isolated_git_env(temporary / "git"),
            "PATH": ":".join([str(fake_bin), path_without(PROVIDER_CLIS | RELAY_TOOLS, temporary / "bin")]),
            "FAKE_PROVIDER_CLI": str(FIXTURES / "fake_cli.py"),
            "FAKE_PROVIDER_LOG": str(temporary / f"{name}-provider.log"),
            "FAKE_PROVIDER_SCENARIO": str(FIXTURES / "codex_long_turns.json")}


def start(stack, command, home, env):
    return managed_server(stack, shlex.split(command), home, secrets.token_urlsafe(32), secrets.token_bytes(32),
                          env=env)


def run_turns(url, cookie, workspace, turns):
    """The project, the thread and its turns, each sent once the one before it settled."""
    make_checkout(workspace, "https://github.com/example/long-thread.git")
    status, _, body = http(url, "POST", "/api/projects/mutate", encode({
        "type": "project.create", "commandId": "create-project", "projectId": PROJECT, "title": "Long thread",
        "workspaceRoot": str(workspace)}), {"Cookie": cookie, "Content-Type": "application/json"})
    assert status == 200, (status, body[:300])
    rpc(url, cookie, "orchestration.dispatchCommand", {
        "type": "thread.create", "commandId": "create-thread", "threadId": THREAD, "projectId": PROJECT,
        "title": "Long thread", "modelSelection": {"instanceId": "codex", "model": "fixture"},
        "runtimeMode": "full-access", "interactionMode": "default", "branch": None, "worktreePath": None,
        "createdBy": "user", "creationSource": "web"})
    for turn in range(turns):
        message = f"message:long-{turn}"
        rpc(url, cookie, "orchestration.dispatchCommand", {
            "type": "message.dispatch", "commandId": f"turn-{turn}", "threadId": THREAD, "messageId": message,
            "text": f"Run echo hi and write notes.txt ({turn})", "attachments": [], "createdBy": "user",
            "creationSource": "web", "dispatchMode": {"type": "start_immediately"}})
        deadline = time.monotonic() + 60
        while True:
            runs = rpc(url, cookie, "orchestration.getThreadProjection", {"threadId": THREAD}).get("runs", [])
            run = next((r for r in runs if r.get("userMessageId") == message), None)
            if run is not None and run.get("status") not in ACTIVE and not any(r.get("status") in ACTIVE for r in runs):
                assert run["status"] == "completed", run
                break
            assert time.monotonic() < deadline, f"turn {turn} did not settle: {run}"
            time.sleep(0.3)


def subscribe(url, cookie, options):
    with connect(url.replace("http", "ws", 1) + "/ws?orchestrationProtocol=2", additional_headers={"Cookie": cookie},
                 proxy=None, compression=None, max_size=None) as ws:
        ws.send(encode({"_tag": "Request", "id": "thread", "tag": "orchestration.subscribeThread",
                        "payload": {"threadId": THREAD, "requestCompletionMarker": True, "acceptBoundedSnapshot": True,
                                    **options}, "headers": []}).decode())
        while True:
            frame = json.loads(recv_frame(ws, timeout=30))
            if frame.get("_tag") == "Chunk":
                ws.send(encode({"_tag": "Ack", "requestId": "thread"}).decode())
                for value in frame["values"]:
                    if value.get("kind") == "snapshot":
                        return value
            elif frame.get("_tag") == "Exit":
                raise AssertionError(f"subscribeThread ended: {frame}")


def answers(url, cookie):
    out = {}
    for flags in itertools.product((False, True), repeat=len(SUBSCRIBE_OPTIONS)):
        options = {name: True for name, on in zip(SUBSCRIBE_OPTIONS, flags) if on}
        out[f"subscribeThread {sorted(options) or ['bounded only']}"] = subscribe(url, cookie, options)
    out["getThreadProjection"] = rpc(url, cookie, "orchestration.getThreadProjection", {"threadId": THREAD})
    for flags in itertools.product((False, True), repeat=len(BOUNDED_QUERY)):
        query = {name: "1" for name, on in zip(BOUNDED_QUERY, flags) if on}
        status, _, body = http(url, "GET", f"/api/orchestration/threads/{quote(THREAD)}/bounded?{urlencode(query)}",
                               None, {"Cookie": cookie, "x-t3-orchestration-protocol": "2"})
        out[f"/bounded {sorted(query) or ['no query']}"] = {"status": status, "body": json.loads(body)}
    return out


def first_difference(a, b, path="$"):
    if type(a) is not type(b):
        return f"{path}: {json.dumps(a)[:160]} != {json.dumps(b)[:160]}"
    if isinstance(a, dict):
        for key in list(a) + [k for k in b if k not in a]:
            if key not in a or key not in b:
                return f"{path}.{key}: only in {'the reference' if key in a else 'Rust'}"
            found = first_difference(a[key], b[key], f"{path}.{key}")
            if found:
                return found
        return None
    if isinstance(a, list):
        for index, (x, y) in enumerate(zip(a, b)):
            found = first_difference(x, y, f"{path}[{index}]")
            if found:
                return found
        if len(a) != len(b):
            ids = lambda items: [i.get("id") if isinstance(i, dict) else i for i in items]
            return f"{path}: {len(a)} entries != {len(b)}; ids {ids(a)[:12]} vs {ids(b)[:12]}"
        return None
    return None if a == b else f"{path}: {json.dumps(a)[:160]} != {json.dumps(b)[:160]}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--original-command", required=True)
    parser.add_argument("--rust-command", required=True)
    parser.add_argument("--reference-root")
    parser.add_argument("--turns", type=int, default=16)
    args = parser.parse_args()
    with TemporaryDirectory() as temporary:
        temporary = Path(temporary)
        reference_home, rust_home = temporary / "reference-home", temporary / "rust-home"
        reference_env, rust_env = server_env(temporary, "reference"), server_env(temporary, "rust")
        with ExitStack() as stack:
            url, cookie = start(stack, args.original_command, reference_home, reference_env)
            run_turns(url, cookie, temporary / "workspace", args.turns)
        # The reference's rows, for the Rust server's home.
        (rust_home / "userdata").mkdir(parents=True)
        source = sqlite3.connect(reference_home / "userdata/statev2.sqlite")
        target = sqlite3.connect(rust_home / "userdata/statev2.sqlite")
        source.backup(target)
        target.close()
        source.close()
        found = {}
        with ExitStack() as stack:
            for name, command, home, env in (("reference", args.original_command, reference_home, reference_env),
                                             ("rust", args.rust_command, rust_home, rust_env)):
                url, cookie = start(stack, command, home, env)
                found[name] = answers(url, cookie)
        parity_harness.assert_nothing_escaped()
    failed = 0
    for check, original in found["reference"].items():
        difference = first_difference(original, found["rust"][check])
        expected = next((reason for part, reason in XFAIL.items() if part in check), None)
        if difference is None and expected is None:
            print(f"PASS {check}")
        elif difference is None:
            print(f"XPASS {check}: matched, but this suite expects: {expected}")
            failed += 1
        elif expected is not None:
            print(f"XFAIL {check}: {expected}")
        else:
            print(f"FAIL {check}: {difference}")
            failed += 1
    print(f"{len(found['reference']) - failed}/{len(found['reference'])} long thread checks as expected")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
