//! 읽기 전용 관계도. 저장소가 이미 확인한 소속과 직접 인용만 사용한다.
use crate::{api::Lab, store::Records};
use anyhow::{Result, ensure};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

struct Edge<'a> {
    from: String,
    to: String,
    role: &'a str,
    argument: Option<u64>,
}

fn id(key: &str) -> &str {
    key.split_once('@').map_or(key, |(id, _)| id)
}

impl Edge<'_> {
    fn ends(&self, reverse: bool) -> (&str, &str) {
        if reverse {
            (&self.to, &self.from)
        } else {
            (&self.from, &self.to)
        }
    }
    fn label(&self) -> String {
        let arg = self.argument.map(|n| format!("[{n}]")).unwrap_or_default();
        let target = if self.role == "질문" {
            id(&self.to)
        } else {
            &self.to
        };
        format!("{}{arg}→{target}", self.role)
    }
}

// 단계별로 도달한 연결만 보관하고, 끝에 닿지 못한 가지는 역순으로 뺀다.
// 시작은 ID로 찾되 그 뒤에는 판본과 결과까지 일치해야 한다.
fn follow(edges: &[Edge<'_>], start: &str, path: &str) -> Result<BTreeSet<usize>> {
    let mut frontier = BTreeSet::new();
    let mut layers = vec![];
    for step in path.split('/') {
        let reverse = step.starts_with('^');
        let role = step.strip_prefix('^').unwrap_or(step);
        ensure!(
            matches!(role, "질문" | "인용" | "전제" | "반례" | "발상" | "원자료"),
            "질문, 인용 또는 전제·반례·발상·원자료를 /로 잇고 역방향은 ^를 붙이세요"
        );
        let mut next = BTreeSet::new();
        let mut hits = vec![];
        for (i, e) in edges.iter().enumerate() {
            if !(e.role == role || (role == "인용" && e.role != "질문")) {
                continue;
            }
            let (a, b) = e.ends(reverse);
            let reached = if layers.is_empty() {
                id(a) == start
            } else {
                frontier.contains(a)
            };
            if reached {
                next.insert(b);
                hits.push(i);
            }
        }
        layers.push((reverse, hits));
        frontier = next;
    }
    let mut selected = BTreeSet::new();
    for (reverse, hits) in layers.into_iter().rev() {
        let mut prev = BTreeSet::new();
        for i in hits {
            let (a, b) = edges[i].ends(reverse);
            if frontier.contains(b) {
                prev.insert(a);
                selected.insert(i);
            }
        }
        frontier = prev;
    }
    Ok(selected)
}

impl Lab {
    pub fn graph(&self, records: &Records, commit: &str, args: &[&str]) -> Result<Value> {
        let focus = args.first().copied();
        if let Some(key) = focus {
            ensure!(records.contains_key(key), "관계도를 볼 기록 ID 필요");
        }
        if let Some(problem) = records.problem() {
            anyhow::bail!("{problem}");
        }
        let version = |key: &str| format!("{key}@{}", records[key].meta["x-rf-rev"]);
        let mut edges = vec![];
        for (key, r) in records.iter() {
            if r.kind() == "Hypothesis" {
                for question in r.questions() {
                    edges.push(Edge {
                        from: version(key),
                        to: version(question),
                        role: "질문",
                        argument: None,
                    });
                }
            }
            for link in &records.provenance[key].used_by {
                edges.push(Edge {
                    from: version(link["id"].as_str().unwrap()),
                    to: link["ref"].as_str().unwrap().to_owned(),
                    role: link["role"].as_str().unwrap(),
                    argument: link["argument"].as_u64(),
                });
            }
        }
        let mut visible: BTreeSet<_> = focus.into_iter().collect();
        let mut links = BTreeMap::<_, BTreeSet<_>>::new();
        if let [start, path] = args {
            let selected = follow(&edges, start, path)?;
            if selected.is_empty() {
                return Ok(Value::String(format!("{commit} · 경로 없음")));
            }
            for i in selected {
                let e = &edges[i];
                visible.extend([id(&e.from), id(&e.to)]);
                links.entry(id(&e.from)).or_default().insert(e.label());
            }
        } else {
            if let Some(key) = focus {
                // 질문과 근거 사이의 가설을 함께 펼친다.
                for e in &edges {
                    let (a, b) = (id(&e.from), id(&e.to));
                    if a == key && b.starts_with("H-") {
                        visible.insert(b);
                    }
                    if b == key && a.starts_with("H-") {
                        visible.insert(a);
                    }
                }
                let centers = visible.clone();
                for e in &edges {
                    let (a, b) = (id(&e.from), id(&e.to));
                    if centers.contains(a) || centers.contains(b) {
                        visible.extend([a, b]);
                    }
                }
            }
            for e in &edges {
                let (a, b) = (id(&e.from), id(&e.to));
                if focus.is_none() || (visible.contains(a) && visible.contains(b)) {
                    links.entry(a).or_default().insert(e.label());
                }
            }
        }
        let restricted = crate::selection::restricted(records, &self.settings);
        let mut lines = vec![format!(
            "{commit} · {} · → 질문 소속 또는 인용, [번호] 논증, ?→ 검토할 인과관계",
            focus.unwrap_or("전체")
        )];
        for kind in ["Question", "Hypothesis", "Literature", "Experiment"] {
            for (id, r) in records.iter().filter(|(id, r)| {
                r.kind() == kind && (focus.is_none() || visible.contains(id.as_str()))
            }) {
                let m = &r.meta;
                let mut parts = vec![format!(
                    "{id}@{} {}",
                    m["x-rf-rev"],
                    m["title"].as_str().unwrap()
                )];
                if let Some(state) = m["x-rf-evidence"].as_str() {
                    parts.push(state.to_owned());
                }
                if m["x-rf-hold"] == true {
                    parts.push("보류".into());
                }
                if let Some(cause) = restricted.get(id) {
                    parts.push(format!("사용 제한 · 비활성 · {cause}"));
                }
                if !records.provenance[id].changes.is_empty() {
                    parts.push("근거 변경".into());
                }
                parts.extend(links.remove(id.as_str()).unwrap_or_default());
                // 경로를 지정하면 다른 결과를 설명하는 인과 주석은 함께 내보내지 않는다.
                if args.len() < 2 {
                    for pair in m["x-rf-causal"].as_array().into_iter().flatten() {
                        let result = pair["result"].as_str().unwrap_or("");
                        parts.push(format!(
                            "{} {} ?→ {}",
                            result,
                            pair["cause"].as_str().unwrap(),
                            pair["effect"].as_str().unwrap()
                        ));
                    }
                }
                lines.push(
                    parts
                        .join(" | ")
                        .split_whitespace()
                        .collect::<Vec<_>>()
                        .join(" "),
                );
            }
        }
        Ok(Value::String(lines.join("\n")))
    }
}
