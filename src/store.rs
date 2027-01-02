use anyhow::{Context, Result, ensure};
use std::{path::Path, process::Command};

pub fn git_command(dir: &Path) -> Command {
    let mut cmd = Command::new("git");
    cmd.current_dir(dir)
        .args([
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgSign=false",
        ])
        .env("GIT_TERMINAL_PROMPT", "0");
    cmd
}

pub fn git(dir: &Path, args: &[&str]) -> Result<String> {
    let out = git_command(dir)
        .args(args)
        .output()
        .context("Git 실행 실패")?;
    ensure!(out.status.success(), "Git {} 실패", args[0]);
    Ok(String::from_utf8(out.stdout)?)
}
// 작업 트리나 FETCH_HEAD를 바꾸지 않고 지정한 객체 또는 참조만 가져온다.
pub fn fetch(root: &Path, work: &Path, refs: &[&str]) -> Result<()> {
    let mut args = vec![
        "fetch",
        "-q",
        "--atomic",
        "--no-tags",
        "--no-write-fetch-head",
        "--no-auto-maintenance",
        root.to_str().context("저장소 경로")?,
    ];
    args.extend_from_slice(refs);
    git(work, &args)?;
    Ok(())
}

pub fn head(dir: &Path) -> Result<String> {
    Ok(
        git(dir, &["rev-parse", "--verify", "refs/heads/main^{commit}"])?
            .trim()
            .to_owned(),
    )
}

use anyhow::bail;
use regex::Regex;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    io::{BufRead, BufReader, Read, Write},
    process::Stdio,
    sync::LazyLock,
};

pub const REQUIRED: [&str; 7] = [
    "research_goal.md",
    "index.md",
    "research/index.md",
    "research/questions/index.md",
    "research/hypotheses/index.md",
    "research/literature/index.md",
    "research/experiments/index.md",
];

pub fn oid(s: &str) -> bool {
    matches!(s.len(), 40 | 64) && s.bytes().all(|c| c.is_ascii_hexdigit())
}
fn markdown(text: String) -> String {
    if text.contains('\r') {
        text.replace("\r\n", "\n")
    } else {
        text
    }
}
pub fn at(dir: &Path, rev: &str, path: &str) -> Result<String> {
    ensure!(oid(rev), "잘못된 판본");
    git(dir, &["show", &format!("{rev}:{path}")])
        .map(markdown)
        .with_context(|| format!("{path} 판본 없음"))
}
pub fn header(text: &str) -> Result<(Value, &str)> {
    let (meta, body) = text
        .strip_prefix("---\n")
        .and_then(|s| s.split_once("\n---\n"))
        .context("YAML 머리말 필요")?;
    let yaml: serde_yaml_ng::Value =
        serde_yaml_ng::from_str(meta).map_err(|e| anyhow::anyhow!("YAML 형식 오류 · {e}"))?;
    let v = serde_json::to_value(yaml)?;
    for key in ["title", "description"] {
        string(&v, key)?;
    }
    ensure!(!body.trim().is_empty(), "본문이 비었습니다");
    Ok((v, body))
}
fn string<'a>(v: &'a Value, key: &str) -> Result<&'a str> {
    v[key]
        .as_str()
        .filter(|s| !s.trim().is_empty())
        .with_context(|| format!("{key} 문자열 필요"))
}
fn strings(v: &Value, k: &str) -> Result<Vec<String>> {
    let list = v[k].as_array().with_context(|| format!("{k} 목록 필요"))?;
    let mut unique = BTreeSet::new();
    let mut result = vec![];
    for entry in list {
        let id = entry.as_str().context("문자열 ID 필요")?;
        ensure!(
            !id.trim().is_empty() && unique.insert(id),
            "{k} 중복 또는 빈 ID"
        );
        result.push(id.to_owned());
    }
    Ok(result)
}
pub fn research_goal(root: &Path, rev: &str) -> Result<String> {
    let text = at(root, rev, "research_goal.md")?;
    let (h, _) = header(&text).context("research_goal.md 원문과 목적 필요")?;
    ensure!(h["type"] == "Intent", "research_goal.md type 오류");
    Ok(text)
}

