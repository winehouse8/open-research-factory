//! 한 서버가 실행을 시작하고 해당 실행이 끝날 때까지 권한과 사본을 점유한다.
use crate::{
    api::{Lab, RESEARCHER, REVIEWER},
    store::{self, git},
    task::{Stage, Task},
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::{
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
}
pub struct Runtime {
    pub state: PathBuf,
    pub url: String,
    sessions: Vec<Session>,
    worker: Option<PathBuf>,
}
impl Runtime {
    pub fn new(state: &Path) -> Result<Self> {
        let worker = env::var_os("ORF_WORKER")
            .map(fs::canonicalize)
            .transpose()?;
        Ok(Self {
            state: state.canonicalize()?,
            url: String::new(),
            sessions: vec![],
            worker,
        })
    }
    pub fn workspace(&self, name: &str) -> PathBuf {
        self.state.join("copies").join(name)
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
        lab.agent(session.idx, session.run, &session.context, args, root, name)
    }
    pub fn reap(&mut self, name: &str, lab: &mut Lab) -> Result<()> {
        let mut i = 0;
        while i < self.sessions.len() {
            let s = &mut self.sessions[i];
            if s.name == name && s.child.try_wait()?.is_some() {
                let s = self.sessions.swap_remove(i);
                let task = &mut lab.tasks[s.idx];
                if task.run == Some(s.run) {
                    task.interrupt();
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
                t.interrupt();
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
        if lab.settings.mode != "running" {
            return Ok(None);
        }
        if self.worker.is_some() {
            lab.refresh_targets(&store::load(root, &store::head(root)?)?);
            let mut chosen = None;
            for (idx, t) in lab.tasks.iter().enumerate() {
                if t.stage != Stage::Assigned
                    || t.problem.is_some()
                    || self.sessions.iter().any(|s| s.name == name && s.idx == idx)
                {
                    continue;
                }
                if t.role == REVIEWER {
                    if lab.usage(REVIEWER) > 0
                        || lab.tasks.iter().any(|t| t.stage == Stage::Approved)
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
                    && !crate::selection::restricted(&records, &lab.settings).contains_key(target),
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
        if !author && (t.submitted.is_none() || t.resolve(root) != t.submitted) {
            t.problem = Some("등록본 불일치 · 지정 판본 복원 후 재개".into());
            t.stage = Stage::Review;
            return Ok(());
        }
        let diff = if !author {
            match t.prepare(root, &rev) {
                Ok(diff) => Some(diff),
                Err(e) => {
                    t.handoff(RESEARCHER, &e.to_string());
                    return Ok(());
                }
            }
        } else {
            None
        };
        let mut proposals = vec![];
        for p in lab.proposals.values_mut() {
            if author && !p.cancelled && p.task.is_none() {
                p.task = Some(t.id.clone());
                t.related.push(p.id.clone());
            }
            if p.task.as_ref() == Some(&t.id) && p.decision.is_none() {
                proposals.push(p.view(false));
            }
        }
        lab.runs += 1;
        let run = lab.runs;
        t.run = Some(run);
        t.stage = Stage::Running;
        t.base = rev.clone();
        t.event("started",json!({"commit":rev,"candidate":t.candidate,"settings":lab.settings.version,"proposals":proposals.iter().map(|p|&p["id"]).collect::<Vec<_>>()}));
        let context = json!({"intent":intent,"commit":rev,"diff":diff,"index":store::at(root,&rev,"index.md")?,
 "instructions":lab.settings.instructions(&t.role)?,"task":t.view(true),"scope":lab.settings.scope,
 "proposals":proposals,"history_command":format!("orf show {} --history",t.id)});
        let token = format!(
            "{:032x}{:032x}",
            rand::random::<u128>(),
            rand::random::<u128>()
        );
        let worker = self.worker.as_ref().context("실행할 역할 프로그램 없음")?;
        let mut cmd = isolated(worker, &work, &self.state, root, author)?;
        cmd.current_dir(&work)
            .env_clear()
            .env("PATH", "/usr/bin:/bin:/usr/sbin")
            .env("HOME", &work)
            .env("TMPDIR", &work)
            .env("GIT_CONFIG_GLOBAL", "/dev/null")
            .env("GIT_CONFIG_NOSYSTEM", "1")
            .env("GIT_AUTHOR_NAME", "ORF")
            .env("GIT_COMMITTER_NAME", "ORF")
            .env("GIT_AUTHOR_EMAIL", "orf@example.invalid")
            .env("GIT_COMMITTER_EMAIL", "orf@example.invalid")
            .env("ORF_BIN", env::current_exe()?)
            .env("ORF_URL", &self.url)
            .env("ORF_LAB", name)
            .env("ORF_TOKEN", &token)
            .stdin(lock)
            .stdout(Stdio::null())
            .stderr(Stdio::inherit());
        let child = cmd.spawn().context("격리 실행 시작 실패")?;
        self.sessions.push(Session {
            name: name.to_owned(),
            idx,
            run,
            token,
            child,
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
