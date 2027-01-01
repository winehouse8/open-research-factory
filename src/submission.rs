//! 실행기는 판본과 참조를 확인하고, 원문이 판단을 뒷받침하는지는 검토자가 판단한다.
use crate::{
    control::Settings,
    store::{self, Records},
    task::Task,
};
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::{collections::BTreeSet, path::Path};

fn require(v: &Value, keys: &str) -> Result<()> {
    for k in keys.split_whitespace() {
        ensure!(
            v[k].as_str().is_some_and(|s| !s.trim().is_empty()),
            "보고에 {k} 필요"
        );
    }
    Ok(())
}

pub fn latest(task: &Task) -> Option<&Value> {
    task.history
        .iter()
        .rev()
        .find(|e| {
            e["event"] == "report" && e["role"] == "researcher" && e["detail"]["commit"].is_string()
        })
        .map(|e| &e["detail"]["study"])
}

pub fn check_scope(path: &str) -> Result<()> {
    ensure!(
        path.starts_with("research/") && path.split('/').all(|p| !p.starts_with('.')),
        "연구 범위 밖 · {path}"
    );
    ensure!(
        path.ends_with(".md") || store::artifact_owner(path).is_some(),
        "허용되지 않은 경로 · {path} · 실험 코드는 code/에, 결과 CSV는 experiment.md 옆에 두세요"
    );
    Ok(())
}

pub fn check_paths(
    root: &Path,
    rev: &str,
    docs: &Records,
    paths: &[String],
    settings: &Settings,
) -> Result<()> {
    let denied = crate::selection::restricted(docs, settings);
    for path in paths {
        check_scope(path)?;
        if let Some(id) = store::artifact_owner(path) {
            if let Some(reason) = docs.problems.get(id) {
                bail!("{reason}")
            }
            ensure!(
                docs.contains_key(id),
                "{path} · {} 필요",
                store::path_for(id)?
            );
            if let Some(cause) = denied.get(id) {
                bail!("{path} · {id} 사용 제한 · {cause}")
            }
            if path.ends_with(".csv") {
                let record = &docs[id].path;
                ensure!(
                    paths.contains(record),
                    "{path} · 결과 변경 시 {record}도 새 판본으로 제출하세요"
                );
                let table = store::at(root, rev, path)
                    .with_context(|| format!("{path} · UTF-8 CSV 필요"))?;
                ensure!(!table.contains('\0'), "{path} · UTF-8 CSV 필요");
            }
        }
    }
    Ok(())
}

// 제출 즉시 고칠 수 있는 오류를 알리고 실제 병합 후보에도 같은 조건을 적용한다.
pub fn check_records(
    task: &Task,
    before: &Records,
    docs: &Records,
    paths: &[String],
    study: &Value,
) -> Result<()> {
    if task.citation().is_some() {
        let id = task.target.as_deref().context("확인할 결론 없음")?;
        ensure!(
            paths.contains(&store::path_for(id)?),
            "{id}에 제보 확인 결과와 판단 근거를 남기세요"
        );
    }
    if let Some(reason) = &docs.ranking_error {
        bail!("{reason}")
    }
    // 판본은 작업 사본의 커밋 횟수와 무관하다. 검토 전과 병합 직전에 같은 main 기준을 쓴다.
    for (id, r) in docs.iter().filter(|(_, r)| paths.contains(&r.path)) {
        let n = r.meta["x-rf-rev"].as_u64().unwrap();
        if let Some(previous) = before.get(id) {
            let prior = previous.meta["x-rf-rev"].as_u64().unwrap();
            ensure!(n > prior, "{id} · x-rf-rev를 main의 {prior}보다 높이세요");
        } else {
            ensure!(task.owns(id), "{id} 과제 ID와 일련번호 필요");
            ensure!(
                n == 1,
                "{id} · main에 없는 새 기록은 보완해도 x-rf-rev가 1입니다. 인용은 1판에 맞추고 초안 간 정정은 제외하세요"
            );
        }
    }
    for (id, reason) in &docs.problems {
        ensure!(
            before.problems.get(id) == Some(reason)
                && !paths.iter().any(|p| store::key_from_path(p) == id)
                && task.target.as_ref() != Some(id),
            "{reason}"
        );
    }
    // 파싱하지 못한 기존 문서도 경로로 보존한다.
    for path in paths {
        let id = store::key_from_path(path);
        if store::path_for(id).as_ref().ok() == Some(path) {
            ensure!(docs.contains_key(id), "기존 기록 삭제 금지 · {path}");
        }
    }
    // 신규 삽입으로 기존 등수만 밀리는 경우와 기존 순서가 달라지는 경우를 구분한다.
    for (old, new) in before.order.iter().zip(&docs.order) {
        let prior: BTreeSet<_> = old.iter().collect();
        let current: BTreeSet<_> = new.iter().collect();
        let previous = old.iter().filter(|k| current.contains(*k));
        let proposed = new.iter().filter(|k| prior.contains(*k));
        if !previous.clone().eq(proposed.clone()) {
            require(study, "rank_reason")?;
            // 재평가한 가설을 빼면 나머지끼리의 순서는 보존되어야 한다.
            let untouched = |id: &&String| study["pairs"][*id].is_null();
            ensure!(
                previous.filter(untouched).eq(proposed.filter(untouched)),
                "순서를 바꾼 기존 가설의 pairs에 Importance와 Novelty 비교 근거가 필요합니다"
            );
        }
    }
    Ok(())
}