// 실험 기록에 귀속되는 파일만 문서 외에 허용한다.
pub fn artifact_owner(path: &str) -> Option<&str> {
    let (id, tail) = path
        .strip_prefix("research/experiments/")?
        .split_once('/')?;
    let table = !tail.contains('/') && tail.ends_with(".csv");
    (id.starts_with("EXP-") && IDENT.is_match(id) && (tail.starts_with("code/") || table))
        .then_some(id)
}

fn files(root: &Path, rev: &str) -> Result<BTreeMap<String, String>> {
    ensure!(oid(rev), "잘못된 판본");
    let tree = git(
        root,
        &[
            "ls-tree",
            "-rz",
            rev,
            "--",
            "research_goal.md",
            "index.md",
            "research",
        ],
    )?;
    let mut result = BTreeMap::new();
    let mut batch = Blobs::new(root)?;
    for row in tree.split_terminator('\0') {
        let (info, path) = row.split_once('\t').context("Git 트리 형식")?;
        ensure!(
            info.starts_with("100644 blob ") || info.starts_with("100755 blob "),
            "{path} 일반 파일 필요"
        );
        if path.ends_with(".md") && artifact_owner(path).is_none() {
            result.insert(
                path.to_string(),
                batch.read(info.split_whitespace().last().unwrap(), path)?,
            );
        }
    }
    Ok(result)
}

// 한 번의 조회에서 필요한 문서만 같은 Git 프로세스에서 읽는다.
struct Blobs {
    child: std::process::Child,
    output: Option<BufReader<std::process::ChildStdout>>,
}
impl Blobs {
    fn new(root: &Path) -> Result<Self> {
        let mut child = git_command(root)
            .args(["cat-file", "--batch"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        let output = BufReader::new(child.stdout.take().unwrap());
        Ok(Self {
            child,
            output: Some(output),
        })
    }
    fn read(&mut self, hash: &str, path: &str) -> Result<String> {
        ensure!(oid(hash), "Git 파일 ID 오류");
        writeln!(self.child.stdin.as_mut().unwrap(), "{hash}")?;
        let mut line = String::new();
        let output = self.output.as_mut().unwrap();
        output.read_line(&mut line)?;
        let mut info = line.split_whitespace();
        ensure!(
            info.next() == Some(hash) && info.next() == Some("blob"),
            "{path} 원문 확인 실패"
        );
        let n = info.next().context("Git 크기")?.parse::<usize>()?;
        ensure!(n <= 8 * 1024 * 1024, "{path} 문서 크기 초과");
        let mut buf = vec![0; n + 1];
        output.read_exact(&mut buf)?;
        ensure!(buf.pop() == Some(b'\n'), "Git 응답 형식");
        Ok(markdown(String::from_utf8(buf)?))
    }
}
impl Drop for Blobs {
    fn drop(&mut self) {
        drop(self.child.stdin.take());
        drop(self.output.take());
        let _ = self.child.wait();
    }
}

// 한 판본을 검사하는 동안 과거 문서 경로는 한 번만 조사한다.
// 파일마다 최신순을 보존해야 정정 당시에 이미 있던 결과만 대조할 수 있다.
pub struct History<'a> {
    root: &'a Path,
    paths: BTreeMap<String, Vec<String>>,
    headers: BTreeMap<String, Vec<Value>>,
    batch: Option<Blobs>,
}
impl<'a> History<'a> {
    fn new(root: &'a Path, rev: &str, records: &mut Records) -> Result<Self> {
        // 코드만 반영한 과제도 최신 판단에 포함한다. 문서 판본은 Markdown만 추적한다.
        let log = git(
            root,
            &[
                "log",
                "--first-parent",
                "--no-renames",
                "--raw",
                "--no-abbrev",
                "-z",
                "--format=%H",
                rev,
            ],
        )?;
        let mut paths = BTreeMap::<String, Vec<String>>::new();
        let mut rows = log.split_terminator('\0');
        let mut commit = "";
        while let Some(row) = rows.next() {
            if oid(row) {
                commit = row;
                records
                    .commits
                    .insert(row.to_owned(), records.commits.len());
                continue;
            }
            let name = rows.next().context("Git 이력 경로 누락")?;
            if !name.starts_with("research/") || !name.ends_with(".md") {
                continue;
            }
            let mut info = row.split_whitespace();
            let blob = info.nth(3).context("Git 이력 형식")?;
            let change = info.next().context("Git 변경 종류")?;
            if change == "D" {
                continue;
            }
            records
                .last_edit
                .entry(name.into())
                .or_insert(*records.commits.get(commit).context("Git 이력 판본 누락")?);
            paths.entry(name.into()).or_default().push(blob.into());
            if change == "A" {
                // 최신순이므로 맨 마지막 추가가 최초 등록이다.
                records.first_added.insert(name.into(), commit.into());
            }
        }
        Ok(Self {
            root,
            paths,
            headers: BTreeMap::new(),
            batch: None,
        })
    }
    pub fn versions(&mut self, id: &str) -> Result<&[Value]> {
        let path = path_for(id)?;
        if self.batch.is_none() {
            self.batch = Some(Blobs::new(self.root)?);
        }
        if !self.headers.contains_key(id) {
            let mut versions = Vec::new();
            for hash in self.paths.get(&path).into_iter().flatten() {
                let text = self.batch.as_mut().unwrap().read(hash, &path)?;
                if let Ok((meta, _)) = header(&text)
                    && meta["x-rf-id"] == id
                {
                    versions.push(meta);
                }
            }
            self.headers.insert(id.into(), versions);
        }
        Ok(&self.headers[id])
    }
    pub fn find(&mut self, link: &str) -> Result<&Value> {
        let (id, _, _) = reference(link)?;
        version(self.versions(id)?, link)
    }
}
pub fn version<'a>(versions: &'a [Value], link: &str) -> Result<&'a Value> {
    let (id, num, result) = reference(link)?;
    let meta = versions
        .iter()
        .find(|v| v["x-rf-id"] == id && v["x-rf-rev"] == num)
        .with_context(|| format!("{link} 판본 없음"))?;
    check_result(meta, result)?;
    Ok(meta)
}

