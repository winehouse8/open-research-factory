use crate::store::{self, git, head};
use anyhow::{Context, Result, bail, ensure};
use rusqlite::{Connection, params, types::ValueRef};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    env, fs,
    path::{Path, PathBuf},
};

pub const DIRECTOR: &str = "director";
pub const RESEARCHER: &str = "researcher";
pub const REVIEWER: &str = "research-reviewer";
pub fn prompt(role: &str) -> Result<&'static str> {
    match role {
        DIRECTOR => Ok(include_str!("../content/prompts/director.md")),
        RESEARCHER => Ok(include_str!("../content/prompts/researcher.md")),
        REVIEWER => Ok(include_str!("../content/prompts/research-reviewer.md")),
        _ => bail!("알 수 없는 역할"),
    }
}
#[derive(Deserialize)]
pub struct Command {
    pub lab: Option<String>,
    pub args: Vec<String>,
}

use crate::control::{Proposal, Settings};
#[derive(Serialize, Deserialize, Default)]
#[serde(default)]
pub struct Lab {
    pub settings: Settings,
    pub runs: u64,
    pub rounds: u64,
    pub rejected: Vec<Value>,
    pub seen: Vec<usize>,
    pub deferred_strategy: Option<String>,
    pub requests: BTreeMap<String, crate::task::Request>,
    pub tasks: Vec<crate::task::Task>,
    pub receipts: BTreeMap<String, Value>,
    pub notice: Option<Value>,
    pub scanned: String,
    pub proposals: BTreeMap<String, Proposal>,
}

