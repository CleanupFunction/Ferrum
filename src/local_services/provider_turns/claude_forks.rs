//! A Claude `context: fork` skill's transcript, followed while the fork runs, as the reference's
//! adapter follows it (`followForkedSkillTranscript`): Claude Code withholds a fork's frames
//! from the stream until it ends, and writes its report only to its transcript, so the
//! transcript is read every second while it runs, and once more when it ends. Lines already
//! shown are not shown again when the stream repeats them (by `uuid`).
use serde_json::{json, Value};
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::time::Duration;

/// How often a running fork's transcript is read (`CLAUDE_FORKED_SKILL_TRANSCRIPT_POLL`).
pub(super) const POLL: Duration = Duration::from_secs(1);
/// How long an ended fork's report may take to reach its transcript
/// (`WORKFLOW_MEMBER_TRANSCRIPT_FLUSH_MS`).
pub(super) const FLUSH: Duration = Duration::from_millis(500);
/// The most read at once (`TRANSCRIPT_READ_BYTE_CAP`).
const READ_CAP: u64 = 512 * 1024;

/// One forked skill's transcript, as far as it was read.
pub(super) struct ForkFollow {
    /// The fork's task, which names its transcript (`agent-<task>.jsonl`).
    pub(super) task: String,
    /// `forked-command-<skill>`, the parent its frames name.
    pub(super) call: String,
    /// Its transcript, once found.
    file: Option<PathBuf>,
    /// How far it was read.
    offset: u64,
    /// The lines shown, by `uuid`.
    shown: HashSet<String>,
    /// Whether the last line shown ends the fork's turn (its report).
    pub(super) turn_ended: bool,
    /// Its task ended: its transcript is no longer polled, only kept to skip repeated frames.
    pub(super) finished: bool,
}

impl ForkFollow {
    pub(super) fn new(task: String, call: String) -> Self {
        ForkFollow {
            task,
            call,
            file: None,
            offset: 0,
            shown: HashSet::new(),
            turn_ended: false,
            finished: false,
        }
    }

    pub(super) fn located(&self) -> bool {
        self.file.is_some()
    }

    pub(super) fn shown(&self, uuid: &str) -> bool {
        self.shown.contains(uuid)
    }

    /// The conversation lines written since the last read, each as a frame of the fork (its
    /// `parent_tool_use_id` the fork's call), marked shown.
    pub(super) async fn read(&mut self, projects: &Path, session: &str) -> Vec<Value> {
        if !valid_agent_id(&self.task) {
            return Vec::new();
        }
        if self.file.is_none() {
            self.file = find(projects, session, &self.task).await;
        }
        let Some(file) = self.file.clone() else {
            return Vec::new();
        };
        let mut out = Vec::new();
        // Until a read ends short of the cap, or makes no progress.
        loop {
            let (contents, end, truncated) = match read_from(&file, self.offset).await {
                Some(read) => read,
                None => break,
            };
            let advanced = end != self.offset;
            self.offset = end;
            for line in conversation_lines(&contents) {
                let Some(uuid) = line["uuid"].as_str().map(str::to_owned) else {
                    continue;
                };
                if !self.shown.insert(uuid) {
                    continue;
                }
                self.turn_ended = turn_end(&line);
                let mut frame = line;
                frame["parent_tool_use_id"] = json!(self.call);
                out.push(frame);
            }
            if !truncated || !advanced {
                break;
            }
        }
        out
    }
}

/// `AGENT_ID_PATTERN`.
fn valid_agent_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 128
        && id
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-')
}

/// `findSubagentTranscriptDir`: Claude names the project folder after the resolved, possibly
/// hashed, working directory, so the session's folder is looked for in each.
async fn find(projects: &Path, session: &str, task: &str) -> Option<PathBuf> {
    let mut entries = tokio::fs::read_dir(projects).await.ok()?;
    while let Ok(Some(entry)) = entries.next_entry().await {
        let candidate = entry
            .path()
            .join(session)
            .join("subagents")
            .join(format!("agent-{task}.jsonl"));
        if tokio::fs::metadata(&candidate)
            .await
            .is_ok_and(|meta| meta.is_file())
        {
            return Some(candidate);
        }
    }
    None
}

