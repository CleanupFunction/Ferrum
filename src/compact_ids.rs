//! The opt-in compact id form of a thread's snapshot and history pages (`withRecordIdTable`,
//! `packages/contracts/src/orchestrationV2IdTable.ts`): on each record (an element of a top-level
//! array, a top-level object, or a record's `item`), the values under `id`, `*Id` and `*Ids`
//! become indexes into the response's `ids` table, each distinct id once, in first-seen order.
//! Clients that ask for it (`acceptCompactIds`, `compactIds=1`) expand them again; the rule is
//! fixed by the protocol.
use serde_json::{Map, Value};
use std::collections::HashMap;

fn is_id_key(key: &str) -> bool {
    key == "id" || key.ends_with("Id")
}

fn is_id_list_key(key: &str) -> bool {
    key.ends_with("Ids")
}

/// The ids table being built: its entries and where each sits (strings and numbers apart, as
/// JavaScript's `Map` keeps them).
#[derive(Default)]
struct Table {
    ids: Vec<Value>,
    index: HashMap<(bool, String), usize>,
}

impl Table {
    /// `ref`: a string or number becomes its index; anything else stays as it is.
    fn reference(&mut self, value: &Value) -> Value {
        let key = match value {
            Value::String(text) => (false, text.clone()),
            Value::Number(number) => (true, number.to_string()),
            _ => return value.clone(),
        };
        let next = self.ids.len();
        let position = *self.index.entry(key).or_insert_with(|| next);
        if position == next {
            self.ids.push(value.clone());
        }
        Value::from(position)
    }

    fn record(&mut self, record: &Map<String, Value>) -> Value {
        let mut out = Map::new();
        for (key, value) in record {
            let value = if is_id_key(key) {
                self.reference(value)
            } else if is_id_list_key(key) && value.is_array() {
                Value::Array(
                    value
                        .as_array()
                        .into_iter()
                        .flatten()
                        .map(|entry| self.reference(entry))
                        .collect(),
                )
            } else if key == "item" && value.is_object() {
                self.record(value.as_object().expect("an object"))
            } else {
                value.clone()
            };
            out.insert(key.clone(), value);
        }
        Value::Object(out)
    }

    /// `internRecordIds`: each top-level array's object elements and each top-level object.
    fn container(&mut self, container: &Map<String, Value>) -> Value {
        let mut out = Map::new();
        for (key, value) in container {
            let value = match value {
                Value::Array(records) => Value::Array(
                    records
                        .iter()
                        .map(|record| match record {
                            Value::Object(record) => self.record(record),
                            other => other.clone(),
                        })
                        .collect(),
                ),
                Value::Object(record) => self.record(record),
                other => other.clone(),
            };
            out.insert(key.clone(), value);
        }
        Value::Object(out)
    }
}

/// `response` in the compact id form: the records under `container` (a key of `response`, or the
/// response itself with `None`) interned, and the `ids` table added last. A response whose
/// container is not an object is left as it is.
pub(crate) fn with_id_table(response: &mut Value, container: Option<&str>) {
    let mut table = Table::default();
    match container {
        Some(key) => {
            let Some(Value::Object(records)) = response.get(key) else {
                return;
            };
            let interned = table.container(records);
            response[key] = interned;
        }
        None => {
            let Some(records) = response.as_object() else {
                return;
            };
            *response = table.container(records);
        }
    }
    response["ids"] = Value::Array(table.ids);
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn ids_index_the_table_in_first_seen_order() {
        let mut snapshot = json!({
            "kind": "snapshot", "snapshotSequence": 3,
            "projection": {
                "thread": {"id": "t", "projectId": "p", "title": "x"},
                "runs": [{"id": "r", "threadId": "t", "userMessageId": null, "ordinal": 1}],
                "visibleTurnItems": [{"position": 0, "sourceThreadId": "t", "sourceItemId": "i",
                    "item": {"id": "i", "runId": "r", "nested": {"runId": "kept"}}}],
                "plans": [{"id": "p2", "stepIds": ["s", 7, null]}],
                "updatedAt": "2026-01-01T00:00:00.000Z",
            },
            "historyCursor": "c",
        });
        with_id_table(&mut snapshot, Some("projection"));
        assert_eq!(
            snapshot,
            json!({
                "kind": "snapshot", "snapshotSequence": 3,
                "projection": {
                    "thread": {"id": 0, "projectId": 1, "title": "x"},
                    "runs": [{"id": 2, "threadId": 0, "userMessageId": null, "ordinal": 1}],
                    "visibleTurnItems": [{"position": 0, "sourceThreadId": 0, "sourceItemId": 3,
                        "item": {"id": 3, "runId": 2, "nested": {"runId": "kept"}}}],
                    "plans": [{"id": 4, "stepIds": [5, 6, null]}],
                    "updatedAt": "2026-01-01T00:00:00.000Z",
                },
                "historyCursor": "c",
                "ids": ["t", "p", "r", "i", "p2", "s", 7],
            })
        );
    }

    #[test]
    fn a_page_interns_its_top_level_records() {
        let mut page = json!({"snapshotSequence": 1, "items": [{"sourceItemId": "a", "item": {"id": "a"}}],
            "nextCursor": null, "hasMoreHistory": false});
        with_id_table(&mut page, None);
        assert_eq!(
            page,
            json!({"snapshotSequence": 1, "items": [{"sourceItemId": 0, "item": {"id": 0}}],
                "nextCursor": null, "hasMoreHistory": false, "ids": ["a"]})
        );
    }

    #[test]
    fn a_string_and_a_number_are_different_ids() {
        let mut page = json!({"items": [{"id": "1"}, {"id": 1}, {"id": "1"}]});
        with_id_table(&mut page, None);
        assert_eq!(
            page,
            json!({"items": [{"id": 0}, {"id": 1}, {"id": 0}], "ids": ["1", 1]})
        );
    }
}