pub struct ServerState {
    pub runtime: crate::runtime::Runtime,
    db: Connection,
    labs: BTreeMap<String, PathBuf>,
    operator: String,
    _locks: Vec<fs::File>,
}
impl ServerState {
    pub fn open(state: &Path, items: &[String]) -> Result<Self> {
        let operator = env::var("ORF_TOKEN").context("ORF_TOKEN 필요")?;
        ensure!(!operator.trim().is_empty(), "빈 토큰");
        fs::create_dir_all(state)?;
        let lock = fs::File::create(state.join("running.lock"))?;
        fs2::FileExt::try_lock_exclusive(&lock).context("이미 실행 중")?;
        let db = Connection::open(state.join("lab.db"))?;
        db.execute_batch("PRAGMA synchronous=FULL; CREATE TABLE IF NOT EXISTS lab(name TEXT PRIMARY KEY, root TEXT UNIQUE, data TEXT NOT NULL);")?;
        db.execute_batch(
            "CREATE TABLE IF NOT EXISTS review_diff(
            lab TEXT NOT NULL, task TEXT NOT NULL, seq INTEGER NOT NULL,
            body TEXT NOT NULL, PRIMARY KEY(lab, task, seq))",
        )?;
        let mut labs = BTreeMap::new();
        let mut locks = vec![lock];
        for item in items {
            let (name, path) = item.split_once('=').context("이름=경로 필요")?;
            ensure!(
                !name.is_empty()
                    && name
                        .bytes()
                        .all(|x| x.is_ascii_alphanumeric() || b"_-".contains(&x)),
                "연구실 이름 오류"
            );
            let root = Path::new(path).canonicalize()?;
            ensure!(
                root == Path::new(git(&root, &["rev-parse", "--show-toplevel"])?.trim()),
                "저장소 루트 필요"
            );
            let common = git(
                &root,
                &["rev-parse", "--path-format=absolute", "--git-common-dir"],
            )?;
            let guard = fs::OpenOptions::new()
                .write(true)
                .create(true)
                .truncate(false)
                .open(Path::new(common.trim()).join("orf.lock"))?;
            fs2::FileExt::try_lock_exclusive(&guard).context("연구실 이미 사용 중")?;
            locks.push(guard);
            let txt = root.to_str().context("경로 오류")?;
            db.execute(
                "INSERT OR IGNORE INTO lab VALUES(?,?,?)",
                params![name, txt, serde_json::to_string(&Lab::default())?],
            )?;
            ensure!(
                db.query_row(
                    "SELECT count(*) FROM lab WHERE name=? AND root=?",
                    [name, txt],
                    |r| r.get::<_, i64>(0)
                )? == 1
                    && labs.insert(name.to_owned(), root).is_none(),
                "중복되거나 다른 연구실 경로"
            );
            read(&db, name)?.export_strategy(state, name);
        }
        Ok(Self {
            runtime: crate::runtime::Runtime::new(state)?,
            db,
            labs,
            operator,
            _locks: locks,
        })
    }

    pub fn check_models(&self, token: &str, input: &mut Command) -> Result<Option<Value>> {
        let owner = self.account(token).context("인증 실패")?;
        let (name, _) = self.lab(input.lab.clone())?;
        ensure!(self.runtime.uses_codex(), "Codex 역할 실행기 필요");
        let settings = read(&self.db, &name)?.settings;
        if input.args[0] == "list" {
            ensure!(
                input.args.len() == 2 && settings.provider == "codex",
                "기존 Codex 구독을 먼저 연결하세요"
            );
            return Ok(None);
        }
        ensure!(owner, "운영자만 역할 모델을 변경할 수 있습니다");
        let profile = crate::control::model_request(
            input.args.get(2).context("역할 필요")?,
            &input.args[3..],
        )?;
        ensure!(
            profile.is_none() || settings.provider == "codex",
            "기존 Codex 구독을 먼저 연결하세요"
        );
        if !input.args.iter().any(|s| s == "--if-version") {
            input
                .args
                .extend(["--if-version".into(), settings.version.to_string()]);
        }
        Ok(profile)
    }
    pub fn check_connection(&mut self, token: &str, input: &Command) -> Result<()> {
        ensure!(token == self.operator, "운영자만 연결 가능");
        let [_, _, flag, version] = input.args.as_slice() else {
            bail!("설정 판본 필요")
        };
        let current = self.execute(
            token,
            Command {
                lab: input.lab.clone(),
                args: vec!["show".into(), "settings".into()],
            },
        )?;
        ensure!(
            flag == "--if-version" && current["version"] == version.parse::<u64>()?,
            "설정 판본이 달라졌습니다"
        );
        Ok(())
    }
    fn lab(&self, name: Option<String>) -> Result<(String, PathBuf)> {
        let name = name
            .or_else(|| (self.labs.len() == 1).then(|| self.labs.keys().next().unwrap().clone()))
            .context("--lab으로 연구실을 선택하세요")?;
        let root = self.labs.get(&name).context("연구실 없음")?;
        Ok((name, root.clone()))
    }

    fn account(&self, token: &str) -> Option<bool> {
        if token == self.operator {
            Some(true)
        } else if !token.is_empty() && env::var("ORF_READER").as_deref() == Ok(token) {
            Some(false)
        } else {
            None
        }
    }

    // 화면 하나에 쓰는 조회는 한 시점의 운영 상태와 같은 main을 공유한다.
    pub fn page_data(&self, token: &str, lab: Option<String>) -> Result<PageData<'_>> {
        let owner = self.account(token).context("인증 실패")?;
        let (name, root) = self.lab(lab)?;
        let lab = read(&self.db, &name)?;
        Ok(PageData {
            server: self,
            lab,
            name,
            commit: head(&root)?,
            root,
            owner,
        })
    }

    pub fn execute(&mut self, token: &str, input: Command) -> Result<Value> {
        let driver = cfg!(debug_assertions)
            && !token.is_empty()
            && env::var("ORF_DRIVER").as_deref() == Ok(token);
        let account = self.account(token);
        let (name, root) = self.lab(input.lab)?;
        let root = root.as_path();
        let tx = self
            .db
            .transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        let mut lab = read(&tx, &name)?;
        let previous_strategy = lab.current_strategy().map(str::to_owned);
        let result = if let [op, provider, flag, version] = input.args.as_slice()
            && op == "connect"
        {
            ensure!(account == Some(true), "운영자만 연결 가능");
            ensure!(
                flag == "--if-version" && lab.settings.version == version.parse::<u64>()?,
                "설정 판본이 달라졌습니다"
            );
            if self.runtime.uses_codex() && provider != "codex" {
                lab.settings.mode = "paused".into();
            }
            lab.settings.provider = provider.clone();
            lab.settings.version += 1;
            json!({"provider":provider,"version":lab.settings.version})
        } else if driver {
            self.runtime.pulse(&name, &mut lab, root, &input.args)?
        } else if let Some(owner) = account {
            if self.runtime.uses_codex()
                && input
                    .args
                    .starts_with(&["set".into(), "mode".into(), "running".into()])
            {
                ensure!(
                    lab.settings.provider == "codex",
                    "Codex 역할에는 설정에서 Codex 연결 필요"
                );
            }
            lab.apply(&name, root, &input.args, owner)?
        } else {
            let before = lab.rejected.len();
            let result = self
                .runtime
                .access(&name, token, &mut lab, root, &input.args);
            if result.is_err() && lab.rejected.len() > before {
                // 거부 사유만 저장한다. 실패한 과제는 만들지 않는다.
                let mut original = read(&tx, &name)?;
                original.rejected = lab.rejected;
                save(&tx, &name, &mut original)?;
                tx.commit()?;
                return result;
            }
            let result = result?;
            // 같은 권한과 입력 검사를 마쳤다. 미리보기는 DB 저장과 인계 전에 끝낸다.
            if let [agent, action, rest @ ..] = input.args.as_slice()
                && agent == "agent"
                && matches!(action.as_str(), "submit" | "revise" | "approve" | "request")
                && rest.iter().any(|a| a == "--preview")
            {
                return Ok(json!({"preview":true, "task":result["task"], "action":action}));
            }
            result
        };
        if !matches!(
            input.args.first().map(String::as_str),
            Some("status" | "show" | "list")
        ) {
            save(&tx, &name, &mut lab)?;
        }
        tx.commit()?;
        if lab.current_strategy() != previous_strategy.as_deref() {
            lab.export_strategy(&self.runtime.state, &name);
        }
        self.response(&name, &input.args, result)
    }
    fn response(&self, lab: &str, args: &[String], mut result: Value) -> Result<Value> {
        if let [op] = args
            && op == "status"
        {
            result["director_active"] = json!(self.runtime.director_active(lab));
        }
        if let (Some(task), Some(seq)) = (result["task"].as_str(), result["diff_seq"].as_u64()) {
            let diff = self
                .db
                .query_row(
                    "SELECT body FROM review_diff WHERE lab=? AND task=? AND seq=?",
                    params![lab, task, seq],
                    |r| Ok(review_text(r.get_ref(0)?)),
                )
                .context("검토한 변경 원문 없음")?
                .context("검토한 변경 원문 복원 실패")?;
            result["diff"] = Value::String(diff);
        }
        Ok(result)
    }

    pub fn maintain(&mut self, auto: bool) -> Result<()> {
        for (name, root) in &self.labs {
            let tx = self
                .db
                .transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
            let mut lab = read(&tx, name)?;
            self.runtime.reap(name, &mut lab, root)?;
            let hand = lab.reconcile(root, &self.runtime.workspace(name));
            lab.check_changes(root)?;
            if hand {
                crate::task::crash("before_handoff");
            }
            if auto
                && self.runtime.automatic()
                && let Err(e) = self.runtime.schedule(name, &mut lab, root)
            {
                eprintln!("실행 대기 · {e}");
                // 생성 중인 실행이나 단서 이전이 부분 저장되지 않도록 한다.
                continue;
            }
            save(&tx, name, &mut lab)?;
            tx.commit()?;
            self.runtime.clean_finished(name, root, &lab);
            if hand {
                crate::task::crash("after_handoff");
            }
        }
        Ok(())
    }
}
fn read(db: &Connection, name: &str) -> Result<Lab> {
    let raw = db.query_row("SELECT data FROM lab WHERE name=?", [name], |r| {
        r.get::<_, String>(0)
    })?;
    Ok(serde_json::from_str(&raw)?)
}
fn strategy_path(state: &Path, name: &str) -> PathBuf {
    state.join("strategies").join(name).join("strategy.md")
}
impl Lab {
    fn last_assignment(&self) -> Option<&crate::task::Task> {
        self.tasks.iter().rev().find(|t| t.action != "verify")
    }
    pub fn current_strategy(&self) -> Option<&str> {
        self.deferred_strategy
            .as_deref()
            .or_else(|| self.last_assignment()?.choice["strategy"].as_str())
    }

