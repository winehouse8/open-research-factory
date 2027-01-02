//! 설계 비교를 켠 연구실에서 배정, 실행, 독립 판정을 원래 과제에 연결한다.
use crate::{api::Lab, control::Options, director::brief, selection, store, task::Task};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::path::Path;

const GUIDE: &str = "배정마다 --design direct|replace|unblock|parallel. 첫 배정 이후 --after 직전 주 과제 ID. direct는 직접 비교, replace는 근거를 제시하고 대체 비교를 시작한다. 둘 다 --candidate 후보 --baseline 비교군. 장애 해결은 unblock --resume 복귀조건, 별도 조사 parallel은 주 과제가 진행 중일 때만. 중단된 주 과제는 장애 해소 또는 새 비교로 이을 수 있다. --observation에 결과별 설계 결정, --reason에 직전 결과·복귀조건을 다시 판단한 이유. show comparison [T-번호]로 확인.";
pub const RUN: &str = "비교를 실제 측정했으면 agent finish에 --table 파일명.csv를 붙인다. 실험 폴더 바로 아래에 새로 commit한 요약 CSV. 첫 행 method,setup,quality,cost,uncertainty,check 순서. 방법별 설정과 seed, 분모와 성능, 단위별 비용, 불확실성, 실제 작동 증거를 각 셀에 쓴다. --result에 원자료와 재현 명령. 제출 시 시도를 실험 문서에 연결한다. 전체 판정은 show comparison T-번호.";
pub const REVIEW: &str = "설계 과제 승인 시 --finding 유리|불리|차이불명|비교불가|미확인. 미확인 외에는 --reason에 무엇과 비교해 어떤 조건에서 어디까지 말할 수 있는지 짧게 쓴다. 실제 비교를 판정한다면 --measured A-번호[,A-번호]로 검증한 관측 표를 지정한다. --text에 작동·비교 조건·독립성 검증, 핵심 반론, 설계 결정과 남은 비교를 쓴다. 이론·단일 점검은 미확인. show comparison T-번호로 표와 판본을 본다.";

pub fn table(work: &Path, exp: &str, code: &str, end: &str, file: &str) -> Result<Value> {
    ensure!(
        file.ends_with(".csv") && !file.contains(['/', '\\']) && !file.starts_with('.'),
        "해당 실험 폴더의 CSV 파일명 필요"
    );
    let path = format!("research/experiments/{exp}/{file}");
    let bytes = store::at(work, end, &path)?;
    ensure!(
        bytes.len() <= 65536 && store::at(work, code, &path).ok().as_ref() != Some(&bytes),
        "실행 뒤 변경된 64KiB 이내 요약표 필요"
    );
    let mut reader = csv::Reader::from_reader(bytes.as_bytes());
    ensure!(
        reader
            .headers()?
            .iter()
            .eq(["method", "setup", "quality", "cost", "uncertainty", "check"]),
        "비교표 머리말 필요 · {RUN}"
    );
    let mut rows = Vec::new();
    for record in reader.records() {
        let r = record?;
        ensure!(
            r.iter().all(|s| !s.trim().is_empty()),
            "빈 셀은 미측정 사유를 표시하세요"
        );
        rows.push(json!({"method":r[0].trim(),"setup":&r[1],"quality":&r[2],"cost":&r[3],"uncertainty":&r[4],"check":&r[5]}));
    }
    ensure!(!rows.is_empty(), "빈 비교표");
    Ok(json!({"path":path,"rows":rows}))
}