fn no_peers() -> Value {
    json!({"importance":"비교 상대 없음","novelty":"비교 상대 없음"})
}

// 과제가 직접 연구한 가설은 문헌·실험만 제출해도 다시 비교한다.
// 발굴 중 갱신한 기존 가설과 새 가설에도 같은 비교 형식을 쓴다.
pub fn check_ranks(
    task: &Task,
    settings: &Settings,
    before: &Records,
    docs: &Records,
    files: &[String],
    study: &Value,
) -> Result<Option<String>> {
    let mut ids: BTreeSet<_> = task.focus.iter().collect();
    ids.extend(
        docs.iter().filter_map(|(id, r)| {
            (r.kind() == "Hypothesis" && files.contains(&r.path)).then_some(id)
        }),
    );
    if let Some(pairs) = study["pairs"].as_object() {
        ids.extend(pairs.keys());
    }
    if ids.is_empty() {
        return Ok(None);
    }
    let blocked = crate::selection::restricted(docs, settings);
    let available = |id: &String| {
        docs.get(id).is_some_and(|r| r.kind() == "Hypothesis") && !blocked.contains_key(id)
    };
    let has_peers = docs.keys().filter(|id| available(id)).take(2).count() == 2;
    for id in &ids {
        ensure!(available(id), "비교 대상 제한 · {id}");
    }
    for id in ids {
        let log = &study["pairs"][id];
        if !has_peers {
            ensure!(
                log.is_null() || *log == no_peers(),
                "비교할 상대가 없습니다 · 해당 가설의 pairs를 생략하세요"
            );
            let r = &docs[id];
            ensure!(
                before
                    .get(id)
                    .map_or((1, 1), |old| (old.importance, old.novelty))
                    == (r.importance, r.novelty),
                "비교 상대가 없으면 기존 순위 유지, 새 가설은 두 목록 맨 앞에 삽입"
            );
            return Ok(Some(id.clone()));
        }
        compare(&blocked, docs, id, log)?;
    }
    Ok(None)
}

pub fn needs_rank_check(task: &Task) -> bool {
    latest(task)
        .and_then(|s| s["pairs"].as_object())
        .is_some_and(|p| p.values().any(|v| *v != no_peers()))
}

fn compare(
    blocked: &std::collections::BTreeMap<String, String>,
    docs: &Records,
    id: &str,
    log: &Value,
) -> Result<()> {
    for axis in ["importance", "novelty"] {
        let rank = |h: &str| -> Result<usize> {
            let r = docs.get(h).context("비교할 가설 없음")?;
            ensure!(
                r.kind() == "Hypothesis" && !blocked.contains_key(h),
                "비교 대상 제한"
            );
            Ok(if axis == "importance" {
                r.importance
            } else {
                r.novelty
            })
        };
        let pairs = log[axis]
            .as_array()
            .map(Vec::as_slice)
            .unwrap_or_else(|| std::slice::from_ref(&log[axis]));
        ensure!(!pairs.is_empty(), "pairs[{id}].{axis} 비교 필요");
        for entry in pairs {
            let (pair, why) = entry
                .as_str()
                .and_then(|s| s.split_once('|'))
                .with_context(|| format!("pairs[{id}].{axis}에 `상위ID > 하위ID | 이유` 필요"))?;
            let (a, b) = pair.split_once('>').context("상위 > 하위 필요")?;
            ensure!(
                !why.trim().is_empty()
                    && [a.trim(), b.trim()].contains(&id)
                    && rank(a.trim())? < rank(b.trim())?,
                "쌍대비교와 순위 순서 불일치"
            );
        }
    }
    Ok(())
}

fn discovery(d: &mut Value) -> Result<()> {
    require(d, "scope prior")?;
    if let Some(sources) = d["sources"].as_array_mut().filter(|a| !a.is_empty()) {
        for source in sources {
            require(source, "url limit")?;
            let url = source["url"].as_str().unwrap().trim();
            if url.starts_with("10.") && url.split_once('/').is_some_and(|(_, s)| !s.is_empty()) {
                source["url"] = json!(format!("https://doi.org/{url}"));
            } else {
                ensure!(
                    url.starts_with("https://") || url.starts_with("http://"),
                    "원문 URL 또는 DOI 필요"
                );
            }
        }
    } else {
        require(d, "date no_hits")?;
    }
    Ok(())
}

