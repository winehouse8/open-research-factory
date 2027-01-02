//! 한 서버가 실행을 시작하고 해당 실행이 끝날 때까지 권한과 사본을 점유한다.
use crate::{
    api::{Lab, RESEARCHER, REVIEWER},
    store::{self, git},
    task::{Stage, WORKSPACE_BLOCKED},
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::{
    collections::HashSet,
    env, fs,
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
};

struct Session {
    name: String,
    idx: Option<usize>,
    run: u64,
    token: String,
    child: Child,
    context: Value,
    diagnostic: Option<std::sync::mpsc::Receiver<String>>,
}
struct SessionInfo {
    idx: Option<usize>,
    run: u64,
    author: bool,
    context: Value,
}
enum Worker {
    Codex,
    Program(PathBuf),
}
pub struct Runtime {
    pub state: PathBuf,
    pub url: String,
    sessions: Vec<Session>,
    retained: HashSet<PathBuf>,
    worker: Option<Worker>,
}
impl Runtime {
    pub fn new(state: &Path) -> Result<Self> {
        let worker = match env::var_os("ORF_WORKER") {
            Some(p) if p == "codex" => Some(Worker::Codex),
            Some(p) => Some(Worker::Program(fs::canonicalize(p)?)),
            None => None,
        };
        Ok(Self {
            state: state.canonicalize()?,
            url: String::new(),
            sessions: vec![],
            retained: HashSet::new(),
            worker,
        })
    }
    pub fn workspace(&self, name: &str) -> PathBuf {
        self.state.join("copies").join(name)
    }
    pub fn uses_codex(&self) -> bool {
        matches!(self.worker, Some(Worker::Codex))
    }
    pub fn automatic(&self) -> bool {
        self.worker.is_some() && !(cfg!(debug_assertions) && env::var_os("ORF_DRIVER").is_some())
    }
    pub fn access(
        &mut self,
        name: &str,
        token: &str,
        lab: &mut Lab,
        root: &Path,
        args: &[String],
    ) -> Result<Value> {
        let work = self.workspace(name);
        let session = self
            .sessions
            .iter_mut()
            .find(|s| s.token == token && s.name == name)
            .context("인증 실패")?;
        let Some(idx) = session.idx else {
            return lab.direct(root, name, &mut session.context, args);
        };
        lab.agent(
            (idx, session.run),
            &session.context,
            args,
            root,
            name,
            &work,
        )
    }
    pub fn reap(&mut self, name: &str, lab: &mut Lab, root: &Path) -> Result<()> {
        let mut i = 0;
        while i < self.sessions.len() {
            let s = &mut self.sessions[i];
            if s.name == name
                && let Some(status) = s.child.try_wait()?
            {
                let s = self.sessions.swap_remove(i);
                let Some(idx) = s.idx else {
                    let basis = &s.context["basis"];
                    let accepted = lab
                        .tasks
                        .iter()
                        .filter(|t| t.choice["round"] == s.run)
                        .count();
                    let remaining = lab.remaining_slots(basis, accepted);
                    if lab.notice.is_none()
                        && remaining > 0
                        && lab.decision_current(basis, &store::head(root)?)?
                    {
                        let step = if s.context["assignment_only"] == true {
                            "배정 요청이 확정되지 않음"
                        } else if s.context["pending_strategy"].is_string() {
                            "전략 초안만 접수됨"
                        } else {
                            "다음 전략 초안이나 보류 요청이 접수되지 않음"
                        };
                        let mut error = format!(
                            "Director가 {accepted}건을 확정하고 {remaining}자리를 남김 · {step}"
                        );
                        if let Some(detail) = s
                            .diagnostic
                            .and_then(|rx| {
                                rx.recv_timeout(std::time::Duration::from_millis(100)).ok()
                            })
                            .or_else(|| (!status.success()).then(|| status.to_string()))
                        {
                            error.push_str(&format!(" · {detail}"));
                        }
                        lab.rejected
                            .push(json!({"round":s.run,"reason":error,"interrupted":true,"accepted":accepted}));
                        if accepted == 0
                            && lab.rejected.iter().any(|v| {
                                v["interrupted"] == true
                                    && v["resolved"] != true
                                    && v["accepted"] == 0
                                    && v["round"] == s.run - 1
                            })
                        {
                            lab.defer(
                                &store::head(root)?,
                                &error,
                                "역할 연결을 점검한 뒤 재개하거나 새 단서를 제공하세요",
                            );
                        }
                    }
                    continue;
                };
                let task = &mut lab.tasks[idx];
                if task.run == Some(s.run) {
                    let repeated = task
                        .history
                        .iter()
                        .rev()
                        .take_while(|e| e["event"] != "report" && e["event"] != "reply")
                        .any(|e| e["event"] == "interrupted");
                    let cause = s
                        .diagnostic
                        .and_then(|rx| rx.recv_timeout(std::time::Duration::from_millis(100)).ok());
                    let reason = format!(
                        "{} · {status}",
                        cause.as_deref().unwrap_or("최종 보고 전 중단")
                    );
                    task.interrupt(&reason);
                    if repeated {
                        task.problem = Some("답변 대기 · 응답 후 재개".into());
                        let id = format!("R-{}", lab.requests.len() + 1);
                        let r = crate::task::Request {
                            id: id.clone(),
                            task: Some(task.id.clone()),
                            commit: None,
                            paper: None,
                            text: "역할 실행 환경을 점검해 주세요".into(),
                            reason: format!("{} 연속 종료 · {reason}", task.role),
                            resume: "실행 환경 점검 후 답변".into(),
                            answer: None,
                            reply_order: None,
                            related: vec![task.id.clone()],
                        };
                        task.event("request", json!(r));
                        lab.requests.insert(id, r);
                    }
                }
            } else {
                i += 1
            }
        }
        for (idx, t) in lab.tasks.iter_mut().enumerate() {
            if t.run.is_some()
                && !self
                    .sessions
                    .iter()
                    .any(|s| s.name == name && s.idx == Some(idx))
                && self.guard(name, &t.id)?.is_some()
            {
                t.interrupt("서버 재시작 후 이전 실행 종료 확인");
            }
        }
        Ok(())
    }
    // 프로세스가 살아 있으면 서버 재시작 뒤에도 같은 작업 사본을 다시 열지 않는다.
    fn guard(&self, name: &str, id: &str) -> Result<Option<fs::File>> {
        let f = fs::OpenOptions::new()
            .create(true)
            .truncate(false)
            .read(true)
            .write(true)
            .open(self.state.join(format!("{name}-{id}.lock")))?;
        match fs2::FileExt::try_lock_exclusive(&f) {
            Ok(_) => Ok(Some(f)),
            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => Ok(None),
            Err(e) => Err(e.into()),
        }
    }
    fn ready(&self, lab: &Lab) -> bool {
        lab.settings.mode == "running"
            && (!self.uses_codex() || lab.settings.provider == "codex")
            && (lab.settings.provider != "codex" || crate::provider::codex_home().is_ok())
    }
    fn resume(&mut self, name: &str, lab: &mut Lab, root: &Path) -> Result<Option<String>> {
        if !self.ready(lab) {
            return Ok(None);
        }
        if self.worker.is_some() {
            lab.refresh_targets(store::load(root, &store::head(root)?)?.as_ref());
            // 실행 가능한지 확인하는 순서만 바꾼다. 과제와 세션의 인덱스는 그대로 둔다.
            let mut assigned: Vec<_> = (0..lab.tasks.len())
                .filter(|&i| lab.tasks[i].stage == Stage::Assigned)
                .collect();
            let review = |i: usize| lab.tasks[i].role == REVIEWER;
            let mut queue: Vec<_> = assigned.iter().copied().filter(|&i| review(i)).collect();
            if queue.len() > 1 && lab.usage(REVIEWER) == 0 {
                queue.sort_by_cached_key(|&i| lab.tasks[i].review_order());
                for (slot, i) in assigned.iter_mut().filter(|i| review(**i)).zip(queue) {
                    *slot = i;
                }
            }
            for idx in assigned {
                let t = &lab.tasks[idx];
                if lab.waiting_for_target(idx)
                    || (t.problem.is_some() && t.problem.as_deref() != Some(WORKSPACE_BLOCKED))
                    || self
                        .sessions
                        .iter()
                        .any(|s| s.name == name && s.idx == Some(idx))
                {
                    continue;
                }
                if t.role == REVIEWER {
                    if lab.usage(REVIEWER) > 0
                        || lab
                            .tasks
                            .iter()
                            .any(|t| t.stage == Stage::Approved && !t.target_blocked())
                    {
                        continue;
                    }
                } else if lab.usage(RESEARCHER) >= lab.settings.researchers {
                    continue;
                }
                if self.launch(name, root, lab, idx)? {
                    return Ok(Some(lab.tasks[idx].id.clone()));
                }
            }
        }
        Ok(None)
    }
    pub fn director_active(&self, name: &str) -> bool {
        self.sessions
            .iter()
            .any(|s| s.name == name && s.idx.is_none())
    }
    pub fn schedule(&mut self, name: &str, lab: &mut Lab, root: &Path) -> Result<Option<String>> {
        let task = self.resume(name, lab, root)?;
        if task.is_some()
            || self.worker.is_none()
            || lab.vacancies() == 0
            || !self.ready(lab)
            || self.director_active(name)
        {
            return Ok(task);
        }
        let rev = store::head(root)?;
        if lab.waiting(&rev)? {
            return Ok(None);
        }
        let Some(lock) = self.guard(name, "director")? else {
            return Ok(None);
        };
        let work = self.workspace(name).join("director");
        fs::create_dir_all(&work)?;
        ensure!(work.canonicalize()? == work, "Director 작업 경로 오류");
        let mut summary = lab.director_context(root, &rev)?;
        summary["role_model"] = lab.settings.role_model(crate::api::DIRECTOR);
        lab.rounds += 1;
        let mut basis = lab.basis(&rev);
        basis["role_model"] = summary["role_model"].clone();
        let context = json!({"summary":summary,"basis":basis});
        self.spawn(
            name,
            root,
            &work,
            lock,
            SessionInfo {
                idx: None,
                run: lab.rounds,
                author: false,
                context,
            },
        )?;
        Ok(None)
    }
    pub fn pulse(
        &mut self,
        name: &str,
        lab: &mut Lab,
        root: &Path,
        args: &[String],
    ) -> Result<Value> {
        ensure!(
            (2..=4).contains(&args.len()) && args[0] == "pulse",
            "실행기 신호만 허용"
        );
        let k = &args[1];
        if let Some(v) = lab.receipts.get(k) {
            return Ok(v.clone());
        }
        // 수동 시나리오의 역할 입력도 운영과 같은 확정·점유 검사를 거친다.
        let mut hit = self.resume(name, lab, root)?;
        if hit.is_none()
            && self.ready(lab)
            && lab.vacancies() > 0
            && let Some(action) = args.get(2)
        {
            let rev = store::head(root)?;
            store::research_goal(root, &rev)?;
            let target = args.get(3).cloned();
            if lab
                .plan(store::load(root, &rev)?.as_ref(), &rev)
                .choices
                .iter()
                .any(|c| c.action == action && c.target == target)
            {
                lab.rounds += 1;
                hit = Some(lab.accept(
                    root, &rev, &lab.basis(&rev), action, target,
                    json!({"strategy":"합성 표본의 대조 조건을 확인한다","question":"합성 실험의 결과","reason":"대조 조건 조사","observation":"가정과 다른 결과"}),
                )?.0);
            }
        }
        let result = json!({"task":hit});
        lab.receipts.insert(k.clone(), result.clone());
        Ok(result)
    }
    // 빈 작업 폴더만 초기화한다. 이미 있는 파일이나 다른 프로세스의 잠금은 건드리지 않는다.
    fn prepare_copy(root: &Path, work: &Path, rev: &str, candidate: Option<&str>) -> Result<()> {
        if !work.try_exists()? {
            // 초기화가 끝난 작업 사본만 다음 실행에 넘긴다.
            let temp = work.with_extension(format!("init-{:016x}", rand::random::<u64>()));
            fs::create_dir(&temp)?;
            let setup = (|| {
                git(&temp, &["init", "-q", "-b", "work"])?;
                Self::fetch_refs(root, &temp, rev, candidate)?;
                git(&temp, &["reset", "--hard", rev])?;
                fs::rename(&temp, work)?;
                Ok(())
            })();
            if setup.is_err() {
                let _ = fs::remove_dir_all(&temp);
            }
            return setup;
        }
        ensure!(
            !work.is_symlink() && work.canonicalize()? == work,
            "작업 사본 경로 오류"
        );
        ensure!(work.join(".git").is_dir(), "작업 저장소 없음");
        git(work, &["rev-parse", "--verify", "HEAD^{commit}"])?;
        Self::fetch_refs(root, work, rev, candidate)
    }
    fn fetch_refs(root: &Path, work: &Path, rev: &str, candidate: Option<&str>) -> Result<()> {
        // 기준과 실제 병합 후보는 같은 Git 연산으로 가져온다. 작업 트리는 유지한다.
        let base = format!("+{rev}:refs/orf/base");
        if let Some(sha) = candidate {
            store::fetch(root, work, &[&base, &format!("+{sha}:refs/orf/candidate")])
        } else {
            store::fetch(root, work, &[&base])
        }
    }
    fn launch(&mut self, name: &str, root: &Path, lab: &mut Lab, idx: usize) -> Result<bool> {
        let rev = store::head(root)?;
        let research_goal = store::research_goal(root, &rev)?;
        let records = store::load(root, &rev)?;
        let t = &mut lab.tasks[idx];
        let author = t.role == RESEARCHER;
        if let Some(target) = &t.target
            && (!records.contains_key(target)
                || crate::selection::targets(&records, &lab.settings).contains_key(target))
        {
            return Ok(false);
        }
        let Some(lock) = self.guard(name, &t.id)? else {
            return Ok(false);
        };
        let dir = self.workspace(name);
        fs::create_dir_all(&dir)?;
        ensure!(dir.canonicalize()? == dir, "과제 작업 경로 오류");
        let work = dir.join(&t.id);
        if !author && (t.submitted.is_none() || t.resolve(root) != t.submitted) {
            t.problem = Some("등록본 불일치 · 지정 판본 복원 후 재개".into());
            t.stage = Stage::Review;
            return Ok(true);
        }
        let diff = if !author {
            match t.prepare(root, &rev) {
                Ok(diff) => Some(diff),
                Err(e) => {
                    t.handoff(RESEARCHER, &e.to_string());
                    return Ok(true);
                }
            }
        } else {
            None
        };
        let candidate = if author { None } else { t.candidate.as_deref() };
        if Self::prepare_copy(root, &work, &rev, candidate).is_err() {
            t.candidate = None;
            if t.problem.is_none() {
                t.problem = Some(WORKSPACE_BLOCKED.into());
                t.event("blocked", json!({"reason":WORKSPACE_BLOCKED}));
            }
            return Ok(false);
        }
        if t.problem.take().is_some() {
            t.event("resumed", json!({"reason":"작업 사본 사용 가능"}));
        }
        let mut proposals = vec![];
        for p in lab.proposals.values_mut() {
            if p.cancelled {
                continue;
            }
            // 첫 전달은 원문만 고정한다. 검토한 과제만 단서와 연결한다.
            if author {
                p.task.get_or_insert_with(|| t.id.clone());
            }
            if author
                || t.history
                    .iter()
                    .any(|e| e["event"] == "proposal" && e["detail"]["id"] == p.id)
            {
                proposals.push(p.view(false));
            }
        }
        lab.runs += 1;
        let run = lab.runs;
        t.run = Some(run);
        t.stage = Stage::Running;
        t.base = rev.clone();
        let profile = lab.settings.role_model(&t.role);
        t.event("started",json!({"role_model":profile,"commit":rev,"candidate":t.candidate,"settings":lab.settings.version,"proposal_count":proposals.len()}));
        let checks = if author {
            Default::default()
        } else {
            t.review_checks(root)?
        };
        let files = if let Some(candidate) = &t.candidate {
            crate::merge::changed(root, &rev, candidate)?
        } else {
            vec![]
        };
        let t = &lab.tasks[idx];
        let review_attempts = if let Some(candidate) = &t.candidate {
            lab.review_attempts(root, candidate, &checks, idx)?
        } else {
            vec![]
        };
        let mut context = json!({"role_model":profile,"files":files,"review_attempts":review_attempts,"review_checks":checks,"provider":lab.settings.provider,"research_goal":research_goal,"commit":rev,"diff":diff,"index":store::at(root,&rev,"index.md")?,
 "instructions":lab.settings.instructions(&t.role)?,"task":t.view(true),"scope":lab.settings.scope,
 "proposals":proposals,"history_command":format!("orf show {} --history",t.id)});
        if let Some(candidate) = &t.candidate {
            let refs = lab.other_attempts(root, candidate, &files);
            if !refs.is_empty() {
                context["other_attempts"] = json!(refs);
            }
        }
        if let Some(target) = &t.target {
            if let Some(summary) = lab.origin_discovery(&records, target) {
                context["origin_discovery"] = summary;
            }
            // 보완 보고가 한 출처만 다뤄도 기준 판본의 다른 인용은 그대로 인계한다.
            if let Some(record) = records.get(target) {
                let uses: Vec<_> = record.meta["x-rf-uses"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .map(|u| json!({"ref":u["ref"],"role":u["role"]}))
                    .collect();
                context["target_uses"] = json!(uses);
            }
        }
        self.spawn(
            name,
            root,
            &work,
            lock,
            SessionInfo {
                idx: Some(idx),
                run,
                author,
                context,
            },
        )?;
        Ok(true)
    }
    fn spawn(
        &mut self,
        name: &str,
        root: &Path,
        work: &Path,
        lock: fs::File,
        info: SessionInfo,
    ) -> Result<()> {
        let SessionInfo {
            idx,
            run,
            author,
            context,
        } = info;
        let token = format!(
            "{:032x}{:032x}",
            rand::random::<u128>(),
            rand::random::<u128>()
        );
        let worker = self.worker.as_ref().context("실행할 역할 프로그램 없음")?;
        let bin = env::current_exe()?;
        let mut cmd = match worker {
            Worker::Codex => crate::provider::codex_session(
                &bin,
                author,
                idx.is_none(),
                if idx.is_none() {
                    &context["summary"]["role_model"]
                } else {
                    &context["role_model"]
                },
            )?,
            Worker::Program(path) => {
                let mut cmd = isolated(path, work, &self.state, root, author)?;
                cmd.env_clear().env("PATH", "/usr/bin:/bin:/usr/sbin");
                cmd
            }
        };
        cmd.current_dir(work)
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .env("HOME", work)
            .env("TMPDIR", work)
            .env("GIT_CONFIG_GLOBAL", "/dev/null")
            .env("GIT_CONFIG_NOSYSTEM", "1")
            .env("GIT_AUTHOR_NAME", "ORF")
            .env("GIT_COMMITTER_NAME", "ORF")
            .env("GIT_AUTHOR_EMAIL", "orf@example.invalid")
            .env("GIT_COMMITTER_EMAIL", "orf@example.invalid")
            .env("ORF_BIN", bin)
            .env("ORF_URL", &self.url)
            .env("ORF_LAB", name)
            .env("ORF_TOKEN", &token)
            .stdin(lock);
        if self.uses_codex() {
            cmd.stdout(Stdio::piped()).stderr(Stdio::null());
        } else {
            cmd.stdout(Stdio::null()).stderr(Stdio::inherit());
        }
        let mut child = cmd.spawn().context("격리 실행 시작 실패")?;
        let diagnostic = child.stdout.take().map(|pipe| {
            let (tx, rx) = std::sync::mpsc::channel();
            std::thread::spawn(move || {
                if let Err(err) = crate::provider::codex_events(pipe, false) {
                    let _ = tx.send(err.to_string());
                }
            });
            rx
        });
        self.sessions.push(Session {
            name: name.to_owned(),
            idx,
            run,
            token,
            child,
            diagnostic,
            context,
        });
        Ok(())
    }
}
#[cfg(target_os = "macos")]
fn isolated(
    worker: &Path,
    work: &Path,
    state: &Path,
    root: &Path,
    author: bool,
) -> Result<Command> {
    let mut cmd = Command::new("/usr/bin/sandbox-exec");
    for (name, path) in [("WORK", work), ("STATE", state), ("ROOT", root)] {
        cmd.arg("-D").arg(format!("{name}={}", path.display()));
    }
    let profile = r#"(version 1)
 (allow default)
 (deny file-write*)
 (deny file-read* (subpath (param "STATE")) (subpath (param "ROOT")))
 (allow file-read* (subpath (param "WORK")))
 (allow file-write* (literal "/dev/null"))
 (deny process-info* (target others))
 "#;
    let write = if author {
        "(allow file-write* (subpath (param \"WORK\")))"
    } else {
        ""
    };
    cmd.arg("-p").arg(format!("{profile}{write}")).arg(worker);
    Ok(cmd)
}
#[cfg(not(target_os = "macos"))]
fn isolated(
    _worker: &Path,
    _work: &Path,
    _state: &Path,
    _root: &Path,
    _author: bool,
) -> Result<Command> {
    anyhow::bail!("이 운영체제에서 과제 쓰기 격리를 사용할 수 없습니다")
}

impl Runtime {
    // 미등록 커밋·파일·브랜치가 남으면 작업 사본도 남긴다. 완료 저장 이후에만 정리한다.
    pub fn clean_finished(&mut self, name: &str, root: &Path, lab: &Lab) {
        for (idx, t) in lab.tasks.iter().enumerate().filter(|(_, t)| t.done()) {
            let copy = self.workspace(name).join(&t.id);
            if self.retained.contains(&copy)
                || !copy.is_dir()
                || self
                    .sessions
                    .iter()
                    .any(|s| s.name == name && s.idx == Some(idx))
            {
                continue;
            }
            let Ok(Some(_lock)) = self.guard(name, &t.id) else {
                continue;
            };
            let Some(sha) = t.submitted.as_deref() else {
                continue;
            };
            // 검토용 참조는 실제 반영된 커밋과 같을 때만 보존 대상에서 뺀다.
            let kept = t
                .candidate
                .as_deref()
                .filter(|oid| {
                    git(&copy, &["rev-parse", "--verify", "refs/orf/candidate"])
                        .is_ok_and(|v| v.trim() == *oid)
                })
                .unwrap_or(sha);
            let safe_to_remove = copy.canonicalize().is_ok_and(|p| p == copy)
                && git(
                    root,
                    &["merge-base", "--is-ancestor", kept, "refs/heads/main"],
                )
                .is_ok()
                && git(&copy, &["rev-parse", "HEAD"]).is_ok_and(|v| v.trim() == sha)
                && git(
                    &copy,
                    &[
                        "status",
                        "--porcelain",
                        "--ignored",
                        "--untracked-files=all",
                    ],
                )
                .is_ok_and(|s| s.is_empty())
                && git(&copy, &["rev-list", "--all", "--not", kept]).is_ok_and(|v| v.is_empty());
            // 잠금을 얻고 검사한 뒤 보존한 사본은 다음 서버 기동 때 다시 확인한다.
            if !safe_to_remove || fs::remove_dir_all(&copy).is_err() {
                self.retained.insert(copy);
            }
        }
    }
}
