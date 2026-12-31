//! 현재 문서가 실제로 인용한 판본만 따라간다. 매번 Git에서 계산하며 별도 지식 사본은 만들지 않는다.
use crate::{
    api::{Lab, RESEARCHER},
    selection::Plan,
    store::{self, Records, header, reference},
    task::{Stage, Task},
};
use anyhow::Result;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Default)]
pub struct Trace {
    pub dependencies: BTreeSet<String>,
    pub observations: BTreeSet<String>,
    pub changes: BTreeSet<String>,
}

fn inputs(meta: &Value) -> impl Iterator<Item = &str> {
    meta["x-rf-uses"]
        .as_array()
        .into_iter()
        .flatten()
        .filter(|u| u["role"] != "발상")
        .filter_map(|u| u["ref"].as_str())
}
pub fn trace(root: &Path, commit: &str, docs: &mut Records) -> Result<()> {
    let mut versions = BTreeMap::new();
    let mut withdrawn: BTreeMap<String, String> = BTreeMap::new();
    for (id, r) in &docs.rows {
        let key = format!("{}@{}", id, r.meta["x-rf-rev"]);
        versions.insert(key, r.meta.clone());
        if matches!(r.kind(), "Literature" | "Experiment")
            && r.meta["x-rf-rev"].as_u64().unwrap() > 1
        {
            let mut collect_changes = |sha: &str, old: &Value| {
                let rev = format!("{}@{}", id, old["x-rf-rev"]);
                for c in old["x-rf-changes"].as_array().into_iter().flatten() {
                    if let Some(s) = c["ref"].as_str()
                        && matches!(c["kind"].as_str(), Some("철회" | "무효" | "정정"))
                        && let Ok((owner, n, _)) = reference(s)
                        && owner == id
                        && n < old["x-rf-rev"].as_u64().unwrap_or(0)
                        && store::historical(root, sha, s).is_ok()
                    {
                        withdrawn.entry(s.into()).or_insert(rev.clone());
                    }
                }
            };
            // 제출 단계의 새 정정은 아직 main 이력에 들어가기 전이다.
            collect_changes(commit, &r.meta);
            // 정정 이후 문서가 한 번 더 바뀌어도 과거 철회가 사라지지 않는다.
            for sha in store::git(
                root,
                &[
                    "log",
                    "--first-parent",
                    "--format=%H",
                    commit,
                    "--",
                    &r.path,
                ],
            )?
            .lines()
            {
                let Ok(text) = store::at(root, sha, &r.path) else {
                    continue;
                };
                let Ok((old, _)) = header(&text) else {
                    continue;
                };
                if old["x-rf-id"] != *id || old == r.meta {
                    continue;
                }
                collect_changes(sha, &old);
            }
        }
    }
    for (id, r) in &docs.rows {
        let mut trace = Trace::default();
        let mut todo: Vec<_> = inputs(&r.meta).map(str::to_owned).collect();
        while let Some(link) = todo.pop() {
            if !trace.dependencies.insert(link.clone()) {
                continue;
            }
            let Ok((other, rev, _)) = reference(&link) else {
                continue;
            };
            let key = format!("{other}@{rev}");
            if let Some(changed) = withdrawn.get(&key).or_else(|| withdrawn.get(&link)) {
                trace.changes.insert(changed.clone());
            }
            if link == key {
                let prefix = format!("{key}#");
                trace.changes.extend(
                    withdrawn
                        .range(prefix.clone()..)
                        .take_while(|(k, _)| k.starts_with(&prefix))
                        .map(|(_, v)| v.clone()),
                );
            }
            if !versions.contains_key(&key) {
                let Some(v) = store::historical(root, commit, &link)
                    .ok()
                    .and_then(|(_, s)| header(&s).ok().map(|p| p.0))
                else {
                    docs.problems
                        .entry(id.clone())
                        .or_insert_with(|| format!("{} · {link} 판본 없음", r.path));
                    continue;
                };
                versions.insert(key.clone(), v);
            }
            let v = &versions[&key];
            if inputs(v).next().is_none()
                && matches!(v["type"].as_str(), Some("Experiment" | "Literature"))
            {
                trace.observations.insert(link);
            }
            todo.extend(inputs(v).map(str::to_owned));
        }
        docs.provenance.insert(id.clone(), trace);
    }
    Ok(())
}

impl Lab {
    pub fn check_changes(&mut self, root: &Path) -> Result<()> {
        let head = store::head(root)?;
        if self.scanned == head {
            return Ok(());
        }
        let Ok(docs) = store::load(root, &head) else {
            return Ok(());
        };
        let mut affected: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for (id, tr) in &docs.provenance {
            if matches!(docs[id].kind(), "Question" | "Hypothesis") {
                for version in &tr.changes {
                    affected
                        .entry(version.clone())
                        .or_default()
                        .push(id.clone());
                }
            }
        }
        for (source, targets) in affected {
            let mut groups: BTreeMap<String, Vec<String>> = BTreeMap::new();
            for id in &targets {
                let parent = if docs[id].kind() == "Question" {
                    targets.iter().find(|h| {
                        docs[*h].kind() == "Hypothesis"
                            && (docs[*h].questions().any(|q| q == id)
                                || docs[id].related.contains(*h))
                    })
                } else {
                    None
                };
                groups
                    .entry(parent.unwrap_or(id).clone())
                    .or_default()
                    .push(id.clone());
            }
            for (id, related) in groups {
                if self.tasks.iter().any(|t| {
                    t.action == "verify"
                        && t.history
                            .first()
                            .is_some_and(|e| e["detail"]["source"] == source)
                        && t.related.contains(&id)
                }) {
                    continue;
                }
                let mut t = Task {
                    id: format!("T-{}", self.tasks.len() + 1),
                    action: "verify".into(),
                    role: RESEARCHER.into(),
                    scope: self.settings.scope.clone(),
                    target: Some(id.clone()),
                    focus: id.starts_with("H-").then_some(id.clone()),
                    condition: format!("{source} 변경의 영향과 남은 근거 검토"),
                    base: head.clone(),
                    choice: Plan {
                        commit: head.clone(),
                        version: self.settings.version,
                        base: Default::default(),
                        choices: vec![],
                        excluded: Default::default(),
                    },
                    history: vec![],
                    related,
                    stage: Stage::Assigned,
                    problem: None,
                    run: None,
                    submitted: None,
                    candidate: None,
                    staged: None,
                    sample: None,
                };
                t.event(
                    "assigned",
                    json!({"source":source,"commit":head,"records":t.related}),
                );
                self.tasks.push(t);
            }
        }
        self.scanned = head;
        Ok(())
    }
}
