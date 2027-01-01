//! 실행기가 확인하는 조건만 계산한다. 연구의 가치는 Director가 판단한다.
use crate::{control::Settings, store::Records, task::Task};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Serialize)]
pub struct Choice {
    pub action: &'static str,
    pub target: Option<String>,
}
#[derive(Serialize)]
pub struct Plan {
    pub commit: String,
    pub version: u64,
    pub choices: Vec<Choice>,
    pub excluded: BTreeMap<String, String>,
}
pub fn targets(records: &Records, settings: &Settings) -> BTreeMap<String, String> {
    let mut blocked: BTreeMap<_, _> = settings
        .inactive
        .iter()
        .map(|id| (id.clone(), id.clone()))
        .collect();
    blocked.extend(records.problems.clone());
    for (id, r) in records.iter() {
        if !blocked.contains_key(id)
            && r.kind() == "Hypothesis"
            && r.questions()
                .all(|q| settings.inactive.contains(q) || records.problems.contains_key(q))
        {
            blocked.insert(id.clone(), r.questions().collect::<Vec<_>>().join(","));
        }
    }
    blocked
}

pub fn restricted(records: &Records, settings: &Settings) -> BTreeMap<String, String> {
    let mut blocked = targets(records, settings);
    for (id, tr) in &records.provenance {
        if let Some(cause) = tr
            .dependencies
            .iter()
            .filter_map(|k| k.split_once('@').map(|p| p.0))
            .find(|k| settings.inactive.contains(*k) || records.problems.contains_key(*k))
        {
            blocked.entry(id.clone()).or_insert(cause.to_owned());
        }
    }
    blocked
}
pub fn plan(records: &Records, settings: &Settings, commit: &str, tasks: &[Task]) -> Plan {
    let mut result = Plan {
        commit: commit.into(),
        version: settings.version,
        choices: vec![Choice {
            action: "discover-question",
            target: None,
        }],
        excluded: records.problems.clone(),
    };
    let occupied: BTreeSet<_> = tasks
        .iter()
        .filter(|t| !t.done())
        .filter_map(|t| t.focus.as_ref())
        .collect();
    let blocked = restricted(records, settings);
    for (id, r) in records.iter() {
        if !matches!(r.kind(), "Question" | "Hypothesis") {
            continue;
        }
        let reason = if let Some(cause) = blocked.get(id) {
            Some(format!("사용 제한 · {cause}"))
        } else if !records.provenance[id].changes.is_empty() {
            Some("근거 재검토 필요".into())
        } else if occupied.contains(id) {
            Some("이미 진행 중".into())
        } else if r.meta["x-rf-evidence"] == "반증" {
            Some("반증".into())
        } else if r.meta["x-rf-hold"] == true {
            Some("추가 연구 보류".into())
        } else {
            None
        };
        if let Some(why) = reason {
            result.excluded.insert(id.clone(), why);
            continue;
        }
        let mut add = |action| {
            result.choices.push(Choice {
                action,
                target: Some(id.clone()),
            })
        };
        if r.kind() == "Question" {
            add("discover-hypothesis");
        } else if let Some(e) = &records.ranking_error {
            result.excluded.insert(format!("exploit/{id}"), e.clone());
        } else {
            add("exploit");
        }
        add("revisit");
    }
    if let Some(e) = &records.ranking_error {
        result.excluded.insert("ranking".into(), e.clone());
    }
    result
}
