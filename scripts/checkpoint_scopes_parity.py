#!/usr/bin/env python3
"""Nested repository checkpoint scopes, on the reference and on the Rust server.

A thread working in a project folder that holds other repositories records a checkpoint scope
for each repository its turn changed (`kind: "manual"`, with `repositoryPath` and `label`). Each
such scope keeps its own checkpoints: the baseline the run started from, and what the run left.
The root's capture leaves the nested repositories out, so it does not record a clone as an
embedded repository.

Flows:
- clone in the project: the project folder is a repository holding an independent clone at
  `vendor/lib`. A fake Codex turn edits `README.md` in both.
- untouched clone: the same, but the turn edits only the project's `README.md`: the clone gets
  no scope.
- submodule: the project holds a submodule at `modules/sub` (added with `git submodule add`
  from a repository outside it), and the turn edits the submodule's `README.md`. The
  submodule gets a scope; the root keeps its gitlink.
- task folder of a plain folder: the project folder is no repository and holds repositories `a`
  and `b`; the thread is launched in a task folder with `a`, and its turn edits `a`. The root's
  checkpoints are missing (turn 0 and the run's), and the turn diffs are an empty patch with
  `a`'s changes.
- plain project folder: the same folder, the thread in it (no task folder).
- checked out in a task folder: a project repository holds repositories `a` and `b`; the
  thread is launched in a task folder with `a` only. Its turn clones `b` where the task folder
  would have put it, inside the thread's folder (`checkedOutSince`), and edits `README.md` in
  both: each gets a scope.

Compared after the run settles (from the thread's projection):
- `checkpointScopes`: every field. Times and ids are masked; the id keeps its form.
- `checkpoints`, in order, by scope, ordinal, run, node, parent, `appRunOrdinal` and status.
  A repository checkpoint's `files` are compared too. The root's `files` and every `ref` and
  `capturedAt` are not compared: the root's file summary is a separate gap.
- The checkpoint turn items: still one, on the root scope.
- Whether the root's turn diff (`getTurnDiff` 0 to 1) names `vendor/lib`.
- The turn diffs themselves: `getTurnDiff` 0 to 1 and 1 to 1, and `getFullThreadDiff` to 1,
  with their `repositories` (each repository's name, paths and diff), or none when the thread
  checkpoints no repository.

All data is fake: temporary homes, local repositories and a fake CLI.
"""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
from urllib.parse import quote

from websockets.sync.client import connect

from client_thread_parity import FIXTURES, GIT_ISOLATION, write_fake_clis
from link_request_parity import TIME, UUID, Server
from parity_harness import PROVIDER_CLIS, RELAY_TOOLS, encode, http, isolated_git_env, path_without, recv_frame

PROJECT = "project:scopes"
THREAD = "thread:scopes"


def git(*args):
    return subprocess.run(["git", *args], env={**os.environ, **GIT_ISOLATION},  # parity-env: git, not a T3 server
                          check=True, capture_output=True, text=True).stdout.strip()


def repository(path):
    path.mkdir(parents=True, exist_ok=True)
    git("init", "-qb", "main", str(path))
    (path / "README.md").write_text(f"{path.name}\n")
    git("-C", str(path), "add", "README.md")
    git("-C", str(path), "-c", "user.email=test@example.test", "-c", "user.name=Parity", "commit", "-qm", "Fixture")


def projection(server):
    return server.rpc("orchestration.getThreadProjection", {"threadId": THREAD}).get("value", {})


def settled(current):
    runs = current.get("runs", [])
    return bool(runs) and all(
        r.get("status") not in ("preparing", "starting", "running", "waiting", "queued") for r in runs)


def wait_settled(server, seconds=60):
    deadline = time.monotonic() + seconds
    while True:
        current = projection(server)
        # The checkpoint lands after the run ends: the root's last, after any repository's.
        root = [c for c in current.get("checkpoints", []) if str(c.get("scopeId", "")).endswith(":name:root")
                and c.get("ordinalWithinScope", 0) >= 1]
        if (settled(current) and root) or time.monotonic() > deadline:
            return current
        time.sleep(0.25)


def scenario(tmp, name, turn):
    steps = json.loads((FIXTURES / "codex_turn.json").read_text())
    at = next(i for i, step in enumerate(steps["steps"]) if step.get("expect") == "turn/start")
    steps["steps"][at + 1:at + 1] = turn
    path = tmp / f"{name}.json"
    path.write_text(json.dumps(steps))
    return path


