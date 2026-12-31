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

pub const REQUIRED: [&str; 8] = [
    "intent.md",
    "index.md",
    "research/index.md",
    "research/ranking.md",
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
pub fn intent(root: &Path, rev: &str) -> Result<String> {
    let text = at(root, rev, "intent.md")?;
    let (h, _) = header(&text).context("intent.md 원문과 목적 필요")?;
    ensure!(h["type"] == "Intent", "intent.md type 오류");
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
            "intent.md",
            "index.md",
            "research",
        ],
    )?;
    let mut result = BTreeMap::new();
    let mut child = Command::new("git")
        .args(["cat-file", "--batch"])
        .current_dir(root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let mut input = child.stdin.take().unwrap();
    let mut output = BufReader::new(child.stdout.take().unwrap());
    let read = (|| -> Result<()> {
        for row in tree.split_terminator('\0') {
            let (info, path) = row.split_once('\t').context("Git 트리 형식")?;
            ensure!(
                info.starts_with("100644 blob ") || info.starts_with("100755 blob "),
                "{path} 일반 파일 필요"
            );
            if !path.ends_with(".md") || artifact_owner(path).is_some() {
                continue;
            }
            writeln!(input, "{}", info.split_whitespace().last().unwrap())?;
            let mut details = String::new();
            output.read_line(&mut details)?;
            let n = details
                .split_whitespace()
                .last()
                .context("Git 크기")?
                .parse::<usize>()?;
            ensure!(n <= 8 * 1024 * 1024, "{path} 문서 크기 초과");
            let mut buf = vec![0; n + 1];
            output.read_exact(&mut buf)?;
            buf.pop();
            result.insert(path.to_string(), markdown(String::from_utf8(buf)?));
        }
        Ok(())
    })();
    drop(input);
    drop(output);
    let status = child.wait()?;
    read?;
    ensure!(status.success(), "Git 원문 확인 실패");
    Ok(result)
}

#[derive(Debug)]
pub struct Record {
    pub path: String,
    pub meta: Value,
    pub text: String,
    pub related: BTreeSet<String>,
    pub importance: usize,
    pub novelty: usize,
}
impl Record {
    pub fn kind(&self) -> &str {
        self.meta["type"].as_str().unwrap()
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
   "version":self.meta["x-rf-rev"],"importance":self.importance,"novelty":self.novelty,
   "uses":self.meta.get("x-rf-uses").cloned().unwrap_or(json!([])),"evidence":self.meta["x-rf-evidence"],"hold":self.meta["x-rf-hold"],"related":self.related,
   "commit":commit,"url":format!("/?lab={lab}&id={id}&at={commit}")})
    }
}
#[derive(Default)]
pub struct Records {
    pub rows: BTreeMap<String, Record>,
    pub problems: BTreeMap<String, String>,
    pub ranking_error: Option<String>,
    pub order: [Vec<String>; 2],
    pub provenance: BTreeMap<String, crate::evidence::Trace>,
}
impl std::ops::Deref for Records {
    type Target = BTreeMap<String, Record>;
    fn deref(&self) -> &Self::Target {
        &self.rows
    }
}
impl Records {
    pub fn problem(&self) -> Option<String> {
        self.problems
            .values()
            .next()
            .or(self.ranking_error.as_ref())
            .cloned()
    }
}
pub fn key_from_path(path: &str) -> &str {
    let file = path.strip_suffix("/experiment.md").unwrap_or(path);
    file.rsplit('/').next().unwrap().trim_end_matches(".md")
}
static LINK: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\]\(([^)\n]+)\)").unwrap());
static IDENT: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^(?:Q|H|EXP|LIT)-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$").unwrap());
fn resolve(from: &str, target: &str) -> Option<String> {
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
    ensure!(meta["type"] == kind, "type과 ID 불일치");
    Ok((
        id,
        Record {
            path: path.to_owned(),
            meta,
            text: text.to_string(),
            related,
            importance: 0,
            novelty: 0,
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
            "결과 없음"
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
pub fn ranking(text: &str) -> Result<[Vec<String>; 2]> {
    let rank = header(text).context("순위표 머리말 형식")?.0;
    ensure!(rank["type"] == "Ranking", "type 필요");
    Ok([
        strings(&rank, "x-rf-importance")?,
        strings(&rank, "x-rf-novelty")?,
    ])
}
pub fn load(root: &Path, rev: &str) -> Result<Records> {
    snapshot(root, rev, files(root, rev)?)
}

// 제출한 파일은 작업 사본에서, 그 안에서 인용한 과거 판본은 검토된 main에서 읽는다.
pub fn submission(root: &Path, base: &str, work: &Path, sha: &str) -> Result<Records> {
    snapshot(root, base, files(work, sha)?)
}

fn snapshot(root: &Path, rev: &str, docs: BTreeMap<String, String>) -> Result<Records> {
    for p in REQUIRED {
        ensure!(docs.contains_key(p), "{p} 필수 경로 없음")
    }
    let mut links: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let mut records = Records::default();
    for (path, text) in &docs {
        for link in LINK.captures_iter(text) {
            if let Some(dest) = resolve(path, &link[1]) {
                if !docs.contains_key(&dest) {
                    let msg = format!("{path} 링크 오류 · {}", &link[1]);
                    ensure!(!REQUIRED.contains(&path.as_str()), "{msg}");
                    records
                        .problems
                        .insert(key_from_path(path).to_string(), msg);
                }
                links.entry(path.clone()).or_default().insert(dest);
            }
        }
        if REQUIRED.contains(&path.as_str()) {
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
        header(&docs["intent.md"]).context("intent.md 본문 필요")?.0["type"] == "Intent",
        "intent.md type 오류"
    );
    for p in REQUIRED.into_iter().skip(1).chain(["intent.md"]) {
        if p == "index.md" {
            continue;
        }
        let idx = if p == "research/index.md" || p == "intent.md" {
            "index.md"
        } else {
            "research/index.md"
        };
        ensure!(
            links.get(idx).is_some_and(|s| s.contains(p)),
            "{idx} · {p} 링크 필요"
        )
    }
    // 머리말 오류가 있는 기록도 원래 순위의 자리를 차지한다.
    let ranking = (|| -> Result<()> {
        records.order = ranking(&docs["research/ranking.md"])?;
        let expected: BTreeSet<_> = docs
            .keys()
            .filter(|k| k.starts_with("research/hypotheses/H-"))
            .map(|s| key_from_path(s))
            .collect();
        for (axis, key) in ["x-rf-importance", "x-rf-novelty"].into_iter().enumerate() {
            let ids = &records.order[axis];
            ensure!(
                ids.iter().map(String::as_str).collect::<BTreeSet<_>>() == expected,
                "{key} 누락 또는 없는 가설"
            );
            for (i, id) in ids.iter().enumerate() {
                if let Some(r) = records.rows.get_mut(id) {
                    if key == "x-rf-importance" {
                        r.importance = i + 1
                    } else {
                        r.novelty = i + 1
                    }
                }
            }
        }
        Ok(())
    })();
    if let Err(e) = ranking {
        records.ranking_error = Some(format!("research/ranking.md · {e}"));
    }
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
                        historical(root, rev, s).with_context(msg)?;
                    }
                }
            }
            Ok(())
        })();
        if let Err(e) = check {
            records.problems.insert(id.clone(), e.to_string());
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
    crate::evidence::trace(root, rev, &mut records)?;
    Ok(records)
}
