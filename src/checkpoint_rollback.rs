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
    // The provider's conversation first, then the files (the reference's order).
    if let Err(error) = rewind_provider(&state, &effect).await {
        tracing::warn!(thread = %effect.thread_id, %error, "provider conversation rollback failed");
        fail(&state, &effect, ROLLBACK_FAILED_MESSAGE.to_owned()).await;
        return;
    }
    if let Some(cwd) = &effect.cwd {
        if !restore_files(&state, &effect, cwd).await {
            return;
        }
    }
    // The rewind's records (the reference's final write): the runs after the target and the
    // checkpoints taken after it.
    let _ = state
        .commit(crate::Event::ConversationRolledBack {
            thread_id: effect.thread_id.clone(),
            target: effect.target,
            at: crate::now(),
        })
        .await;
}

/// The provider turns the rollback drops: those of the runs after the target that ended on the
/// thread's current provider thread with a native turn of their own.
fn turns_to_drop(thread: &crate::Thread, target: u64, native_thread: &str) -> u32 {
    thread
        .runs
        .iter()
        .enumerate()
        .filter(|(index, run)| {
            *index as u64 + 1 > target
                && matches!(
                    run.status.as_str(),
                    "completed" | "interrupted" | "failed" | "cancelled"
                )
        })
        .filter(|(_, run)| {
            thread.provider.runs.get(&run.id).is_some_and(|record| {
                record.native_turn_id.is_some()
                    && record
                        .native_thread_id
                        .as_deref()
                        .is_none_or(|id| id == native_thread)
            })
        })
        .count() as u32
}

/// Rewinds the provider's own conversation to the target (`session.rollbackThread`), tried
/// [`ATTEMPTS`] times. Only Codex threads are rewound; nothing is sent when no turn goes.
async fn rewind_provider(state: &Arc<AppState>, effect: &CheckpointRestore) -> Result<(), String> {
    let settings = state.settings.internal().map_err(|e| e.to_string())?;
    let (spec, turns) = {
        let store = state.store.read().await;
        let Some(thread) = store.threads.get(&effect.thread_id) else {
            return Ok(());
        };
        let Ok(Some((provider, env))) = crate::provider_state::thread_provider_turn(
            &settings,
            &state.model_manifest.current(),
            &store,
            &effect.thread_id,
            &state.oauth,
            state.mcp_endpoint.get().map(String::as_str),
        ) else {
            return Ok(());
        };
        if provider.driver != crate::workspace::provider::CODEX {
            return Ok(());
        }
        let native = provider.resume.clone().unwrap_or_default();
        let turns = turns_to_drop(thread, effect.target, &native);
        let env_remove = if state.settings.policy.summary().is_some() {
            vec!["T3CODE_CODEX_LAUNCH_ARGS".into()]
        } else {
            vec![]
        };
        let spec = crate::workspace::TurnSpec {
            cwd: thread.cwd.clone(),
            env,
            env_remove,
            provider: Some(provider),
            ..Default::default()
        };
        (spec, turns)
    };
    if turns == 0 {
        return Ok(());
    }
    let mut last = String::new();
    for attempt in 0..ATTEMPTS {
        if attempt > 0 {
            tokio::time::sleep(Duration::from_millis(100 << (attempt - 1))).await;
        }
        match CommandHost::workspace(&**state)
            .rollback_provider_thread(spec.clone(), turns)
            .await
        {
            Ok(()) => return Ok(()),
            Err(error) => last = error,
        }
    }
    Err(last)
}

/// Records the rollback's failure on the thread (`checkpoint.rollback.fail`).
async fn fail(state: &Arc<AppState>, effect: &CheckpointRestore, message: String) {
    let _ = crate::orchestration::dispatch_orchestration_command(
        state.clone(),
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

/// The thread's folder back to the checkpoint, tried [`ATTEMPTS`] times; false (with the
/// failure recorded on the thread) when every attempt failed.
async fn restore_files(state: &Arc<AppState>, effect: &CheckpointRestore, cwd: &str) -> bool {
    let mut last = String::new();
    for attempt in 0..ATTEMPTS {
        if attempt > 0 {
            tokio::time::sleep(Duration::from_millis(100 << (attempt - 1))).await;
        }
        let nested: Vec<String> = crate::turn::checkpoint_repositories(
            state,
            CommandHost::workspace(&**state),
            &effect.thread_id,
        )
        .await
        .into_iter()
        .map(|repository| repository.cwd)
        .collect();
        match CommandHost::workspace(&**state)
            .restore_git_tree(cwd, &effect.tree, &nested)
            .await
        {
            Ok(()) => return true,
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
        state.clone(),
        json!({
            "type": "checkpoint.rollback.fail",
            "commandId": format!("{}:rollback-failed", effect.request_id),
            "threadId": effect.thread_id,
            "requestId": effect.request_id,
            "message": message,
        }),
    )
    .await;
    false
}
