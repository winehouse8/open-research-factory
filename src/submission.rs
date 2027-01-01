//! 실행기는 판본과 참조를 확인하고, 원문이 판단을 뒷받침하는지는 검토자가 판단한다.
use crate::{
    control::Settings,
    store::{self, Records},
    task::Task,
};
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::path::Path;

fn require(v: &Value, keys: &str) -> Result<()> {
    for k in keys.split_whitespace() {
        ensure!(
            v[k].as_str().is_some_and(|s| !s.trim().is_empty()),
            "보고에 {k} 필요"
        );
    }
    Ok(())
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
) -> Result<()> {
    if task.citation().is_some() {
        let id = task.target.as_deref().context("확인할 결론 없음")?;
        ensure!(
            paths.contains(&store::path_for(id)?),
            "{id}에 제보 확인 결과와 판단 근거를 남기세요"
        );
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
        require(d, "implementation")?;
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
    check_records(t, &before, &docs, &files)?;
    // 같은 과제에서 새로 제안한 질문·가설도 최초 발굴과 같은 근거를 남긴다.
    let new_idea = files.iter().any(|path| {
        let id = store::key_from_path(path);
        !before.contains_key(id)
            && docs
                .get(id)
                .is_some_and(|r| r.path == *path && matches!(r.kind(), "Question" | "Hypothesis"))
    });
    if t.action.starts_with("discover-") || new_idea || study.get("discovery").is_some() {
        discovery(&mut study["discovery"]).map_err(|e| anyhow::anyhow!(
            "선행연구 대조 · study.discovery에 scope, prior, sources(원문 url, 확인 범위 limit)와 implementation(구현 대조 결과 또는 생략 이유)을 기록하세요. 검색 결과가 없으면 date, no_hits를 남기세요 · {e}"
        ))?;
    }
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