#[derive(Debug)]
pub struct Record {
    pub path: String,
    pub meta: Value,
    pub text: String,
    pub related: BTreeSet<String>,
}
impl Record {
    pub fn kind(&self) -> &str {
        self.meta["type"].as_str().unwrap()
    }
    pub fn lists_result(&self, id: &Value) -> bool {
        self.meta["x-rf-results"]
            .as_array()
            .is_some_and(|ids| ids.contains(id))
    }
    pub fn questions(&self) -> impl Iterator<Item = &str> {
        self.meta["x-rf-questions"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
    }
    pub fn describe(&self, id: &str, commit: &str, lab: &str) -> Value {
        json!({"id":id,"type":self.kind(),"path":self.path,"title":self.meta["title"],"description":self.meta["description"],
   "version":self.meta["x-rf-rev"],
   "assessment":self.meta["x-rf-assessment"],"answer":self.meta["x-rf-answer"],"open":self.meta["x-rf-open"],
   "uses":self.meta.get("x-rf-uses").cloned().unwrap_or(json!([])),"evidence":self.meta["x-rf-evidence"],"hold":self.meta["x-rf-hold"],"related":self.related,
   "commit":commit,"url":format!("/?lab={lab}&id={id}&at={commit}")})
    }
}
#[derive(Default)]
pub struct Records {
    pub first_added: BTreeMap<String, String>,
    pub rows: BTreeMap<String, Record>,
    pub problems: BTreeMap<String, String>,
    // 조회한 main 판본에서 0이 가장 최근이다. 시각과 과제 번호는 병합 순서를 보장하지 않는다.
    pub commits: BTreeMap<String, usize>,
    pub last_edit: BTreeMap<String, usize>,
    pub provenance: BTreeMap<String, crate::evidence::Trace>,
    pub withdrawn: BTreeMap<String, String>,
}
impl std::ops::Deref for Records {
    type Target = BTreeMap<String, Record>;
    fn deref(&self) -> &Self::Target {
        &self.rows
    }
}
impl Records {
    pub fn problem(&self) -> Option<String> {
        self.problems.values().next().cloned()
    }
}
pub fn key_from_path(path: &str) -> &str {
    let file = path.strip_suffix("/experiment.md").unwrap_or(path);
    file.rsplit('/').next().unwrap().trim_end_matches(".md")
}
static LINK: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\]\(([^)\n]+)\)").unwrap());
static IDENT: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^(?:Q|H|EXP|LIT)-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$").unwrap());
pub(crate) fn resolve(from: &str, target: &str) -> Option<String> {
    let target = target.split('#').next()?.split('?').next()?;
    if !target.ends_with(".md") || target.contains("://") {
        return None;
    }
    let mut path: Vec<_> = from.split('/').collect();
    path.pop();
    for part in target.split('/') {
        match part {
            "." => {}
            ".." => {
                path.pop()?;
            }
            _ => path.push(part),
        }
    }
    Some(path.join("/"))
}
pub fn path_for(id: &str) -> Result<String> {
    ensure!(IDENT.is_match(id), "잘못된 x-rf-id");
    Ok(match id.split_once('-').unwrap().0 {
        "H" => format!("research/hypotheses/{id}.md"),
        "Q" => format!("research/questions/{id}.md"),
        "LIT" => format!("research/literature/{id}.md"),
        _ => format!("research/experiments/{id}/experiment.md"),
    })
}
fn parse_record(path: &str, text: &str) -> Result<(String, Record)> {
    let (meta, _) = header(text)?;
    let id = string(&meta, "x-rf-id")?.to_owned();
    ensure!(path_for(&id)? == path, "x-rf-id와 경로 불일치");
    ensure!(
        meta["x-rf-rev"].as_u64().is_some_and(|r| r > 0),
        "x-rf-rev 양의 정수 필요"
    );
    let mut related = BTreeSet::new();
    let kind = match id.split_once('-').unwrap().0 {
        "Q" => "Question",
        "H" => {
            let q = strings(&meta, "x-rf-questions")?;
            ensure!(!q.is_empty(), "x-rf-questions 필요");
            related.extend(q);
            ensure!(
                matches!(
                    string(&meta, "x-rf-evidence")?,
                    "미판별" | "조건부 지지" | "근거 상충" | "반증"
                ),
                "x-rf-evidence 오류"
            );
            string(&meta, "x-rf-assessment")?;
            ensure!(meta["x-rf-hold"].is_boolean(), "x-rf-hold 참거짓 필요");
            "Hypothesis"
        }
        "LIT" => {
            strings(&meta, "x-rf-results")?;
            "Literature"
        }
        _ => {
            if meta.get("x-rf-results").is_some() {
                strings(&meta, "x-rf-results")?;
            }
            "Experiment"
        }
    };
    // 인과 질문이나 예측을 직접 명시했을 때만 그린다. 인용만으로 인과를 추론하지 않는다.
    if let Some(pairs) = meta.get("x-rf-causal") {
        for pair in pairs.as_array().context("x-rf-causal 목록 필요")? {
            string(pair, "cause").context("x-rf-causal")?;
            string(pair, "effect").context("x-rf-causal")?;
            if pair.get("result").is_some() {
                check_result(&meta, Some(string(pair, "result")?)).context("x-rf-causal")?;
            }
        }
    }
    ensure!(meta["type"] == kind, "type과 ID 불일치");
    Ok((
        id,
        Record {
            path: path.to_owned(),
            meta,
            text: text.to_string(),
            related,
        },
    ))
}
pub fn reference(s: &str) -> Result<(&str, u64, Option<&str>)> {
    let (name, result) = s.split_once('#').map_or((s, None), |(a, b)| (a, Some(b)));
    let (id, rev) = name.split_once('@').context("ID@판본 필요")?;
    let r = rev.parse::<u64>()?;
    ensure!(
        r > 0 && rev == r.to_string() && IDENT.is_match(id),
        "유효하지 않은 판본"
    );
    Ok((id, r, result))
}
fn check_result(meta: &Value, result: Option<&str>) -> Result<()> {
    if let Some(key) = result {
        ensure!(
            strings(meta, "x-rf-results")?.iter().any(|r| r == key),
            "x-rf-results에 결과 {key} 없음"
        )
    }
    Ok(())
}
pub fn historical(root: &Path, base: &str, s: &str) -> Result<(String, String)> {
    let (id, r, result) = reference(s)?;
    let path = path_for(id)?;
    let log = git(
        root,
        &["log", "--format=%H", "--first-parent", base, "--", &path],
    )?;
    for commit in log.lines() {
        if let Ok(doc) = at(root, commit, &path)
            && let Ok((v, _)) = header(&doc)
            && v["x-rf-id"] == id
            && v["x-rf-rev"] == r
        {
            check_result(&v, result)?;
            return Ok((commit.to_owned(), doc));
        }
    }
    bail!("{s} 판본 없음")
}
// 같은 커밋의 문서와 인용 관계만 재사용한다. 과제 상태와 권한은 매번 따로 읽는다.
use std::{cell::RefCell, path::PathBuf, rc::Rc};
struct Snapshot {
    root: PathBuf,
    commit: String,
    records: Rc<Records>,
}
thread_local! {
    static RECENT: RefCell<Vec<Snapshot>> = const { RefCell::new(Vec::new()) };
}
pub fn load(root: &Path, rev: &str) -> Result<Rc<Records>> {
    RECENT.with_borrow_mut(|entries| {
        if let Some(i) = entries
            .iter()
            .position(|e| e.root == root && e.commit == rev)
        {
            entries[..=i].rotate_right(1);
            return Ok(Rc::clone(&entries[0].records));
        }
        let mut docs = files(root, rev)?;
        // 이름을 바꾸기 전의 인용과 제출본은 당시의 색인으로 읽는다. 현재 main에는 새 경로만 허용한다.
        if !docs.contains_key(REQUIRED[0]) && rev != head(root)? {
            let text = at(root, rev, "intent.md")?;
            docs.insert("intent.md".into(), text);
            let mut required = REQUIRED;
            required[0] = "intent.md";
            return Ok(Rc::new(snapshot(root, rev, docs, required)?));
        }
        let records = Rc::new(snapshot(root, rev, docs, REQUIRED)?);
        if records.problem().is_none() {
            entries.insert(
                0,
                Snapshot {
                    root: root.to_owned(),
                    commit: rev.to_owned(),
                    records: Rc::clone(&records),
                },
            );
            entries.truncate(4);
        }
        Ok(records)
    })
}

