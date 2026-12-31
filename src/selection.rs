//! 미리보기와 실제 배정이 같은 후보 집합과 확률을 사용한다.
use crate::{
    control::{ACTIONS, Settings},
    store::Records,
    task::Task,
};
use serde::{Deserialize, Serialize};
use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Choice {
    pub action: String,
    pub target: Option<String>,
    pub probability: f64,
}
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Plan {
    pub commit: String,
    pub version: u64,
    pub base: BTreeMap<String, f64>,
    pub choices: Vec<Choice>,
    pub excluded: BTreeMap<String, String>,
}
impl Plan {
    pub fn choose(&self, x: f64) -> Option<&Choice> {
        let mut sum = 0.;
        for c in &self.choices {
            sum += c.probability;
            if x < sum {
                return Some(c);
            }
        }
        self.choices.last()
    }
    pub fn exploit(&self, id: &str) -> f64 {
        self.choices
            .iter()
            .find(|x| x.action == "exploit" && x.target.as_deref() == Some(id))
            .map_or(0., |x| x.probability * 100.)
    }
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
        base: settings.selection.clone(),
        choices: vec![],
        excluded: BTreeMap::new(),
    };
    let mut occupied = BTreeSet::new();
    let mut questions = vec![];
    let mut hypotheses = vec![];
    let mut discover = true;
    for t in tasks.iter().filter(|t| !t.done()) {
        if let Some(target) = &t.target {
            occupied.insert(target);
        } else if t.scope == settings.scope {
            discover = false
        }
    }
    let blocked = restricted(records, settings);
    for (id, r) in records.iter() {
        if let Some(cause) = blocked.get(id) {
            result
                .excluded
                .insert(id.clone(), format!("사용 제한 · {cause}"));
            continue;
        }
        if !records.provenance[id].changes.is_empty() {
            result
                .excluded
                .insert(id.clone(), "근거 재검토 필요".into());
            continue;
        }
        if occupied.contains(id) {
            result.excluded.insert(id.clone(), "이미 진행 중".into());
            continue;
        }
        match r.kind() {
            "Question" => questions.push(Some(id.clone())),
            "Hypothesis" => {
                if r.meta["x-rf-evidence"] == "반증" || r.meta["x-rf-hold"] == true {
                    result.excluded.insert(
                        id.clone(),
                        if r.meta["x-rf-hold"] == true {
                            "추가 연구 보류"
                        } else {
                            "반증"
                        }
                        .into(),
                    );
                } else {
                    let priority = settings.priority.get(id).copied().unwrap_or_default();
                    hypotheses.push((id.clone(), (Reverse(priority), r.importance.max(r.novelty))));
                }
            }
            _ => {}
        }
    }
    let best = hypotheses.iter().map(|(_, score)| *score).min();
    let mut exploit = vec![];
    let mut revisit = vec![];
    for (id, score) in hypotheses {
        revisit.push(Some(id.clone()));
        if Some(score) == best && records.ranking_error.is_none() {
            exploit.push(Some(id));
        } else {
            result
                .excluded
                .insert(format!("exploit/{id}"), "우선순위 또는 Minimax".into());
        }
    }
    if let Some(e) = &records.ranking_error {
        result.excluded.insert("ranking".into(), e.clone());
    }
    result.excluded.extend(records.problems.clone());
    let groups = [
        exploit,
        if discover { vec![None] } else { vec![] },
        questions,
        revisit,
    ];
    let total: f64 = ACTIONS
        .iter()
        .zip(&groups)
        .filter(|(_, g)| !g.is_empty())
        .map(|(k, _)| settings.selection[*k])
        .sum();
    for (action, targets) in ACTIONS.into_iter().zip(groups) {
        let base = settings.selection[action];
        if targets.is_empty() || base == 0. {
            result.excluded.insert(
                action.to_owned(),
                if base == 0. {
                    "설정 0%"
                } else {
                    "가능한 대상 없음"
                }
                .into(),
            );
            continue;
        }
        let probability = base / total / targets.len() as f64;
        for target in targets {
            result.choices.push(Choice {
                action: action.into(),
                target,
                probability,
            });
        }
    }
    result
}
