//! A rollback's file restore (the reference's `CheckpointRollbackService` for the thread's own
//! folder): after `checkpoint.rollback` is dispatched, the thread's worktree goes back to the
//! checkpoint. A failed attempt is tried again (5 attempts, 100 ms doubling between them, as
//! the reference's effect worker does); the last failure is recorded on the thread
//! (`checkpoint.rollback.fail`) with the message a client shows.
use crate::orchestration::{CheckpointRestore, CommandHost};
use crate::server::AppState;
use serde_json::json;
use std::sync::Arc;
use std::time::Duration;

/// `ROLLBACK_FAILED_MESSAGE`.
const ROLLBACK_FAILED_MESSAGE: &str = "The provider could not roll back this conversation. Try again; if it keeps failing, check the provider and server logs.";
/// `maxAttempts` of the reference's effect worker.
const ATTEMPTS: u32 = 5;

pub(crate) async fn execute(state: Arc<AppState>, effect: CheckpointRestore) {
    let mut last = String::new();
    for attempt in 0..ATTEMPTS {
        if attempt > 0 {
            tokio::time::sleep(Duration::from_millis(100 << (attempt - 1))).await;
        }
        let nested: Vec<String> = crate::turn::checkpoint_repositories(
            &state,
            CommandHost::workspace(&*state),
            &effect.thread_id,
        )
        .await
        .into_iter()
        .map(|repository| repository.cwd)
        .collect();
        match CommandHost::workspace(&*state)
            .restore_git_tree(&effect.cwd, &effect.tree, &nested)
            .await
        {
            Ok(()) => return,
            Err(error) => last = error,
        }
    }
    tracing::warn!(thread = %effect.thread_id, error = %last, "checkpoint file restore failed");
    let message = if last == crate::workspace::GIT_INDEX_LOCKED {
        last
    } else {
        ROLLBACK_FAILED_MESSAGE.to_owned()
    };
    let _ = crate::orchestration::dispatch_orchestration_command(
        state,
        json!({
            "type": "checkpoint.rollback.fail",
            "commandId": format!("{}:rollback-failed", effect.request_id),
            "threadId": effect.thread_id,
            "requestId": effect.request_id,
            "message": message,
        }),
    )
    .await;
}
