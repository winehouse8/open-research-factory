//! 등록 전에 판본에서 확인할 수 있는 사실을 대조한다. 과학적 판단은 검토자에게 남긴다.
use crate::{
    api::Lab,
    control::Settings,
    control::options,
    store::{self, Records},
    task::Task,
};
use anyhow::{Context, Result, ensure};
use serde_json::Value;
use std::path::Path;

fn field<'a>(v: &'a Value, key: &str) -> Result<&'a str> {
    v[key]
        .as_str()
        .filter(|s| !s.trim().is_empty())
        .with_context(|| format!("보고에 {key} 필요"))
}
fn require(v: &Value, keys: &str) -> Result<()> {
    for k in keys.split_whitespace() {
        field(v, k)?;
    }
    Ok(())
}
fn same(a: &Value, b: &Value) -> bool {
    ["condition", "control", "prediction", "against"]
        .iter()
        .all(|k| a[k] == b[k])
}
pub fn pair(settings: &Settings, docs: &Records, id: &str, axis: &str, s: &str) -> Result<()> {
    let blocked = crate::selection::restricted(docs, settings);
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
    if !docs
        .iter()
        .any(|(k, r)| r.kind() == "Hypothesis" && k != id && !blocked.contains_key(k))
    {
        ensure!(
            s == "비교 상대 없음" && rank(id)? == 1,
            "비교 상대가 없으면 두 목록 맨 앞에 삽입"
        );
    } else {
        let (parts, why) = s.split_once('|').context("비교 쌍과 이유 필요")?;
        let (a, b) = parts.split_once('>').context("상위 > 하위 필요")?;
        ensure!(
            !why.trim().is_empty()
                && [a.trim(), b.trim()].contains(&id)
                && rank(a.trim())? < rank(b.trim())?,
            "쌍대비교와 순위 순서 불일치"
        );
    }
    Ok(())
}
fn literature(meta: &Value, v: &Value) -> Result<()> {
    let results = meta["x-rf-results"].as_array().context("문헌 결과 필요")?;
    if results.is_empty() {
        return require(v, "searched date");
    }
    let entries = v.as_array().context("결과별 조사 내역 필요")?;
    for id in results {
        let item = entries
            .iter()
            .find(|r| r["ref"] == *id)
            .context("결과 ID별 근거 누락")?;
        require(item, "edition position scope limits claim")?;
        ensure!(
            item["scope"] == "전문" || item["detail"] != true,
            "요약만 확인한 세부 내용"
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

pub fn inspect(
    lab: &Lab,
    idx: usize,
    root: &Path,
    work: &Path,
    sha: &str,
    rest: &[String],
) -> Result<()> {
    ensure!(store::oid(sha), "커밋 ID 필요");
    let tail: Vec<_> = rest.iter().map(String::as_str).collect();
    let opt = options(&tail, &["text", "study"])?;
    let study: Value = opt
        .get("study")
        .map(|s| serde_json::from_str(s))
        .transpose()?
        .unwrap_or_default();
    require(
        &study,
        "method reason cost evidence counter observation limit next",
    )?;
    let t = &lab.tasks[idx];
    if t.action.starts_with("discover-") {
        let d = &study["discovery"];
        require(d, "scope prior")?;
        if let Some(sources) = d["sources"].as_array().filter(|a| !a.is_empty()) {
            for source in sources {
                require(source, "url limit")?;
                let url = field(source, "url")?;
                ensure!(
                    url.starts_with("https://") || url.starts_with("http://"),
                    "원문 주소 필요"
                );
            }
        } else {
            require(d, "date no_hits")?;
        }
    }
    let files = store::git(
        work,
        &["diff", "--name-only", "-z", "--no-renames", &t.base, sha],
    )?;
    let changed: Vec<_> = files
        .split_terminator('\0')
        .filter_map(|p| {
            let k = store::key_from_path(p);
            store::path_for(k).is_ok_and(|path| path == p).then_some(k)
        })
        .collect();
    for event in t.history.iter().filter(|e| e["event"] == "experiment") {
        let experiment = event["detail"]["experiment"]
            .as_str()
            .context("실험 ID 없음")?;
        ensure!(
            changed.contains(&experiment),
            "실험 기록 필요 · {experiment}"
        );
    }
    if changed.is_empty() {
        return Ok(());
    }
    let before = store::load(root, &t.base)?;
    let docs = store::load(work, sha)?;
    for id in changed {
        let Some(r) = docs.get(id) else { continue };
        let old = before.get(id);
        if r.kind() == "Hypothesis" {
            if let Some(old) = old {
                if old.meta["x-rf-evidence"] != r.meta["x-rf-evidence"] {
                    require(&study, "evidence counter limit observation")?;
                }
                if old.meta["x-rf-hold"] != r.meta["x-rf-hold"] {
                    require(&study, "evidence counter hold_reason resume")?;
                    ensure!(
                        study["hold_basis"] == "research",
                        "일시적 장애와 연구 보류 구분 필요"
                    );
                }
                // 등록한 조건과 예측은 유지한다. 이후 근거와 판정만 추가할 수 있다.
                for record in lab.tasks.iter().filter(|v| v.done()).filter_map(latest) {
                    let h = &record["hypotheses"][id];
                    if h.is_object() {
                        ensure!(
                            ["condition", "control", "prediction", "against"]
                                .iter()
                                .all(|k| h[k].as_str().is_some_and(|s| r.text.contains(s))),
                            "기존 명제 변경은 새 ID 필요"
                        );
                    }
                }
                continue;
            }
            ensure!(
                docs.ranking_error.is_none() && r.importance > 0 && r.novelty > 0,
                "두 순위표에 정확히 한 번 필요"
            );
            let h = &study["hypotheses"][id];
            require(h, "condition control prediction against alternative origin")?;
            for field in [
                "condition",
                "control",
                "prediction",
                "against",
                "alternative",
                "origin",
            ] {
                ensure!(
                    r.text.contains(h[field].as_str().unwrap()),
                    "가설 원문에 {field} 필요"
                )
            }
            if let Some(map) = study["hypotheses"].as_object() {
                ensure!(
                    !map.iter().any(|(key, value)| key != id && same(value, h)),
                    "한 제출본 내 동일 명제"
                );
            }
            for (i, other) in lab.tasks.iter().enumerate().filter(|(i, _)| *i != idx) {
                if let Some(map) = latest(other).and_then(|s| s["hypotheses"].as_object()) {
                    for (other_id, o) in map {
                        ensure!(
                            !same(h, o),
                            "동일 명제의 후속 연구로 연결 · {other_id} ({i})"
                        )
                    }
                }
            }
            for (k, old) in before.iter().filter(|(_, r)| r.kind() == "Hypothesis") {
                ensure!(
                    !["condition", "control", "prediction", "against"]
                        .iter()
                        .all(|f| old.text.lines().any(|l| l.trim() == h[f])),
                    "이미 있는 명제 · {k}"
                );
            }
            for axis in ["importance", "novelty"] {
                pair(
                    &lab.settings,
                    &docs,
                    id,
                    axis,
                    field(&study["pairs"][id], axis)?,
                )?;
            }
        } else if r.kind() == "Question" && old.is_none() {
            let q = &study["questions"][id];
            require(q, "problem scope decision gap")?;
            ensure!(q["independent"] == true, "기존 질문의 후속 과제로 연결");
        } else if r.kind() == "Literature" {
            literature(&r.meta, &study["literature"][id])?;
        }
    }
    Ok(())
}