    // DB 확정 뒤에만 파일을 갱신한다. 그 사이에 중단되면 서버를 다시 열 때 복원한다.
    fn export_strategy(&self, state: &Path, name: &str) {
        let path = strategy_path(state, name);
        let Some(text) = self.current_strategy() else {
            if path.is_file()
                && let Err(e) = fs::rename(
                    &path,
                    path.with_extension(format!("unconfirmed-{}.md", crate::task::now())),
                )
            {
                eprintln!("{name} 미확정 전략 파일 분리 실패 · {e}");
            }
            return;
        };
        if fs::read_to_string(&path).as_deref().ok() == Some(text) {
            return;
        }
        let tmp = path.with_extension("tmp");
        if let Err(e) = fs::create_dir_all(path.parent().unwrap())
            .and_then(|_| fs::write(&tmp, text))
            .and_then(|_| fs::rename(tmp, path))
        {
            eprintln!("{name} 전략 파일 갱신 실패 · {e}");
        }
    }
}
// TEXT는 기존 원문 또는 압축 이득이 없는 원문이다.
// BLOB은 원래 길이와 checksum을 담은 하나의 zstd 프레임이다.
fn review_text(body: ValueRef<'_>) -> Result<String> {
    match body {
        ValueRef::Text(bytes) => Ok(std::str::from_utf8(bytes)?.to_owned()),
        ValueRef::Blob(bytes) => {
            let size = zstd::zstd_safe::get_frame_content_size(bytes)
                .ok()
                .flatten()
                .context("원문 길이 없음")?;
            let mut raw = Vec::new();
            raw.try_reserve_exact(usize::try_from(size)?)?;
            zstd::bulk::Decompressor::new()?.decompress_to_buffer(bytes, &mut raw)?;
            ensure!(raw.len() as u64 == size, "원문 길이 불일치");
            Ok(String::from_utf8(raw)?)
        }
        _ => bail!("원문 형식 오류"),
    }
}

