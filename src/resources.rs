//! 시도 시작과 종료는 과제 이력에만 저장한다. 실행과 실험의 수명은 다르다.
use crate::{
    api::{Lab, RESEARCHER},
    control::options,
    store,
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};

// 도구가 종료를 확인하면 분석과 결과 보고에 장비를 잡아 둘 필요가 없다.
fn execution_pending(attempt: &Value) -> bool {
    attempt["outcome"].is_null() && attempt["execution"] != "ended"
}

fn committed(work: &std::path::Path, path: &str) -> Result<String> {
    ensure!(
        store::git(
            work,
            &["status", "--porcelain", "--untracked-files=all", "--", path]
        )?
        .is_empty(),
        "{path} · 먼저 git add와 git commit으로 판본을 보존하세요"
    );
    Ok(store::git(work, &["rev-parse", "HEAD"])?.trim().to_owned())
}

// 한 행씩 읽으며 지금까지 모두 같았던 열만 같은 그룹에 남긴다.
// 값이 고정된 설정 열은 제외한다. 값의 일치만으로 측정의 독립성을 판정하지 않는다.
fn equal_columns(text: &str) -> Option<Vec<Vec<String>>> {
    let mut table = csv::Reader::from_reader(text.as_bytes());
    let names = table.headers().ok()?.clone();
    let mut rows = table.records();
    let first = rows.next()?.ok()?;
    let mut group = vec![0; names.len()];
    let mut varies = vec![false; names.len()];
    for row in std::iter::once(Ok(first.clone())).chain(rows) {
        let row = row.ok()?;
        let mut seen = std::collections::HashMap::new();
        for (i, value) in row.iter().enumerate() {
            varies[i] |= first.get(i) != Some(value);
            group[i] = *seen.entry((group[i], value)).or_insert(i);
        }
        if seen.len() == names.len() {
            return Some(Vec::new());
        }
    }
    let mut sets = vec![Vec::new(); names.len()];
    for (i, name) in names.iter().enumerate() {
        if varies[i] {
            sets[group[i]].push(name.to_owned());
        }
    }
    sets.retain(|set| set.len() > 1);
    Some(sets)
}

// 한 시도의 시작과 종료 사이에 바뀐 결과만 비교한다. 보조 검사가 종료 기록을 막지 않는다.
fn compare_tables(work: &std::path::Path, exp: &str, start: &str, end: &str) -> Result<Vec<Value>> {
    let dir = format!("research/experiments/{exp}/");
    let files = store::git(
        work,
        &[
            "diff",
            "--name-only",
            "-z",
            "--no-renames",
            "--diff-filter=AM",
            start,
            end,
            "--",
            &format!(":(glob){dir}*.csv"),
        ],
    )?;
    let mut matches = vec![];
    for path in files.split_terminator('\0') {
        let Ok(text) = store::git(work, &["show", &format!("{end}:{path}")]) else {
            continue;
        };
        if let Some(groups) = equal_columns(&text) {
            for columns in groups {
                matches.push(json!({"file":path.trim_start_matches(&dir),"columns":columns}));
            }
        }
    }
    Ok(matches)
}

impl crate::task::Task {
    pub fn unfinished_attempts(&self) -> Vec<Value> {
        self.attempts()
            .into_iter()
            .filter(|a| a["outcome"].is_null())
            .collect()
    }

    pub fn check_finished(&self, experiment: Option<&str>) -> Result<()> {
        let pending: Vec<_> = self
            .unfinished_attempts()
            .iter()
            .filter(|a| experiment.is_none_or(|id| a["experiment"] == id))
            .map(|a| {
                let hint = match a["execution"].as_str() {
                    Some("running") => " · 실행 도구에서 종료 확인 필요",
                    Some("ended") => " · 실행 종료 확인 · 결과 보고 대기",
                    _ => " · 종료 확인 필요",
                };
                format!(
                    "{} · {}{hint}",
                    a["experiment"].as_str().unwrap_or_default(),
                    a["id"].as_str().unwrap_or_default()
                )
            })
            .collect();
        ensure!(
            pending.is_empty(),
            "실험 보고 미완료 · {} · agent context --summary에서 unfinished_attempts를 확인하세요. 새로 시작하지 말고 실제 종료를 확인한 각 시도에 agent finish 시도ID --outcome 분류 --log 위치 --result 관측을 기록하세요",
            pending.join(", ")
        );
        Ok(())
    }

