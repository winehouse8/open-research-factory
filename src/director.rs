//! 연구 내용은 Director가 제안하고 실행기는 변경된 사실과 점유를 다시 확인한다.
use crate::{
    api::{DIRECTOR, Lab},
    control::{Options, options, page},
    store,
    task::{Paper, Request},
};
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::path::Path;

fn valid_strategy(text: &str) -> bool {
    !text.trim().is_empty() && text.chars().count() <= 1000
}
pub fn brief(text: &Value) -> Value {
    if let Some(t) = text.as_str()
        && t.chars().count() > 200
    {
        return json!(format!("{}…", t.chars().take(200).collect::<String>()));
    }
    text.clone()
}
pub fn lead_summary(v: &Value) -> Value {
    let text = if v["text"] == "" {
        &v["source"]
    } else {
        &v["text"]
    };
    json!({"id":v["id"],"kind":v["kind"],"version":v["version"],"related":v["related"],"summary":brief(text)})
}
pub fn lead_order(v: &Value) -> std::cmp::Reverse<u64> {
    std::cmp::Reverse(
        v["id"]
            .as_str()
            .and_then(|s| s.strip_prefix("P-")?.parse().ok())
            .unwrap_or(0),
    )
}

// 시작할 때는 짧은 색인을 보여 준다. 검색 가능한 범위는 판정 이력과 무관하다.
pub fn lead_index(rows: &[Value]) -> Result<Value> {
    let mut kinds = std::collections::BTreeMap::new();
    for p in rows {
        *kinds
            .entry(p["kind"].as_str().context("단서 종류 필요")?)
            .or_insert(0usize) += 1;
    }
    let mut items: Vec<_> = rows.iter().map(lead_summary).collect();
    items.sort_by_key(lead_order);
    let mut index = page(items, &options(&["--limit", "10"], &["limit"])?)?;
    index["by_kind"] = json!(kinds);
    index["lookup"] = json!(
        "최신순 예시다. 할 일 목록이 아니다. list proposals --kind question|hypothesis|literature, --query 검색어, --related ID, --cursor next, show P-번호"
    );
    Ok(index)
}
impl Lab {
    pub fn recent(&self) -> Value {
        let items: Vec<_> = self.tasks.iter().rev().filter(|t| t.action != "verify").take(10)
     .map(|t|json!({"task":t.id,"stage":t.stage,"action":t.action,"target":t.target,"question":t.choice["question"],"reason":t.choice["reason"]})).collect();
        let explored = items.iter().filter(|v| v["action"] != "exploit").count();
        let percent = if items.is_empty() {
            None
        } else {
            Some(100. * explored as f64 / items.len() as f64)
        };
        json!({"items":items,"explored":explored,"total":items.len(),"percent":percent,
               "goal":self.settings.exploration,"direction":self.settings.direction})
    }
    pub fn updates(&self, since: &[usize]) -> Vec<Value> {
        let mut changes = Vec::new();
        for (i, t) in self.tasks.iter().enumerate() {
            for e in t.history.iter().skip(since.get(i).copied().unwrap_or(0)) {
                let d = &e["detail"];
                let kind = e["event"].as_str().unwrap_or_default();
                let check = t.action == "verify" && kind == "assigned";
                if !check
                    && !matches!(
                        kind,
                        "observation" | "finished" | "report" | "merged" | "reply"
                    )
                {
                    continue;
                }
                let reviewed = kind == "merged";
                let report = if reviewed {
                    d["submitted"]
                        .as_str()
                        .and_then(|sha| t.report_for(sha))
                        .unwrap_or(d)
                } else {
                    d
                };
                let text = report["study"]
                    .get("observation")
                    .or_else(|| report.get("answer"))
                    .or_else(|| report.get("result"))
                    .unwrap_or(&report["text"]);
                let source = d
                    .get("source")
                    .or_else(|| d.get("citation"))
                    .or_else(|| d.get("log"))
                    .unwrap_or(&report["study"]["evidence"]);
                let mut item = json!({
                    "task":t.id, "target":t.target, "seq":e["seq"], "event":kind, "time":e["time"],
                    "summary":brief(text),"source":brief(source),"commit":d["commit"],"reviewed":reviewed
                });
                if kind == "finished" {
                    item["attempt"] = d["id"].clone();
                }
                if check {
                    item["summary"] = json!(t.condition);
                }
                if reviewed {
                    item["question"] = brief(&t.choice["question"]);
                    item["limit"] = brief(&report["study"]["limit"]);
                    item["next"] = brief(&report["study"]["next"]);
                    if let Some(id) = t.paper_candidate() {
                        item["paper"] = json!(id);
                    }
                }
                changes.push(item);
            }
        }
        changes.sort_by_key(|v| std::cmp::Reverse(v["time"].as_u64()));
        changes
    }
    fn checkpoint(&self) -> Vec<usize> {
        self.tasks.iter().map(|t| t.history.len()).collect()
    }
    pub fn basis(&self, commit: &str) -> Value {
        json!({"commit":commit,"version":self.settings.version,"round":self.rounds,
          "slots":self.vacancies(),"count":self.tasks.len(),"checkpoint":self.checkpoint(),
          "leads":self.proposals.values().map(|p|p.version).sum::<u64>()})
    }
    fn revision_change(&self, basis: &Value, commit: &str) -> Option<&'static str> {
        match (
            basis["commit"] != commit,
            basis["version"] != self.settings.version,
        ) {
            (true, true) => Some("연구 기록과 설정 변경"),
            (true, false) => Some("연구 기록 변경"),
            (false, true) => Some("설정 변경"),
            _ => None,
        }
    }
    // 이미 배정한 연구자가 보낸 새 관측은 보류할 때만 추가로 확인한다.
    pub fn decision_current(&self, basis: &Value, commit: &str) -> Result<bool> {
        let checkpoint: Vec<usize> = serde_json::from_value(basis["checkpoint"].clone())?;
        Ok(self.revision_change(basis, commit).is_none()
            && basis["leads"] == self.basis(commit)["leads"]
            && self.updates(&checkpoint).is_empty())
    }
    fn check_plan(&mut self, basis: &Value, head: &str, action: &str) -> Result<()> {
        let change = match self.revision_change(basis, head) {
            Some(reason) => reason,
            None if action == "defer" && !self.decision_current(basis, head)? => {
                "연구 단서 또는 과제 이력 변경"
            }
            None => return Ok(()),
        };
        let step = if action == "defer" {
            "배정 보류"
        } else {
            "전략 제출"
        };
        let reason = format!("{step} 중 {change} · 이전 전략을 유지하고 다시 판단합니다");
        self.rejected.push(json!({
            "round":basis["round"], "action":action, "reason":reason, "time":crate::task::now(),
            "commit":basis["commit"], "current_commit":head,
            "version":basis["version"], "current_version":self.settings.version
        }));
        bail!("{reason}")
    }
    pub fn waiting(&mut self, commit: &str) -> Result<bool> {
        let Some(notice) = &self.notice else {
            return Ok(false);
        };
        let basis = &notice["basis"];
        if basis["slots"] == self.vacancies() && self.decision_current(basis, commit)? {
            return Ok(true);
        }
        self.notice = None;
        Ok(false)
    }
    pub fn defer(&mut self, commit: &str, reason: &str, resume: &str) {
        self.notice = Some(
            json!({"id":"R-0","text":"새 연구 배정 보류","reason":reason,"resume":resume,"basis":self.basis(commit)}),
        );
    }
    fn director_updates(&self, root: &Path, commit: &str, opts: &Options) -> Result<Value> {
        let mut changes = self.updates(&self.seen);
        // 관측이 연달아 도착해도 검토를 마친 결과부터 보여 준다. 다음 쪽도 같은 순서를 쓴다.
        changes.sort_by_key(|u| u["reviewed"] != true);
        let mut result = page(changes, opts)?;
        if self.settings.comparison {
            let docs = store::load(root, commit)?;
            for item in result["items"].as_array_mut().unwrap() {
                if item["reviewed"] == true
                    && let Some(t) = self.tasks.iter().find(|t| item["task"] == t.id)
                    && t.choice["design"] == "parallel"
                {
                    // 첫 요약에서 사라진 병행 과제도 현재 유효한 판정만 전한다.
                    let mut row = t.comparison_row(&docs, &self.settings, false);
                    row.as_object_mut().unwrap().retain(|k, _| {
                        matches!(k.as_str(), "phase" | "finding" | "review" | "recheck")
                    });
                    item["comparison"] = row;
                }
            }
        }
        Ok(result)
    }
    pub fn director_context(&self, root: &Path, commit: &str) -> Result<Value> {
        let records = store::load(root, commit)?;
        let ongoing:Vec<_>=self.tasks.iter().filter(|t|!t.done()).map(|t|json!({"id":t.id,"target":t.target,"role":t.role,"stage":t.stage,"action":t.action,"question":t.choice["question"],"problem":t.problem})).collect();
        let opts = options(&["--limit", "10"], &["limit"])?;
        let proposals: Vec<_> = self
            .proposals
            .values()
            .filter(|p| !p.cancelled)
            .map(|p| p.view(false))
            .collect();
        let changes = self.director_updates(root, commit, &opts)?;
        let mut summary = json!({"role":DIRECTOR,"provider":self.settings.provider,"commit":commit,"slots":self.vacancies(),"scope":self.settings.scope,
       "research_goal":store::research_goal(root,commit)?,"instructions":self.settings.instructions(DIRECTOR)?,
       "recent":self.recent(),"ongoing":page(ongoing,&opts)?,
       "updates":changes,"leads":lead_index(&proposals)?,
       "questions":records.values().filter(|r|r.kind()=="Question").count(),
       "hypotheses":records.values().filter(|r|r.kind()=="Hypothesis").count(),
       "experiments":records.values().filter(|r|r.kind()=="Experiment").count(),
       "literature":records.values().filter(|r|r.kind()=="Literature").count(),
       "lookup":"show index, show graph [ID [경로]] [--at 커밋], show selection, list ongoing, list tasks, list proposals, list inbox, list questions, list hypotheses [--evidence unknown|supported|mixed|refuted] [--availability ready|held], list experiments, list attempts --related T-번호, list literature. 목록은 --limit N --cursor next. 연구 기록은 --query 검색어로 찾고 show ID --links --at 커밋으로 연결을 본다. 원문은 --links를 뺀다. 지난 판단 이후 변경분은 agent updates"});
        if self.settings.comparison {
            let mut view = self.comparison(root, commit, None)?;
            if view["current"]["task"] == view["last"]["task"] {
                view.as_object_mut().unwrap().remove("last");
            }
            summary["comparison"] = view;
        }
        if let Some(text) = self.current_strategy() {
            summary["strategy"] = json!(text);
        }
        Ok(summary)
    }
    // 처음 맡은 자리까지만 채운다. 보완 중인 과제가 자리를 되찾으면 그만큼 줄어든다.
    pub fn remaining_slots(&self, basis: &Value, accepted: usize) -> usize {
        let slots = basis["slots"].as_u64().unwrap_or(0) as usize;
        self.vacancies().min(slots.saturating_sub(accepted))
    }
    fn open_slots(&self, basis: &Value) -> Result<usize> {
        ensure!(
            self.settings.mode == "running" && self.vacancies() > 0,
            "배정할 빈자리 없음 또는 일시정지"
        );
        ensure!(basis["round"] == self.rounds, "배정 실행이 변경됨");
        let count = basis["count"].as_u64().context("시작 시점 없음")? as usize;
        ensure!(
            self.tasks[count..]
                .iter()
                .all(|t| t.choice["round"] == basis["round"]),
            "함께 검토하지 않은 새 과제 발생"
        );
        let open = self.remaining_slots(basis, self.tasks.len() - count);
        ensure!(open > 0, "제안할 자리 소진");
        Ok(open)
    }
    // 제안 하나마다 API의 쓰기 트랜잭션 안에서 재검사한다.
    pub fn accept(
        &mut self,
        root: &Path,
        commit: &str,
        basis: &Value,
        action: &str,
        target: Option<String>,
        mut decision: Value,
    ) -> Result<(String, usize)> {
        if let Some(reason) = self.revision_change(basis, commit) {
            bail!("{reason}");
        }
        let open = self.open_slots(basis)?;
        let plan = self.plan(store::load(root, commit)?.as_ref(), commit);
        ensure!(
            plan.choices
                .iter()
                .any(|c| c.action == action && c.target == target),
            "현재 배정할 수 없는 활동 또는 대상"
        );
        ensure!(
            decision["strategy"].as_str().is_some_and(valid_strategy),
            "과제마다 먼저 orf agent strategy --text 로 최신 상황을 반영한 전략 초안을 1~1,000자로 제출한 뒤 이번 과제를 다시 제안하세요"
        );
        self.design_choice(&decision)?;
        decision["role_model"] = basis["role_model"].clone();
        decision["commit"] = json!(commit);
        decision["version"] = basis["version"].clone();
        decision["round"] = basis["round"].clone();
        decision["direction"] = json!(self.settings.direction);
        decision["exploration"] = json!(self.settings.exploration);
        self.seen = serde_json::from_value(basis["checkpoint"].clone())?;
        self.notice = None;
        let id = self.assign(action, target, decision)?;
        self.deferred_strategy = None;
        Ok((id, open - 1))
    }
    pub fn direct(
        &mut self,
        root: &Path,
        name: &str,
        ctx: &mut Value,
        args: &[String],
    ) -> Result<Value> {
        let words: Vec<_> = args.iter().map(String::as_str).collect();
        // 명령이 불완전해도 이 초안으로 배정만 다시 시도할 수 있다.
        if matches!(words.as_slice(), ["agent", "assign", ..]) {
            ctx["assignment_only"] = json!(true);
        }
        let basis = &ctx["basis"];
        match words.as_slice() {
            ["agent", "context"] | ["agent", "context", "--summary"] => Ok(ctx["summary"].clone()),
            ["agent", "context", "--refresh"] => {
                ensure!(
                    basis["version"] == self.settings.version,
                    "설정 변경 · 다음 실행에서 판단하세요"
                );
                let head = store::head(root)?;
                ensure!(basis["commit"] != head, "연구 기록이 그대로입니다");
                let open = self.open_slots(basis)?;
                let mut summary = self.director_context(root, &head)?;
                ensure!(
                    summary["research_goal"] == ctx["summary"]["research_goal"],
                    "연구 목적 변경 · 다음 실행에서 판단하세요"
                );
                // 원래 실행의 자리와 과제 범위를 유지한다. 예전 초안은 가져오지 않는다.
                let mut next = self.basis(&head);
                for key in ["count", "slots", "role_model"] {
                    next[key] = basis[key].clone();
                }
                summary["slots"] = json!(open);
                summary["role_model"] = basis["role_model"].clone();
                *ctx = json!({"basis":next,"summary":summary});
                Ok(summary)
            }
            ["show" | "list" | "status", ..] => self.role_read(name, root, args, None),
            ["agent", "updates", rest @ ..] => self.director_updates(
                root,
                &store::head(root)?,
                &options(rest, &["limit", "cursor"])?,
            ),
            ["agent", "strategy", "--text", text] => {
                ensure!(
                    valid_strategy(text),
                    "전략을 1~1,000자로 줄여 주세요. 기존 전략을 유지했습니다"
                );
                self.check_plan(basis, &store::head(root)?, "strategy")?;
                // 초안은 이 Director 실행에만 남긴다. 거절된 제안은 같은 실행에서 고칠 수 있다.
                ctx["pending_strategy"] = json!(text);
                ctx["assignment_only"] = json!(false);
                Ok(json!({"draft":true}))
            }
            ["agent", "assign", action, rest @ ..] => {
                let o = options(
                    rest,
                    &[
                        "target",
                        "question",
                        "reason",
                        "observation",
                        "design",
                        "candidate",
                        "baseline",
                        "after",
                        "resume",
                    ],
                )?;
                let read = |k| {
                    o.get(k)
                        .copied()
                        .context("의문, 이유, 판단을 바꿀 관측 필요")
                };
                let mut decision = json!({
                    "question":read("question")?, "reason":read("reason")?,
                    "observation":read("observation")?,
                    "strategy":ctx["pending_strategy"]
                });
                for key in ["design", "candidate", "baseline", "after", "resume"] {
                    if let Some(value) = o.get(key) {
                        decision[key] = json!(value);
                    }
                }
                let target = o.get("target").map(|s| s.to_string());
                let head = store::head(root)?;
                match self.accept(root, &head, basis, action, target.clone(), decision.clone()) {
                    Ok((id, remaining)) => {
                        ctx["pending_strategy"].take();
                        ctx["assignment_only"] = json!(false);
                        Ok(json!({"accepted":true,"task":id,"remaining":remaining}))
                    }
                    Err(e) => {
                        self.rejected.push(json!({
                            "round":basis["round"],"time":crate::task::now(),
                            "commit":basis["commit"],"current_commit":head,
                            "version":basis["version"],"current_version":self.settings.version,
                            "action":action,"target":target,"proposal":decision,"reason":e.to_string()
                        }));
                        Err(e)
                    }
                }
            }
            ["agent", "defer", rest @ ..] => {
                let o = options(rest, &["reason", "resume"])?;
                let head = store::head(root)?;
                self.check_plan(basis, &head, "defer")?;
                self.defer(
                    &head,
                    o.get("reason").context("보류 이유 필요")?,
                    o.get("resume").context("재개 조건 필요")?,
                );
                if ctx["assignment_only"] != true
                    && (!self.settings.comparison
                        || self.comparison(root, &head, None)?["attention"].is_null())
                    && let Some(text) = ctx["pending_strategy"].take().as_str()
                {
                    self.deferred_strategy = Some(text.to_owned());
                }
                Ok(json!({"deferred":true}))
            }
            ["agent", "paper", rest @ ..] => {
                let o = options(
                    rest,
                    &[
                        "text",
                        "reason",
                        "sources",
                        "preview",
                        "review",
                        "novelty",
                        "importance",
                    ],
                )?;
                let title = o.get("text").context("논문 제안 필요")?.trim();
                let reason = o
                    .get("reason")
                    .context("검증 근거와 핵심 반론 및 한계 필요")?;
                let review = *o.get("review").context("--review 추천한 과제 ID 필요")?;
                // 이미 접수한 제안은 당시 판본과 PI 답변을 그대로 돌려준다.
                if let Some(old) = self
                    .requests
                    .values()
                    .find(|r| r.paper.as_ref().is_some_and(|p| p.review == review))
                {
                    return Ok(json!(old));
                }
                let task = self
                    .tasks
                    .iter()
                    .find(|t| t.id == review)
                    .context("추천 과제 없음")?;
                let result = task
                    .paper_candidate()
                    .context("독립 추천을 받은 병합 결과가 없습니다. 후속 연구를 검토하세요")?;
                let paper = Paper {
                    review: review.to_owned(),
                    novelty: o
                        .get("novelty")
                        .context("--novelty 가장 가까운 연구를 넘어선 발견 필요")?
                        .trim()
                        .into(),
                    importance: o
                        .get("importance")
                        .context("--importance 현재 결과로 달라질 결정 필요")?
                        .trim()
                        .into(),
                };
                let commit = store::head(root)?;
                ensure!(
                    basis["version"] == self.settings.version && basis["commit"] == commit,
                    "제안의 판단 기준이 바뀌었습니다"
                );
                let records = store::load(root, &commit)?;
                let mut related = Vec::new();
                let blocked = crate::selection::restricted(&records, &self.settings);
                for id in o
                    .get("sources")
                    .context("근거 기록 ID 필요")?
                    .split(',')
                    .map(str::trim)
                {
                    ensure!(
                        records.contains_key(id)
                            && !blocked.contains_key(id)
                            && records.provenance[id].changes.is_empty(),
                        "검토된 사용 가능 기록 필요"
                    );
                    related.push(id.to_string());
                }
                ensure!(
                    related.iter().any(|id| id == result),
                    "추천 결과 {result}를 근거에 포함하세요"
                );
                let merge = task
                    .candidate
                    .as_ref()
                    .and_then(|sha| records.commits.get(sha))
                    .context("추천 판본이 현재 main에 없습니다")?;
                ensure!(
                    records.last_edit.get(&records[result].path) == Some(merge),
                    "추천한 결과의 판본이 바뀌었습니다"
                );
                ensure!(
                    related.iter().any(|id| {
                        let doc = &records[id];
                        doc.kind() == "Literature"
                            && doc.meta["x-rf-results"]
                                .as_array()
                                .is_some_and(|v| !v.is_empty())
                    }),
                    "비교 결과가 있는 선행연구 LIT 기록을 포함하세요"
                );
                if let Some(old) = self.requests.values().find(|r| {
                    r.task.is_none()
                        && r.text == title
                        && (r.commit.as_ref() == Some(&commit) || r.reason == **reason)
                }) {
                    return Ok(json!(old));
                }
                let id = format!("R-{}", self.requests.len() + 1);
                let r = Request {
                    id: id.clone(),
                    task: None,
                    paper: Some(paper),
                    text: title.into(),
                    reason: reason.to_string(),
                    resume: "연구 계속".into(),
                    answer: None,
                    reply_order: None,
                    related,
                    commit: Some(commit),
                };
                let result = json!(r);
                if !o.contains_key("preview") {
                    self.requests.insert(id, r);
                }
                Ok(result)
            }
            _ => bail!("Director에게 허용되지 않은 명령"),
        }
    }
}
