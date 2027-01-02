use crate::{
    api::{Lab, prompt},
    store::{self, Records},
};
use anyhow::{Context, Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

pub const EVIDENCE: [(&str, &str); 4] = [
    ("unknown", "미판별"),
    ("supported", "조건부 지지"),
    ("mixed", "근거 상충"),
    ("refuted", "반증"),
];
pub type Options<'a> = BTreeMap<&'a str, &'a str>;
pub fn options<'a>(args: &[&'a str], allowed: &[&str]) -> Result<Options<'a>> {
    let mut result = Options::new();
    let mut i = 0;
    while i < args.len() {
        let k = args[i].strip_prefix("--").context("옵션 이름 필요")?;
        ensure!(
            allowed.contains(&k) && !result.contains_key(k),
            "알 수 없거나 중복된 옵션"
        );
        i += 1;
        let v = if matches!(k, "preview" | "clear" | "decline" | "history" | "checked") {
            "true"
        } else {
            let value = *args.get(i).context("입력값 필요")?;
            i += 1;
            ensure!(
                !value.trim().is_empty()
                    && (!value.starts_with("--") || value.starts_with("---\n")),
                "유효한 입력값 필요"
            );
            value
        };
        result.insert(k, v);
    }
    Ok(result)
}
#[derive(Serialize, Deserialize, Clone)]
pub struct Settings {
    #[serde(default)]
    pub provider: String,
    pub version: u64,
    pub mode: String,
    pub scope: String,
    pub researchers: usize,
    pub instructions: BTreeMap<String, String>,
    #[serde(default)]
    pub role_models: BTreeMap<String, Value>,
    #[serde(default)]
    pub comparison: bool,
    pub direction: String,
    pub inactive: BTreeSet<String>,
    pub exploration: f64,
}
impl Default for Settings {
    fn default() -> Self {
        Self {
            version: 1,
            provider: String::new(),
            mode: "paused".into(),
            scope: String::new(),
            researchers: 2,
            instructions: BTreeMap::new(),
            role_models: BTreeMap::new(),
            comparison: false,
            direction: String::new(),
            inactive: BTreeSet::new(),
            exploration: 30.,
        }
    }
}
const MODEL_FLAGS: &[&str] = &["preview", "if-version", "clear", "model", "effort"];
pub fn model_change(opts: &Options) -> Result<Option<Value>> {
    if opts.contains_key("clear") {
        ensure!(
            !opts.contains_key("model") && !opts.contains_key("effort"),
            "복원할 때는 --clear만 지정하세요"
        );
        return Ok(None);
    }
    Ok(Some(
        json!({"worker":"codex","model":opts.get("model").context("모델 필요")?,
        "effort":opts.get("effort").context("Effort 필요")?}),
    ))
}
pub fn model_request(role: &str, rest: &[String]) -> Result<Option<Value>> {
    prompt(role)?;
    let words: Vec<_> = rest.iter().map(String::as_str).collect();
    model_change(&options(&words, MODEL_FLAGS)?)
}
impl Settings {
    pub fn role_model(&self, role: &str) -> Value {
        match std::env::var_os("ORF_WORKER") {
            Some(p) if p == "codex" => self
                .role_models
                .get(role)
                .cloned()
                .unwrap_or_else(|| json!({"worker":"codex","model":null,"effort":null})),
            Some(_) => json!({"worker":"external"}),
            None => json!({"worker":"off"}),
        }
    }

