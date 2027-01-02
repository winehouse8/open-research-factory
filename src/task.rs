use crate::{
    api::{Lab, RESEARCHER},
    selection::{self, Plan},
    store::{self, Records},
};
use anyhow::{Result, bail, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{env, path::Path};

#[derive(Serialize, Deserialize, Clone, Copy, Debug, PartialEq, Eq, Default)]
#[serde(rename_all = "snake_case")]
pub enum Stage {
    #[default]
    Assigned,
    Running,
    Register,
    Review,
    Revise,
    Approved,
    Done,
}

#[derive(Serialize, Deserialize, Debug)]
pub struct Task {
    pub id: String,
    pub action: String,
    pub scope: String,
    pub target: Option<String>,
    pub focus: Option<String>,
    pub choice: Value,
    pub condition: String,
    pub role: String,
    pub stage: Stage,
    pub history: Vec<Value>,
    pub run: Option<u64>,
    pub problem: Option<String>,
    pub submitted: Option<String>,
    pub staged: Option<String>,
    // 등록 전 재시작해도 제출 검사 때 확정한 문서만 연결한다.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub staged_records: Option<Vec<String>>,
    #[serde(default)]
    pub candidate: Option<String>,
    pub base: String,
    pub related: Vec<String>,
}
pub const WORKSPACE_BLOCKED: &str =
    "작업 사본을 열 수 없습니다 · 해당 과제의 Git 작업 폴더를 복원하면 자동으로 재개합니다";
// 과제 이력에서 복원한다. 같은 판본을 다시 검토할 때는 새 인계부터 센다.
#[derive(Default, Serialize)]
struct ReviewTime {
    registered: Option<u64>,
    handoff: Option<u64>,
    started: Option<u64>,
}
impl ReviewTime {
    fn since(&self) -> Option<u64> {
        self.registered.or(self.handoff)
    }
}
impl Task {
    // 같은 제출도 검토 기준이 바뀌면 이전 승인으로 대체할 수 없다.
    pub fn approval(&self) -> Option<&Value> {
        if !self.done() {
            return None;
        }
        let submitted = self.submitted.as_deref()?;
        let event = self
            .history
            .iter()
            .rev()
            .find(|e| e["event"] == "report" && e["role"] == crate::api::REVIEWER)?;
        let r = &event["detail"];
        (r["decision"] == "approve" && r["base"] == self.base && r["submitted"] == submitted)
            .then_some(event)
    }
    pub fn paper_candidate(&self) -> Option<&str> {
        self.approval()?["detail"]["paper"].as_str()
    }
    // --advice는 같은 요청에서 승인 보고 바로 앞에 기록된다.
    pub fn approval_advice(&self, report: &Value) -> Option<&Value> {
        let i = usize::try_from(report["seq"].as_u64()?)
            .ok()?
            .checked_sub(2)?;
        let e = self.history.get(i)?;
        (e["event"] == "advice"
            && e["role"] == crate::api::REVIEWER
            && e["run"].is_number()
            && e["run"] == report["run"]
            && e["detail"]["commit"] == report["detail"]["submitted"])
            .then_some(e)
    }
    pub fn review_view(&self) -> Option<Value> {
        let event = self.approval()?;
        let r = &event["detail"];
        let commit = self.candidate.as_ref()?;
        let mut report = json!({"task":self.id,"commit":commit,"base":self.base,
            "submitted":self.submitted,"seq":event["seq"],"text":r["text"]});
        for key in ["reason", "finding"] {
            if !r[key].is_null() {
                report[key] = r[key].clone();
            }
        }
        if let Some(e) = self.approval_advice(event) {
            report["advice"] = e["detail"]["text"].clone();
        }
        // 처음 검토할 때 본 자료나 다른 실행의 관측을 최종 검산으로 간주하지 않는다.
        let checks: Vec<_> = self
            .history
            .iter()
            .take_while(|e| e["seq"] != event["seq"])
            .filter(|e| {
                e["event"] == "observation"
                    && e["role"] == crate::api::REVIEWER
                    && e["run"].is_number()
                    && e["run"] == event["run"]
                    && e["detail"]["review_commit"] == *commit
                    && e["detail"]["test"].is_string()
            })
            .map(|e| {
                let d = &e["detail"];
                json!({"seq":e["seq"],"source":d["source"],"source_commit":d["source_commit"],
                     "alternative":d["alternative"],"test":d["test"],"text":d["text"]})
            })
            .collect();
        report["checks"] = Value::Array(checks);
        Some(report)
    }
    pub fn report_for(&self, submitted: &str) -> Option<&Value> {
        self.history
            .iter()
            .rev()
            .find(|e| {
                e["event"] == "report"
                    && e["role"] == crate::api::RESEARCHER
                    && e["detail"]["commit"] == submitted
            })
            .map(|e| &e["detail"])
    }
    pub fn discovery_summary(&self) -> Option<Value> {
        let report = self.report_for(self.submitted.as_deref()?)?;
        let discovery = report["study"].get("discovery")?;
        let mut summary = json!({});
        for key in ["scope", "prior", "implementation", "date", "no_hits"] {
            if let Some(value) = discovery.get(key).filter(|v| v.is_string()) {
                summary[key] = crate::director::brief(value);
            }
        }
        if let Some(sources) = discovery["sources"].as_array().filter(|s| !s.is_empty()) {
            let limits = sources
                .iter()
                .filter_map(|s| s["limit"].as_str())
                .collect::<Vec<_>>()
                .join(" / ");
            summary["source_count"] = json!(sources.len());
            summary["limits"] = crate::director::brief(&json!(limits));
        }
        Some(summary)
    }
    pub fn done(&self) -> bool {
        self.stage == Stage::Done
    }
    pub fn citation(&self) -> Option<&str> {
        self.history.first()?["detail"]["citation"].as_str()
    }
    pub fn event(&mut self, kind: &str, detail: Value) {
        let n = self.history.len() + 1;
        self.history
            .push(json!({"seq":n,"time":now(),"event":kind,"role":self.role,"run":self.run,"detail":detail}));
    }
    // 이번 실행에서 아직 대조하지 않은 출처를 안내와 승인 검사에 함께 쓴다.
    fn pending_checks<'a>(&self, ctx: &'a Value) -> Result<Vec<&'a str>> {
        let mut pending = Vec::new();
        for source in ctx["review_checks"].as_array().context("검토 목록 없음")? {
            let id = source.as_str().context("검토 출처 필요")?;
            if !self.history.iter().any(|e| {
                e["run"].as_u64() == self.run
                    && e["event"] == "observation"
                    && e["detail"]["test"].is_string()
                    && e["detail"]["source"] == id
                    && e["detail"]["review_commit"] == ctx["task"]["candidate"]
            }) {
                pending.push(id);
            }
        }
        Ok(pending)
    }
    // 과제 번호 뒤의 한국어 조사를 허용하되 GPT-1, T-1a, T-1-2는 분리하지 않는다.
    fn reason_ids(&self) -> impl Iterator<Item = &str> {
        self.choice["reason"]
            .as_str()
            .unwrap_or_default()
            .split(|c: char| !c.is_ascii_alphanumeric() && c != '-' && c != '_')
            .filter(|part| part.starts_with("T-"))
    }
    fn review_times(&self) -> Vec<ReviewTime> {
        let mut times = vec![];
        let mut wait = ReviewTime::default();
        for e in &self.history {
            let time = e["time"].as_u64();
            let reviewer = e["role"] == REVIEWER;
            match e["event"].as_str() {
                Some("registered") => {
                    wait = ReviewTime {
                        registered: time,
                        ..Default::default()
                    }
                }
                Some("handoff") if reviewer => wait.handoff = time,
                Some("started") if reviewer && wait.handoff.is_some() => {
                    wait.started = time;
                    times.push(std::mem::take(&mut wait));
                }
                Some("handoff" | "started") => wait = ReviewTime::default(),
                _ => {}
            }
        }
        if wait.since().is_some() && !self.done() {
            times.push(wait);
        }
        times
    }
    pub fn review_order(&self) -> u64 {
        self.review_times()
            .last()
            .filter(|t| t.started.is_none())
            .and_then(ReviewTime::since)
            .or_else(|| self.history.last()?["time"].as_u64())
            .unwrap_or_default()
    }
    pub fn view(&self, history: bool) -> Value {
        self.read_view(history, false)
    }
    pub fn detail(&self) -> Value {
        self.read_view(false, true)
    }
    fn read_view(&self, history: bool, timing: bool) -> Value {
        let mut v = json!(self);
        let times = self.review_times();
        let waits: Vec<_> = times
            .iter()
            .filter_map(|t| Some(t.started?.saturating_sub(t.handoff?)))
            .collect();
        v["review_wait_ms"] = json!(waits);
        v["waiting_since"] = json!(
            times
                .last()
                .filter(|t| t.started.is_none())
                .and_then(|t| t.handoff)
        );
        if timing {
            v["review_timing"] = json!(times);
        }
        v["record_prefix"] = json!(self.id.trim_start_matches("T-"));
        if !history {
            v.as_object_mut().unwrap().remove("history");
        }
        v
    }
}
pub fn now() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis() as u64
}
pub fn fault(name: &str) -> bool {
    cfg!(debug_assertions) && env::var("ORF_FAULT").as_deref() == Ok(name)
}
impl Lab {
    // 배정 순서상 이미 존재한 과제만 연결한다. 언급은 배정 순서나 연구 문서 인용을 바꾸지 않는다.
    pub fn mentions(&self, task: &Task) -> Vec<&str> {
        let ids = task.reason_ids().collect::<std::collections::BTreeSet<_>>();
        self.tasks
            .iter()
            .take_while(|t| t.id != task.id)
            .filter(|t| ids.contains(t.id.as_str()))
            .map(|t| t.id.as_str())
            .collect()
    }
    pub fn mentioned_by(&self, id: &str) -> Vec<&str> {
        self.tasks
            .iter()
            .skip_while(|t| t.id != id)
            .skip(1)
            .filter(|t| t.reason_ids().any(|s| s == id))
            .map(|t| t.id.as_str())
            .collect()
    }
    pub fn plan(&self, records: &Records, commit: &str) -> Plan {
        selection::plan(records, &self.settings, commit, &self.tasks)
    }
    pub fn waiting_for_target(&self, idx: usize) -> bool {
        let t = &self.tasks[idx];
        t.action == "verify"
            && t.focus.is_some()
            && self.tasks[..idx]
                .iter()
                .any(|earlier| !earlier.done() && earlier.focus == t.focus)
    }
    pub fn vacancies(&self) -> usize {
        let used = self
            .tasks
            .iter()
            .enumerate()
            .filter(|(i, t)| {
                !t.done()
                    && t.role == RESEARCHER
                    && (t.run.is_some() || (t.problem.is_none() && !self.waiting_for_target(*i)))
            })
            .count();
        self.settings.researchers.saturating_sub(used)
    }
    pub fn assign(
        &mut self,
        action: &str,
        target: Option<String>,
        choice: Value,
    ) -> Result<String> {
        let focus = target.clone().filter(|v| v.starts_with("H-"));
        let id = format!("T-{}", self.tasks.len() + 1);
        let mut task = Task {
            id: id.clone(),
            action: action.into(),
            scope: self.settings.scope.clone(),
            target: target.clone(),
            focus,
            condition: "검토를 통과한 연구 변경이 로컬 main에 반영됨".into(),
            role: RESEARCHER.into(),
            stage: Stage::Assigned,
            related: target.iter().cloned().collect(),
            base: choice["commit"].as_str().context("기준 판본 없음")?.into(),
            choice,
            history: vec![],
            run: None,
            problem: None,
            submitted: None,
            staged: None,
            staged_records: None,
            candidate: None,
        };
        task.event(
            "assigned",
            json!({"action":task.action,"target":task.target,"commit":task.base}),
        );
        self.tasks.push(task);
        if fault("before_reservation_commit") {
            bail!("점유 트랜잭션 중단")
        }
        Ok(id)
    }
}

