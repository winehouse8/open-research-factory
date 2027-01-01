//! 검토한 두 커밋으로 만든 병합 커밋을 고정한다. Git 전후에 서버가 꺼져도 같은 ID로 복구한다.
mod indexes;
use crate::{
    api::Lab,
    control::Settings,
    selection::restricted,
    store::{self, git, head},
    task::{Stage, Task, crash},
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::{
    io::Write,
    path::Path,
    process::{Command, Stdio},
};

pub fn diff(root: &Path, base: &str, commit: &str) -> Result<String> {
    ensure!(store::oid(commit) && store::oid(base), "비교 판본 오류");
    git(
        root,
        &[
            "-c",
            "core.quotePath=false",
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--binary",
            base,
            commit,
        ],
    )
}
pub fn changed(root: &Path, base: &str, commit: &str) -> Result<Vec<String>> {
    Ok(git(
        root,
        &["diff", "--name-only", "--no-renames", "-z", base, commit],
    )?
    .split_terminator('\0')
    .map(String::from)
    .collect())
}

fn check_submitted_paths(root: &Path, base: &str, sub: &str) -> Result<()> {
    let origin = git(root, &["merge-base", base, sub])?;
    for path in changed(root, origin.trim(), sub)? {
        crate::submission::check_scope(&path)?;
    }
    Ok(())
}

// 실행 시작 시점의 refs/orf/base와 작업 트리는 그대로 둔다. 충돌하면 같은 사본에서
// 이 커밋 ID로 병합할 수 있도록 main의 Git 객체만 가져온다.
pub fn submission_tree(
    root: &Path,
    work: &Path,
    start: &str,
    sub: &str,
) -> Result<(String, String)> {
    let base = head(root)?;
    if base == start {
        return Ok((base, sub.to_owned()));
    }
    store::fetch(root, work, &[&base])?;
    check_submitted_paths(work, &base, sub)?;
    let tree = indexes::merge_tree(work, &base, sub)?;
    Ok((base, tree))
}

impl Task {
    // 검토해야 할 실험은 작업 폴더가 아니라 병합 후보와 기준의 차이에서 얻는다.
    pub fn review_checks(&self, root: &Path) -> Result<std::collections::BTreeSet<String>> {
        let candidate = self.candidate.as_deref().context("병합 후보 필요")?;
        let mut ids = std::collections::BTreeSet::new();
        for path in changed(root, &self.base, candidate)? {
            if let Some(id) = store::artifact_owner(&path) {
                ids.insert(id.to_owned());
            } else if path.ends_with("/experiment.md") {
                let id = store::key_from_path(&path);
                if store::path_for(id).is_ok_and(|p| p == path) {
                    ids.insert(id.to_owned());
                }
            }
        }
        if let Some(citation) = self.citation() {
            ids.insert(citation.to_owned());
        }
        Ok(ids)
    }

    pub fn prepare(
        &mut self,
        root: &Path,
        base: &str,
        records: &store::Records,
    ) -> Result<(String, bool)> {
        let sub = self.submitted.as_deref().context("제출본 없음")?;
        let tree = indexes::merge_tree(root, base, sub)?;
        let merge = git(
            root,
            &[
                "commit-tree",
                &tree,
                "-p",
                base,
                "-p",
                sub,
                "-m",
                &format!("{} · 검토된 연구 반영", self.id),
            ],
        )?;
        let merge = merge.trim();
        let change = diff(root, base, merge)?;
        let order = store::ranking(&store::at(root, merge, "research/ranking.md")?)?;
        self.candidate = Some(merge.to_owned());
        Ok((change, order != records.order))
    }
    fn check(&self, root: &Path, candidate: &str, settings: &Settings) -> Result<()> {
        let sub = self.submitted.as_deref().context("제출본 누락")?;
        let base = &self.base;
        ensure!(
            git(root, &["show", "-s", "--format=%P", candidate])?.trim() == format!("{base} {sub}"),
            "검토 쌍과 병합 대상 불일치"
        );
        let paths = changed(root, base, candidate)?;
        ensure!(!paths.is_empty(), "기록 변경 없음");
        check_submitted_paths(root, base, sub)?;
        let old = store::load(root, base)?;
        let docs = store::load(root, candidate)?;
        crate::submission::check_paths(root, candidate, &docs, &paths, settings)?;
        let study = crate::submission::latest(self).context("연구 보고 필요")?;
        crate::submission::check_records(self, &old, &docs, &paths, study)?;
        let denied = restricted(&docs, settings);
        if self.action == "verify" {
            for id in self.history[0]["detail"]["records"]
                .as_array()
                .into_iter()
                .flatten()
                .filter_map(|v| v.as_str())
            {
                ensure!(
                    docs.provenance
                        .get(id)
                        .is_some_and(|tr| tr.changes.is_empty()),
                    "재검토 필요 · {id}의 철회된 근거가 아직 판정에 쓰임"
                );
            }
        }
        for (id, r) in docs.iter().filter(|(_, r)| paths.contains(&r.path)) {
            ensure!(!denied.contains_key(id), "사용 제한 기록 · {id}");
            ensure!(docs.provenance[id].changes.is_empty(), "철회된 근거 · {id}");
            for u in r.meta["x-rf-uses"].as_array().into_iter().flatten() {
                let (other, _, _) = store::reference(u["ref"].as_str().context("인용 오류")?)?;
                if settings.inactive.contains(other) {
                    ensure!(
                        u["role"] == "발상"
                            && old
                                .get(id)
                                .and_then(|v| v.meta["x-rf-uses"].as_array())
                                .is_some_and(|a| a.contains(u)),
                        "사용 제한 기록 · {other}"
                    );
                }
            }
            if r.kind() == "Hypothesis" {
                for q in r.questions() {
                    ensure!(
                        !settings.inactive.contains(q)
                            || old.get(id).is_some_and(|r| r.questions().any(|v| v == q)),
                        "비활성 질문에 새 연결 · {q}"
                    );
                }
                if !old.contains_key(id) {
                    crate::submission::compare(settings, &docs, id, &study["pairs"][id])?;
                }
            }
            for u in r.meta["x-rf-uses"].as_array().into_iter().flatten() {
                let source = u["ref"].as_str().context("인용 오류")?;
                let (name, ver, result) = store::reference(source)?;
                for change in docs[name].meta["x-rf-changes"]
                    .as_array()
                    .into_iter()
                    .flatten()
                {
                    let (_, v, key) =
                        store::reference(change["ref"].as_str().context("변경 판본 오류")?)?;
                    ensure!(
                        v != ver || key.is_some() && key != result,
                        "철회 또는 정정된 결과 · {source}"
                    );
                }
            }
        }
        Ok(())
    }
    fn publish(&self, root: &Path, merge: &str) -> Result<()> {
        // 제출 참조 검증과 main 변경은 동일한 Git 참조 트랜잭션 안에서 실행한다.
        let mut git = Command::new("git")
            .args(["-c", "core.hooksPath=/dev/null", "update-ref", "--stdin"])
            .current_dir(root)
            .stdin(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()?;
        write!(
            git.stdin.take().unwrap(),
            "verify {} {}\nupdate refs/heads/main {} {}\n",
            self.latest_ref(),
            self.submitted.as_deref().context("제출본 없음")?,
            merge,
            self.base
        )?;
        ensure!(
            git.wait()?.success(),
            "기준 또는 등록본 변경 · 두 판본을 다시 대조합니다"
        );
        Ok(())
    }
    fn finish_merge(&mut self, root: &Path, settings: &Settings) -> Result<()> {
        let approved = self.candidate.clone().context("검토 커밋 누락")?;
        let current = head(root)?;
        let integrated = git(root, &["merge-base", "--is-ancestor", &approved, &current]).is_ok();
        let on_main =
            git(root, &["symbolic-ref", "-q", "HEAD"]).is_ok_and(|s| s.trim() == "refs/heads/main");
        if !integrated {
            if self.resolve(root) != self.submitted {
                self.candidate = None;
                self.stage = Stage::Review;
                self.problem = Some("등록본 불일치 · 검토한 제출본 복원 후 재검토".into());
                self.event("invalidated", json!({"reason":self.problem}));
                return Ok(());
            }
            if current != self.base {
                self.candidate = None;
                self.stage = Stage::Review;
                return Ok(());
            }
            if let Some(id) = &self.target
                && let Some(cause) =
                    crate::selection::targets(store::load(root, &current)?.as_ref(), settings)
                        .get(id)
            {
                self.problem = Some(format!("대상 제한 · {cause} 확인 후 재개"));
                return Ok(());
            }
            if let Err(e) = self.check(root, &approved, settings) {
                self.candidate = None;
                self.problem = Some(format!("통합 검사 실패 · {e}"));
                self.stage = Stage::Revise;
                return Ok(());
            }
            ensure!(
                git(root, &["status", "--porcelain", "--untracked-files=all"])?.is_empty(),
                "미커밋 변경을 정리한 뒤 재개"
            );
            ensure!(
                on_main
                    || !git(root, &["worktree", "list", "--porcelain"])?
                        .lines()
                        .any(|s| s == "branch refs/heads/main"),
                "다른 작업 폴더의 main을 닫은 뒤 재개"
            );
            crash("before_merge");
            self.publish(root, &approved)?;
            crash("after_ref");
        }
        let latest = head(root)?;
        ensure!(
            git(root, &["merge-base", "--is-ancestor", &approved, &latest]).is_ok(),
            "반영 확인 실패 · 승인한 커밋을 대조합니다"
        );
        if on_main && latest == approved {
            let tree = git(root, &["rev-parse", &format!("{approved}^{{tree}}")])?;
            let index = git(root, &["write-tree"])?;
            if index != tree {
                ensure!(
                    index == git(root, &["rev-parse", &format!("{}^{{tree}}", self.base)])?
                        && git(root, &["diff", "--quiet"]).is_ok(),
                    "인덱스 또는 파일 변경 보존 · 확인 후 재개"
                );
                git(root, &["read-tree", "-u", "-m", &self.base, &approved])?;
            }
            ensure!(
                git(root, &["status", "--porcelain", "--untracked-files=all"])?.is_empty(),
                "작업 폴더 변경 보존 · 확인 후 재개"
            );
        }
        crash("after_merge");
        self.stage = Stage::Done;
        self.problem = None;
        self.event(
            "merged",
            json!({"base":self.base,"submitted":self.submitted,"commit":approved}),
        );
        Ok(())
    }
}
impl Lab {
    pub fn integrate(&mut self, root: &Path) {
        if let Some(t) = self
            .tasks
            .iter_mut()
            .find(|t| t.stage == Stage::Approved && !t.target_blocked())
            && let Err(e) = t.finish_merge(root, &self.settings)
        {
            let message = e.to_string();
            if t.problem.as_deref() != Some(&message) {
                t.event("merge_blocked", json!({"reason":message}));
                t.problem = Some(message);
            }
        }
    }
}