    // 기존 연구실의 추가 지침은 역할 이름만으로 저장돼 있다.
    fn part_key(role: &str, part: &str) -> String {
        if part == "extra" {
            role.to_owned()
        } else {
            format!("{role}/{part}")
        }
    }
    pub fn instructions(&self, role: &str) -> Result<Value> {
        let mut data = json!({"source":format!("content/prompts/{role}.md"),
            "common":prompt(role)?,"startup":crate::provider::startup(role)?,
            "extra":"","version":self.version});
        let mut custom = vec![];
        for part in ["startup", "common", "extra"] {
            if let Some(value) = self.instructions.get(&Self::part_key(role, part)) {
                data[part] = json!(value);
                custom.push(part);
            }
        }
        data["custom"] = json!(custom);
        Ok(data)
    }
    fn change(
        &mut self,
        args: &[&str],
        opts: &Options,
        root: &Path,
        commit: &str,
    ) -> Result<&'static str> {
        match args {
            ["mode", mode @ ("running" | "paused")] => {
                self.mode = mode.to_string();
                return Ok("현재 실행은 보고까지 허용, 이후 배정부터 적용");
            }
            ["scope"] => self.scope = opts.get("text").context("연구 범위 필요")?.to_string(),
            ["limits"] => {
                self.researchers = opts.get("researchers").context("연구자 수 필요")?.parse()?;
                ensure!(self.researchers > 0, "양의 정수 필요")
            }
            ["model", role] => {
                prompt(role)?;
                ensure!(
                    self.role_model(role)["worker"] == "codex",
                    "Codex 역할 실행기 필요"
                );
                if let Some(profile) = model_change(opts)? {
                    ensure!(
                        self.provider == "codex",
                        "기존 Codex 구독을 먼저 연결하세요"
                    );
                    self.role_models.insert(role.to_string(), profile);
                } else {
                    self.role_models.remove(*role);
                }
                return Ok("다음 실행부터 적용됩니다.");
            }
            ["instructions", role] => {
                prompt(role)?;
                let part = opts.get("part").copied().unwrap_or("extra");
                ensure!(
                    matches!(part, "startup" | "common" | "extra"),
                    "지침 부분은 startup, common, extra 중 하나입니다"
                );
                let key = Self::part_key(role, part);
                ensure!(
                    opts.contains_key("text") != opts.contains_key("clear"),
                    "지침 본문 또는 --clear 필요"
                );
                if let Some(text) = opts.get("text") {
                    self.instructions.insert(key, text.to_string());
                } else {
                    self.instructions.remove(&key);
                }
            }
            ["comparison", mode @ ("on" | "off")] => {
                self.comparison = *mode == "on";
                return Ok("다음 새 배정부터");
            }
            ["direction"] => {
                ensure!(
                    opts.contains_key("text") != opts.contains_key("clear"),
                    "연구 방향 또는 --clear 필요"
                );
                self.direction = opts.get("text").copied().unwrap_or_default().into();
            }
            ["exploration", goal] => {
                let n: f64 = goal.parse()?;
                ensure!((0.0..=100.0).contains(&n), "탐험 목표는 0~100%");
                self.exploration = n;
            }
            ["active", id, flag] => {
                ensure!(
                    store::load(root, commit)?
                        .get(*id)
                        .is_some_and(|r| r.kind() != "Experiment"),
                    "질문·가설·문헌 ID 필요"
                );
                if flag.parse::<bool>()? {
                    self.inactive.remove(*id);
                } else {
                    self.inactive.insert(id.to_string());
                }
                return Ok("모든 판본에 즉시 적용");
            }
            _ => bail!("설정 형식 오류"),
        }
        Ok("다음 실행부터")
    }
}

#[derive(Serialize, Deserialize, Clone, Default)]
pub struct Proposal {
    pub id: String,
    pub kind: String,
    pub version: u64,
    pub source: String,
    pub text: String,
    pub related: Option<String>,
    pub cancelled: bool,
    pub task: Option<String>,
    pub decision: Option<Value>,
}
impl Proposal {
    pub fn view(&self, owner: bool) -> Value {
        let mut v = json!(self);
        v["allowed"] = if self.task.is_none() && !self.cancelled && owner {
            json!(["edit", "delete"])
        } else {
            json!([])
        };
        v
    }
}
impl Lab {
    // 과제별 판단은 이력에서 읽는다. 기존 decision은 첫 판단을 읽는 클라이언트용이다.
    pub fn proposal_view(&self, id: &str, owner: bool) -> Result<Value> {
        let mut v = self.proposals.get(id).context("단서 없음")?.view(owner);
        let mut events: Vec<_> = self
            .tasks
            .iter()
            .flat_map(|t| &t.history)
            .filter(|e| e["event"] == "proposal" && e["detail"]["id"] == id)
            .collect();
        events.sort_by_key(|e| e["time"].as_u64());
        v["decisions"] = Value::Array(events.into_iter().map(|e| e["detail"].clone()).collect());
        Ok(v)
    }