impl Task {
    pub fn design(&self) -> bool {
        self.choice["design"].is_string()
    }
    pub fn finding(&self, root: &Path, opts: &Options, approved: bool) -> Result<Value> {
        if !self.design() || !approved {
            ensure!(
                !opts.contains_key("finding") && !opts.contains_key("measured"),
                "설계 과제 승인에만 비교 판정을 남기세요"
            );
            return Ok(Value::Null);
        }
        let label = *opts.get("finding").context(REVIEW)?;
        ensure!(
            matches!(label, "미확인" | "비교불가" | "차이불명" | "유리" | "불리"),
            REVIEW
        );
        ensure!(
            label == "미확인" || opts.get("reason").is_some_and(|s| !s.trim().is_empty()),
            "비교 판정에는 --reason으로 비교 대상과 결론이 성립하는 범위를 요약하세요"
        );
        let ids: Vec<_> = opts
            .get("measured")
            .map(|v| v.split(',').collect())
            .unwrap_or_default();
        ensure!(
            matches!(label, "미확인" | "비교불가") || !ids.is_empty(),
            REVIEW
        );
        let sha = self.candidate.as_deref().context("후보 없음")?;
        let docs = store::load(root, sha)?;
        let attempts = self.attempts();
        let mut methods = std::collections::BTreeSet::new();
        for id in &ids {
            let a = attempts
                .iter()
                .find(|a| a["id"] == *id)
                .context("이 과제의 시도 필요")?;
            let exp = a["experiment"].as_str().context(REVIEW)?;
            let path = a["table"]["path"].as_str().context(REVIEW)?;
            ensure!(
                a["outcome"] == "관측" && docs.get(exp).is_some_and(|r| r.lists_result(&a["id"])),
                "실험 문서에 연결된 관측이 필요합니다"
            );
            ensure!(
                store::at(root, sha, path)?
                    == store::at(root, a["result_commit"].as_str().context(REVIEW)?, path)?,
                "결과표가 달라졌습니다. 새 측정 또는 미확인 판정 필요"
            );
            for row in a["table"]["rows"].as_array().context(REVIEW)? {
                methods.insert(row["method"].as_str().context(REVIEW)?);
            }
        }
        ensure!(
            matches!(label, "미확인" | "비교불가") || methods.len() >= 2,
            "서로 다른 방법의 관측 필요"
        );
        Ok(json!({"label":label,"measured":ids}))
    }
    fn comparison_row(
        &self,
        docs: &store::Records,
        settings: &crate::control::Settings,
        detail: bool,
    ) -> Value {
        let attempts = self.attempts();
        let review = self
            .history
            .iter()
            .rev()
            .find(|e| {
                e["event"] == "report"
                    && e["detail"]["decision"] == "approve"
                    && e["detail"]["submitted"].as_str() == self.submitted.as_deref()
                    && e["detail"]["base"] == self.base
            })
            .map(|e| &e["detail"])
            .filter(|_| self.done());
        let study = self.submitted.as_ref().and_then(|s| self.report_for(s));
        let mut row = json!({"task":self.id,"stage":self.stage,"design":self.choice["design"],"after":self.choice["after"],"resume":self.choice["resume"],"candidate":self.choice["candidate"],"baseline":self.choice["baseline"],"question":self.choice["question"],"reason":self.choice["reason"],"observation":self.choice["observation"],"commit":self.choice["commit"],"problem":self.problem,"measured":[]});
        let mut phase = if attempts.is_empty() {
            "설계 검토"
        } else {
            "점검"
        };
        if attempts.iter().any(|a| a["table"].is_object()) {
            phase = "측정 보고";
        }
        if let Some(r) = review {
            let finding = &r["finding"];
            let ids = &finding["measured"];
            let blocked = selection::restricted(docs, settings);
            let merge = self.candidate.as_ref().and_then(|s| docs.commits.get(s));
            let mut check = Vec::new();
            for a in &attempts {
                if !ids.as_array().is_some_and(|v| v.contains(&a["id"])) {
                    continue;
                }
                let exp = a["experiment"].as_str().unwrap_or_default();
                if !docs.get(exp).is_some_and(|doc| {
                    doc.lists_result(&a["id"])
                        && docs.last_edit.get(&doc.path) == merge
                        && !blocked.contains_key(exp)
                        && docs.provenance[exp].changes.is_empty()
                }) {
                    check.push(exp);
                }
            }
            row["merged"] = json!(self.candidate);
            row["measured"] = ids.clone();
            // 옛 검토문 앞부분만 보면 결론의 조건이나 반례를 놓칠 수 있다.
            if finding["scope"]
                .as_str()
                .is_some_and(|s| !s.trim().is_empty())
            {
                row["review"] = finding["scope"].clone();
            } else if detail {
                row["review"] = r["text"].clone();
                row["review_is_report"] = json!(true);
            } else {
                row["review"] = json!(format!(
                    "범위 요약 없음 · orf show comparison {}에서 검토 원문 확인",
                    self.id
                ));
            }
            if let Some(s) = study {
                row["next"] = brief(&s["study"]["next"]);
            }
            if !check.is_empty() || merge.is_none() {
                phase = "근거 재검토 필요";
                row["recheck"] = json!(check);
                row["historical_review"] = row["review"].take();
                row["next"] = Value::Null;
            } else {
                phase = "검토 완료";
                row["finding"] = finding["label"].clone();
            }
        }
        row["phase"] = json!(phase);
        if detail {
            row["attempts"] = json!(attempts);
        } else {
            row["attempts"] = Value::Array(attempts.iter().map(|a| json!({
                "id": a["id"], "experiment": a["experiment"], "execution": a["execution"],
                "unknown": a["unknown"], "outcome": a["outcome"], "result": brief(&a["result"])
            })).collect());
        }
        row
    }
}
impl Lab {
    fn primary(&self) -> impl Iterator<Item = &Task> {
        self.tasks
            .iter()
            .rev()
            .filter(|t| t.design() && t.choice["design"] != "parallel")
    }
    pub fn design_choice(&self, d: &Value) -> Result<()> {
        let keys = ["design", "candidate", "baseline", "after", "resume"];
        if !self.settings.comparison {
            ensure!(
                !keys.iter().any(|k| d.get(k).is_some()),
                "설계 비교가 꺼져 있습니다"
            );
            return Ok(());
        }
        let last = self.primary().next();
        ensure!(
            d["after"].as_str() == last.map(|t| t.id.as_str()),
            "직전 주 과제를 확인하세요 · show comparison"
        );
        let active = last.is_some_and(|t| !t.done() && t.problem.is_none());
        if let Some(prev) = last
            && !active
            && d["design"] == "unblock"
        {
            ensure!(
                prev.choice["design"] != "unblock"
                    || prev.choice["question"] != d["question"]
                    || prev.choice["resume"] != d["resume"],
                "같은 장애를 반복하기 전에 새 근거나 달라진 복귀 조건을 밝히세요"
            );
        }
        match d["design"].as_str() {
            Some("parallel") => ensure!(active, "진행 중인 주 과제에만 병행 조사 가능"),
            Some("direct" | "replace") => {
                ensure!(
                    !active
                        && d["candidate"].is_string()
                        && d["baseline"].is_string()
                        && d["candidate"].as_str().map(str::trim)
                            != d["baseline"].as_str().map(str::trim),
                    GUIDE
                );
            }
            Some("unblock") => ensure!(!active && d["resume"].is_string(), GUIDE),
            _ => anyhow::bail!(GUIDE),
        }
        Ok(())
    }
    pub fn comparison(&self, root: &Path, commit: &str, id: Option<&str>) -> Result<Value> {
        let mut v = json!({"enabled":self.settings.comparison});
        if !self.settings.comparison && id.is_none() {
            return Ok(v);
        }
        let docs = store::load(root, commit)?;
        if let Some(key) = id {
            let t = self
                .tasks
                .iter()
                .find(|t| t.id == key)
                .context("과제 없음")?;
            if t.design() {
                v["current"] = t.comparison_row(&docs, &self.settings, true);
                v["followups"]=Value::Array(self.tasks.iter().filter(|next|next.choice["after"]==key).map(|n|json!({"task":n.id,"design":n.choice["design"],"reason":brief(&n.choice["reason"])})).collect());
            }
            return Ok(v);
        }
        v["guide"] = json!(GUIDE);
        v["commit"] = json!(commit);
        if let Some(t) = self.primary().next() {
            v["current"] = t.comparison_row(&docs, &self.settings, false);
        }
        if let Some(t) = self
            .primary()
            .find(|t| matches!(t.choice["design"].as_str(), Some("direct" | "replace")) && t.done())
        {
            v["last"] = t.comparison_row(&docs, &self.settings, false);
        }
        v["parallel"]=Value::Array(self.tasks.iter().rev().filter(|t|t.choice["design"]=="parallel" && !t.done()).map(|t|json!({"task":t.id,"after":t.choice["after"],"question":brief(&t.choice["question"])})).collect());
        let mut replies: Vec<_> = self
            .requests
            .values()
            .filter(|r| r.answer.is_some())
            .collect();
        replies.sort_by_key(|r| {
            std::cmp::Reverse((
                r.reply_order,
                r.id.trim_start_matches("R-").parse::<u64>().ok(),
            ))
        });
        v["feedback"]=Value::Array(replies.into_iter().take(3).map(|r| json!({"id":r.id,"task":r.task,"related":r.related,"answer":brief(&json!(r.answer))})).collect());
        if self
            .primary()
            .take(2)
            .filter(|t| {
                t.done()
                    && !matches!(
                        t.comparison_row(&docs, &self.settings, false)["finding"].as_str(),
                        Some("유리" | "불리" | "차이불명")
                    )
            })
            .count()
            == 2
        {
            v["attention"] = json!(
                "두 차례 직접 비교를 확인하지 못했습니다. 장애가 풀렸는지 확인하고 직접 비교, 대체 비교 또는 복귀 조건이 있는 장애 해결을 선택하세요. 배정을 보류하면 기존 전략이 유지됩니다."
            );
        }
        Ok(v)
    }
}