// 제출한 파일은 작업 사본에서, 그 안에서 인용한 과거 판본은 검토된 main에서 읽는다.
pub fn submission(root: &Path, base: &str, work: &Path, sha: &str) -> Result<Records> {
    snapshot(root, base, files(work, sha)?, REQUIRED)
}

fn snapshot(
    root: &Path,
    rev: &str,
    docs: BTreeMap<String, String>,
    required: [&str; 7],
) -> Result<Records> {
    for p in required {
        ensure!(docs.contains_key(p), "{p} 필수 경로 없음")
    }
    let mut links: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let mut records = Records::default();
    for (path, text) in &docs {
        // 이전 연구실의 비교 기록은 보존하되 연구 문서나 운영 조건으로 읽지 않는다.
        if path == "research/ranking.md" {
            continue;
        }
        for link in LINK.captures_iter(text) {
            if let Some(dest) = resolve(path, &link[1]) {
                if !docs.contains_key(&dest) {
                    let msg = format!("{path} 링크 오류 · {}", &link[1]);
                    ensure!(!required.contains(&path.as_str()), "{msg}");
                    records
                        .problems
                        .insert(key_from_path(path).to_string(), msg);
                }
                links.entry(path.clone()).or_default().insert(dest);
            }
        }
        if required.contains(&path.as_str()) {
            continue;
        }
        let (id, r) = match parse_record(path, text) {
            Ok(pair) => pair,
            Err(e) => {
                records
                    .problems
                    .insert(key_from_path(path).to_string(), format!("{path} · {e}"));
                continue;
            }
        };
        ensure!(records.rows.insert(id, r).is_none(), "{path} 중복 x-rf-id");
    }
    let (root_index, _) = header(&docs["index.md"]).context("index.md 머리말")?;
    ensure!(
        root_index["okf_version"] == "0.3",
        "index.md okf_version 필요"
    );
    ensure!(
        header(&docs[required[0]])
            .context("research_goal.md 본문 필요")?
            .0["type"]
            == "Intent",
        "research_goal.md type 오류"
    );
    for p in required {
        if p == "index.md" {
            continue;
        }
        let idx = if p == "research/index.md" || p == required[0] {
            "index.md"
        } else {
            "research/index.md"
        };
        ensure!(
            links.get(idx).is_some_and(|s| s.contains(p)),
            "{idx} · {p} 링크 필요"
        )
    }
    let mut history = History::new(root, rev, &mut records)?;
    let mut edges = vec![];
    for (id, r) in &records.rows {
        let check = (|| -> Result<()> {
            let index = format!("research/{}/index.md", r.path.split('/').nth(1).unwrap());
            ensure!(
                links.get(&index).is_some_and(|s| s.contains(&r.path)),
                "{index} · {} 링크 필요",
                r.path
            );
            for q in r.questions() {
                ensure!(
                    records.get(q).is_some_and(|x| x.kind() == "Question"),
                    "{} x-rf-questions {q}",
                    r.path
                );
                edges.push((id.clone(), q.to_owned()));
            }
            if r.kind() == "Question" {
                // 질문의 변화는 본문 링크로도 이어진다. 인용한 근거로 계산하지 않는다.
                for path in links.get(&r.path).into_iter().flatten() {
                    let other = key_from_path(path);
                    if id != other
                        && records
                            .get(other)
                            .is_some_and(|q| q.kind() == "Question" && &q.path == path)
                    {
                        edges.push((id.clone(), other.to_owned()));
                    }
                }
                for key in ["x-rf-answer", "x-rf-open"] {
                    if r.meta.get(key).is_some() {
                        string(&r.meta, key)?;
                    }
                }
            }
            for k in ["x-rf-uses", "x-rf-changes"] {
                let Some(v) = r.meta.get(k) else { continue };
                for item in v
                    .as_array()
                    .with_context(|| format!("{} {k} 목록", r.path))?
                {
                    let s = item["ref"].as_str().unwrap_or("");
                    let msg = || format!("{} {k} · {s}", r.path);
                    let (other, num, result) = reference(s).with_context(msg)?;
                    let target = records.get(other).with_context(msg)?;
                    if k == "x-rf-uses" {
                        ensure!(
                            matches!(
                                item["role"].as_str(),
                                Some("전제" | "반례" | "원자료" | "발상")
                            ) && (target.kind() != "Literature" || result.is_some()),
                            "{}",
                            msg()
                        );
                        ensure!(
                            links.get(&r.path).is_some_and(|l| l.contains(&target.path)),
                            "{} 상대 링크 필요",
                            msg()
                        );
                        if r.kind() == "Hypothesis" && item["role"] != "발상" {
                            ensure!(
                                item["argument"].as_u64().is_some_and(|n| n > 0),
                                "{} · 논증 번호 argument 필요",
                                msg()
                            );
                        }
                        edges.push((id.clone(), other.to_owned()))
                    } else {
                        ensure!(
                            matches!(item["kind"].as_str(), Some("정정" | "철회" | "무효"))
                                && other == id
                                && matches!(r.kind(), "Experiment" | "Literature")
                                && num < r.meta["x-rf-rev"].as_u64().unwrap(),
                            "{}",
                            msg()
                        );
                    }
                    if target.meta["x-rf-rev"] == num {
                        check_result(&target.meta, result).with_context(msg)?;
                    } else {
                        history.find(s).with_context(|| format!("{} · main에 반영된 판본과 결과를 확인하세요. 초안은 정정 대상이 아닙니다",msg()))?;
                    }
                }
            }
            Ok(())
        })();
        if let Err(e) = check {
            records.problems.insert(id.clone(), format!("{e:#}"));
        }
    }
    for (id, other) in edges {
        records
            .rows
            .get_mut(&id)
            .unwrap()
            .related
            .insert(other.clone());
        records.rows.get_mut(&other).unwrap().related.insert(id);
    }
    // 직접 연결된 문서가 파싱되지 않았으면 링크가 있어도 검토 근거로 쓸 수 없다.
    let invalid = &records.problems;
    let mut invalid_links = Vec::new();
    for (id, r) in &records.rows {
        if let Some(other) = links
            .get(&r.path)
            .into_iter()
            .flatten()
            .map(|p| key_from_path(p))
            .find(|id| invalid.contains_key(*id))
        {
            invalid_links.push((
                id.clone(),
                format!("{} · 연결된 기록 오류 {other} · {}", r.path, invalid[other]),
            ));
        }
    }
    for (id, reason) in invalid_links {
        records.problems.entry(id).or_insert(reason);
    }
    crate::evidence::trace(&mut history, &mut records)?;
    Ok(records)
}