// 원문과 이력의 연결은 같은 트랜잭션에 저장한다. 기존 이력도 첫 저장 때 분리된다.
fn save(db: &Connection, name: &str, lab: &mut Lab) -> Result<()> {
    lab.resolve_interruption();
    for task in &mut lab.tasks {
        for event in &mut task.history {
            if let Some(diff) = event.get("diff").and_then(Value::as_str) {
                let seq = event["seq"].as_u64().context("변경 이력 번호 없음")?;
                let mut encoder = zstd::bulk::Compressor::new(1)?;
                encoder.include_checksum(true)?;
                let packed = encoder.compress(diff.as_bytes())?;
                let body: &dyn rusqlite::ToSql = if packed.len() < diff.len() {
                    &packed
                } else {
                    &diff
                };
                db.execute(
                    "INSERT INTO review_diff(lab,task,seq,body) VALUES(?,?,?,?)",
                    params![name, task.id, seq, body],
                )?;
                event.as_object_mut().unwrap().remove("diff");
                event["has_diff"] = json!(true);
            }
        }
    }
    let raw = serde_json::to_string(lab)?;
    db.execute(
        "UPDATE lab SET data=?1 WHERE name=?2 AND data<>?1",
        [&raw, name],
    )?;
    Ok(())
}
pub struct PageData<'a> {
    server: &'a ServerState,
    lab: Lab,
    name: String,
    root: PathBuf,
    owner: bool,
    commit: String,
}
impl PageData<'_> {
    pub fn lead_summary(&self, id: &str) -> Option<Value> {
        self.lab
            .proposals
            .get(id)
            .map(|p| crate::director::lead_summary(&json!(p)))
    }
    // 발굴 통계는 화면 필터와 무관하다. 문서와 인용 목록을 모두 펼치지 않는다.
    pub fn origins(&self) -> Result<[Vec<Value>; 2]> {
        let records = store::load(&self.root, &self.commit)?;
        let mut rows = [vec![], vec![]];
        for r in records.values() {
            let col = match r.kind() {
                "Question" => 0,
                "Hypothesis" => 1,
                _ => continue,
            };
            rows[col].push(self.lab.origin(&records, &r.path));
        }
        Ok(rows)
    }
    pub fn info(&self) -> Value {
        json!({"lab":self.name,"root":self.root,"account":if self.owner{"operator"}else{"reader"}})
    }
    pub fn get(&mut self, words: &[&str]) -> Result<Value> {
        ensure!(
            matches!(words.first(), Some(&"status" | &"show" | &"list")),
            "조회만 가능"
        );
        let args: Vec<_> = words.iter().map(|s| s.to_string()).collect();
        let value = self.lab.apply_at(
            &self.name,
            &self.root,
            &args,
            self.owner,
            self.commit.clone(),
            None,
        )?;
        self.server.response(&self.name, &args, value)
    }
}