    pub fn configure(&mut self, args: &[&str], root: &Path, commit: &str) -> Result<Value> {
        let i = args
            .iter()
            .position(|x| x.starts_with("--"))
            .unwrap_or(args.len());
        let (what, rest) = args.split_at(i);
        let mut allowed = vec!["preview", "if-version"];
        match what.first().copied() {
            Some("model") => allowed = MODEL_FLAGS.to_vec(),
            Some("instructions") => allowed.extend(["part", "text", "clear"]),
            Some("direction") => allowed.extend(["text", "clear"]),
            Some("scope") => allowed.push("text"),
            Some("limits") => allowed.push("researchers"),
            _ => {}
        }
        let opts = options(rest, &allowed)?;
        if let Some(v) = opts.get("if-version") {
            ensure!(
                v.parse::<u64>()? == self.settings.version,
                "설정 판본 변경됨"
            )
        }
        let mut next = self.settings.clone();
        let effective = next.change(what, &opts, root, commit)?;
        next.version += 1;
        let preview = opts.contains_key("preview");
        let mut result =
            json!({"before":self.settings,"after":next,"preview":preview,"effective":effective});
        if let ["active", _, _] = what {
            let records = store::load(root, commit)?;
            let before = crate::selection::restricted(&records, &self.settings);
            let after = crate::selection::restricted(&records, &next);
            let changed: BTreeSet<_> = records
                .keys()
                .filter(|id| before.get(*id) != after.get(*id))
                .collect();
            result["affected_records"] = json!(changed);
            result["affected_tasks"] = json!(
                self.tasks
                    .iter()
                    .filter(|t| !t.done() && t.related.iter().any(|r| changed.contains(r)))
                    .map(|t| &t.id)
                    .collect::<Vec<_>>()
            );
        }
        if !preview {
            self.settings = next;
            self.notice = None;
            if what.first() == Some(&"active") {
                self.refresh_targets(store::load(root, commit)?.as_ref());
            }
        }
        Ok(result)
    }
    pub fn change_proposal(
        &mut self,
        op: &str,
        id: &str,
        rest: &[&str],
        root: &Path,
        commit: &str,
    ) -> Result<Value> {
        let allowed: &[&str] = match op {
            "delete" => &["preview", "if-version"],
            "edit" => &["preview", "if-version", "text", "source", "related"],
            _ => &["text", "source", "related"],
        };
        let opts = options(rest, allowed)?;
        let mut p = if op == "propose" {
            ensure!(
                matches!(id, "question" | "literature" | "hypothesis"),
                "질문·가설·문헌만 제출 가능"
            );
            Proposal {
                id: format!("P-{}", self.proposals.len() + 1),
                kind: id.into(),
                ..Default::default()
            }
        } else {
            let p = self
                .proposals
                .get(id)
                .context("접수 ID 필요 · 확정 기록은 set active 사용")?;
            if let Some(t) = &p.task {
                bail!("{t}에 전달되어 수정할 수 없습니다")
            }
            ensure!(!p.cancelled, "이미 취소됨");
            if !opts.contains_key("preview") || opts.contains_key("if-version") {
                ensure!(
                    p.version
                        == opts
                            .get("if-version")
                            .context("--if-version 필요")?
                            .parse::<u64>()?,
                    "접수 판본 변경됨"
                );
            }
            p.clone()
        };
        if op == "delete" {
            p.cancelled = true;
        } else {
            ensure!(
                ["source", "text", "related"]
                    .iter()
                    .any(|x| opts.contains_key(x)),
                "변경할 내용 필요"
            );
            if let Some(v) = opts.get("source") {
                p.source = v.to_string()
            }
            if let Some(v) = opts.get("text") {
                p.text = v.to_string()
            }
            if let Some(v) = opts.get("related") {
                ensure!(
                    store::load(root, commit)?.contains_key(*v),
                    "연결할 기록 없음"
                );
                p.related = Some(v.to_string())
            }
            if p.kind == "literature" {
                ensure!(!p.source.trim().is_empty(), "문헌을 찾을 단서 필요");
            } else {
                ensure!(!p.text.is_empty(), "본문 필요")
            }
        }
        p.version += 1;
        if opts.contains_key("preview") {
            return Ok(
                json!({"before":self.proposals.get(id),"after":p,"effective":"전달 전 즉시"}),
            );
        }
        let view = p.view(true);
        self.notice = None;
        self.proposals.insert(p.id.clone(), p);
        Ok(view)
    }
    fn completed_cycles(&self, id: &str) -> usize {
        self.tasks
            .iter()
            .filter(|t| t.done() && t.focus.as_deref() == Some(id))
            .count()
    }
    fn origin_task(&self, records: &Records, path: &str) -> Option<&crate::task::Task> {
        records.first_added.get(path).and_then(|commit| {
            self.tasks
                .iter()
                .find(|t| t.done() && t.candidate.as_ref() == Some(commit))
        })
    }
    pub fn origin_discovery(&self, records: &Records, id: &str) -> Option<Value> {
        let record = records.get(id)?;
        if !matches!(record.kind(), "Question" | "Hypothesis") {
            return None;
        }
        let origin = self.origin_task(records, &record.path)?;
        let mut summary = origin.discovery_summary()?;
        summary["task"] = json!(&origin.id);
        Some(summary)
    }
    pub fn origin(&self, records: &Records, path: &str) -> Value {
        self.origin_task(records, path).map_or(
            Value::Null,
            |t| json!({"task":t.id,"action":t.action,"target":t.target}),
        )
    }
    // 가설이 바뀌지 않은 채 실험·문헌만 병합될 수 있다. 해당 판본에 실제 반영된
    // 직접 연구의 최종 보고만 사용한다. 가설도 함께 갱신됐다면 해당 문서가 기준이다.
    fn assessment(&self, id: &str, records: &Records, value: &mut Value) {
        let Some(&edit) = records.last_edit.get(&records[id].path) else {
            return;
        };
        let latest = self
            .tasks
            .iter()
            .filter(|t| t.done() && t.focus.as_deref() == Some(id))
            .filter_map(|t| Some((*records.commits.get(t.candidate.as_ref()?)?, t)))
            .min_by_key(|(pos, _)| *pos);
        if let Some((pos, t)) = latest
            && pos < edit
            && let Some(report) = t.submitted.as_deref().and_then(|sha| t.report_for(sha))
        {
            value["assessment"] = report["text"].clone();
            value["assessment_task"] = json!(t.id);
        }
    }
    pub fn document(
        &self,
        id: &str,
        records: &Records,
        commit: &str,
        lab: &str,
        owner: bool,
    ) -> Result<Value> {
        let r = records.get(id).context("기록 없음")?;
        let mut value = r.describe(id, commit, lab);
        // ID 모양이나 최근 수정 과제로 등록 경로를 추측하지 않는다.
        if matches!(
            r.kind(),
            "Question" | "Hypothesis" | "Literature" | "Experiment"
        ) {
            value["origin"] = self.origin(records, &r.path);
        }
        // related에는 단순 인용도 섞인다. 소속은 가설이 명시한 질문으로만 정한다.
        if matches!(r.kind(), "Question" | "Hypothesis") {
            let question = r.kind() == "Question";
            let links: Vec<_> = r
                .related
                .iter()
                .filter_map(|key| {
                    let peer = records.get(key)?;
                    let answers = if question {
                        peer.kind() == "Hypothesis" && peer.questions().any(|q| q == id)
                    } else {
                        peer.kind() == "Question" && r.questions().any(|q| q == key)
                    };
                    answers.then(|| {
                        let mut link = json!({"id":key, "title":peer.meta["title"]});
                        if question {
                            link["evidence"] = peer.meta["x-rf-evidence"].clone();
                            link["hold"] = peer.meta["x-rf-hold"].clone();
                            link["cycles"] = json!(self.completed_cycles(key));
                        } else {
                            link["description"] = peer.meta["description"].clone();
                        }
                        link
                    })
                })
                .collect();
            value[if question { "hypotheses" } else { "questions" }] = json!(links);
        }
        let settings = &self.settings;
        value["restricted_by"] = json!(crate::selection::restricted(records, settings).get(id));
        if let Some(cause) = value["restricted_by"].as_str() {
            value["restriction"] = json!(format!("사용 제한 · 비활성 또는 기록 오류 · {cause}"));
        }
        let trace = &records.provenance[id];
        value["arguments"] = json!(trace.arguments);
        value["used_by"] = json!(trace.used_by);
        value["observations"] = json!(trace.observations);
        value["recheck"] = json!(trace.changes);
        value["affected"] = json!(
            records
                .provenance
                .iter()
                .filter(|(_, t)| t.changes.iter().any(|k| k.split('@').next() == Some(id)))
                .map(|(k, _)| k)
                .collect::<Vec<_>>()
        );
        value["active"] = json!(!settings.inactive.contains(id));
        value["allowed"] = if owner && r.kind() != "Experiment" {
            json!(["set active"])
        } else {
            json!([])
        };
        if r.kind() == "Hypothesis" {
            value["cycles"] = json!(self.completed_cycles(id));
            self.assessment(id, records, &mut value);
        }
        if owner && matches!(r.kind(), "Question" | "Hypothesis") {
            value["allowed"]
                .as_array_mut()
                .unwrap()
                .push(json!("recheck"));
        }
        Ok(value)
    }
    // 담당자가 목록에서 자료를 찾을 때는 개요만 전달한다. 원문은 같은 판본의 show로 연다.
    pub fn role_read(
        &mut self,
        lab: &str,
        root: &Path,
        args: &[String],
        task: Option<usize>,
    ) -> Result<Value> {
        let mut data = self.apply_at(lab, root, args, false, store::head(root)?, task)?;
        if args[0] == "status" {
            let role = task.map_or(crate::api::DIRECTOR, |i| self.tasks[i].role.as_str());
            data["account"] = json!(role);
            data["allowed"] = json!(["show", "list", "status", "agent"]);
        } else if args[0] == "list"
            && let Some(rows) = data["items"].as_array_mut()
        {
            for row in rows {
                match args[1].as_str() {
                    "questions" | "literature" | "experiments" => {
                        *row = json!({"id":row["id"],"title":row["title"],"description":row["description"],"commit":row["commit"],"restriction":row["restriction"]});
                    }
                    "proposals" => *row = crate::director::lead_summary(row),
                    _ => {}
                }
            }
        }
        Ok(data)
    }
    pub fn list(
        &self,
        group: &str,
        args: &[&str],
        name: &str,
        root: &Path,
        commit: &str,
        owner: bool,
    ) -> Result<Value> {
        let opts = options(
            args,
            if group == "proposals" {
                &["related", "query", "cursor", "limit", "kind"]
            } else if group == "hypotheses" {
                &[
                    "related",
                    "query",
                    "cursor",
                    "limit",
                    "evidence",
                    "availability",
                ]
            } else {
                &["related", "query", "cursor", "limit"]
            },
        )?;
        let mut rows = vec![];
        let mut bodies = BTreeMap::new();
        match group {
            "proposals" => {
                let kind = opts.get("kind").copied();
                ensure!(
                    matches!(kind, None | Some("question" | "hypothesis" | "literature")),
                    "--kind question|hypothesis|literature"
                );
                rows.extend(
                    self.proposals
                        .values()
                        .filter(|p| !p.cancelled && kind.is_none_or(|k| p.kind == k))
                        .map(|p| p.view(owner)),
                );
                rows.sort_by_key(crate::director::lead_order);
            }
            "inbox" => {
                rows.extend(self.requests.values().map(|r| json!(r)));
                rows.extend(self.notices(root, commit));
            }
            "updates" => rows = self.updates(&[]),
            "ongoing" | "tasks" => {
                for t in self.tasks.iter().filter(|t| group == "tasks" || !t.done()) {
                    let mut row = t.view(false);
                    // 배정 당시의 전략 전문은 과제 상세에서만 읽는다.
                    if let Some(choice) = row["choice"].as_object_mut() {
                        choice.remove("strategy");
                    }
                    rows.push(row);
                }
            }
            "rejected" => rows.extend(self.rejected.iter().rev().cloned()),
            "attempts" => {
                // 문서를 읽을 수 없어도 종료 확인에 필요한 실행 이력은 돌려준다.
                let main = store::load(root, commit).ok();
                for t in &self.tasks {
                    let merged = t.candidate.as_deref().filter(|_| t.done());
                    for mut a in t.attempts() {
                        a["task_merge"] = json!(merged);
                        let id = a["experiment"].as_str().context("시도의 실험 ID 필요")?;
                        let listed = main
                            .as_ref()
                            .filter(|docs| !docs.problems.contains_key(id))
                            .map(|docs| docs.get(id).is_some_and(|r| r.lists_result(&a["id"])));
                        a["listed_in_main"] = json!(listed);
                        rows.push(a);
                    }
                }
            }
            _ => {
                let kind = match group {
                    "questions" => "Question",
                    "hypotheses" => "Hypothesis",
                    "experiments" => "Experiment",
                    "literature" => "Literature",
                    _ => bail!("목록 종류 확인"),
                };
                let records = store::load(root, commit)?;
                if matches!(group, "hypotheses" | "literature") {
                    let state = opts
                        .get("evidence")
                        .map(|key| {
                            EVIDENCE
                                .iter()
                                .find(|(k, _)| k == key)
                                .map(|(_, v)| *v)
                                .context("--evidence unknown|supported|mixed|refuted")
                        })
                        .transpose()?;
                    let availability = opts.get("availability").copied();
                    ensure!(
                        matches!(availability, None | Some("ready" | "held")),
                        "--availability ready|held"
                    );
                    let ready = (availability == Some("ready")).then(|| {
                        crate::selection::plan(&records, &self.settings, commit, &self.tasks)
                            .choices
                            .into_iter()
                            .filter(|c| c.action == "exploit")
                            .filter_map(|c| c.target)
                            .collect::<BTreeSet<_>>()
                    });
                    let query = opts.get("query").map(|s| s.to_lowercase());
                    let mut found: Vec<_> = records
                        .iter()
                        .filter(|(_, r)| r.kind() == kind)
                        .filter(|(id, r)| {
                            state.is_none_or(|s| r.meta["x-rf-evidence"] == s)
                                && (availability != Some("held") || r.meta["x-rf-hold"] == true)
                                && ready.as_ref().is_none_or(|ids| ids.contains(*id))
                                && opts.get("related").is_none_or(|i| r.related.contains(*i))
                                && query.as_ref().is_none_or(|q| {
                                    [id.as_str(), &r.text]
                                        .into_iter()
                                        .chain(
                                            ["title", "description"]
                                                .into_iter()
                                                .filter_map(|key| r.meta[key].as_str()),
                                        )
                                        .any(|s| s.to_lowercase().contains(q))
                                })
                        })
                        .collect();
                    if group == "literature" {
                        // 첫 등록이 최근인 문서부터, 같은 판본에서는 기존 ID 순서로.
                        found.sort_by_key(|(_, r)| {
                            records
                                .first_added
                                .get(&r.path)
                                .and_then(|rev| records.commits.get(rev))
                                .copied()
                                .unwrap_or(usize::MAX)
                        });
                    }
                    // 먼저 거르고 페이지에 담을 기록만 구성한다.
                    let ids = found.into_iter().map(|(id, _)| json!(id)).collect();
                    let mut selected = page(ids, &opts)?;
                    for item in selected["items"].as_array_mut().unwrap() {
                        *item =
                            self.document(item.as_str().unwrap(), &records, commit, name, owner)?;
                    }
                    return Ok(selected);
                }
                for (id, r) in records.iter() {
                    if r.kind() == kind {
                        rows.push(self.document(id, &records, commit, name, owner)?);
                        bodies.insert(id.clone(), r.text.to_lowercase());
                    }
                }
            }
        }
        if let Some(&id) = opts.get("related") {
            let mut mentions = BTreeSet::new();
            if matches!(group, "tasks" | "ongoing") && id.starts_with("T-") {
                mentions.extend(self.mentioned_by(id));
            }
            rows.retain(|x| {
                x["id"].as_str().is_some_and(|s| mentions.contains(s))
                    || x["related"] == id
                    || x["related"]
                        .as_array()
                        .is_some_and(|a| a.iter().any(|k| k == id))
            });
        }
        if let Some(q) = opts.get("query") {
            let q = q.to_lowercase();
            rows.retain(|x| {
                [
                    &x["id"],
                    &x["title"],
                    &x["description"],
                    &x["text"],
                    &x["source"],
                ]
                .iter()
                .any(|v| v.as_str().is_some_and(|s| s.to_lowercase().contains(&q)))
                    || bodies
                        .get(x["id"].as_str().unwrap_or(""))
                        .is_some_and(|b| b.contains(&q))
            });
        }
        let mut result = page(rows, &opts)?;
        if group == "attempts" {
            result["main"] = json!(commit);
        }
        Ok(result)
    }
}
pub fn page(rows: Vec<Value>, opts: &Options) -> Result<Value> {
    let start = opts.get("cursor").unwrap_or(&"0").parse::<usize>()?;
    let limit = opts.get("limit").unwrap_or(&"100").parse::<usize>()?;
    ensure!(limit > 0 && start <= rows.len(), "목록 위치 오류");
    let end = start.saturating_add(limit).min(rows.len());
    Ok(json!({"items":&rows[start..end],"next":(end<rows.len()).then_some(end),"total":rows.len()}))
}
