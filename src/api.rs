use crate::store::{self, git, head};
use anyhow::{Context, Result, bail, ensure};
use rusqlite::{Connection, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    env, fs,
    path::{Path, PathBuf},
};

pub const RESEARCHER: &str = "researcher";
pub const REVIEWER: &str = "research-reviewer";
pub fn prompt(role: &str) -> Result<&'static str> {
    match role {
        RESEARCHER => Ok(include_str!("../content/prompts/researcher.md")),
        REVIEWER => Ok(include_str!("../content/prompts/research-reviewer.md")),
        _ => bail!("알 수 없는 역할"),
    }
}
#[derive(Deserialize)]
pub struct Command {
    lab: Option<String>,
    args: Vec<String>,
}

use crate::control::{Proposal, Settings};
#[derive(Serialize, Deserialize, Default)]
#[serde(default)]
pub struct Lab {
    pub settings: Settings,
    pub proposals: BTreeMap<String, Proposal>,
}

pub struct ServerState {
    db: Connection,
    labs: BTreeMap<String, PathBuf>,
    operator: String,
    _lock: fs::File,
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
        let mut labs = BTreeMap::new();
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
        }
        Ok(Self {
            db,
            labs,
            operator,
            _lock: lock,
        })
    }
    pub fn execute(&mut self, token: &str, input: Command) -> Result<Value> {
        let owner = token == self.operator;
        ensure!(
            owner || (!token.is_empty() && env::var("ORF_READER").as_deref() == Ok(token)),
            "인증 실패"
        );
        let name = input
            .lab
            .or_else(|| (self.labs.len() == 1).then(|| self.labs.keys().next().unwrap().clone()))
            .context("--lab으로 연구실을 선택하세요")?;
        let root = self.labs.get(&name).context("연구실 없음")?;
        let tx = self
            .db
            .transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        let raw = tx.query_row("SELECT data FROM lab WHERE name=?", [&name], |r| {
            r.get::<_, String>(0)
        })?;
        let mut lab: Lab = serde_json::from_str(&raw)?;
        let result = lab.apply(&name, root, &input.args, owner)?;
        let new = serde_json::to_string(&lab)?;
        if new != raw {
            tx.execute("UPDATE lab SET data=? WHERE name=?", [&new, &name])?;
        }
        tx.commit()?;
        Ok(result)
    }
}
impl Lab {
    fn apply(&mut self, name: &str, root: &Path, args: &[String], owner: bool) -> Result<Value> {
        let mut commit = head(root)?;
        let args = if args.len() >= 2 && args[args.len() - 2] == "--at" {
            let id = args.last().unwrap();
            ensure!(
                args[0] == "show"
                    && store::oid(id)
                    && git(root, &["merge-base", "--is-ancestor", id, &commit]).is_ok(),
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
                "status", "show", "list", "set", "propose", "edit", "delete", "reply",
            ]
        } else {
            vec!["status", "show", "list"]
        };
        ensure!(
            words.first().is_some_and(|s| allowed.contains(s)),
            "허용되지 않은 명령"
        );
        let usage = json!({"researchers":0,"experiments":0,"reviewers":0});
        match words.as_slice() {
            ["status"] => Ok(
                json!({"lab":name,"mode":self.settings.mode,"tasks":0,"runs":0,"commit":commit,"root":root,
 "account":if owner{"operator"}else{"reader"},"allowed":allowed,"active":0,"waiting":0,"inbox":[],
 "problem":store::load(root,&commit).err().map(|e|e.to_string())}),
            ),
            ["show", "settings"] => {
                let mut data = json!(self.settings);
                data["usage"] = usage;
                Ok(data)
            }
            ["show", "instructions", role] => self.settings.instructions(role),
            ["show", "intent"] => Ok(json!({"text":store::intent(root,&commit)?,"commit":commit})),
            ["show", "index"] => {
                Ok(json!({"text":store::at(root,&commit,"index.md")?,"commit":commit}))
            }
            ["list", kind, rest @ ..] => self.list(kind, rest, name, root, &commit, owner),
            ["set", rest @ ..] => self.configure(rest, root, &commit),
            [op @ ("propose" | "edit" | "delete"), id, rest @ ..] => {
                self.change_proposal(op, id, rest, root, &commit)
            }
            ["show", id] if id.starts_with("P-") => {
                Ok(self.proposals.get(*id).context("단서 없음")?.view(owner))
            }
            ["show", id] => {
                let id = if id.contains('@') {
                    commit = store::historical(root, &commit, id)?.0;
                    store::reference(id)?.0
                } else {
                    *id
                };
                let records = store::load(root, &commit)?;
                let mut v = self.document(id, &records, &commit, name, owner)?;
                v["text"] = json!(records[id].text);
                Ok(v)
            }
            _ => bail!("잘못된 명령"),
        }
    }
}