def watch(server, events, stop):
    """Each event `orchestration.subscribeThread` sends for the thread until `stop` is set, as
    its type (with the scope's kind for a checkpoint scope)."""
    with connect(server.url.replace("http", "ws", 1) + "/ws?orchestrationProtocol=2",
                 additional_headers={"Cookie": server.cookie}, proxy=None, compression=None, max_size=None) as ws:
        ws.send(encode({"_tag": "Request", "id": "thread", "tag": "orchestration.subscribeThread",
                        "payload": {"threadId": THREAD}, "headers": []}).decode())
        while not stop.is_set():
            try:
                frame = json.loads(recv_frame(ws, timeout=0.5))
            except TimeoutError:
                continue
            if frame.get("_tag") == "Ping":
                ws.send(encode({"_tag": "Pong"}).decode())
            elif frame.get("_tag") == "Chunk":
                ws.send(encode({"_tag": "Ack", "requestId": "thread"}).decode())
                for value in frame["values"]:
                    event = value.get("event") if value.get("kind") == "event" else None
                    if event:
                        payload = event.get("payload", {})
                        kind = payload.get("kind") if event["type"] == "checkpoint-scope.created" else None
                        if event["type"] == "checkpoint.captured":
                            kind = "root" if str(payload.get("scopeId", "")).endswith(":name:root") else "repository"
                        events.append(event["type"] + (f" {kind}" if kind else ""))
            elif frame.get("_tag") == "Exit":
                return


def at_capture(events):
    """The live events from the turn's capture on: from the first repository scope or checkpoint."""
    start = next((i for i, event in enumerate(events)
                  if event == "checkpoint-scope.created manual" or event.startswith("checkpoint.captured")),
                 len(events))
    return events[start:]


def observe(server, root, folder, strategy=None):
    status, _, _ = http(server.url, "POST", "/api/projects/mutate", encode({
        "type": "project.create", "commandId": "create-project", "projectId": PROJECT,
        "title": "Scopes", "workspaceRoot": str(folder)}),
        {"Cookie": server.cookie, "Content-Type": "application/json"})
    launched = server.rpc("orchestration.launchThread", {
        "commandId": "launch", "threadId": THREAD, "projectId": PROJECT, "title": "Scopes",
        "modelSelection": {"instanceId": "codex", "model": "fixture"}, "runtimeMode": "full-access",
        "interactionMode": "default", "workspaceStrategy": strategy or {"type": "root"},
        "initialMessage": {"text": "Edit both", "attachments": []}})
    # The thread exists once launched; its capture comes after the turn, well after this.
    events, stop = [], threading.Event()
    watcher = threading.Thread(target=watch, args=(server, events, stop), daemon=True)
    watcher.start()
    final = wait_settled(server)
    # Whatever the capture sends after the run settles has arrived by now.
    time.sleep(1.5)
    stop.set()
    watcher.join(10)
    record = {"project created": status, "launch": launched.get("_tag"),
              "runs": [r.get("status") for r in final.get("runs", [])]}
    record["checkpointScopes"] = final.get("checkpointScopes")
    # The order of the capture's live events: the reference writes a repository's scope before
    # its checkpoints.
    record["live at capture"] = at_capture(events)
    record["checkpoints"] = [
        {key: value for key, value in checkpoint.items()
         if key not in ("ref", "capturedAt") and not (key == "files" and checkpoint.get("scopeId", "").endswith(":name:root"))}
        for checkpoint in final.get("checkpoints", [])]
    record["checkpoint items"] = [
        {"scopeId": item.get("scopeId"), "checkpointId": item.get("checkpointId")}
        for item in final.get("turnItems", []) if item.get("type") == "checkpoint"]
    diff = server.rpc("orchestration.getTurnDiff", {"threadId": THREAD, "fromTurnCount": 0, "toTurnCount": 1})
    record["root diff names vendor/lib"] = "vendor/lib" in str(diff.get("value", {}).get("diff"))
    record["turn diff 0 to 1"] = diff
    record["turn diff 1 to 1"] = server.rpc("orchestration.getTurnDiff",
                                            {"threadId": THREAD, "fromTurnCount": 1, "toTurnCount": 1})
    record["full thread diff to 1"] = server.rpc("orchestration.getFullThreadDiff",
                                                 {"threadId": THREAD, "toTurnCount": 1})
    return record


def project_with_clone(root):
    folder = root / "projects" / "app"
    repository(folder)
    repository(folder / "vendor" / "lib")
    return folder


def clone_in_project(server, root, tmp):
    return observe(server, root, project_with_clone(root))


def untouched_clone(server, root, tmp):
    return observe(server, root, project_with_clone(root))