use crate::{
    api::REVIEWER,
    control::{Options, options},
};
use anyhow::Context;

pub fn crash(point: &str) {
    if fault(point) {
        std::process::exit(86)
    }
}
#[derive(Serialize, Deserialize)]
pub struct Paper {
    pub review: String,
    pub novelty: String,
    pub importance: String,
}

#[derive(Serialize, Deserialize)]
pub struct Request {
    pub id: String,
    pub task: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub commit: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub paper: Option<Paper>,
    pub text: String,
    pub reason: String,
    pub resume: String,
    pub answer: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reply_order: Option<usize>,
    pub related: Vec<String>,
}
fn need<'a>(o: &Options<'a>, key: &str) -> Result<&'a str> {
    o.get(key).copied().context("필수 항목 누락")
}

impl Task {
    pub fn interrupt(&mut self, reason: &str) {
        self.event(
            "interrupted",
            json!({"reason":reason,"resume":"같은 과제에서 재개"}),
        );
        self.stage = Stage::Assigned;
        self.run = None;
    }
    pub fn handoff(&mut self, role: &str, why: &str) {
        let old = std::mem::replace(&mut self.role, role.into());
        self.event("handoff", json!({"from":old,"to":role,"reason":why}));
        self.problem = None;
        self.stage = Stage::Assigned;
    }
    pub fn latest_ref(&self) -> String {
        format!("refs/orf/{}/latest", self.id)
    }
    pub fn ref_for(&self, oid: &str) -> String {
        format!("refs/orf/{}/versions/{oid}", self.id)
    }
    pub fn resolve(&self, root: &Path) -> Option<String> {
        store::git(root, &["rev-parse", "--verify", &self.latest_ref()])
            .ok()
            .map(|s| s.trim().to_owned())
    }
    // DB에 먼저 저장한 제출 의도와 Git의 최신 등록본을 대조한다.
    pub fn register(&mut self, root: &Path, work: &Path) -> Result<()> {
        let sha = self.staged.clone().context("제출 ID 없음")?;
        let prev = self.resolve(root);
        crash("before_register");
        if prev.as_ref() != Some(&sha) {
            ensure!(
                prev == self.submitted,
                "등록본 불일치 · 원래 과제의 최신 제출본 복원 필요"
            );
            store::git(
                root,
                &[
                    "fetch",
                    "--no-tags",
                    "--no-write-fetch-head",
                    work.to_str().context("작업 경로")?,
                    &sha,
                ],
            )?;
            ensure!(
                store::git(root, &["cat-file", "-t", &sha])?.trim() == "commit",
                "커밋만 등록 가능"
            );
            store::git(root, &["update-ref", &self.ref_for(&sha), &sha])?;
            store::git(
                root,
                &[
                    "update-ref",
                    &self.latest_ref(),
                    &sha,
                    prev.as_deref().unwrap_or(""),
                ],
            )?;
            crash("after_register");
        }
        ensure!(
            self.resolve(root).as_ref() == Some(&sha),
            "등록본 불일치 · 지정 커밋 확인 필요"
        );
        let docs = match self.staged_records.take() {
            Some(ids) => ids,
            // 이전 버전에서 이미 제출했지만 아직 등록되지 않은 과제.
            None => crate::submission::record_ids(&crate::merge::changed(root, &self.base, &sha)?),
        };
        self.submitted = Some(sha.clone());
        self.candidate = None;
        self.staged = None;
        for id in &docs {
            if !self.related.contains(id) {
                self.related.push(id.clone());
            }
        }
        self.event("registered", json!({"commit":sha,"records":docs}));
        self.stage = Stage::Review;
        self.problem = None;
        Ok(())
    }
}
impl Lab {
    pub fn usage(&self, role: &str) -> usize {
        self.tasks
            .iter()
            .filter(|t| t.run.is_some() && t.role == role)
            .count()
    }
    fn open_interruption(&self) -> Option<usize> {
        self.rejected
            .iter()
            .rposition(|v| v["interrupted"] == true)
            .filter(|&i| self.rejected[i]["resolved"] != true)
    }
    pub fn resolve_interruption(&mut self) {
        if let Some(i) = self.open_interruption()
            && (self.notice.is_some()
                || self.vacancies() == 0
                || self
                    .tasks
                    .iter()
                    .any(|t| t.choice["round"].as_u64() > self.rejected[i]["round"].as_u64()))
        {
            self.rejected[i]["resolved"] = json!(true);
        }
    }
    pub fn notices(&self, root: &Path, commit: &str) -> Vec<Value> {
        let mut notes = Vec::new();
        if let Some(v) = &self.notice {
            notes.push(
                json!({"id":"R-0","text":v["text"],"reason":v["reason"],"resume":v["resume"]}),
            );
        }
        if let Some(i) = self.open_interruption() {
            let v = &self.rejected[i];
            notes.push(
                json!({"id":"director","text":"Director 배정 중단","reason":v["reason"],
              "resume":"확정한 과제는 그대로 진행하고 남은 자리만 다시 검토합니다."}),
            );
        }
        for task in &self.tasks {
            if task.problem.as_deref() == Some(WORKSPACE_BLOCKED) {
                notes.push(json!({"id":task.id,"task":task.id,"text":"작업 사본 확인 필요","reason":WORKSPACE_BLOCKED}));
            }
        }
        if store::research_goal(root, commit).is_err() {
            notes.push(json!({"id":"research_goal.md","text":"연구 목적을 확인할 수 없어 새 실행이 보류됐습니다.","reason":"로컬 main의 research_goal.md 본문을 복원하세요."}));
        }
        for a in self
            .tasks
            .iter()
            .flat_map(|t| t.unfinished_attempts())
            .filter(|a| a["unknown"] == true || a["execution"] == "ended")
        {
            let (status, action) = if a["execution"] == "ended" {
                (
                    "실행 종료 확인 · 결과 보고 대기",
                    "저장된 결과와 로그를 확인하고 같은 과제에서 보고",
                )
            } else {
                ("실험 종료 미확인", "종료 확인 후 같은 과제에서 보고")
            };
            let text = match (a["resource"].is_string(), a["execution"].as_str()) {
                (false, _) => status.to_owned(),
                (true, Some("ended")) => format!("{status} · 자원 반납"),
                (true, _) => format!("{status} · 자원 점유 유지"),
            };
            let resource = a["resource"]
                .as_str()
                .map(|name| format!("{name} · "))
                .unwrap_or_default();
            notes.push(json!({"id":a["id"],"task":a["task"],"text":text,"reason":format!("{resource}{} {action}",a["experiment"])}))
        }
        notes
    }
    pub fn inbox(&self, root: &Path, commit: &str) -> Vec<Value> {
        self.requests
            .values()
            .filter(|r| r.answer.is_none())
            .map(|r| json!(r))
            .chain(self.notices(root, commit))
            .collect()
    }
    pub fn reply(&mut self, id: &str, tail: &[&str]) -> Result<Value> {
        let o = options(tail, &["text", "decline"])?;
        ensure!(o.len() == 1, "답변 또는 거절 한 가지 필요");
        let sequence = 1 + self
            .requests
            .values()
            .filter(|r| r.answer.is_some())
            .count();
        let r = self.requests.get_mut(id).context("요청 없음")?;
        ensure!(r.answer.is_none(), "이미 응답함");
        r.reply_order = Some(sequence);
        r.answer = Some(o.get("text").unwrap_or(&"거절").to_string());
        self.notice = None;
        let Some(task) = r.task.as_ref() else {
            return Ok(json!(r));
        };
        let t = self
            .tasks
            .iter_mut()
            .find(|t| &t.id == task)
            .context("과제 없음")?;
        t.event("reply", json!(r));
        if t.problem.as_deref() == Some("답변 대기 · 응답 후 재개")
            && !self
                .requests
                .values()
                .any(|v| v.task.as_ref() == Some(&t.id) && v.answer.is_none())
        {
            t.problem = None;
        }
        Ok(json!(self.requests[id]))
    }
    pub fn agent(
        &mut self,
        (idx, run): (usize, u64),
        ctx: &Value,
        args: &[String],
        root: &Path,
        lab: &str,
        workspace: &Path,
    ) -> Result<Value> {
        ensure!(
            self.tasks[idx].run == Some(run) && self.tasks[idx].stage == Stage::Running,
            "실행의 점유가 끝났습니다"
        );
        if args
            .first()
            .is_some_and(|x| x == "list" || x == "show" || x == "status")
        {
            return self.role_read(lab, root, args, Some(idx));
        }
        if let [_, op, rest @ ..] = args
            && args[0] == "agent"
            && op == "updates"
        {
            let parts: Vec<_> = rest.iter().map(String::as_str).collect();
            let opts = options(&parts, &["limit", "cursor"])?;
            let mut changes = self.updates(&[]);
            changes.retain(|v| v["task"] != self.tasks[idx].id);
            return crate::control::page(changes, &opts);
        }
        if let [agent, op, id] = args
            && agent == "agent"
            && op == "fetch"
        {
            return self.fetch_attempt(root, &workspace.join(&self.tasks[idx].id), id);
        }
        if let [agent, op, id, rest @ ..] = args
            && agent == "agent"
            && matches!(op.as_str(), "start" | "execution" | "finish")
        {
            let tail: Vec<_> = rest.iter().map(String::as_str).collect();
            if op == "start" {
                let records = store::load(root, &store::head(root)?)?;
                let task = &self.tasks[idx];
                let blocked = selection::targets(&records, &self.settings);
                ensure!(
                    !task
                        .target
                        .as_ref()
                        .is_some_and(|k| blocked.contains_key(k)),
                    "대상 제한"
                );
                ensure!(
                    !blocked.contains_key(id) && (records.contains_key(id) || task.owns(id)),
                    "현재 과제의 실험 ID 필요"
                );
            }
            return self.experiment(idx, op, id, &tail, &workspace.join(&self.tasks[idx].id));
        }
        if args.get(1).is_some_and(|a| a == "submit") {
            self.tasks[idx].check_finished(None)?;
        }
        let task = &mut self.tasks[idx];
        let author = task.role == RESEARCHER;
        let words: Vec<_> = args.iter().map(String::as_str).collect();
        let mut finish = None;
        match words.as_slice() {
            ["agent", "guide", "experiment"] if author => {
                return Ok(json!({"text":include_str!("../content/experiment.md")}));
            }
            ["agent", "guide"] => {
                let rules = include_str!("../content/install.md")
                    .split_once("<!-- orf:records -->")
                    .context("연구 기록 작성 지침 필요")?
                    .1;
                return Ok(json!({"text":rules}));
            }
            ["agent", "context"] | ["agent", "context", "--summary"] => {
                let mut data = ctx
                    .as_object()
                    .context("실행 문맥 없음")?
                    .iter()
                    .filter(|(k, _)| {
                        k.as_str() != "task"
                            && (!matches!(k.as_str(), "diff" | "proposals") || words.len() == 2)
                    })
                    .map(|(k, v)| (k.clone(), v.clone()))
                    .collect::<serde_json::Map<_, _>>();
                let summary = words.len() == 3;
                let mut view = task.view(!summary);
                if task.design() {
                    view["comparison_guide"] = json!(if author {
                        crate::comparison::RUN
                    } else {
                        crate::comparison::REVIEW
                    });
                }
                // 이 역할이 다른 담당자에게 마지막으로 넘긴 뒤 받은 답만 이어받는다.
                let mut replies = task
                    .history
                    .iter()
                    .rev()
                    .take_while(|e| {
                        !(e["event"] == "handoff"
                            && e["detail"]["from"] == task.role
                            && e["role"] != task.role)
                    })
                    .filter(|e| e["event"] == "reply")
                    .map(|e| &e["detail"])
                    .collect::<Vec<_>>();
                replies.reverse();
                view["replies"] = json!(replies);
                if author {
                    view["unfinished_attempts"] = json!(task.unfinished_attempts().iter().map(|a|
                        json!({"id":a["id"], "experiment":a["experiment"], "resource":a["resource"], "unknown":a["unknown"], "execution":a["execution"]})
                    ).collect::<Vec<_>>());
                }
                if summary {
                    view["history_count"] = json!(task.history.len());
                    view["history"] = json!(task.history.last().into_iter().collect::<Vec<_>>());
                    view["handoff"] =
                        json!(task.history.iter().rev().find(|e| e["event"] == "handoff"));
                    view["review_request"] = json!(
                        task.history
                            .iter()
                            .rev()
                            .find(|v| v["detail"]["decision"].is_string() && v["event"] == "report")
                            .filter(|v| author
                                && v["detail"]["decision"] == "revise"
                                && v["detail"]["submitted"].as_str() == task.submitted.as_deref())
                    );
                    if !author && let Some(summary) = task.discovery_summary() {
                        view["discovery"] = summary;
                    }
                    if task.action == "verify" {
                        view["verification"] = task.history[0].clone();
                    }
                    let mut index = crate::director::lead_index(
                        ctx["proposals"].as_array().context("단서 목록 필요")?,
                    )?;
                    data.insert(
                        "proposals".into(),
                        index
                            .as_object_mut()
                            .and_then(|m| m.remove("items"))
                            .context("단서 색인 필요")?,
                    );
                    data.insert("proposal_index".into(), index);
                    data.insert("lookup".into(),json!("agent guide, agent updates, show P-번호, show T-번호 --history, show index, list questions, list hypotheses. next가 있으면 --cursor와 함께 조회"));
                }
                data.insert("task".into(), view);
                data.insert("pending_checks".into(), json!(task.pending_checks(ctx)?));
                return Ok(Value::Object(data));
            }
            [
                "agent",
                "record-id",
                kind @ ("Q" | "H" | "LIT" | "EXP"),
                number,
            ] if author => {
                let seq = number.parse::<u64>()?;
                ensure!(seq > 0, "과제 내 1 이상의 일련번호 필요");
                let id = format!("{kind}-{}-{seq}", task.id.trim_start_matches("T-"));
                ensure!(
                    !store::load(root, &store::head(root)?)?.contains_key(&id),
                    "이미 사용 중인 ID"
                );
                return Ok(json!({"id":id}));
            }
            ["agent", "observe", rest @ ..] => {
                let o = options(rest, &["source", "text", "test", "alternative"])?;
                ensure!(
                    !o.contains_key("alternative") || o.contains_key("test"),
                    "다른 설명을 확인한 --test 검사 방법 필요"
                );
                let source = need(&o, "source")?;
                let mut note = json!({"text":need(&o,"text")?, "source":source, "reviewed":false});
                // 외부 출처도 그대로 보존한다. 내부 문서만 당시 읽을 수 있던 판본에 연결한다.
                if let Some(test) = o.get("test") {
                    ensure!(
                        !author
                            && ctx["review_checks"]
                                .as_array()
                                .is_some_and(|ids| ids.iter().any(|id| id == source)),
                        "이번 검토에서 확인할 자료 ID 필요"
                    );
                    if source.starts_with("EXP-") {
                        note["alternative"] = json!(o.get("alternative").context(
                            "실험 검토에는 --alternative 필요 · 주장한 원인이 없어도 같은 결과가 나올 다른 설명을 적고 --test로 구별한 방법과 --text로 직접 확인한 결과를 남기세요")?);
                    } else {
                        ensure!(
                            !o.contains_key("alternative"),
                            "--alternative는 실험 검토에 사용하세요"
                        );
                    }
                    note["test"] = json!(test);
                    let candidate = task.candidate.as_deref().context("병합 후보 필요")?;
                    note["review_commit"] = json!(candidate);
                    if source.contains('@') {
                        note["source_commit"] =
                            json!(store::historical(root, &task.base, source)?.0);
                    } else {
                        // 보완 요청 뒤에도 검토한 실험의 본문과 첨부 자료가 남아야 한다.
                        store::git(root, &["update-ref", &task.ref_for(candidate), candidate])?;
                        note["source_commit"] = json!(candidate);
                    }
                } else if let Ok((commit, _)) = store::historical(root, &task.base, source) {
                    note["source_commit"] = json!(commit);
                } else if let Ok(path) = store::path_for(source)
                    && store::at(root, &task.base, &path).is_ok()
                {
                    note["source_commit"] = json!(task.base);
                }
                task.event("observation", note);
            }
            ["agent", "request", rest @ ..] => {
                let o = options(rest, &["text", "reason", "resume", "preview"])?;
                let id = format!("R-{}", self.requests.len() + 1);
                let r = Request {
                    id: id.clone(),
                    task: Some(task.id.clone()),
                    commit: None,
                    paper: None,
                    text: need(&o, "text")?.into(),
                    reason: need(&o, "reason")?.into(),
                    resume: need(&o, "resume")?.into(),
                    answer: None,
                    reply_order: None,
                    related: vec![task.id.clone()],
                };
                let data = json!(r);
                task.event("request", data.clone());
                self.requests.insert(id, r);
                return Ok(data);
            }
            ["agent", "proposal", id, rest @ ..] if author => {
                let o = options(rest, &["use", "reason"])?;
                let p = self.proposals.get_mut(*id).context("단서 없음")?;
                ensure!(
                    ctx["proposals"]
                        .as_array()
                        .is_some_and(|items| items.iter().any(|v| v["id"] == *id))
                        && !task
                            .history
                            .iter()
                            .any(|e| e["event"] == "proposal" && e["detail"]["id"] == *id),
                    "이번 실행에 전달됐으며 이 과제에서 판단을 남기지 않은 단서가 필요합니다"
                );
                let use_it = need(&o, "use")?;
                ensure!(matches!(use_it, "yes" | "no"), "yes 또는 no 필요");
                let decision =
                    json!({"use":use_it,"reason":need(&o,"reason")?,"task":task.id,"id":id});
                if !task.related.contains(&p.id) {
                    task.related.push(p.id.clone());
                }
                task.event("proposal", decision.clone());
                // 기존 클라이언트에는 첫 판단을 제공하고 전체 판단은 과제 이력에서 읽는다.
                if p.decision.is_none() {
                    p.task = Some(task.id.clone());
                    p.decision = Some(decision);
                }
            }
            ["agent", "report", rest @ ..] => {
                let o = options(rest, &["text"])?;
                if self
                    .requests
                    .values()
                    .any(|r| r.task.as_ref() == Some(&task.id) && r.answer.is_none())
                {
                    task.problem = Some("답변 대기 · 응답 후 재개".into());
                }
                ensure!(
                    task.problem.is_some()
                        || task
                            .history
                            .iter()
                            .rev()
                            .take_while(|e| e["event"] != "started")
                            .any(|e| e["event"] == "request" && e["run"] == run),
                    "대기할 요청 없음 · 중간 관측은 observe, 결과는 submit, 검토는 approve 또는 revise"
                );
                finish = Some((Stage::Assigned, json!({"text":need(&o,"text")?})));
            }
            ["agent", "submit", sha, rest @ ..] if author => {
                let o = options(rest, &["text", "study", "preview"])?;
                let mut study: Value = o
                    .get("study")
                    .map(|s| serde_json::from_str(s))
                    .transpose()?
                    .unwrap_or_default();
                let work = workspace.join(&task.id);
                // HEAD는 요청을 받았을 때 한 번만 해석한다. 등록과 복구는 같은 ID를 쓴다.
                let sha = if *sha == "HEAD" {
                    store::git(&work, &["rev-parse", "--verify", "HEAD^{commit}"])?
                        .trim()
                        .to_owned()
                } else {
                    ensure!(
                        store::oid(sha)
                            && store::git(&work, &["cat-file", "-t", sha])
                                .is_ok_and(|s| s.trim() == "commit"),
                        "작업 사본에 해당 커밋이 없습니다 · git log -1로 확인하고 현재 커밋은 agent submit HEAD로 제출하세요"
                    );
                    sha.to_ascii_lowercase()
                };
                task.staged_records = Some(crate::submission::inspect(
                    task,
                    &self.settings,
                    root,
                    &work,
                    &sha,
                    &mut study,
                )?);
                task.staged = Some(sha.clone());
                finish = Some((
                    Stage::Register,
                    json!({"text":need(&o,"text")?,"commit":sha,"study":study}),
                ));
            }
            ["agent", op @ ("revise" | "approve"), args @ ..] if !author => {
                // 검토를 시작할 때 실제로 제시한 변경에만 판정을 묶는다.
                let (base, sha, rest) = match args {
                    ["--current", rest @ ..] => (
                        ctx["task"]["base"].as_str().context("검토 기준 없음")?,
                        ctx["task"]["submitted"]
                            .as_str()
                            .context("검토 제출본 없음")?,
                        rest,
                    ),
                    [base, sha, rest @ ..] => (*base, *sha, rest),
                    _ => anyhow::bail!("검토한 판본 지정 필요 · --current 또는 기준ID 제출ID"),
                };
                let o = options(
                    rest,
                    &[
                        "text", "reason", "checked", "advice", "preview", "paper", "finding",
                        "measured",
                    ],
                )?;
                ensure!(
                    base == task.base && Some(sha) == task.submitted.as_deref(),
                    "현재 판본 쌍 필요 · agent context에서 검토할 변경을 확인하고 --current를 사용하세요"
                );
                let approved = *op == "approve";
                if approved {
                    ensure!(o.contains_key("checked"), "디렉터리와 기록 확인 필요");
                    if let Some(id) = task.pending_checks(ctx)?.first() {
                        let alternative = if id.starts_with("EXP-") {
                            " --alternative 다른설명"
                        } else {
                            ""
                        };
                        bail!(
                            "{id} 검증 필요 · agent observe --source {id}{alternative} --test 검사방법 --text 직접확인한결과"
                        );
                    }
                } else {
                    need(&o, "reason")?;
                }
                if let Some(note) = o.get("advice") {
                    task.event("advice", json!({"text":note,"commit":sha}));
                }
                let mut detail = json!({"decision":op,"base":base,"submitted":sha,"reason":o.get("reason"),"checked":o.contains_key("checked"),"text":need(&o,"text")?});
                let finding = task.finding(root, &o, approved)?;
                if !finding.is_null() {
                    detail["finding"] = finding;
                    // 이전 승인에 적힌 일반 사유와 구분해 비교의 적용 범위를 한 곳에 보존한다.
                    if detail["finding"]["label"] != "미확인" {
                        detail["finding"]["scope"] = detail["reason"].take();
                    }
                }
                if let Some(&id) = o.get("paper") {
                    ensure!(approved, "승인할 때만 논문 추천 가능");
                    let docs =
                        store::load(root, task.candidate.as_deref().context("검토 판본 필요")?)?;
                    let doc = docs.get(id).context("추천할 핵심 결과 ID 필요")?;
                    ensure!(
                        docs.last_edit.get(&doc.path) == Some(&0)
                            && (matches!(doc.kind(), "Hypothesis" | "Experiment")
                                || doc.kind() == "Question" && doc.meta["x-rf-answer"].is_string()),
                        "이번에 변경한 가설, 실험 또는 답이 있는 질문만 추천할 수 있습니다"
                    );
                    detail["paper"] = json!(id);
                }
                finish = Some((
                    if approved {
                        Stage::Approved
                    } else {
                        Stage::Revise
                    },
                    detail,
                ));
            }
            _ => bail!("현재 역할에서 허용하지 않는 조작"),
        }
        if let Some((stage, detail)) = finish {
            task.event("report", detail);
            if !author && ctx["diff"].is_string() {
                task.history.last_mut().unwrap()["diff"] = ctx["diff"].clone();
            }
            task.run = None;
            task.stage = stage;
        }
        Ok(json!({"task":task.id,"stage":task.stage}))
    }
    pub fn reconcile(&mut self, root: &Path, workspace: &Path) -> bool {
        let mut handed = false;
        self.integrate(root);
        for task in &mut self.tasks {
            if task.stage == Stage::Register
                && let Err(e) = task.register(root, &workspace.join(&task.id))
            {
                task.problem = Some(format!("{e} · 제출본 또는 작업 사본 확인 후 재개"));
                continue;
            }
            if self.settings.mode != "running" {
                continue;
            }
            if task.role == REVIEWER
                && task.stage == Stage::Assigned
                && task.resolve(root) != task.submitted
            {
                task.problem = Some("등록본 불일치 · 최신 제출본을 복원한 뒤 재검토".into());
                task.stage = Stage::Review;
                continue;
            }
            match task.stage {
                Stage::Review if task.resolve(root) == task.submitted => {
                    let reason = if task.role == REVIEWER {
                        "기준 또는 등록본 변경 · 다시 검토"
                    } else {
                        "제출본 등록 확인"
                    };
                    task.handoff(REVIEWER, reason);
                    handed = true;
                }
                Stage::Review => {
                    task.problem = Some("지정 커밋과 등록본 불일치 · 복원 필요".into())
                }
                Stage::Revise => {
                    let reason = task.problem.take();
                    task.handoff(RESEARCHER, reason.as_deref().unwrap_or("검토 보완 요청"));
                    handed = true;
                }
                _ => {}
            }
        }
        handed
    }
}