// 새 실행과 기존 데이터의 재분석을 구별한다. 이전 시도의 표를 새 결과로 덮지 않는다.
fn check_attempts(
    t: &Task,
    work: &Path,
    sha: &str,
    files: &[String],
    docs: &Records,
    study: &Value,
) -> Result<()> {
    let attempts = t.attempts();
    let mut latest = std::collections::BTreeMap::new();
    for a in &attempts {
        if a["submission"].is_null() {
            for commit in [&a["code_commit"], &a["result_commit"]]
                .into_iter()
                .filter_map(Value::as_str)
            {
                ensure!(
                    store::git(work, &["merge-base", "--is-ancestor", commit, sha]).is_ok(),
                    "시도 {}의 판본 {commit}을 제출 이력에 보존하세요",
                    a["id"]
                );
            }
        }
        if matches!(a["outcome"].as_str(), Some("관측" | "판별력 부족")) {
            latest.insert(a["experiment"].as_str().context("실험 ID 없음")?, a);
        }
    }
    let reason = |id: &str| {
        study["reanalysis"][id]
            .as_str()
            .is_some_and(|s| !s.trim().is_empty())
    };
    for (&id, a) in &latest {
        let linked = docs
            .get(id)
            .and_then(|r| r.meta["x-rf-results"].as_array())
            .is_some_and(|ids| ids.contains(&a["id"]));
        ensure!(
            linked || (!a["submission"].is_null() && reason(id)),
            "{id} · 실행 결과 {}를 experiment.md의 x-rf-results에 연결하세요",
            a["id"]
        );
    }
    // 다른 과제가 main에 넣은 표는 이번 과제의 측정이 아니다.
    for path in files {
        let Some(id) = store::artifact_owner(path).filter(|_| path.ends_with(".csv")) else {
            continue;
        };
        if reason(id) {
            continue;
        }
        let reference = if let Some(a) = latest.get(id).filter(|a| a["submission"].is_null()) {
            // 업데이트 전에 종료한 시도에는 결과 커밋이 없다.
            let Some(commit) = a["result_commit"].as_str() else {
                continue;
            };
            commit
        } else if let Some(prev) = &t.submitted {
            let doc = store::path_for(id)?;
            if store::git(work, &["ls-tree", prev, "--", &doc])?.is_empty() {
                continue;
            }
            prev
        } else {
            continue;
        };
        ensure!(
            store::git(
                work,
                &[
                    "diff",
                    "--name-only",
                    "--no-renames",
                    reference,
                    sha,
                    "--",
                    path
                ]
            )?
            .is_empty(),
            "{id} · {path}가 바뀌었습니다. 다시 실행할 때는 agent start와 finish로 새 시도를 기록하세요. 실행 없는 정정·재분석이면 study.reanalysis[{id}]에 원자료와 이유를 남기세요"
        );
    }
    Ok(())
}

pub fn inspect(
    t: &Task,
    settings: &Settings,
    root: &Path,
    work: &Path,
    sha: &str,
    study: &mut Value,
) -> Result<Vec<String>> {
    require(study, "method reason observation limit next")?;
    if t.action.starts_with("discover-") {
        discovery(&mut study["discovery"])?;
    }
    ensure!(
        store::git(work, &["merge-base", "--is-ancestor", &t.base, sha]).is_ok(),
        "이번 실행의 기준 커밋이 제출 이력에 없습니다 · 작업을 보존하고 git merge --no-edit refs/orf/base (기준 {}) 후 충돌을 해결해 다시 제출하세요",
        t.base
    );
    // 같은 실행 중 이미 합친 다른 과제의 문서를 이번 과제의 신규 기록으로 세지 않는다.
    let (base, tree) = crate::merge::submission_tree(root, work, &t.base, sha)?;
    let files = crate::merge::changed(work, &base, &tree)?;
    ensure!(
        !files.is_empty(),
        "연구 기록 변경 필요 · 새 발견이 없어도 조사 범위와 한계를 기록하세요"
    );
    for e in t.history.iter().filter(|e| e["event"] == "experiment") {
        let id = e["detail"]["experiment"].as_str().context("실험 ID 없음")?;
        ensure!(
            files.contains(&store::path_for(id)?),
            "실험 기록 필요 · {id}"
        );
    }
    let before = store::load(root, &base)?;
    let docs = store::submission(root, &base, work, &tree)?;
    check_paths(work, &tree, &docs, &files, settings)?;
    check_records(t, &before, &docs, &files, study)?;
    check_attempts(t, work, sha, &files, &docs, study)?;
    for (id, r) in docs
        .iter()
        .filter(|(_, r)| r.kind() == "Hypothesis" && files.contains(&r.path))
    {
        let old = before.get(id);
        let hold = r.meta["x-rf-hold"] == true;
        if hold != old.is_some_and(|v| v.meta["x-rf-hold"] == true) {
            require(study, "hold_reason")?;
            if hold {
                require(study, "resume")?;
            }
        }
    }
    if let Some(id) = check_ranks(t, settings, &before, &docs, &files, study)? {
        ensure!(
            study["pairs"].is_null() || study["pairs"].is_object(),
            "가설 ID별 비교 기록 필요"
        );
        study["pairs"][id] = no_peers();
    }
    Ok(record_ids(&files))
}

pub fn record_ids(files: &[String]) -> Vec<String> {
    files
        .iter()
        .filter_map(|path| {
            let id = store::key_from_path(path);
            store::path_for(id)
                .is_ok_and(|p| p == *path)
                .then(|| id.to_owned())
        })
        .collect()
}
