//! 현재 문서가 실제로 인용한 판본만 따라간다. 과거 인용도 조회한 Git 커밋을 기준으로 확인한다.
use crate::{
    api::{Lab, RESEARCHER},
    selection::Plan,
    store::{self, Records, reference},
    task::{Stage, Task},
};
use anyhow::{Context, Result, ensure};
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
pub fn trace(history: &mut store::History<'_>, docs: &mut Records) -> Result<()> {
    let mut versions = BTreeMap::new();
    let mut withdrawn: BTreeMap<String, String> = BTreeMap::new();
    for (id, r) in &docs.rows {
        let key = format!("{}@{}", id, r.meta["x-rf-rev"]);
        versions.insert(key, r.meta.clone());
        if matches!(r.kind(), "Literature" | "Experiment")
            && r.meta["x-rf-rev"].as_u64().unwrap() > 1
        {
            let mut collect_changes = |prior: &[Value], old: &Value| {
                let rev = format!("{}@{}", id, old["x-rf-rev"]);
                for c in old["x-rf-changes"].as_array().into_iter().flatten() {
                    if let Some(s) = c["ref"].as_str()
                        && matches!(c["kind"].as_str(), Some("철회" | "무효" | "정정"))
                        && let Ok((owner, n, _)) = reference(s)
                        && owner == id
                        && n < old["x-rf-rev"].as_u64().unwrap_or(0)
                        && store::version(prior, s).is_ok()
                    {
                        withdrawn.entry(s.into()).or_insert(rev.clone());
                    }
                }
            };
            // 제출 단계의 새 정정은 아직 main 이력에 들어가기 전이다.
            let past = history.versions(id)?;
            collect_changes(past, &r.meta);
            for (i, old) in past.iter().enumerate() {
                if old != &r.meta {
                    collect_changes(&past[i..], old);
                }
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
                let Ok(v) = history.find(&link) else {
                    docs.problems
                        .entry(id.clone())
                        .or_insert_with(|| format!("{} · {link} 판본 없음", r.path));
                    continue;
                };
                versions.insert(key.clone(), v.clone());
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
    fn verification(
        &self,
        head: &str,
        id: String,
        related: Vec<String>,
        condition: String,
    ) -> Task {
        Task {
            id: format!("T-{}", self.tasks.len() + 1),
            action: "verify".into(),
            role: RESEARCHER.into(),
            scope: self.settings.scope.clone(),
            target: Some(id.clone()),
            focus: id.starts_with("H-").then_some(id.clone()),
            condition,
            base: head.to_string(),
            choice: Plan {
                commit: head.to_string(),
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
            staged_records: None,
            sample: None,
        }
    }

    pub fn recheck(
        &mut self,
        root: &Path,
        head: &str,
        target: &str,
        tail: &[&str],
    ) -> Result<Value> {
        let opts = crate::control::options(tail, &["source", "reason"])?;
        let source = *opts.get("source").context("확인할 인용 필요")?;
        let reason = opts.get("reason").context("오류 사유 필요")?.trim();
        if let Some(t) = self.tasks.iter().find(|t| {
            t.action == "verify"
                && t.target.as_deref() == Some(target)
                && t.history.first().is_some_and(|e| {
                    e["detail"]["citation"] == source && e["detail"]["reason"] == reason
                })
        }) {
            return Ok(json!({"task":t.id}));
        }
        let docs = store::load(root, head)?;
        let record = docs.get(target).context("확인할 결론 없음")?;
        ensure!(
            matches!(record.kind(), "Question" | "Hypothesis")
                && !docs.problems.contains_key(target),
            "유효한 질문이나 가설 필요"
        );
        let (id, _, _) = reference(source)?;
        ensure!(
            (id.starts_with("EXP-") || id.starts_with("LIT-"))
                && inputs(&record.meta).any(|s| s == source),
            "현재 판단에 직접 사용한 문헌·실험 인용 필요"
        );
        let mut t = self.verification(
            head,
            target.into(),
            vec![target.into()],
            format!("{source} 근거 확인 · {reason}"),
        );
        t.event(
            "assigned",
            json!({"commit":head,"citation":source,"reason":reason,"records":t.related}),
        );
        let result = json!({"task":t.id});
        self.tasks.push(t);
        Ok(result)
    }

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
                let mut t = self.verification(
                    &head,
                    id,
                    related,
                    format!("{source} 변경의 영향과 남은 근거 검토"),
                );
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
