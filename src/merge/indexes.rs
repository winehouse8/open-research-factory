//! 종류별 색인의 독립적인 링크 추가만 합친다. 작업 폴더와 Git index는 건드리지 않는다.
use crate::store::{self, git, git_command};
use anyhow::{Context, Result, ensure};
use std::{collections::BTreeSet, io::Write, path::Path, process::Stdio};

pub(super) fn merge_tree(root: &Path, base: &str, sub: &str) -> Result<String> {
    let output = git_command(root)
        .args([
            "merge-tree",
            "--write-tree",
            "--no-messages",
            "--name-only",
            "-z",
            base,
            sub,
        ])
        .output()?;
    ensure!(
        matches!(output.status.code(), Some(0 | 1)),
        "Git 병합 후보 계산 실패"
    );
    let result = String::from_utf8(output.stdout)?;
    let mut parts = result.split_terminator('\0');
    let mut tree = parts.next().context("병합 트리 누락")?.to_owned();
    ensure!(store::oid(&tree), "병합 트리 확인 실패");
    if output.status.success() {
        return Ok(tree);
    }

    let paths: Vec<_> = parts.collect();
    let conflict = || {
        format!(
            "통합 충돌 · {base} 기준으로 수정 필요 · {}",
            paths.join(", ")
        )
    };
    ensure!(
        !paths.is_empty() && paths.iter().all(|p| store::REQUIRED.contains(p)),
        "{}",
        conflict()
    );
    let ancestor = git(root, &["merge-base", "--all", base, sub])?;
    ensure!(store::oid(ancestor.trim()), "{}", conflict());
    for path in &paths {
        let read = |rev: &str| git(root, &["show", &format!("{rev}:{path}")]);
        let original = read(ancestor.trim()).with_context(conflict)?;
        let main = read(base).with_context(conflict)?;
        let incoming = read(sub).with_context(conflict)?;
        let combined = combine(path, &original, &main, &incoming).with_context(conflict)?;
        tree = replace_index(root, &tree, path, &combined)?;
    }
    Ok(tree)
}

fn combine(path: &str, original: &str, main: &str, incoming: &str) -> Option<String> {
    let dir = path.strip_prefix("research/")?.strip_suffix("/index.md")?;
    // 색인은 순위표와 달리 순서에 의미가 없다. 최신 설명과 순서는 그대로 둔다.
    let mut original_rows = original.lines().filter(|s| !s.trim().is_empty()).peekable();
    let mut combined = main.to_string();
    let mut seen = BTreeSet::new();
    for line in incoming.lines().filter(|s| !s.trim().is_empty()) {
        if original_rows.next_if_eq(&line).is_some() {
            continue;
        }
        let (id, link) = line.strip_prefix("- [")?.split_once("](")?;
        let (dest, _) = link.split_once(')')?;
        if store::path_for(id).ok()? != format!("research/{dir}/{dest}") || !seen.insert(id) {
            return None;
        }
        if main.lines().any(|prior| prior == line) {
            continue;
        }
        let target = format!("]({dest})");
        if main.contains(&target) || original.contains(&target) {
            return None;
        }
        if !combined.ends_with('\n') {
            combined.push('\n');
        }
        combined.push_str(line);
        combined.push('\n');
    }
    (original_rows.next().is_none() && !seen.is_empty()).then_some(combined)
}

// Git 객체만 만들어 변경한 색인부터 루트까지 트리 ID를 교체한다.
fn replace_index(root: &Path, tree: &str, path: &str, text: &str) -> Result<String> {
    let write = |args: &[&str], input: &str| -> Result<String> {
        let mut cmd = git_command(root)
            .args(args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        cmd.stdin.take().unwrap().write_all(input.as_bytes())?;
        let result = cmd.wait_with_output()?;
        let id = String::from_utf8(result.stdout)?.trim().to_owned();
        ensure!(
            result.status.success() && store::oid(&id),
            "색인 객체 생성 실패 · {path}"
        );
        Ok(id)
    };
    let mut id = write(&["hash-object", "-w", "--stdin"], text)?;
    let mut part = path;
    while !part.is_empty() {
        let (dir, name) = part.rsplit_once('/').unwrap_or(("", part));
        let entries = git(root, &["ls-tree", "-z", &format!("{tree}:{dir}")])?;
        let mut rows: Vec<_> = entries.split_terminator('\0').collect();
        let old = rows
            .iter_mut()
            .find(|row| row.split_once('\t').is_some_and(|(_, file)| file == name))
            .context("색인 트리 경로 없음")?;
        let kind = if part == path {
            "100644 blob"
        } else {
            "040000 tree"
        };
        ensure!(old.starts_with(kind), "색인 트리 항목 형식 오류 · {path}");
        let updated = format!("{kind} {id}\t{name}");
        *old = &updated;
        id = write(&["mktree", "-z"], &rows.join("\0"))?;
        part = dir;
    }
    Ok(id)
}
