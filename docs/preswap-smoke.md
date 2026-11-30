# Pre-swap smoke test

`scripts/preswap_smoke.py` checks that a Ferrum build serves a real T3 database before you swap it in for the live server. It needs no environment link and no real provider: it starts a local Ferrum on a copy of the database and drives it over HTTP, WebSocket RPC and the agent tools.

```sh
python3 scripts/preswap_smoke.py \
  --database ~/.t3/userdata/statev2.sqlite \
  --rust-command target/debug/t3code-server
```

It prints one `PASS`/`FAIL` line per check, with its wall time, and exits non-zero if any check fails.

## What it checks

| Check | How |
| --- | --- |
| Copy the database | SQLite's backup API, from a read-only connection, into a fresh temporary home. A consistent copy, even while the live server writes. |
| Start Ferrum on the copy | The harness's server launch, with a fake Claude Code on its PATH, no provider CLIs, and the refusing proxy. |
| The thread list | `GET /api/orchestration/shell`; prints how many projects and threads it lists. |
| Thread reads | `orchestration.getThreadProjection` for the three most recently updated threads. |
| Message search | `orchestration.searchThreads`. |
| Agent tools | A fake Claude driver in a new sandbox project (a temporary git checkout) calls the tools below and checks that each answers without an error. |

The agent tools it calls, in order:
1. `t3_thread_list` and `t3_thread_search`.
2. `t3_thread_launch` with a first message.
3. `t3_thread_wait` and `t3_thread_read` on the launched thread.
4. `schedule_task`, `run_scheduled_task_now`, `list_scheduled_tasks` and `delete_scheduled_task`.

These are the live acceptance checks that need no real provider: listing and search, launching and reading a thread, and scheduled tasks. Turns on real providers, approvals, delegation and attachments still need a run against real providers.

## Safety

- **The source is never written.** It is opened `mode=ro`, so it can be the live server's own `statev2.sqlite`. Every write goes to the copy.
- **The copy is temporary.** It lives in a temporary directory, under `--work-dir` or `$TMPDIR`, that is deleted afterwards. `--keep` keeps it instead.
- **Disk:** the script refuses to start without about twice the database's size free in that directory. A live database of tens of GiB needs that much room for a few minutes.
- **Nothing leaves the machine:** no provider CLI runs (the fake one answers), and the server's off-loopback requests are refused and listed at the end.

## Options

| Option | Meaning |
| --- | --- |
| `--database PATH` | The `statev2.sqlite` to copy (required). |
| `--rust-command CMD` | The Ferrum server to start (required). |
| `--work-dir DIR` | Where the copy goes (default `$TMPDIR` or `/tmp`). The fake Claude Code, its fixture and its log always go in the system temporary directory: the harness keeps a provider program on the server's PATH only when its real file is there, and hides any other as a real CLI. |
| `--keep` | Keep the copied home, to inspect it. |
| `--timeout SECONDS` | How long the agent-tool checks may take (default 120). |