def submodule(server, root, tmp):
    source = root / "sources" / "sub"
    repository(source)
    folder = root / "projects" / "app"
    repository(folder)
    git("-C", str(folder), "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(source), "modules/sub")
    git("-C", str(folder), "-c", "user.email=test@example.test", "-c", "user.name=Parity", "commit", "-qm", "Submodule")
    return observe(server, root, folder)


def project_with_repositories(root):
    """A project folder that is a repository itself, holding repositories `a` and `b` (untracked
    in it): its task folder is the project's worktree, with `a`'s worktree inside."""
    folder = root / "projects" / "workspace"
    repository(folder)
    for name in ("a", "b"):
        repository(folder / name)
    return folder


def checked_out_in_task_folder(server, root, tmp):
    folder = project_with_repositories(root)
    return observe(server, root, folder, {"type": "worktree", "baseRef": "HEAD", "branch": "feature",
                                          "repositories": [{"path": str(folder / "a")}]})


def plain_folder_with_repositories(root):
    """A project folder that is not a repository, holding repositories `a` and `b`: its task
    folder is a tree of links with `a`'s worktree inside."""
    folder = root / "projects" / "workspace"
    folder.mkdir(parents=True)
    (folder / "notes.md").write_text("notes\n")
    for name in ("a", "b"):
        repository(folder / name)
    return folder


def task_folder_of_plain_folder(server, root, tmp):
    folder = plain_folder_with_repositories(root)
    return observe(server, root, folder, {"type": "worktree", "baseRef": "HEAD", "branch": "feature",
                                          "repositories": [{"path": str(folder / "a")}]})


def plain_project_folder(server, root, tmp):
    return observe(server, root, plain_folder_with_repositories(root))


def in_project(files):
    """A turn that writes `files` (relative to the project folder `projects/app`)."""
    return lambda project: [{"writeFiles": {str(project / "app" / name): text for name, text in files.items()}}]


FLOWS = (("clone in the project", clone_in_project,
          in_project({"README.md": "# project\n", "vendor/lib/README.md": "# clone\n"})),
         ("untouched clone", untouched_clone, in_project({"README.md": "# project\n"})),
         ("submodule", submodule, in_project({"modules/sub/README.md": "# submodule\n"})),
         # The thread's task folder has `a` only; the turn checks `b` out where the task folder
         # would have put it, inside the thread's folder, and edits both.
         # The thread's own folder is no repository: its root checkpoints are missing.
         ("task folder of a plain folder", task_folder_of_plain_folder,
          lambda project: [{"writeFiles": {"a/README.md": "# a\n"}}]),
         ("plain project folder", plain_project_folder,
          lambda project: [{"writeFiles": {str(project / "workspace" / "a" / "README.md"): "# a\n"}}]),
         ("checked out in a task folder", checked_out_in_task_folder,
          lambda project: [{"git": ["clone", "-q", str(project / "workspace" / "b"), "b"]},
                           {"writeFiles": {"a/README.md": "# a\n", "b/README.md": "# b\n"}}]))


def mask(value, tmp):
    text = json.dumps(value, sort_keys=True)
    for side in ("original", "rust"):
        home = f"{tmp}/{side}"
        once = quote(home, safe="-_.!~*'()")
        text = text.replace(quote(once, safe="-_.!~*'()"), "<home>").replace(once, "<home>").replace(home, "<home>")
    text = re.sub(r"<home>(%2F|%252F)[a-z0-9-]+", r"<home>\1<flow>", text)
    # A task folder's name ends with a hash of its server's own project path.
    text = re.sub(r"(feature-)[0-9a-f]{16}", r"\1<hash>", text)
    text = re.sub(r"<home>/[a-z0-9-]+/", "<home>/<flow>/", text)
    return json.loads(TIME.sub("<time>", UUID.sub("<uuid>", text)))


def start(stack, side, flow, command, tmp, turn):
    fake_bin = tmp / f"{side}-{flow}-bin"
    write_fake_clis(fake_bin, {"codex"})
    log = tmp / f"{side}-{flow}-provider.log"
    env = {**GIT_ISOLATION, "FAKE_PROVIDER_CLI": str(FIXTURES / "fake_cli.py"), "FAKE_PROVIDER_LOG": str(log),
           "FAKE_PROVIDER_SCENARIO": str(scenario(tmp, f"{side}-{flow}", turn(tmp / side / flow / "projects"))),
           "PATH": os.pathsep.join([str(fake_bin), path_without(PROVIDER_CLIS | RELAY_TOOLS, tmp / f"{side}-{flow}-hidden")])}
    root = tmp / side / flow
    return Server(stack, command, root, secrets.token_urlsafe(32), secrets.token_bytes(32), env), root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-command", required=True)
    parser.add_argument("--rust-command", required=True)
    parser.add_argument("--dump", type=Path, help="write both servers' answers here as JSON")
    args = parser.parse_args()
    results = {}
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        GIT_ISOLATION.update(isolated_git_env(tmp / "git"))
        for side, command in (("original", args.original_command), ("rust", args.rust_command)):
            record = {}
            for flow, run, turn in FLOWS:
                with ExitStack() as stack:
                    server, root = start(stack, side, flow.replace(" ", "-"), command, tmp, turn)
                    record.update({f"{flow}: {name}": value for name, value in run(server, root, tmp).items()})
            results[side] = mask(record, tmp)
    if args.dump:
        args.dump.write_text(json.dumps(results, indent=1, sort_keys=True))
    failures = 0
    original, rust = results["original"], results["rust"]
    for name in original:
        same = original[name] == rust.get(name)
        failures += not same
        print(f"{'PASS' if same else 'FAIL'} {name}")
        if not same:
            print(f"  original {json.dumps(original[name])[:3000]}\n  rust     {json.dumps(rust.get(name))[:3000]}")
    print(f"{len(original) - failures}/{len(original)} checkpoint scope checks matched across the reference and the Rust server")
    return int(failures != 0)


if __name__ == "__main__":
    raise SystemExit(main())
