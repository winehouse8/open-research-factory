//! 한 서버가 실행을 시작하고 해당 실행이 끝날 때까지 권한과 사본을 점유한다.
use crate::{
    api::{Lab, RESEARCHER, REVIEWER},
    store::{self, git},
    task::{Stage, Task, WORKSPACE_BLOCKED},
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
    idx: usize,
    run: u64,
    token: String,
    child: Child,
    context: Value,
    diagnostic: Option<std::sync::mpsc::Receiver<String>>,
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
        &self,
        name: &str,
        token: &str,
        lab: &mut Lab,
        root: &Path,
        args: &[String],
    ) -> Result<Value> {
        let session = self
            .sessions
            .iter()
            .find(|s| s.token == token && s.name == name)
            .context("인증 실패")?;
        lab.agent(
            (session.idx, session.run),
            &session.context,
            args,
            root,
            name,
            &self.workspace(name),
        )
    }
    pub fn reap(&mut self, name: &str, lab: &mut Lab) -> Result<()> {
        let mut i = 0;
        while i < self.sessions.len() {
            let s = &mut self.sessions[i];
            if s.name == name
                && let Some(status) = s.child.try_wait()?
            {
                let s = self.sessions.swap_remove(i);
                let task = &mut lab.tasks[s.idx];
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
                            task: task.id.clone(),
                            text: "역할 실행 환경을 점검해 주세요".into(),
                            reason: format!("{} 연속 종료 · {reason}", task.role),
                            resume: "실행 환경 점검 후 답변".into(),
                            answer: None,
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
                && !self.sessions.iter().any(|s| s.name == name && s.idx == idx)
                && self.guard(name, t)?.is_some()
            {
                t.interrupt("서버 재시작 후 이전 실행 종료 확인");
            }
        }
        Ok(())
    }
    // 프로세스가 살아 있으면 서버 재시작 뒤에도 같은 작업 사본을 다시 열지 않는다.
    fn guard(&self, name: &str, t: &Task) -> Result<Option<fs::File>> {
        let f = fs::OpenOptions::new()
            .create(true)
            .truncate(false)
            .read(true)
            .write(true)
            .open(self.state.join(format!("{name}-{}.lock", t.id)))?;
        match fs2::FileExt::try_lock_exclusive(&f) {
            Ok(_) => Ok(Some(f)),
            Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => Ok(None),
            Err(e) => Err(e.into()),
        }
    }
    pub fn schedule(&mut self, name: &str, lab: &mut Lab, root: &Path) -> Result<Option<String>> {
        if lab.settings.mode != "running"
            || (self.uses_codex() && lab.settings.provider != "codex")
            || (lab.settings.provider == "codex" && crate::provider::codex_home().is_err())
        {
            return Ok(None);
        }
        if self.worker.is_some() {
            // 과제 하나의 손상된 사본이 다음 과제 배정과 앞선 인계를 막지 않게 한다.
            for t in &mut lab.tasks {
                let blocked = t.problem.as_deref() == Some(WORKSPACE_BLOCKED);
                if t.stage != Stage::Assigned || (t.problem.is_some() && !blocked) {
                    continue;
                }
                let work = self.workspace(name).join(&t.id);
                let usable = if work.is_symlink() {
                    false
                } else if !work.exists() {
                    true
                } else {
                    work.canonicalize().is_ok_and(|p| p == work)
                        && work.join(".git").is_dir()
                        && git(&work, &["rev-parse", "--verify", "HEAD^{commit}"]).is_ok()
                };
                if usable && blocked {
                    t.problem = None;
                    t.event("resumed", json!({"reason":"작업 사본 사용 가능"}));
                } else if !usable && !blocked {
                    t.problem = Some(WORKSPACE_BLOCKED.into());
                    t.event("blocked", json!({"reason":WORKSPACE_BLOCKED}));
                }
            }
            lab.refresh_targets(store::load(root, &store::head(root)?)?.as_ref());
            let mut chosen = None;
            for (idx, t) in lab.tasks.iter().enumerate() {
                if lab.waiting_for_target(idx) {
                    continue;
                }
                if t.stage != Stage::Assigned
                    || t.problem.is_some()
                    || self.sessions.iter().any(|s| s.name == name && s.idx == idx)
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
                chosen = Some(idx);
                break;
            }
            if let Some(idx) = chosen {
                self.launch(name, root, lab, idx)?;
                return Ok(Some(lab.tasks[idx].id.clone()));
            }
        }
        lab.reserve(root)
    }
    pub fn pulse(
        &mut self,
        name: &str,
        lab: &mut Lab,
        root: &Path,
        args: &[String],
    ) -> Result<Value> {
        ensure!(args.len() == 2 && args[0] == "pulse", "실행기 신호만 허용");
        let k = &args[1];
        if let Some(v) = lab.receipts.get(k) {
            return Ok(v.clone());
        }
        let hit = self.schedule(name, lab, root)?;
        let result = json!({"task":hit});
        lab.receipts.insert(k.clone(), result.clone());
        Ok(result)
    }
    fn launch(&mut self, name: &str, root: &Path, lab: &mut Lab, idx: usize) -> Result<()> {
        let rev = store::head(root)?;
        let intent = store::intent(root, &rev)?;
        let records = store::load(root, &rev)?;
        let t = &mut lab.tasks[idx];
        let author = t.role == RESEARCHER;
        if let Some(target) = &t.target {
            ensure!(
                records.contains_key(target)
                    && !crate::selection::targets(&records, &lab.settings).contains_key(target),
                "대상 사용 제한 · 복구 후 재개"
            )
        }
        let lock = self.guard(name, t)?.context("기존 실행 종료 대기")?;
        let work = self.workspace(name).join(&t.id);
        fs::create_dir_all(work.parent().unwrap())?;
        if !work.exists() {
            fs::create_dir(&work)?;
            git(&work, &["init", "-q", "-b", "work"])?;
            git(
                &work,
                &["fetch", "-q", "--no-tags", root.to_str().unwrap(), &rev],
            )?;
            git(&work, &["reset", "--hard", &rev])?;
        }
        ensure!(
            !work.is_symlink() && work.canonicalize()? == work,
            "작업 사본 경로 오류"
        );
        if author && git(&work, &["cat-file", "-e", &rev]).is_err() {
            git(
                &work,
                &[
                    "fetch",
                    "--quiet",
                    "--no-tags",
                    root.to_str().unwrap(),
                    &rev,
                ],
            )?;
        }
        if author {
            // 이전 작업은 그대로 두고, 이번 실행이 통합해야 할 커밋만 이름으로 제공한다.
            git(&work, &["update-ref", "refs/orf/base", &rev])?;
        }
        if !author && (t.submitted.is_none() || t.resolve(root) != t.submitted) {
            t.problem = Some("등록본 불일치 · 지정 판본 복원 후 재개".into());
            t.stage = Stage::Review;
            return Ok(());
        }
        let (diff, rank_changed) = if !author {
            match t.prepare(root, &rev, &records) {
                Ok((diff, changed)) => {
                    let candidate = t.candidate.as_deref().context("검토할 커밋 없음")?;
                    // 파일을 덮어쓰지 않고 기준과 실제 병합 후보를 읽을 이름만 고정한다.
                    git(
                        &work,
                        &[
                            "fetch",
                            "-q",
                            "--no-tags",
                            "--no-write-fetch-head",
                            root.to_str().unwrap(),
                            &format!("+{rev}:refs/orf/base"),
                            &format!("+{candidate}:refs/orf/candidate"),
                        ],
                    )?;
                    (Some(diff), changed)
                }
                Err(e) => {
                    t.handoff(RESEARCHER, &e.to_string());
                    return Ok(());
                }
            }
        } else {
            (None, false)
        };
        let mut proposals = vec![];
        for p in lab.proposals.values_mut() {
            if p.cancelled || p.decision.is_some() {
                continue;
            }
            // 전달은 편집만 잠근다. 사용 여부를 판정하기 전까지 후속 과제에도 보인다.
            if author {
                p.task.get_or_insert_with(|| t.id.clone());
                if !t.related.contains(&p.id) {
                    t.related.push(p.id.clone());
                }
            }
            if t.related.contains(&p.id) {
                proposals.push(p.view(false));
            }
        }
        lab.runs += 1;
        let run = lab.runs;
        t.run = Some(run);
        t.stage = Stage::Running;
        t.base = rev.clone();
        t.event("started",json!({"commit":rev,"candidate":t.candidate,"settings":lab.settings.version,"proposals":proposals.iter().map(|p|&p["id"]).collect::<Vec<_>>()}));
        let checks = if author {
            Default::default()
        } else {
            t.review_checks(root)?
        };
        let context = json!({"review_checks":checks,"rank_changed":rank_changed,"provider":lab.settings.provider,"intent":intent,"commit":rev,"diff":diff,"index":store::at(root,&rev,"index.md")?,
 "instructions":lab.settings.instructions(&t.role)?,"task":t.view(true),"scope":lab.settings.scope,
 "proposals":proposals,"history_command":format!("orf show {} --history",t.id)});
        let token = format!(
            "{:032x}{:032x}",
            rand::random::<u128>(),
            rand::random::<u128>()
        );
        let worker = self.worker.as_ref().context("실행할 역할 프로그램 없음")?;
        let bin = env::current_exe()?;
        let mut cmd = match worker {
            Worker::Codex => crate::provider::codex_session(&bin, author)?,
            Worker::Program(path) => {
                let mut cmd = isolated(path, &work, &self.state, root, author)?;
                cmd.env_clear().env("PATH", "/usr/bin:/bin:/usr/sbin");
                cmd
            }
        };
        cmd.current_dir(&work)
            .env("HOME", &work)
            .env("TMPDIR", &work)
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
                || self.sessions.iter().any(|s| s.name == name && s.idx == idx)
            {
                continue;
            }
            let Ok(Some(_lock)) = self.guard(name, t) else {
                continue;
            };
            let Some(sha) = t.submitted.as_deref() else {
                continue;
            };
            let safe_to_remove = copy.canonicalize().is_ok_and(|p| p == copy)
                && git(
                    root,
                    &["merge-base", "--is-ancestor", sha, "refs/heads/main"],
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
                && git(&copy, &["rev-list", "--all", "--not", sha]).is_ok_and(|v| v.is_empty());
            // 잠금을 얻고 검사한 뒤 보존한 사본은 다음 서버 기동 때 다시 확인한다.
            if !safe_to_remove || fs::remove_dir_all(&copy).is_err() {
                self.retained.insert(copy);
            }
        }
    }
}
