//! 시도 시작과 종료는 과제 이력에만 저장한다. 실행과 실험의 수명은 다르다.
use crate::{
    api::{Lab, RESEARCHER},
    control::options,
    store,
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};

impl Lab {
    pub fn attempts(&self) -> Vec<Value> {
        let mut attempts = Vec::<Value>::new();
        for t in &self.tasks {
            for event in &t.history {
                let detail = &event["detail"];
                if event["event"] == "experiment" {
                    let mut row = detail.clone();
                    row["unknown"] = json!(event["run"] != json!(t.run));
                    attempts.push(row);
                } else if event["event"] == "finished"
                    && let Some(a) = attempts.iter_mut().find(|a| a["id"] == detail["id"])
                {
                    a["unknown"] = json!(false);
                    a.as_object_mut()
                        .unwrap()
                        .extend(detail.as_object().unwrap().clone());
                }
            }
        }
        attempts
    }
    pub fn active_experiments(&self) -> Vec<Value> {
        self.attempts()
            .into_iter()
            .filter(|a| a["outcome"].is_null())
            .collect()
    }
    pub fn experiment(&mut self, idx: usize, op: &str, id: &str, rest: &[&str]) -> Result<Value> {
        let attempts = self.attempts();
        let t = &mut self.tasks[idx];
        ensure!(t.role == RESEARCHER, "연구자 전용");
        if op == "finish" {
            let a = attempts
                .iter()
                .find(|a| a["id"] == id && a["task"] == t.id)
                .context("현재 과제 시도 필요")?;
            ensure!(a["outcome"].is_null(), "종료한 시도");
            let opts = options(rest, &["outcome", "log", "result"])?;
            ensure!(opts.len() == 3, "결과·관측·로그 필요");
            ensure!(
                matches!(
                    opts["outcome"],
                    "관측" | "판별력 부족" | "실행 실패" | "무효" | "중단"
                ),
                "결과 분류 오류"
            );
            let v = json!({"id":id,"outcome":opts["outcome"],"result":opts["result"],"log":opts["log"]});
            t.event("finished", v.clone());
            return Ok(v);
        }
        ensure!(
            id.starts_with("EXP-") && store::path_for(id).is_ok(),
            "실험 ID 필요"
        );
        let mut opts = options(
            rest,
            &[
                "resource",
                "gap",
                "compare",
                "control",
                "criterion",
                "code",
                "input",
                "previous",
            ],
        )?;
        let resource = opts.remove("resource").map(str::trim);
        let previous = opts.remove("previous");
        ensure!(
            opts.contains_key("code") && opts.contains_key("input"),
            "코드·입력 필요"
        );
        let (plan, previous) = if let Some(prior) = attempts.iter().find(|a| a["experiment"] == id)
        {
            let plan = &prior["plan"];
            ensure!(
                ["compare", "control", "criterion"]
                    .iter()
                    .all(|k| opts.get(k).is_none_or(|s| plan[*k] == *s))
                    && previous.is_none_or(|prev| prior["previous"] == prev),
                "비교 설계 변경은 새 ID와 --previous 필요"
            );
            (plan.clone(), prior["previous"].clone())
        } else {
            if let Some(prev) = previous {
                ensure!(
                    prev != id && attempts.iter().any(|a| a["experiment"] == prev),
                    "원 실험 필요"
                );
            }
            ensure!(opts.len() == 6, "공백·비교·대조군·판정 기준·코드·입력 필요");
            (
                json!({"gap":opts["gap"],"compare":opts["compare"],"control":opts["control"],"criterion":opts["criterion"]}),
                json!(previous),
            )
        };
        if let Some(name) = resource {
            ensure!(
                !attempts
                    .iter()
                    .any(|a| a["outcome"].is_null() && a["resource"] == name),
                "전용 자원 사용 중"
            );
        }
        let attempt = json!({"id":format!("A-{}",attempts.len()+1),"experiment":id,"task":t.id,
            "related":[id,t.id],"plan":plan,"previous":previous,"code":opts["code"],
            "input":opts["input"],"resource":resource});
        t.event("experiment", attempt.clone());
        Ok(attempt)
    }
}
