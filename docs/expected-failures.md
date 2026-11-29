# Expected failures: what they are

The parity suites list the checks known to differ from the pinned reference (`2e830d77`) in expected-failure files. Each entry fails CI if it starts passing, and is removed then. This page groups them, so it's clear which ones are Ferrum gaps worth fixing and who owns each one.

Counts are as of `main` `b8545ca` (#413 removed five Muse `live content` entries).

| File | Entries |
| --- | --- |
| [`scripts/client_thread_parity_xfail.json`](../scripts/client_thread_parity_xfail.json) | 88 |
| [`scripts/provider_status_parity_xfail.json`](../scripts/provider_status_parity_xfail.json) | 11 |
| [`scripts/client_rpc_parity_xfail.json`](../scripts/client_rpc_parity_xfail.json), [`scripts/shared_store_parity_xfail.json`](../scripts/shared_store_parity_xfail.json), [`scripts/parity_gaps.json`](../scripts/parity_gaps.json) | 0 |

## Live provider turns (88 entries)

Most entries are on the strict `live` check, which compares the whole interleaved order of a live turn's events. That order also shows where each server's commit batches place one record's update among the others'. The `live content` check (#399) ignores that placement and compares each record's own transitions.

| Group | Entries | What it means | Owner |
| --- | --- | --- | --- |
| Reference race | 36 | Marked `Racy:`. The reference itself varies (its provider commit batch #39502, reactors, timeouts); each entry gives its counts. Nothing to fix in Ferrum. | None |
| Placement only | 28 | `live content` matches. Only where the reference's batch places the provider session's and thread's updates differs: it writes the session's latest state in whichever batch commits next. | Performance (batcher) |
| Batch coalescing | 9 | One side's batch merges a record's queued updates (an item streamed `running` then `completed` on one side, only `completed` on the other) or places a command's completion differently. | Performance (batcher) |
| Real Ferrum gap | 6 | Ferrum does something the reference doesn't; see the table below. | Mostly delegation |
| Intentional difference | 9 | A deliberate difference; see below. | None |

**Reference race:** `claude delegate`, `claude delegate worktree` (agent mcp, live), `claude delegate remote cancel` (peer calls), `claude delegate followup` (live, orchestration.subscribeThread (live turn), missing delivery task status), `claude delegate live` (live, items), `codex delegate` (agent mcp, live), `codex delegate followup`, `codex thread tools` (live, linked pull request sync), `grok approval interrupted` (cli approvals), `claude plan mode`, `claude steer` (live, items, shape), `claude approval interrupted`, `claude auto-accept-edits`, `claude approval-required`, `opencode turn`, `opencode second turn`, `opencode steer`, `opencode2 interrupt`, `kiro turn`, `muse interrupt`, `codex native subagent wake`, `codex native subagent stop`, `claude native subagent background`, `claude delegate cancel`, `muse crash`, `claude delegate stop`, `claude approval`, `claude approval declined`.

**Placement only:** `pi failed turn`, `pi interrupt`, `pi second turn`, `pi steer`, `pi stop then resume`, `opencode approval`, `opencode approval declined`, `opencode approval for session`, `opencode failed turn`, `opencode2 approval`, `opencode2 approval declined`, `opencode2 approval for session`, `opencode2 question`, `opencode2 steer`, `opencode2 failed turn`, `muse turn`, `muse second turn`, `muse model and effort`, `muse effort unlisted`, `muse agent mcp`, `muse approval`, `muse approval always`, `muse auto`, `muse approval declined`, `muse steer`, `muse failed turn`, `muse usage limit`, `muse approval for session`.

**Batch coalescing:** `acp auto`, `grok steer`, `opencode2 turn`, `opencode2 second turn`, `kiro second turn`, `kiro approval`, `kiro approval declined`, `kiro approval for session`, `kiro auto`.

### Real Ferrum gaps

| Entry | Cause | Suggested owner |
| --- | --- | --- |
| `claude delegate live` (live content), `claude delegate remote cancel` (live content) | Rust doesn't mark the parent's provider thread `not_loaded` again before the run that takes the delegated result. | Delegation |
| `claude delegate remote cancel` (live) | Rust starts the run that answers the steered delivery after the first turn's checkpoint; the reference starts it just before. The delivery card's extra updates are batching. | Delegation |
| `claude delegate remote stop` (live) | Rust captures the stopped run's checkpoint sooner, so the stopped task's `subagent.updated` streams after the checkpoint and the run's end. | Delegation |
| `codex native subagent late stop` (live) | At a late child turn's stop, Rust writes the interrupted subagent's node before its record; the reference writes the record first. | Delegation |
| `muse approval for session` (runtimeRequests) | Rust records the user's answer that Muse's card didn't offer (`acceptForSession`) as sent. The reference refuses it and records Muse's `cancel`. | Context handoff (provider requests) |

### Intentional differences

- `claude then codex`, `codex then claude`, `codex then claude then codex` (cli launch): the reference's Claude Agent SDK sets `CLAUDE_AGENT_SDK_VERSION` in its own process environment, so a Codex app-server started afterwards inherits it. Rust sets it only for the Claude Code CLI it starts.
- `antigravity auto-accept-edits read-only command` (items, live, live kinds, respondReply, runtimeRequests, live content): a user decision. In auto-accept-edits, Antigravity runs a plainly read-only command line without asking (see the README).

## Provider status (11 entries)

All eleven entries are one real Ferrum gap, the OpenCode 2 `catalog event subscription`. The reference follows the OpenCode 2 event stream when it loads the model catalog, so later model updates refresh it. Ferrum watches events only during a turn or a folder scan. Suggested owner: whoever owns the OpenCode catalog (the repin work).

## Keeping this page current

When a PR removes or reclassifies an entry, update the counts and lists here, along with the README total.