    pub fn attempts(&self) -> Vec<Value> {
        let mut attempts = Vec::<Value>::new();
        let mut pending = 0;
        for event in &self.history {
            let detail = &event["detail"];
            if event["event"] == "registered" {
                // 보완 제출로 이전 시도의 결과 판본을 덮어쓰지 않는다.
                for row in &mut attempts[pending..] {
                    row["submission"] = detail["commit"].clone();
                }
                pending = attempts.len();
            } else if event["event"] == "experiment" {
                let mut row = detail.clone();
                row["unknown"] = json!(event["run"] != json!(self.run));
                attempts.push(row);
            } else if matches!(event["event"].as_str(), Some("execution" | "finished"))
                && let Some(a) = attempts.iter_mut().find(|a| a["id"] == detail["id"])
            {
                if event["event"] == "finished" || detail["execution"] == "ended" {
                    a["unknown"] = json!(false);
                }
                a.as_object_mut()
                    .unwrap()
                    .extend(detail.as_object().unwrap().clone());
            }
        }
        attempts
    }
}
impl Lab {
    pub fn attempts(&self) -> Vec<Value> {
        self.tasks.iter().flat_map(|t| t.attempts()).collect()
    }
    // 다른 실험을 비교한 것인지 ID를 잘못 옮겼는지는 검토자가 판단한다.
    pub fn other_attempts(
        &self,
        root: &std::path::Path,
        candidate: &str,
        files: &[String],
    ) -> Vec<Value> {
        let mut refs = Vec::new();
        for path in files.iter().filter(|p| p.ends_with("/experiment.md")) {
            let id = store::key_from_path(path);
            if !store::path_for(id).is_ok_and(|expected| expected == *path) {
                continue;
            }
            let Ok(text) = store::at(root, candidate, path) else {
                continue;
            };
            let Ok((meta, _)) = store::header(&text) else {
                continue;
            };
            let Some(results) = meta["x-rf-results"].as_array() else {
                continue;
            };
            for e in self
                .tasks
                .iter()
                .flat_map(|t| &t.history)
                .filter(|e| e["event"] == "experiment")
            {
                let a = &e["detail"];
                if a["experiment"] != id && results.contains(&a["id"]) {
                    refs.push(json!({"listed_in":id,"id":a["id"],"experiment":a["experiment"],"task":a["task"]}));
                }
            }
        }
        refs
    }
    // 보완이나 재검토에서 제출본의 같은 경로가 과거 실행 코드와 다를 수 있다.
    pub fn review_attempts(
        &self,
        root: &std::path::Path,
        candidate: &str,
        checks: &std::collections::BTreeSet<String>,
        idx: usize,
    ) -> Result<Vec<Value>> {
        let ids = checks
            .iter()
            .map(|r| r.split(['@', '#']).next().unwrap())
            .filter(|id| id.starts_with("EXP-"))
            .collect::<std::collections::BTreeSet<_>>();
        let mut pairs = Vec::new();
        if ids.is_empty() {
            return Ok(pairs);
        }
        for (n, t) in self.tasks.iter().enumerate() {
            if n != idx && !t.done() {
                continue;
            }
            if !t.history.iter().any(|e| {
                e["event"] == "experiment"
                    && e["detail"]["experiment"]
                        .as_str()
                        .is_some_and(|v| ids.contains(v))
            }) {
                continue;
            }
            for row in t.attempts() {
                let Some(id) = row["experiment"].as_str() else {
                    continue;
                };
                if !ids.contains(id) || !row["result_commit"].is_string() {
                    continue;
                }
                let code = row["code_commit"]
                    .as_str()
                    .context("시도별 실행 코드 판본 필요")?;
                let changes = store::git(
                    root,
                    &[
                        "-c",
                        "core.quotePath=false",
                        "diff",
                        "--name-only",
                        "--no-renames",
                        "--diff-filter=MDT",
                        code,
                        candidate,
                        "--",
                        &format!("research/experiments/{id}/code/"),
                    ],
                )?;
                let mut pair = json!({"experiment":id,"id":row["id"],"code_commit":code,
                    "gap":crate::director::brief(&row["plan"]["gap"]),
                    "result_commit":row["result_commit"],"changed":changes.lines().collect::<Vec<_>>()});
                if let Some(columns) = row.get("equal_columns") {
                    pair["equal_columns"] = columns.clone();
                }
                pairs.push(pair);
            }
        }
        Ok(pairs)
    }
    // 같은 연구실의 등록된 시도만 허용한다. 판본은 사용자가 아닌 제출 이력에서 구한다.
    pub fn fetch_attempt(
        &self,
        root: &std::path::Path,
        work: &std::path::Path,
        id: &str,
    ) -> Result<Value> {
        let a = self
            .tasks
            .iter()
            .flat_map(|t| t.attempts())
            .find(|a| a["id"] == id)
            .context("실험 시도 없음")?;
        let submission = a["submission"]
            .as_str()
            .context("등록된 제출본이 없습니다. 제출 후 다시 확인하세요")?;
        let code = a["code_commit"].as_str().context("코드 판본 없음")?;
        let mut refs = vec![code];
        if let Some(result) = a["result_commit"].as_str().filter(|s| *s != code) {
            refs.push(result);
        }
        ensure!(
            store::oid(submission)
                && refs.iter().all(|rev| store::oid(rev)
                    && store::git(root, &["merge-base", "--is-ancestor", rev, submission]).is_ok()),
            "제출본에서 판본을 확인할 수 없습니다"
        );
        let repo = work.join(".git");
        ensure!(
            repo.is_dir() && repo.canonicalize()? == repo,
            "작업 사본 경로 오류"
        );
        // 참조 대상이나 작업 파일을 바꾸지 않는다. git show로 당시 파일을 확인한다.
        store::fetch(root, work, &refs)?;
        Ok(
            json!({"id":id,"submission":submission,"code_commit":code,"result_commit":a["result_commit"]}),
        )
    }
    pub fn active_experiment_count(&self) -> usize {
        self.attempts()
            .iter()
            .filter(|a| execution_pending(a))
            .count()
    }
    pub fn experiment(
        &mut self,
        idx: usize,
        op: &str,
        id: &str,
        rest: &[&str],
        work: &std::path::Path,
    ) -> Result<Value> {
        let attempts = self.attempts();
        let t = &mut self.tasks[idx];
        ensure!(t.role == RESEARCHER, "연구자 전용");
        if op != "start" {
            let a = attempts
                .iter()
                .find(|a| a["id"] == id && a["task"] == t.id)
                .context("현재 과제 시도 필요")?;
            ensure!(a["outcome"].is_null(), "종료한 시도");
            if op == "execution" {
                let opts = options(rest, &["state"])?;
                let state = *opts
                    .get("state")
                    .context("실행 도구의 --state running 또는 ended 필요")?;
                let signal = json!({"id":id,"execution":state});
                if a["execution"] != state {
                    ensure!(
                        matches!(
                            (a["execution"].as_str(), state),
                            (None, "running") | (Some("running"), "ended")
                        ),
                        "실행 도구는 같은 시도의 시작과 종료를 순서대로 보고하세요"
                    );
                    t.event("execution", signal.clone());
                }
                return Ok(signal);
            }
            ensure!(
                a["execution"] != "running",
                "{id} · 실행 도구의 종료 확인이 없습니다. 같은 시도의 상태와 결과를 도구로 다시 확인하세요. 새로 실행하지 마세요"
            );
            let opts = options(rest, &["outcome", "log", "result", "table"])?;
            ensure!(
                ["outcome", "log", "result"]
                    .iter()
                    .all(|k| opts.contains_key(k)),
                "결과·관측·로그 필요"
            );
            ensure!(
                !opts.contains_key("table") || (t.design() && opts["outcome"] == "관측"),
                "설계 과제의 관측일 때만 표를 지정하세요"
            );
            ensure!(
                matches!(
                    opts["outcome"],
                    "관측" | "판별력 부족" | "실행 실패" | "무효" | "중단"
                ),
                "결과 분류 오류"
            );
            let mut v = json!({"id":id,"outcome":opts["outcome"],"result":opts["result"],"log":opts["log"]});
            if matches!(opts["outcome"], "관측" | "판별력 부족") {
                let exp = a["experiment"].as_str().context("실험 ID 없음")?;
                let path = format!(":(glob)research/experiments/{exp}/**/*.csv");
                let end = committed(work, &path)?;
                if let Some(code) = a["code_commit"].as_str()
                    && let Ok(matches) = compare_tables(work, exp, code, &end)
                    && !matches.is_empty()
                {
                    v["equal_columns"] = json!(matches);
                }
                if let Some(file) = opts.get("table") {
                    v["table"] = crate::comparison::table(
                        work,
                        exp,
                        a["code_commit"].as_str().context("코드 판본 필요")?,
                        &end,
                        file,
                    )?;
                }
                v["result_commit"] = json!(end);
            }
            t.event("finished", v.clone());
            return Ok(v);
        }
        ensure!(
            id.starts_with("EXP-") && store::path_for(id).is_ok(),
            "실험 ID 필요"
        );
        t.check_finished(Some(id))?;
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
                    .any(|a| a["resource"] == name && execution_pending(a)),
                "전용 자원 사용 중"
            );
        }
        let folder = format!("research/experiments/{id}");
        if t.design() {
            committed(work, &format!(":(glob){folder}/*.csv"))?;
        }
        let commit = committed(work, &format!("{folder}/code/"))?;
        let attempt = json!({"id":format!("A-{}",attempts.len()+1),"experiment":id,"task":t.id,
            "related":[id,t.id],"plan":plan,"previous":previous,"code":opts["code"],"code_commit":commit.trim(),
            "input":opts["input"],"resource":resource});
        t.event("experiment", attempt.clone());
        Ok(attempt)
    }
}