impl Lab {
    pub fn refresh_targets(&mut self, records: &Records) {
        let blocked = selection::targets(records, &self.settings);
        for t in &mut self.tasks {
            if t.done()
                || t.problem
                    .as_ref()
                    .is_some_and(|p| !p.starts_with("대상 제한"))
            {
                continue;
            }
            let Some(id) = &t.target else { continue };
            let reason = if let Some(cause) = blocked.get(id) {
                Some(format!("대상 제한 · {cause} 확인 후 재개"))
            } else if !records.contains_key(id) {
                Some(format!("대상 제한 · {id} 복원 후 재개"))
            } else {
                None
            };
            if reason != t.problem {
                t.problem = reason;
                t.event(
                    if t.problem.is_some() {
                        "blocked"
                    } else {
                        "resumed"
                    },
                    json!({"reason":t.problem}),
                );
            }
        }
    }
}

impl Task {
    pub fn owns(&self, id: &str) -> bool {
        id.split_once('-')
            .and_then(|(_, tail)| tail.split_once('-'))
            .is_some_and(|(task, n)| {
                task == self.id.trim_start_matches("T-")
                    && n.parse::<u64>().is_ok_and(|x| x > 0 && x.to_string() == n)
            })
    }
    pub fn target_blocked(&self) -> bool {
        self.problem
            .as_deref()
            .is_some_and(|v| v.starts_with("대상 제한"))
    }
    pub fn registered(&self, oid: &str) -> bool {
        self.history.iter().any(|e| {
            (e["event"] == "registered" && e["detail"]["commit"] == oid)
                || (e["event"] == "observation"
                    && e["detail"]["test"].is_string()
                    && e["detail"]["source_commit"] == oid)
        })
    }
    pub fn links(&self, lab: &str, event: &Value) -> Value {
        let detail = &event["detail"];
        let mut links = vec![];
        if let (Some(source), Some(commit)) =
            (detail["source"].as_str(), detail["source_commit"].as_str())
        {
            let id = source.split('@').next().unwrap();
            links.push(json!({"id":id,"url":format!("/?lab={lab}&id={id}&at={commit}")}));
        }
        if let Some(commit) = detail["commit"].as_str() {
            for id in self.target.iter().map(String::as_str).chain(
                detail["records"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .filter_map(Value::as_str),
            ) {
                if !links.iter().any(|x: &Value| x["id"] == id) {
                    links.push(json!({"id":id,"url":format!("/?lab={lab}&id={id}&at={commit}")}));
                }
            }
        }
        json!(links)
    }
}