impl Lab {
    pub fn apply(
        &mut self,
        name: &str,
        root: &Path,
        args: &[String],
        owner: bool,
    ) -> Result<Value> {
        self.apply_at(name, root, args, owner, head(root)?, None)
    }
    pub(crate) fn apply_at(
        &mut self,
        name: &str,
        root: &Path,
        args: &[String],
        owner: bool,
        mut commit: String,
        task: Option<usize>,
    ) -> Result<Value> {
        let specified = args.len() >= 2 && args[args.len() - 2] == "--at";
        let args = if specified {
            let id = args.last().unwrap();
            let candidate = task
                .map(|idx| &self.tasks[idx])
                .filter(|t| t.role == REVIEWER)
                .and_then(|t| t.candidate.as_ref());
            ensure!(
                args[0] == "show"
                    && store::oid(id)
                    && (candidate == Some(id)
                        || git(root, &["merge-base", "--is-ancestor", id, &commit]).is_ok()
                        || self.tasks.iter().any(|t| t.registered(id))),
                "판본 없음"
            );
            commit = id.to_owned();
            &args[..args.len() - 2]
        } else {
            args
        };
        let words: Vec<_> = args.iter().map(String::as_str).collect();

        let allowed = if owner {
            vec![
                "status", "show", "list", "set", "propose", "edit", "delete", "reply", "recheck",
            ]
        } else {
            vec!["status", "show", "list"]
        };
        ensure!(
            words.first().is_some_and(|s| allowed.contains(s)),
            "허용되지 않은 명령"
        );
        match words.as_slice() {
            ["status"] => {
                let mut problem = match store::load(root, &commit) {
                    Ok(r) => r.problem(),
                    Err(e) => Some(e.to_string()),
                };
                if self.settings.provider == "codex"
                    && let Err(e) = crate::provider::codex_home()
                {
                    problem = Some(e.to_string());
                }
                Ok(
                    json!({"lab":name,"mode":self.settings.mode,"tasks":self.tasks.len(),"runs":self.runs,"director_runs":self.rounds,"commit":commit,"root":root,
 "account":if owner{"operator"}else{"reader"},"allowed":allowed,"active":self.tasks.iter().filter(|t|t.run.is_some()).count(),"waiting":self.tasks.iter().filter(|t|t.problem.is_some()).count(),"inbox":self.inbox(root,&commit),
 "problem":problem}),
                )
            }
            ["show", "strategy"] => {
                let text = self.current_strategy();
                let assigned = self
                    .last_assignment()
                    .filter(|t| text.is_some() && t.choice["strategy"].as_str() == text);
                Ok(json!({"text":text,"task":assigned.map(|t|&t.id)}))
            }
            ["show", "comparison"] => self.comparison(root, &commit, None),
            ["show", "comparison", key] => self.comparison(root, &commit, Some(key)),
            ["show", "assignments"] => Ok(self.recent()),
            ["show", "selection"] => Ok(json!(
                self.plan(store::load(root, &commit)?.as_ref(), &commit)
            )),
            ["show", id, tail @ ..] if id.starts_with("T-") => {
                let task = self
                    .tasks
                    .iter()
                    .find(|t| t.id == *id)
                    .context("과제 없음")?;
                if tail == ["--review"] {
                    if specified
                        && let Some(merged) = &task.candidate
                        && !store::load(root, &commit)?.commits.contains_key(merged)
                    {
                        return Ok(json!({"review":null}));
                    }
                    return Ok(json!({"review":task.review_view()}));
                }
                if let ["--diff", seq] = tail {
                    let seq = seq.parse::<u64>()?;
                    ensure!(
                        task.history
                            .iter()
                            .any(|e| e["seq"] == seq && e["has_diff"] == true),
                        "검토한 변경이 있는 이력 번호 필요"
                    );
                    return Ok(json!({"task":id,"diff_seq":seq}));
                }
                let opts = crate::control::options(tail, &["history", "limit", "cursor"])?;
                let mut v = task.detail();
                v["mentions"] = json!(self.mentions(task));
                v["mentioned_by"] = json!(self.mentioned_by(id));
                if opts.contains_key("history") {
                    if let Some(event) = task.approval() {
                        v["review_start_seq"] =
                            task.approval_advice(event).unwrap_or(event)["seq"].clone();
                    }
                    let page = crate::control::page(task.history.clone(), &opts)?;
                    v["history"] = page["items"].clone();
                    for event in v["history"].as_array_mut().unwrap() {
                        event["links"] = task.links(name, event);
                    }
                    v["next"] = page["next"].clone();
                }
                Ok(v)
            }
            ["show", id] if id.starts_with("R-") => {
                Ok(json!(self.requests.get(*id).context("요청 없음")?))
            }
            ["recheck", id, tail @ ..] => self.recheck(root, &commit, id, tail),
            ["reply", id, tail @ ..] => {
                let r = self.reply(id, tail)?;
                self.refresh_targets(store::load(root, &commit)?.as_ref());
                Ok(r)
            }
            ["show", "settings"] => {
                let mut data = json!(self.settings);
                data["usage"] = json!({
                    "researchers": self.usage(RESEARCHER),
                    "experiments": self.active_experiment_count(),
                    "reviewers": self.usage(REVIEWER)
                });
                for role in [DIRECTOR, RESEARCHER, REVIEWER] {
                    data["role_models"][role] = self.settings.role_model(role);
                }
                Ok(data)
            }
            ["show", "instructions", role] => {
                let mut view = self.settings.instructions(role)?;
                view["launch"] = json!(crate::provider::LAUNCH);
                view["role_model"] = self.settings.role_model(role);
                Ok(view)
            }
            ["show", "research-goal" | "intent"] => {
                let goal = if specified
                    && commit != store::head(root)?
                    && store::at(root, &commit, "research_goal.md").is_err()
                {
                    store::at(root, &commit, "intent.md")?
                } else {
                    store::research_goal(root, &commit)?
                };
                Ok(json!({"text":goal,"commit":commit}))
            }
            ["show", "graph", rest @ ..] if rest.len() <= 2 => {
                self.graph(store::load(root, &commit)?.as_ref(), &commit, rest)
            }
            ["show", "index"] => {
                Ok(json!({"text":store::at(root,&commit,"index.md")?,"commit":commit}))
            }
            ["list", kind, rest @ ..] => self.list(kind, rest, name, root, &commit, owner),
            ["set", rest @ ..] => self.configure(rest, root, &commit),
            [op @ ("propose" | "edit" | "delete"), id, rest @ ..] => {
                self.change_proposal(op, id, rest, root, &commit)
            }
            ["show", id] if id.starts_with("P-") => self.proposal_view(id, owner),
            ["show", id] | ["show", id, "--links" | "--review"] => {
                let basis = commit.clone();
                let requested = *id;
                let snapshot = store::load(root, &basis)?;
                let id = if requested.contains('@') {
                    commit = store::historical(root, &basis, requested)?.0;
                    store::reference(requested)?.0
                } else {
                    requested
                };
                // 문서 판본이 같아도 나중 과제의 판단이나 소속 가설이 추가됐을 수 있다.
                let records = store::load(root, &commit)?;
                if let Some(e) = records.problems.get(id) {
                    bail!("{e}")
                }
                if words.get(2) == Some(&"--review") {
                    let doc = records.get(id).context("기록 없음")?;
                    // 문서를 가장 최근에 바꾼 판본에 한정한다. 처음 등록한 과제와 다를 수 있다.
                    let review = records
                        .last_edit
                        .get(&doc.path)
                        .and_then(|edit| {
                            self.tasks.iter().rev().find(|task| {
                                task.done()
                                    && task.candidate.as_ref().and_then(|c| records.commits.get(c))
                                        == Some(edit)
                            })
                        })
                        .and_then(|task| task.review_view());
                    return Ok(json!({"review":review}));
                }
                let mut v = self.document(id, &records, &commit, name, owner)?;
                // 원문은 인용한 판본으로 고정하되, 그 뒤에 등록된 인용처는 조회 기준에서 구한다.
                v["links_commit"] = json!(basis);
                // 소속 카드의 제목과 판정은 records와 같은 시점에서만 연다.
                v["related_commit"] = json!(commit);
                if requested != id {
                    if commit != basis {
                        v["recheck"] =
                            json!(records.provenance[id].changes_at(&snapshot.withdrawn));
                        for group in v["arguments"].as_object_mut().unwrap().values_mut() {
                            for link in group.as_array_mut().unwrap() {
                                let (target, _, _) = store::reference(
                                    link["ref"].as_str().context("인용 ID 필요")?,
                                )?;
                                crate::evidence::annotate(
                                    link,
                                    snapshot.get(target).context("조회 시점의 인용 기록 없음")?,
                                );
                            }
                        }
                    }
                    let citations = snapshot
                        .provenance
                        .get(id)
                        .into_iter()
                        .flat_map(|t| &t.used_by);
                    v["used_by"] = json!(
                        citations
                            .filter(|edge| {
                                let key = edge["ref"].as_str().unwrap_or("");
                                key == requested
                                    || key.split_once('#').is_some_and(|(doc, _)| doc == requested)
                            })
                            .collect::<Vec<_>>()
                    );
                    let route: String =
                        form_urlencoded::byte_serialize(requested.as_bytes()).collect();
                    v["links_url"] = json!(format!("/?lab={name}&id={route}&at={basis}"));
                    v["reference"] = json!(requested);
                }
                v["causal"] = records[id]
                    .meta
                    .get("x-rf-causal")
                    .cloned()
                    .unwrap_or(json!([]));
                for link in v["uses"].as_array_mut().into_iter().flatten() {
                    let (target, rev, _) =
                        store::reference(link["ref"].as_str().context("인용 ID 필요")?)?;
                    let meta = &records[target].meta;
                    crate::evidence::annotate(
                        link,
                        snapshot.get(target).context("조회 시점의 인용 기록 없음")?,
                    );
                    if meta["x-rf-rev"] == rev {
                        link["title"] = meta["title"].clone();
                    }
                }
                if words.len() == 3 {
                    // 본문·간접 인용 이력 없이 선택한 문서의 한 단계만 넘긴다.
                    v.as_object_mut().unwrap().retain(|key, _| {
                        matches!(
                            key.as_str(),
                            "id" | "type"
                                | "version"
                                | "title"
                                | "description"
                                | "commit"
                                | "url"
                                | "origin"
                                | "links_commit"
                                | "related_commit"
                                | "links_url"
                                | "reference"
                                | "questions"
                                | "hypotheses"
                                | "uses"
                                | "used_by"
                                | "causal"
                                | "evidence"
                                | "active"
                                | "restriction"
                                | "recheck"
                        )
                    });
                    return Ok(v);
                }
                v["text"] = json!(records[id].text);
                if let Some(summary) = self.origin_discovery(&records, id) {
                    v["origin_discovery"] = summary;
                }
                Ok(v)
            }
            _ => bail!("잘못된 명령"),
        }
    }
}