/// The complete lines from `offset`, at most [`READ_CAP`] bytes: their text, the offset after
/// them, and whether the cap cut the read short.
async fn read_from(file: &Path, offset: u64) -> Option<(String, u64, bool)> {
    use tokio::io::{AsyncReadExt, AsyncSeekExt};
    let mut handle = tokio::fs::File::open(file).await.ok()?;
    let length = handle.metadata().await.ok()?.len();
    // A transcript rewritten shorter starts again.
    let offset = if length < offset { 0 } else { offset };
    handle.seek(std::io::SeekFrom::Start(offset)).await.ok()?;
    let wanted = (length - offset).min(READ_CAP);
    let mut bytes = vec![0; wanted as usize];
    handle.read_exact(&mut bytes).await.ok()?;
    // Only whole lines: the rest is read once it is complete.
    let whole = bytes
        .iter()
        .rposition(|b| *b == b'\n')
        .map_or(0, |at| at + 1);
    bytes.truncate(whole);
    let truncated = wanted < length - offset;
    Some((
        String::from_utf8_lossy(&bytes).into_owned(),
        offset + whole as u64,
        truncated,
    ))
}

/// `parseWorkflowAgentTranscriptLines`: the user and assistant lines, but for harness
/// bookkeeping (`isMeta`) and lines without a `uuid`.
fn conversation_lines(contents: &str) -> Vec<Value> {
    contents
        .lines()
        .filter(|line| !line.trim().is_empty())
        .filter_map(|line| serde_json::from_str::<Value>(line).ok())
        .filter(|entry| matches!(entry["type"].as_str(), Some("user" | "assistant")))
        .filter(|entry| entry["isMeta"] != true && entry["uuid"].is_string())
        .collect()
}

/// `isClaudeTranscriptTurnEnd`: an assistant line that stopped for a reason other than a tool
/// call.
fn turn_end(entry: &Value) -> bool {
    entry["type"] == "assistant"
        && entry["message"]["stop_reason"]
            .as_str()
            .is_some_and(|reason| reason != "tool_use")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn a_forks_transcript_is_read_once_line_by_line_as_it_grows() {
        let root = std::env::temp_dir().join(format!("t3-fork-{}", crate::platform::uuid_v4()));
        let folder = root.join("projects/p/sess/subagents");
        std::fs::create_dir_all(&folder).unwrap();
        let file = folder.join("agent-t1.jsonl");
        let line = |uuid: &str, kind: &str, stop: Value| {
            json!({"type": kind, "uuid": uuid,
                "message": {"role": kind, "content": [{"type": "text", "text": uuid}], "stop_reason": stop}})
            .to_string()
        };
        let mut fork = ForkFollow::new("t1".into(), "forked-command-x".into());
        assert!(fork.read(&root.join("projects"), "sess").await.is_empty());
        // A meta line and a line still being written are not read yet.
        std::fs::write(
            &file,
            format!(
                "{}\n{}\n{{\"type\":\"assi",
                json!({"type": "user", "uuid": "meta", "isMeta": true}),
                line("u1", "assistant", Value::Null)
            ),
        )
        .unwrap();
        let first = fork.read(&root.join("projects"), "sess").await;
        assert_eq!(first.len(), 1);
        assert_eq!(first[0]["parent_tool_use_id"], "forked-command-x");
        assert!(fork.shown("u1") && !fork.turn_ended);
        // The rest of the line, then the report.
        let mut rest = std::fs::read_to_string(&file).unwrap();
        rest.truncate(rest.rfind('\n').unwrap() + 1);
        rest.push_str(&format!("{}\n", line("u2", "assistant", json!("end_turn"))));
        std::fs::write(&file, rest).unwrap();
        let second = fork.read(&root.join("projects"), "sess").await;
        assert_eq!(second.len(), 1);
        assert_eq!(second[0]["uuid"], "u2");
        assert!(fork.turn_ended);
        assert!(fork.read(&root.join("projects"), "sess").await.is_empty());
        std::fs::remove_dir_all(&root).ok();
    }
}
