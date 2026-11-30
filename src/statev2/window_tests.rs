//! A window read (`read::thread_window`) reads a thread's turn items and nodes as outlines and only
//! its window's records whole. These tests check that what a window is built from that read is
//! what it is built from the whole thread: `orchestration.getThreadProjection`'s answer and a
//! bounded snapshot's.
use super::lazy_tests::seeded_wide;
use super::*;
use crate::thread_history::Window;
use serde_json::{json, Value};

/// What `window` answers from a thread's records (`statev2::read` shape).
fn answer(thread_id: &str, records: Value, window: Window) -> Value {
    let projection = crate::thread_projection::wire_projection_of(thread_id, records);
    match window {
        Window::Read => crate::thread_history::bounded_read(&projection, 7),
        Window::Snapshot => {
            let (bounded, cursor, more) = crate::thread_history::bounded_snapshot(&projection, 7);
            json!([bounded, cursor, more])
        }
    }
}

fn window_read(conn: &Connection, thread_id: &str, window: Window) -> Value {
    let pick = |records: &Value| {
        let projection = crate::thread_projection::wire_projection_of(thread_id, records.clone());
        crate::thread_history::window_ids(&projection, window)
    };
    read::thread_window(conn, thread_id, &pick)
        .unwrap()
        .unwrap()
}

/// Records read whole: an outline has only the fields a window is chosen by.
fn whole_records(records: &Value, key: &str) -> usize {
    records[key]
        .as_array()
        .unwrap()
        .iter()
        .filter(|record| record.get("threadId").is_some())
        .count()
}

#[test]
fn a_window_read_answers_as_a_whole_read() {
    // Every case of the synthetic threads, each grown past a window.
    let (_home, conn) = seeded_wide(24, 700, 16);
    let mut checked = 0;
    for id in read::thread_ids(&conn).unwrap() {
        let whole = read::thread_projection(&conn, &id).unwrap().unwrap();
        for window in [Window::Read, Window::Snapshot] {
            let windowed = window_read(&conn, &id, window);
            assert_eq!(
                answer(&id, windowed.clone(), window),
                answer(&id, whole.clone(), window),
                "{id} {window:?}"
            );
            // Only the window's records were read whole.
            let items = whole["turnItems"].as_array().unwrap().len();
            assert!(items > 700, "{id}");
            let kept = whole_records(&windowed, "turnItems");
            assert!(kept < items / 2, "{id} {window:?}: {kept} of {items}");
            assert_eq!(
                windowed["turnItems"].as_array().unwrap().len(),
                items,
                "every turn item is there, as an outline or whole"
            );
            assert!(whole_records(&windowed, "nodes") < whole["nodes"].as_array().unwrap().len());
        }
        checked += 1;
    }
    assert_eq!(checked, 24);
}

#[test]
fn a_window_read_of_a_missing_thread_is_none() {
    let (_home, conn) = seeded_wide(1, 1, 1);
    let pick = |_: &Value| Default::default();
    assert!(read::thread_window(&conn, "thread:missing", &pick)
        .unwrap()
        .is_none());
}

/// The same on a real database, whose state directory `T3CODE_LAZY_PARITY_DIR` names: every
/// thread's answers from a window read equal those from a whole read. Prints only counts and
/// times.
#[test]
#[ignore]
fn a_window_read_answers_as_a_whole_read_on_a_real_database() {
    let Ok(dir) = std::env::var("T3CODE_LAZY_PARITY_DIR") else {
        return;
    };
    let conn = open(std::path::Path::new(&dir)).unwrap();
    let (mut whole_time, mut window_time) = (std::time::Duration::ZERO, std::time::Duration::ZERO);
    let (mut checked, mut differing) = (0, Vec::new());
    let mut slowest = (std::time::Duration::ZERO, std::time::Duration::ZERO, 0usize);
    for id in read::thread_ids(&conn).unwrap() {
        let started = std::time::Instant::now();
        let Some(whole) = read::thread_projection(&conn, &id).unwrap() else {
            continue;
        };
        let whole_read = started.elapsed();
        for window in [Window::Read, Window::Snapshot] {
            let started = std::time::Instant::now();
            let windowed = window_read(&conn, &id, window);
            let window_read = started.elapsed();
            window_time += window_read;
            whole_time += whole_read;
            if whole_read > slowest.0 {
                slowest = (
                    whole_read,
                    window_read,
                    whole["turnItems"].as_array().map_or(0, Vec::len),
                );
            }
            if answer(&id, windowed, window) != answer(&id, whole.clone(), window) {
                differing.push(format!("{} {window:?}", checked));
            }
        }
        checked += 1;
    }
    eprintln!(
        "checked {checked} threads; reads: whole {whole_time:?}, window {window_time:?}; \
         slowest whole read {:?} ({} turn items) against {:?} for its window; differing: {differing:?}",
        slowest.0, slowest.2, slowest.1
    );
    assert!(differing.is_empty(), "{differing:?}");
}
