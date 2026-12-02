#!/usr/bin/env python3
"""Rolling a thread back to a checkpoint (`checkpoint.rollback`), files included, on the
reference and on the Rust server.

Each flow makes a project repository on `main` (with a committed `.gitignore` that ignores
`*.log`), launches a thread in a new worktree on `feature` whose fake Codex turn writes
`README.md` and a new `new.txt`, and waits for the turn's checkpoint. The script then changes
the worktree by hand, as a person might after the turn, and rolls the thread back to the
turn's checkpoint (the latest, so no provider conversation is rewound):
- edits `README.md` and stages that edit;
- deletes `tracked.txt` (committed) and `new.txt` (the turn's, untracked);
- adds an untracked `extra/x.txt` and an ignored `keep.log`.

Flows:
- restore latest: `restoreFiles` omitted: the worktree goes back to the checkpoint. The
  checkpoint's files return, files added since are removed, ignored files stay, the index
  ends equal to HEAD, and HEAD and the branch do not move.
- rewind without files: `restoreFiles: false`: the files stay as the script left them.
- project folder thread: a thread in the project folder itself (no worktree): file restore is
  refused, since the folder may hold others' changes; nothing changes.

Refusals (nothing changes on disk in any of them):
- wrong scope / unknown checkpoint: the command names another scope, or no checkpoint.
- deleted thread: the thread is deleted before the rollback.
- shared worktree: a second thread is launched into the first's worktree.
- idle side chat: a side chat of the thread (which shares its worktree) that has not run:
  the restore goes ahead, as nothing of the side chat's can be in the folder.
- busy side chat: the side chat has a run under way (its turn is still starting): refused.
- repository checkpoint: the target is a nested repository's checkpoint (a thread in a project
  folder holding a clone at `vendor/lib`, whose turn also wrote the clone's `README.md`).
- locked index: Git's index lock is held in the worktree while the restore runs: every attempt
  fails, and the thread records the index-lock message.

Task folder:
- task folder: the project repository holds a repository `a` of its own (untracked in it), so
  the worktree launch makes a task folder: the project's worktree with `a`'s inside it. The
  turn writes `a/README.md` too, and the hand edits also change `a/README.md` and add
  `a/extra.txt`. The rollback restores both folders: `a`'s from its own checkpoint. Compared
  too: `a`'s `git status` and branch.
- linked project folder: the project folder is no repository but holds repositories `a` and
  `b`, so its task folder links the project's files and holds `a`'s and `b`'s worktrees. The
  thread's own folder has no snapshot (its checkpoints are missing); the rollback restores
  `a` from its own checkpoint.
- linked project folder unchanged: the same, but the turn changed no repository:
  with nothing to go back to, the rollback is refused as missing.
- task folder with a locked repository: the same, with Git's index lock held in `a`'s
  worktree: `a` cannot be restored, so the project's worktree, restored first, is put back
  too, and the thread records the index-lock message.

Compared: the dispatch reply, every file in the folder with its content (not `.git`),
`git status`, HEAD and the branch, and the thread's rollback fields, runs and checkpoint
statuses (from the turn's checkpoint on). All data is fake: temporary homes, local repositories and a fake CLI.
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
import time
from urllib.parse import quote

from client_thread_parity import FIXTURES, GIT_ISOLATION, write_fake_clis
from link_request_parity import TIME, UUID, Server
from parity_harness import PROVIDER_CLIS, RELAY_TOOLS, encode, http, isolated_git_env, path_without

PROJECT = "project:rollback"
THREAD = "thread:rollback"
TURN_FILES = {"README.md": "written by the turn\n", "new.txt": "new from the turn\n"}
# The repository checkpoint flow's turn also changes the clone.
CLONE_FILES = {**TURN_FILES, "vendor/lib/README.md": "clone from the turn\n"}


def git(*args):
    return subprocess.run(["git", *args], env={**os.environ, **GIT_ISOLATION},  # parity-env: git, not a T3 server
                          check=True, capture_output=True, text=True).stdout.strip()


def project_repository(folder):
    folder.mkdir(parents=True)
    git("init", "-qb", "main", str(folder))
    (folder / "README.md").write_text("committed\n")
    (folder / "tracked.txt").write_text("tracked\n")
    (folder / ".gitignore").write_text("*.log\n")
    git("-C", str(folder), "add", ".")
    git("-C", str(folder), "-c", "user.email=test@example.test", "-c", "user.name=Parity", "commit", "-qm", "Fixture")


def projection(server):
    return server.rpc("orchestration.getThreadProjection", {"threadId": THREAD}).get("value", {})


def wait_for(server, done, seconds):
    deadline = time.monotonic() + seconds
    while True:
        current = projection(server)
        if done(current) or time.monotonic() > deadline:
            return current
        time.sleep(0.25)


def settled(current):
    runs = current.get("runs", [])
    return bool(runs) and all(
        r.get("status") not in ("preparing", "starting", "running", "waiting", "queued") for r in runs) \
        and any(c.get("appRunOrdinal") == 1 for c in current.get("checkpoints", []))


def files(folder):
    out = {}
    for path in sorted(Path(folder).rglob("*")):
        relative = path.relative_to(folder)
        if ".git" in relative.parts or not path.is_file():
            continue
        # A restore under way may remove a file between the listing and the read.
        try:
            out[str(relative)] = path.read_text()
        except FileNotFoundError:
            continue
    return out


def hand_edits(folder):
    (folder / "README.md").write_text("edited by hand\n")
    git("-C", str(folder), "add", "README.md")
    (folder / "tracked.txt").unlink(missing_ok=True)
    if (folder / "new.txt").exists():
        (folder / "new.txt").unlink()
    (folder / "extra").mkdir(exist_ok=True)
    (folder / "extra" / "x.txt").write_text("added by hand\n")
    (folder / "keep.log").write_text("ignored\n")


def state(server, folder, repo=None):
    current = projection(server)
    thread = current.get("thread", {})
    repo = repo or folder
    return {
        "files": files(folder),
        "status": git("-C", str(repo), "status", "--porcelain=v1", "-uall"),
        "branch": git("-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"),
        "rollbackFailure": thread.get("rollbackFailure"),
        "rollbackUnrestored": thread.get("rollbackUnrestored", "<absent>"),
        "runs": [r.get("status") for r in current.get("runs", [])],
        # From the turn's on: a worktree thread's thread-start baseline is a separate gap.
        "checkpoints": [(c.get("ordinalWithinScope"), c.get("status")) for c in current.get("checkpoints", [])
                        if (c.get("ordinalWithinScope") or 0) >= 1],
    }


def flow(server, root, strategy, restore_files, before=None, change=None, target_of=None, nested=False,
         fails=False, linked=False):
    folder = root / "projects" / "app"
    if linked:
        # A plain folder holding two repositories, with a file of its own.
        folder.mkdir(parents=True)
        (folder / "AGENTS.md").write_text("Notes for agents\n")
        for name in ("a", "b"):
            repo = folder / name
            repo.mkdir()
            git("init", "-qb", "main", str(repo))
            (repo / "README.md").write_text(f"{name}\n")
            git("-C", str(repo), "add", ".")
            git("-C", str(repo), "-c", "user.email=test@example.test", "-c", "user.name=Parity", "commit", "-qm", "Fixture")
    else:
        project_repository(folder)
    if nested:
        inner = folder / "a"
        inner.mkdir()
        git("init", "-qb", "main", str(inner))
        (inner / "README.md").write_text("a\n")
        git("-C", str(inner), "add", ".")
        git("-C", str(inner), "-c", "user.email=test@example.test", "-c", "user.name=Parity", "commit", "-qm", "A")
    if target_of is not None:
        clone = folder / "vendor" / "lib"
        clone.mkdir(parents=True)
        git("init", "-qb", "main", str(clone))
        (clone / "README.md").write_text("clone\n")
        git("-C", str(clone), "add", ".")
        git("-C", str(clone), "-c", "user.email=test@example.test", "-c", "user.name=Parity", "commit", "-qm", "Clone")
    http(server.url, "POST", "/api/projects/mutate", encode({
        "type": "project.create", "commandId": "create-project", "projectId": PROJECT,
        "title": "Rollback", "workspaceRoot": str(folder)}),
        {"Cookie": server.cookie, "Content-Type": "application/json"})
    launched = server.rpc("orchestration.launchThread", {
        "commandId": "launch", "threadId": THREAD, "projectId": PROJECT, "title": "Rollback",
        "modelSelection": {"instanceId": "codex", "model": "fixture"}, "runtimeMode": "full-access",
        "interactionMode": "default", "workspaceStrategy": strategy,
        "initialMessage": {"text": "Write files", "attachments": []}})
    current = wait_for(server, settled, 60)
    worktree = Path(current.get("thread", {}).get("worktreePath") or folder)
    record = {"launch": launched.get("_tag"), "worktree is the project": worktree == folder}
    # A linked project folder is no repository: its Git state is `a`'s.
    repo = worktree / "a" if linked else worktree
    head = git("-C", str(repo), "rev-parse", "HEAD")
    record["after the turn"] = files(worktree)
    if linked:
        (worktree / "a" / "README.md").write_text("a edited by hand\n")
        (worktree / "a" / "extra.txt").write_text("added by hand\n")
    else:
        hand_edits(worktree)
    if nested:
        (worktree / "a" / "README.md").write_text("a edited by hand\n")
        (worktree / "a" / "extra.txt").write_text("added by hand\n")
    pick = target_of or (lambda checkpoint: checkpoint.get("appRunOrdinal") == 1)
    target = next((c for c in current.get("checkpoints", []) if pick(c)), {})
    command = {"type": "checkpoint.rollback", "commandId": "rollback-1", "threadId": THREAD,
               "scopeId": target.get("scopeId"), "checkpointId": target.get("id")}
    if restore_files is not None:
        command["restoreFiles"] = restore_files
    if change is not None:
        change(command)
    if before is not None:
        record["before"] = before(server, worktree)
    reply = server.rpc("orchestration.dispatchCommand", command)
    record["dispatch"] = {"_tag": reply.get("_tag"), "cause": reply.get("cause") if reply.get("_tag") != "Success" else None}
    edited = files(worktree)
    # The restore runs after the dispatch answers: wait for the files to change or a failure.
    failed = lambda p: (p.get("thread") or {}).get("rollbackFailure")
    # A restore that fails puts back what it restored before each new attempt: only its
    # recorded failure says it ended.
    wait_for(server, failed if fails else lambda p: files(worktree) != edited or failed(p),
             15 if fails else 10 if restore_files is None and reply.get("_tag") == "Success" else 2)
    time.sleep(0.5)
    record["after the rollback"] = state(server, worktree, repo)
    record["head moved"] = git("-C", str(repo), "rev-parse", "HEAD") != head
    if nested:
        record["a after the rollback"] = {
            "status": git("-C", str(worktree / "a"), "status", "--porcelain=v1", "-uall"),
            "branch": git("-C", str(worktree / "a"), "rev-parse", "--abbrev-ref", "HEAD")}
    record["rollbackRequestId"] = (projection(server).get("thread") or {}).get("rollbackRequestId")
    return record


def restore_latest(server, root):
    return flow(server, root, {"type": "worktree", "baseRef": "main", "branch": "feature"}, None)


def rewind_without_files(server, root):
    return flow(server, root, {"type": "worktree", "baseRef": "main", "branch": "feature"}, False)


def project_folder_thread(server, root):
    return flow(server, root, {"type": "root"}, None)


WORKTREE = {"type": "worktree", "baseRef": "main", "branch": "feature"}


def wrong_scope(server, root):
    return flow(server, root, WORKTREE, None,
                change=lambda command: command.update(scopeId="checkpoint-scope:thread:thread%3Aother:name:root"))


def unknown_checkpoint(server, root):
    return flow(server, root, WORKTREE, None,
                change=lambda command: command.update(checkpointId=command["checkpointId"][:-1] + "9"))


def deleted_thread(server, root):
    def delete(server, worktree):
        return server.rpc("orchestration.dispatchCommand",
                          {"type": "thread.delete", "commandId": "delete-thread", "threadId": THREAD}).get("_tag")
    return flow(server, root, WORKTREE, None, before=delete)


def shared_worktree(server, root):
    def second(server, worktree):
        launched = server.rpc("orchestration.launchThread", {
            "commandId": "launch-second", "threadId": "thread:second", "projectId": PROJECT, "title": "Second",
            "modelSelection": {"instanceId": "codex", "model": "fixture"}, "runtimeMode": "full-access",
            "interactionMode": "default",
            "workspaceStrategy": {"type": "existing_worktree", "worktreePath": str(worktree)},
            "initialMessage": {"text": "Share it", "attachments": []}})
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            other = server.rpc("orchestration.getThreadProjection", {"threadId": "thread:second"}).get("value", {})
            if settled(other):
                break
            time.sleep(0.25)
        # Its turn wrote the same files; the hand edits stand again.
        hand_edits(worktree)
        return launched.get("_tag")
    return flow(server, root, WORKTREE, None, before=second)


def side_chat(ran):
    def make(server, worktree):
        forked = server.rpc("orchestration.dispatchCommand", {
            "type": "thread.fork", "commandId": "fork-side-chat", "sourceThreadId": THREAD,
            "targetThreadId": "thread:side", "sourcePoint": {"type": "latest_stable"},
            "createdBy": "user", "creationSource": "web", "sideChat": True})
        if ran:
            server.rpc("orchestration.dispatchCommand", {
                "type": "message.dispatch", "commandId": "side-message", "threadId": "thread:side",
                "messageId": "message:side", "text": "Look around", "attachments": [],
                "createdBy": "user", "creationSource": "web", "dispatchMode": {"type": "start_immediately"}})
            # The run is recorded before the dispatch answers; it stays under way.
            time.sleep(1)
        side = server.rpc("orchestration.getThreadProjection", {"threadId": "thread:side"}).get("value", {})
        return {"fork": forked.get("_tag"), "worktree shared": (side.get("thread") or {}).get("worktreePath") == str(worktree),
                "runs": [r.get("status") for r in side.get("runs", [])]}
    return make


def idle_side_chat(server, root):
    return flow(server, root, WORKTREE, None, before=side_chat(False))


def busy_side_chat(server, root):
    return flow(server, root, WORKTREE, None, before=side_chat(True))


def repository_checkpoint(server, root):
    return flow(server, root, {"type": "root"}, None,
                target_of=lambda checkpoint: ":name:repository" in checkpoint.get("scopeId", "")
                and checkpoint.get("runId") is not None)


def locked_index(server, root):
    def lock(server, worktree):
        path = git("-C", str(worktree), "rev-parse", "--path-format=absolute", "--git-path", "index.lock")
        Path(path).write_text("")
        return "locked"
    record = flow(server, root, WORKTREE, None, before=lock, fails=True)
    return record


def task_folder(server, root):
    return flow(server, root, WORKTREE, None, nested=True)


def task_folder_locked(server, root):
    def lock(server, worktree):
        path = git("-C", str(worktree / "a"), "rev-parse", "--path-format=absolute", "--git-path", "index.lock")
        Path(path).write_text("")
        return "locked"
    return flow(server, root, WORKTREE, None, nested=True, before=lock, fails=True)


def linked_project_folder(server, root):
    return flow(server, root, {"type": "worktree", "baseRef": "HEAD", "branch": "feature"}, None, linked=True)


FLOWS = (("restore latest", restore_latest),
         ("linked project folder", linked_project_folder),
         ("linked project folder unchanged", linked_project_folder),
         ("task folder", task_folder),
         ("task folder with a locked repository", task_folder_locked),
         ("wrong scope", wrong_scope),
         ("unknown checkpoint", unknown_checkpoint),
         ("deleted thread", deleted_thread),
         ("shared worktree", shared_worktree),
         ("idle side chat", idle_side_chat),
         ("busy side chat", busy_side_chat),
         ("repository checkpoint", repository_checkpoint),
         ("locked index", locked_index),
         ("rewind without files", rewind_without_files),
         ("project folder thread", project_folder_thread))


def scenario(tmp, name):
    steps = json.loads((FIXTURES / "codex_turn.json").read_text())
    at = next(i for i, step in enumerate(steps["steps"]) if step.get("expect") == "turn/start")
    written = {} if "folder-unchanged" in name else \
        {"a/README.md": "a from the turn\n"} if "linked" in name else \
        CLONE_FILES if "repository-checkpoint" in name else \
        {**TURN_FILES, "a/README.md": "a from the turn\n"} if "task-folder" in name else TURN_FILES
    steps["steps"].insert(at + 1, {"writeFiles": written})
    path = tmp / f"{name}.json"
    path.write_text(json.dumps(steps))
    return path


def mask(value, tmp):
    text = json.dumps(value, sort_keys=True)
    for side in ("original", "rust"):
        home = f"{tmp}/{side}"
        once = quote(home, safe="-_.!~*'()")
        # Checkpoint ids carry the path encoded once or twice.
        text = text.replace(quote(once, safe="-_.!~*'()"), "<home>").replace(once, "<home>").replace(home, "<home>")
    return json.loads(TIME.sub("<time>", UUID.sub("<uuid>", text)))


def start(stack, side, flow_name, command, tmp):
    fake_bin = tmp / f"{side}-{flow_name}-bin"
    write_fake_clis(fake_bin, {"codex"})
    log = tmp / f"{side}-{flow_name}-provider.log"
    env = {**GIT_ISOLATION, "FAKE_PROVIDER_CLI": str(FIXTURES / "fake_cli.py"), "FAKE_PROVIDER_LOG": str(log),
           "FAKE_PROVIDER_SCENARIO": str(scenario(tmp, f"{side}-{flow_name}")),
           "PATH": os.pathsep.join([str(fake_bin), path_without(PROVIDER_CLIS | RELAY_TOOLS, tmp / f"{side}-{flow_name}-hidden")])}
    root = tmp / side / flow_name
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
            for name, run in FLOWS:
                with ExitStack() as stack:
                    server, root = start(stack, side, name.replace(" ", "-"), command, tmp)
                    record.update({f"{name}: {key}": value for key, value in run(server, root).items()})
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
            print(f"  original {json.dumps(original[name])[:2500]}\n  rust     {json.dumps(rust.get(name))[:2500]}")
    print(f"{len(original) - failures}/{len(original)} checkpoint rollback checks matched across the reference and the Rust server")
    return int(failures != 0)


if __name__ == "__main__":
    raise SystemExit(main())
