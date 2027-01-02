//! HAI. 웹과 CLI가 같은 권한 검사와 조회를 거친다.
use crate::api::ServerState;
use anyhow::{Context, Result};
use serde_json::Value;
use std::fmt::Write;
use tiny_http::Request;

const PAGE: &str = include_str!("../web/index.html");
const LOGIN: &str = r#"<form><h2>연구실 열기</h2><small>로컬 서버에 설정한 키로 접속합니다.</small><label>연구실 이름<input name="lab" placeholder="한 곳이면 생략 가능"></label><label>접속 키<input name="key" type="password" autocomplete="off" required></label><button>현황 보기</button><p role="alert"></p></form>"#;
fn esc(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}
fn val(v: &Value) -> String {
    esc(v.as_str().unwrap_or(""))
}
fn text(v: &Value, k: &str) -> String {
    val(&v[k])
}
fn elapsed(ms: u64) -> String {
    match ms / 1000 {
        0 => "1초 미만".into(),
        secs @ 1..=59 => format!("{secs}초"),
        _ => {
            let rounded = ms.saturating_add(500) / 1000;
            format!("{}분 {}초", rounded / 60, rounded % 60)
        }
    }
}
fn usage(v: &Value) -> &'static str {
    if v["use"] == "yes" {
        "사용"
    } else {
        "미사용"
    }
}
// 담당자가 정해져도 실행을 시작하기 전에는 대기로 보여 준다.
fn task_state(t: &Value) -> String {
    let stage = t["stage"].as_str().unwrap_or("");
    let (kind, title) = match stage {
        "done" => ("done", "완료".into()),
        "running" if t["run"].is_number() => ("active", label(&t["role"])),
        _ if t["problem"].is_string() => ("pending", "확인 필요".into()),
        "approved" => ("pending", "승인 · 반영 대기".into()),
        "assigned" | "running" => ("pending", format!("{} 대기", label(&t["role"]))),
        "register" | "review" | "revise" => ("pending", "인계 중".into()),
        _ => ("pending", label(&t["stage"])),
    };
    format!(
        r#"<span class="pill task-state" data-state="{kind}">{}</span>"#,
        esc(&title)
    )
}
fn label(v: &Value) -> String {
    match v.as_str().unwrap_or("") {
        "researcher" => "연구자",
        "director" => "Director",
        "research-reviewer" => "검토자",
        "assigned" => "배정",
        "started" => "착수",
        "experiment" => "실험 예약",
        "execution" => "실행 확인",
        "finished" => "실험 결과 보고",
        "observation" => "관측",
        "request" => "응답 요청",
        "reply" => "답변",
        "report" => "보고",
        "advice" => "권고",
        "registered" => "제출본 등록",
        "handoff" => "인계",
        "merged" => "반영 확인",
        "approved" => "승인 · 반영 대기",
        "revise" => "보완 요청",
        "approve" => "승인",
        "done" => "완료",
        "running" => "진행 중",
        "paused" => "일시정지",
        "interrupted" => "중단",
        "review" => "검토 인계 대기",
        "merge_blocked" => "반영 보류",
        "register" => "제출 대기",
        "blocked" => "차단",
        "resumed" => "재개",
        "invalidated" => "판정 만료",
        "exploit" => "활용",
        "revisit" => "재검토",
        "verify" => "근거 확인",
        "discover-question" => "질문 발굴",
        "discover-hypothesis" => "가설 발굴",
        "proposal" => "단서 검토",
        s => s,
    }
    .to_string()
}
fn record_notice(doc: &Value) -> String {
    let mut notice = alert(&doc["restriction"]);
    let changes = doc["recheck"]
        .as_array()
        .into_iter()
        .flatten()
        .map(val)
        .collect::<Vec<_>>();
    if !changes.is_empty() {
        notice.push_str(&format!(r#"<p class="warn">원자료 변경으로 재검토 중 · {}. 표시된 판단은 재검토 전 기록입니다.</p>"#, changes.join(", ")));
    }
    notice
}
fn alert(s: &Value) -> String {
    if s.is_string() {
        format!("<p class=\"warn\">{}</p>", val(s))
    } else {
        String::new()
    }
}
pub fn page(state: &mut ServerState, req: &Request, addr: &str) -> (String, bool) {
    let mut review = false;
    let field = |n: &'static str| {
        req.headers()
            .iter()
            .find(|h| h.field.equiv(n))
            .map(|h| h.value.as_str())
    };
    let mut content = LOGIN.to_string();
    if field("Host") == Some(addr)
        && let Some(token) = field("Authorization").and_then(|s| s.strip_prefix("Bearer "))
    {
        let query = req.url().split_once('?').map_or("", |x| x.1);
        let params: Vec<_> = form_urlencoded::parse(query.as_bytes()).collect();
        let get = |key: &str| {
            params
                .iter()
                .find(|(k, v)| k == key && !v.is_empty())
                .map(|(_, v)| v.as_ref())
        };
        let lab = get("lab").map(str::to_owned);
        if let Ok(mut page) = state.page_data(token, lab) {
            let s = page.info();
            let name = text(&s, "lab");
            let nav = format!(
                r#"<nav data-lab="{name}"><a href="/?lab={name}" aria-label="{name} 연구실">{name}<span> 연구실</span></a>
    <a href="/?lab={name}&amp;id=research-goal">연구 목적</a>
    <a href="/?lab={name}&amp;id=proposals">연구 단서</a>
    <a href="/?lab={name}&amp;id=settings">설정</a></nav><p role="alert"></p>"#
            );
            review = get("diff").is_some();
            content = view(
                &s,
                get("id"),
                get("at"),
                get("diff"),
                [get("evidence"),get("availability"),get("cursor"),get("q")],
                &mut page,
            )
            .unwrap_or_else(|e| {
                format!(
                    r#"<h1>조회 보류</h1><p class="warn">{}</p><a href="/?lab={name}&amp;id=inbox">받은 편지함</a>"#,
                    esc(&e.to_string())
                )
            });
            content.insert_str(0, &nav);
            let _ = write!(
                content,
                "<footer>로컬 Git · main<br><code>{}</code></footer>",
                text(&s, "root")
            );
        }
    }
    (PAGE.replace("<!--content-->", &content), review)
}
// DB에 보존한 판정 당시 원문을 읽는다. 파일명은 표시만 하고 이동에는 쪽 번호만 쓴다.
fn review_changes(name: &str, data: &Value, cursor: Option<&str>) -> Result<String> {
    const PAGE_BYTES: usize = 32 * 1024;
    let task = text(data, "task");
    let changes = data["diff"].as_str().context("변경 원문 없음")?;
    let mut starts = vec![0];
    let mut files = vec![];
    if changes.len() > PAGE_BYTES {
        let mut pos = 0;
        for line in changes.split_inclusive('\n') {
            let header = line.strip_prefix("diff --git ");
            let end = pos + line.len();
            let last = *starts.last().unwrap();
            if pos > last && (header.is_some() || end - last > PAGE_BYTES) {
                starts.push(pos);
            }
            if let Some(label) = header {
                let label = label.trim_end();
                let path = label
                    .strip_prefix("a/")
                    .and_then(|pair| pair.split_once(" b/"))
                    .filter(|(a, b)| a == b)
                    .map_or(label, |(a, _)| a);
                files.push((starts.len(), path));
            }
            while end - starts.last().unwrap() > PAGE_BYTES {
                starts.push(changes.floor_char_boundary(starts.last().unwrap() + PAGE_BYTES));
            }
            pos = end;
        }
    }
    let page = cursor.unwrap_or("1").parse::<usize>()?;
    let count = starts.len();
    anyhow::ensure!(
        (1..=count).contains(&page),
        "검토한 변경에 해당 쪽이 없습니다"
    );
    let url = format!(
        "/?lab={name}&amp;id={task}&amp;diff={}&amp;cursor=",
        data["diff_seq"]
    );
    let mut html = format!(
        r#"<h1>{task} · 검토한 변경</h1><a href="/?lab={name}&amp;id={task}">과제 이력으로 돌아가기</a>"#
    );
    let mut nav = String::new();
    if count > 1 {
        if !files.is_empty() {
            write!(
                html,
                "<details><summary>변경 파일 {}개</summary>",
                files.len()
            )?;
            const GROUP: usize = 64;
            let current = files.partition_point(|(i, _)| *i <= page).saturating_sub(1);
            let begin = current / GROUP * GROUP;
            if begin > 0 {
                write!(
                    html,
                    r#"<p><a href="{url}{}">이전 파일 목록</a></p>"#,
                    files[begin - GROUP].0
                )?;
            }
            for (idx, file) in files[begin..].iter().take(GROUP) {
                write!(
                    html,
                    r#"<p><a href="{url}{idx}">{}</a> · {idx}쪽</p>"#,
                    esc(file)
                )?;
            }
            if let Some((next, _)) = files.get(begin + GROUP) {
                write!(html, r#"<p><a href="{url}{next}">다음 파일 목록</a></p>"#)?;
            }
            write!(
                html,
                "</details><p><code>{}</code></p>",
                esc(files[current].1)
            )?;
        }
        nav.push_str(r#"<p class="diff-pages">"#);
        if page > 1 {
            write!(nav, r#"<a rel="prev" href="{url}{}">이전 쪽</a>"#, page - 1)?;
        }
        write!(nav, "<span>{page} / {count}쪽</span>")?;
        if page < count {
            write!(nav, r#"<a rel="next" href="{url}{}">다음 쪽</a>"#, page + 1)?;
        }
        nav.push_str("</p>");
    }
    let chunk = &changes[starts[page - 1]..starts.get(page).copied().unwrap_or(changes.len())];
    write!(html, "{nav}<pre><code>{}</code></pre>{nav}", esc(chunk))?;
    Ok(html)
}
fn view(
    s: &Value,
    id: Option<&str>,
    at: Option<&str>,
    diff: Option<&str>,
    [evidence, availability, cursor, query]: [Option<&str>; 4],
    page: &mut crate::api::PageData<'_>,
) -> Result<String> {
    let mut read = |words: &[&str]| page.get(words);
    let name = text(s, "lab");
    let owner = s["account"] == "operator";
    let mut html = String::new();
    if matches!(
        id,
        None | Some("tasks" | "questions" | "inbox" | "literature")
    ) {
        let s = read(&["status"])?;
        write!(
            html,
            r#"<div class="top overview"><h1>{} <span class="pill">{}</span></h1>
                <span class="meta">실행 중인 과제 {} · 확인 필요 {} · 누적 과제 {}</span></div>{}"#,
            if id == Some("inbox") {
                "받은 편지함"
            } else {
                "연구 현황"
            },
            label(&s["mode"]),
            s["active"],
            s["waiting"],
            s["tasks"],
            alert(&s["problem"])
        )?;
        if s["director_active"] == true {
            html.push_str(r#"<span class="pill">Director 실행 중</span>"#);
        }
        if matches!(id, None | Some("questions" | "tasks")) {
            comparison(&mut html, &name, &read(&["show", "comparison"])?, false)?;
            strategy(&mut html, &read(&["show", "strategy"])?)?;
        }
        let pending = s["inbox"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|v| v.get("answer").is_some_and(Value::is_null))
            .count();
        html.push_str(r#"<nav class="tabs" aria-label="연구 현황 보기">"#);
        for (key, title) in [
            ("", "가설"),
            ("questions", "연구 질문"),
            ("literature", "선행연구"),
            ("tasks", "과제 이력"),
            ("inbox", "받은 편지함"),
        ] {
            let suffix = if key.is_empty() {
                String::new()
            } else {
                format!("&amp;id={key}")
            };
            let badge = if key == "inbox" && pending > 0 {
                format!(r#" <span aria-hidden="true" class="badge">{pending}</span>"#)
            } else {
                String::new()
            };
            write!(
                html,
                r#"<a href="/?lab={name}{suffix}"{}>{title}{badge}</a>"#,
                current(id.unwrap_or_default() == key)
            )?;
        }
        html.push_str("</nav>");
    }
    match id {
        Some("literature") => {
            literature_list(&mut html, &name, query.unwrap_or("").trim(), cursor, page)?
        }
        Some("settings") => settings(&mut html, &read(&["show", "settings"])?, owner, &name)?,
        Some(id) if id.starts_with("prompt-") => {
            let role = &id[7..];
            prompt_page(
                &mut html,
                &name,
                role,
                &read(&["show", "instructions", role])?,
                owner,
            )?;
        }
        Some("inbox") => {
            let inbox = read(&["list", "inbox", "--limit", "1000000"])?;
            let items = inbox["items"].as_array().context("편지함 없음")?;
            if items.is_empty() {
                html.push_str("<section>도착한 소식이 없습니다.</section>");
            }
            for item in items.iter().rev() {
                let rid = text(item, "id");
                let request = item.get("answer").is_some();
                let kind = if !request {
                    "알림"
                } else if item["answer"].is_null() {
                    "답변 필요"
                } else {
                    "답변 완료"
                };
                write!(
                    html,
                    r#"<section><small>{rid}</small><h2>{}</h2>"#,
                    text(item, "text")
                )?;
                let paper = &item["paper"];
                if paper.is_object() {
                    let review = text(paper, "review");
                    write!(
                        html,
                        r#"<p><b>Novelty</b> · 무엇이 새로운가?</p><p>{}</p><p><b>Importance</b> · 어떤 결정이 달라지는가?</p><p>{}</p><p><b>검증 근거와 남은 한계</b> · <a href="/?lab={name}&amp;id={review}">{review} 검토 기록</a></p>"#,
                        text(paper, "novelty"),
                        text(paper, "importance")
                    )?;
                }
                write!(
                    html,
                    "<p>{}</p><p>{}</p>",
                    text(item, "reason"),
                    text(item, "resume")
                )?;
                if let Some(tid) = item["task"].as_str() {
                    let t = read(&["show", tid])?;
                    write!(
                        html,
                        r#"<div class="meta"><a href="/?lab={name}&amp;id={tid}">{tid}</a> · 과제 {}</div>{}"#,
                        task_state(&t),
                        alert(&t["problem"])
                    )?;
                }
                if let Some(commit) = item["commit"].as_str() {
                    for key in item["related"].as_array().into_iter().flatten() {
                        let key = val(key);
                        write!(
                            html,
                            r#"<a href="/?lab={name}&amp;id={key}&amp;at={commit}">{key} 원문</a> "#
                        )?;
                    }
                }
                write!(html, "<p>{kind} · {}</p>", text(item, "answer"))?;
                if request && owner && item["answer"].is_null() {
                    write!(
                        html,
                        r#"<form data-cmd="reply {rid}"><label>{rid} 답변<input required name="text"></label><button>답변 보내기</button><button value="decline" formnovalidate>거절</button></form>"#
                    )?;
                }
                html.push_str("</section>");
            }
        }
        Some("proposals") => {
            html.push_str("<h1>연구 단서</h1>");
            if owner {
                html.push_str("<p>문헌은 제목, 식별자 또는 원문 주소로 제안할 수 있습니다. 경로만 적으면 파일은 전송되지 않습니다.</p>");
                html.push_str(r#"<form data-cmd="propose"><label>단서 종류<select name="positional"><option value="literature">문헌</option><option value="question">연구 질문</option><option value="hypothesis">가설</option></select></label><label>제안 내용<textarea required name="text"></textarea></label><small>검토 후 연구 기록에 반영됩니다.</small><button>제안 보내기</button></form>"#);
            }
            for p in read(&["list", "proposals", "--limit", "1000000"])?["items"]
                .as_array()
                .into_iter()
                .flatten()
            {
                let id = text(p, "id");
                let status = if p["cancelled"] == true {
                    "취소"
                } else if p["task"].is_null() {
                    "접수"
                } else if p["decision"].is_null() {
                    "판단 기록 없음"
                } else {
                    "과제별 판단 보기"
                };
                write!(
                    html,
                    r#"<section><a href="/?lab={name}&amp;id={id}">{id} · {status}</a><p>{}</p><p>{}</p></section>"#,
                    text(p, "source"),
                    text(p, "text")
                )?;
                if owner && p["allowed"].as_array().is_some_and(|a| !a.is_empty()) {
                    let id = text(p, "id");
                    let field = if p["kind"] == "literature" {
                        "source"
                    } else {
                        "text"
                    };
                    let version = &p["version"];
                    write!(
                        html,
                        r#"<form data-cmd="edit {id}" data-version="{version}"><label>{id} 수정<textarea name="{field}" required>{}</textarea></label><button>수정 저장</button></form><form data-cmd="delete {id}" data-version="{version}"><button>접수 취소</button></form>"#,
                        text(p, field)
                    )?;
                }
            }
        }
        Some(id) if id.starts_with("P-") => {
            let p = read(&["show", id])?;
            write!(
                html,
                "<h1>연구 단서 {}</h1><section><p>{}</p><p>{}</p></section><h2>과제별 판단</h2>",
                text(&p, "id"),
                text(&p, "source"),
                text(&p, "text")
            )?;
            let decisions = p["decisions"].as_array().context("단서 판단 이력 필요")?;
            if decisions.is_empty() {
                html.push_str("<p>아직 기록한 판단이 없습니다.</p>");
            }
            for d in decisions {
                let task = text(d, "task");
                write!(
                    html,
                    r#"<section><a href="/?lab={name}&amp;id={task}">{task} · {}</a><p>{}</p></section>"#,
                    usage(d),
                    text(d, "reason")
                )?;
            }
        }
        Some("research-goal" | "intent") => {
            write!(
                html,
                "<h1>연구 목적</h1><p class=\"meta\">{}/research_goal.md</p>",
                text(s, "root")
            )?;
            match read(&["show", "research-goal"]) {
                Ok(d) => write!(html, "<section><pre>{}</pre></section>", text(&d, "text"))?,
                Err(e) => write!(html, "<p class=\"warn\">{}</p>", esc(&e.to_string()))?,
            }
        }
        Some(task) if task.starts_with("T-") => {
            if let Some(seq) = diff {
                let d = read(&["show", task, "--diff", seq])?;
                return review_changes(&name, &d, cursor);
            }
            let t = read(&["show", task, "--history", "--limit", "1000000"])?;
            let action = label(&t["action"]);
            let target = text(&t, "target");
            write!(
                html,
                r#"<div class="top"><h1>{} · {action} {target}</h1>{}</div>
    <p>{}</p>{}"#,
                text(&t, "id"),
                task_state(&t),
                text(&t, "condition"),
                alert(&t["problem"])
            )?;
            if t["review_start_seq"].is_number() {
                html.push_str(
                    r#"<button type="button" data-jump="approval">최종 검토로 이동</button>"#,
                );
            }
            if t["choice"]["design"].is_string() {
                comparison(
                    &mut html,
                    &name,
                    &read(&["show", "comparison", task])?,
                    true,
                )?;
            }
            write!(
                html,
                "<section><h2>선택 근거</h2><p>설정 {}판 · {}</p>",
                t["choice"]["version"],
                if t["action"] == "verify" {
                    "근거 확인"
                } else {
                    "Director 배정"
                }
            )?;
            for (key, caption) in [
                ("mentions", "선택 이유에 나온 과제"),
                ("mentioned_by", "이 과제를 언급한 배정"),
            ] {
                if let Some(ids) = t[key].as_array().filter(|ids| !ids.is_empty()) {
                    write!(
                        html,
                        "<details><summary>{caption} · {}건</summary>",
                        ids.len()
                    )?;
                    for id in ids {
                        let peer = val(id);
                        write!(html, r#"<a href="/?lab={name}&amp;id={peer}">{peer}</a> "#)?;
                    }
                    html.push_str("</details>");
                }
            }
            let choice = &t["choice"];
            if choice["reason"].is_string() {
                write!(
                    html,
                    r#"<div class="run-model">배정 당시 설정 · {}</div>"#,
                    role_model(&choice["role_model"])
                )?;
                for (key, title) in [
                    ("question", "풀려던 의문"),
                    ("reason", "지금 고른 이유"),
                    ("observation", "판단을 바꿀 관측"),
                    ("direction", "당시 PI의 추가 요청"),
                ] {
                    if key == "question" && choice["design"].is_string() {
                        continue;
                    }
                    if !text(choice, key).is_empty() {
                        write!(
                            html,
                            "<p><strong>{title}</strong> {}</p>",
                            text(choice, key)
                        )?;
                    }
                }
                write!(
                    html,
                    "<p>당시 Exploration 목표 {}%</p>",
                    choice["exploration"]
                )?;
                if let Some(saved) = choice["strategy"].as_str() {
                    write!(
                        html,
                        "<details><summary>배정 당시 Director 전략</summary><p>{}</p></details>",
                        esc(saved)
                    )?;
                } else {
                    html.push_str(
                        r#"<p class="meta">배정 당시의 전략은 과제에 저장되지 않았습니다.</p>"#,
                    );
                }
            }
            for (i, span) in t["review_timing"]
                .as_array()
                .into_iter()
                .flatten()
                .enumerate()
            {
                let registered = span["registered"].as_u64();
                let handoff = span["handoff"].as_u64();
                let started = span["started"].as_u64();
                let end = started.unwrap_or_else(crate::task::now);
                let Some(start) = registered.or(handoff) else {
                    continue;
                };
                let from = if registered.is_some() {
                    "제출 등록"
                } else {
                    "인계"
                };
                let label = if started.is_some() {
                    format!("{from}부터 검토 시작까지")
                } else {
                    format!("{from} 후 대기 중")
                };
                write!(
                    html,
                    "<small>검토 {}차 · {label} {}",
                    i + 1,
                    elapsed(end.saturating_sub(start))
                )?;
                if let (Some(reg), Some(assigned)) = (registered, handoff) {
                    let prior = assigned.saturating_sub(reg);
                    write!(
                        html,
                        " (인계 전 {} · 인계 후 {})",
                        elapsed(prior),
                        elapsed(end.saturating_sub(assigned))
                    )?;
                } else if handoff.is_none() {
                    html.push_str(" · 인계 전");
                }
                html.push_str("</small>");
            }
            write!(
                html,
                "<div class=\"meta\">기준 {}</div></section><section><h2>과제 이력</h2><ol class=\"history\">",
                text(&t["choice"], "commit")
            )?;
            let history = t["history"].as_array().context("이력 없음")?;
            for group in history.chunk_by(|a, b| {
                a["event"] == "proposal"
                    && b["event"] == "proposal"
                    && a["run"] == b["run"]
                    && a["detail"]["use"] == b["detail"]["use"]
                    && a["detail"]["reason"] == b["detail"]["reason"]
            }) {
                let e = &group[0];
                let detail = &e["detail"];
                if e["event"] == "proposal" {
                    let count = group.len();
                    write!(
                        html,
                        r#"<li data-seq="{}" data-event="proposal"><b>단서 {count}건 · 이 과제에서 {}</b> <small>{} · 실행 {}</small><p>{}</p>"#,
                        e["seq"],
                        usage(detail),
                        label(&e["role"]),
                        e["run"],
                        text(detail, "reason")
                    )?;
                    if count > 1 {
                        write!(html, "<details><summary>단서 {count}건 보기</summary>")?;
                    }
                    for item in group {
                        let id = text(&item["detail"], "id");
                        let summary = page
                            .lead_summary(&id)
                            .map(|p| text(&p, "summary"))
                            .unwrap_or_default();
                        write!(
                            html,
                            r#"<p><a data-source-seq="{}" href="/?lab={name}&amp;id={id}">{id} · {summary}</a></p>"#,
                            item["seq"]
                        )?;
                    }
                    if count > 1 {
                        html.push_str("</details>");
                    }
                    html.push_str("</li>");
                    continue;
                }
                if e["event"] == "reply" {
                    write!(
                        html,
                        r#"<li data-seq="{}" data-event="reply"><b>답변 {}</b><p>{}</p></li>"#,
                        e["seq"],
                        text(detail, "id"),
                        text(detail, "answer")
                    )?;
                    continue;
                }
                let run = e["run"]
                    .as_u64()
                    .map(|n| format!(" · 실행 {n}"))
                    .unwrap_or_default();
                write!(
                    html,
                    r#"<li data-seq="{}" data-event="{}"{}><b>{} {}</b> <small>{}{run}</small>"#,
                    e["seq"],
                    text(e, "event"),
                    if t["review_start_seq"] == e["seq"] {
                        r#" data-part="approval""#
                    } else {
                        ""
                    },
                    label(&e["event"]),
                    label(&detail["decision"]),
                    label(&e["role"])
                )?;
                if e["event"] == "request" {
                    write!(html, " <small>{}</small>", text(detail, "id"))?;
                }
                match e["event"].as_str() {
                    Some("started") => write!(
                        html,
                        r#"<div class="run-model">실행 당시 설정 · {}</div>"#,
                        role_model(&detail["role_model"])
                    )?,
                    Some("experiment") => write!(
                        html,
                        "<p>{} · {}</p>",
                        text(detail, "id"),
                        text(detail, "experiment")
                    )?,
                    Some("execution") => write!(
                        html,
                        "<p>{} · {}</p>",
                        text(detail, "id"),
                        if detail["execution"] == "running" {
                            "실행 도구가 시작을 알림"
                        } else {
                            "실행 도구가 종료를 확인함"
                        }
                    )?,
                    Some("finished") => write!(
                        html,
                        "<p>{} · {}</p><details><summary>관측과 로그</summary><p>{}</p><p>{}</p></details>",
                        text(detail, "id"),
                        text(detail, "outcome"),
                        text(detail, "result"),
                        text(detail, "log")
                    )?,
                    _ => {}
                }
                if detail["alternative"].is_string() {
                    write!(
                        html,
                        "<p><b>검토한 다른 설명</b> {}</p>",
                        text(detail, "alternative")
                    )?;
                }
                if detail["paper"].is_string() {
                    write!(html, "<p><b>논문 추천</b> · {}</p>", text(detail, "paper"))?;
                }
                for field in ["reason", "test", "text", "source", "resume"] {
                    if detail[field].is_string() {
                        write!(html, "<p>{}</p>", text(detail, field))?;
                    }
                }
                for (k, title) in [("base", "기준"), ("submitted", "제출"), ("commit", "판본")]
                {
                    if detail[k].is_string() {
                        write!(
                            html,
                            "<div class=\"meta\">{title} <code>{}</code></div>",
                            text(detail, k)
                        )?;
                    }
                }
                if detail["study"].is_object() {
                    let study = &detail["study"];
                    html.push_str("<details><summary>연구 보고</summary><dl>");
                    for (key, name) in [
                        ("method", "방법"),
                        ("reason", "선택 이유"),
                        ("cost", "비용"),
                        ("evidence", "근거"),
                        ("counter", "반례"),
                        ("observation", "관측"),
                        ("limit", "한계"),
                        ("next", "후속 제안"),
                        ("rank_reason", "순위 변경 이유"),
                        ("hold_reason", "보류 또는 재개 근거"),
                        ("resume", "재개 조건"),
                    ] {
                        if study[key].is_string() {
                            write!(html, "<dt>{name}</dt><dd>{}</dd>", text(study, key))?;
                        }
                    }
                    if let Some(pairs) = study["pairs"].as_object() {
                        for (id, axes) in pairs {
                            for (key, label) in
                                [("importance", "Importance"), ("novelty", "Novelty")]
                            {
                                let reasons = &axes[key];
                                if reasons.is_null() {
                                    continue;
                                }
                                write!(html, "<dt>{} · {label}</dt>", esc(id))?;
                                for item in reasons
                                    .as_array()
                                    .map(Vec::as_slice)
                                    .unwrap_or_else(|| std::slice::from_ref(reasons))
                                {
                                    write!(html, "<dd>{}</dd>", val(item))?;
                                }
                            }
                        }
                    }
                    html.push_str("</dl>");
                    for (k, name) in [
                        ("discovery", "선행연구 대조"),
                        ("literature", "문헌별 확인 범위"),
                    ] {
                        if !study[k].is_null() {
                            write!(
                                html,
                                "<h2>{name}</h2><pre>{}</pre>",
                                esc(&serde_json::to_string_pretty(&study[k])?)
                            )?;
                        }
                    }
                    html.push_str("</details>");
                }
                if e["has_diff"] == true {
                    write!(
                        html,
                        r#"<p><a href="/?lab={name}&amp;id={}&amp;diff={}">검토한 변경</a></p>"#,
                        text(&t, "id"),
                        e["seq"]
                    )?;
                }
                html.push_str("<div class=\"links\">");
                for l in e["links"].as_array().into_iter().flatten() {
                    write!(
                        html,
                        r#"<a href="{}">{} 원문</a>"#,
                        text(l, "url"),
                        text(l, "id")
                    )?;
                }
                html.push_str("</div></li>");
            }
            html.push_str("</ol></section>");
        }
        None | Some("questions" | "tasks") => {
            if id == Some("tasks") {
                html.push_str("<section><h2>과제 이력</h2>");
                let v = read(&["show", "assignments"])?;
                let recent = if let Some(p) = v["percent"].as_f64() {
                    format!("최근 {}건 중 {}건 ({p:.1}%)", v["total"], v["explored"])
                } else {
                    "배정 기록 없음".into()
                };
                write!(
                    html,
                    r#"<p class="meta">Exploration 목표 {}% · {recent}</p>"#,
                    v["goal"]
                )?;
                let refused = read(&["list", "rejected"])?;
                if refused["total"] != 0 {
                    html.push_str("<details><summary>배정하지 못한 이유</summary>");
                    for v in refused["items"].as_array().into_iter().flatten() {
                        write!(
                            html,
                            "<p>Director 실행 {} · {} {} {}</p>",
                            v["round"].as_u64().context("배정 실행 번호 필요")?,
                            text(v, "target"),
                            text(v, "reason"),
                            text(&v["proposal"], "question")
                        )?;
                    }
                    html.push_str("</details>");
                }
                let tasks = read(&["list", "tasks", "--limit", "1000000"])?;
                if tasks["total"] == 0 {
                    html.push_str("<p>첫 과제를 기다리고 있습니다.</p>")
                }
                for t in tasks["items"].as_array().into_iter().flatten().rev() {
                    write!(
                        html,
                        r#"<div class="entry"><div class="row"><a href="/?lab={name}&amp;id={}">{} · {} {}</a>{}</div>
       <p>{}</p>{}</div>"#,
                        text(t, "id"),
                        text(t, "id"),
                        label(&t["action"]),
                        text(t, "target"),
                        task_state(t),
                        text(&t["choice"], "question"),
                        alert(&t["problem"])
                    )?;
                }
                html.push_str("</section>");
            } else if id == Some("questions") {
                let qs = read(&["list", "questions", "--limit", "1000000"])?;
                question_list(&mut html, qs["items"].as_array().context("질문 목록 없음")?)?;
            } else {
                hypothesis_list(&mut html, &name, [evidence, availability, cursor], page)?;
            }
        }
        Some(doc) => {
            let mut words = vec!["show", doc];
            if let Some(rev) = at {
                words.extend(["--at", rev]);
            }
            let d = read(&words)?;
            if matches!(
                d["type"].as_str(),
                Some("Question" | "Hypothesis" | "Literature" | "Experiment")
            ) {
                words.insert(2, "--review");
                let review = read(&words)?;
                research_record(&mut html, &name, &d, &review["review"])?;
            } else {
                let title = text(&d, "title");
                let heading = if title.starts_with(doc) {
                    title
                } else {
                    format!("{} · {title}", esc(doc))
                };
                write!(
                    html,
                    r#"<div class="top"><h1>{heading}</h1></div><small>판본 {}</small><section><pre>{}</pre></section>"#,
                    text(&d, "commit"),
                    text(&d, "text")
                )?;
            }
            let commit = text(&d, "related_commit");
            if d["type"] == "Question" {
                for id in d["related"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .filter_map(Value::as_str)
                    .filter(|id| id.starts_with("Q-"))
                {
                    let key = esc(id);
                    write!(
                        html,
                        r#"<p>관련 질문 · <a href="/?lab={name}&amp;id={key}&amp;at={commit}">{key}</a></p>"#
                    )?;
                }
            }
            if owner && d["allowed"].as_array().is_some_and(|a| !a.is_empty()) {
                let key = text(&d, "id");
                let cfg = read(&["show", "settings"])?;
                let version = &cfg["version"];
                write!(
                    html,
                    r#"<div class="meta">현재 설정 {version}판 · 이 기록의 모든 판본에 적용</div>"#
                )?;
                let (flag, name) = if d["active"] == true {
                    ("false", "사용 중지")
                } else {
                    ("true", "사용 재개")
                };
                write!(
                    html,
                    r#"<form data-cmd="set active {key} {flag}" data-version="{version}"><button>{name}</button></form>"#
                )?;
            }
            if let Ok(tasks) = read(&["list", "tasks", "--related", doc, "--limit", "1000000"]) {
                for t in tasks["items"].as_array().into_iter().flatten().rev() {
                    let tid = text(t, "id");
                    write!(
                        html,
                        r#"<p><a href="/?lab={name}&amp;id={tid}">{tid} · 판단 이력</a></p>"#
                    )?;
                }
            }
        }
    }
    Ok(html)
}

fn current(active: bool) -> &'static str {
    if active {
        r#" aria-current="page""#
    } else {
        ""
    }
}

fn idea_origins(html: &mut String, questions: &[Value], hypotheses: &[Value]) -> Result<()> {
    let mut discovery = [0, 0];
    let mut research = [0, 0];
    let mut questions_revisited = [0, 0];
    let mut verify = [0, 0];
    let mut unknown = [0, 0];
    for (column, docs) in [questions, hypotheses].into_iter().enumerate() {
        for doc in docs {
            let row = match doc["action"].as_str() {
                Some("discover-question" | "discover-hypothesis") => &mut discovery,
                Some("revisit")
                    if doc["target"]
                        .as_str()
                        .is_some_and(|id| id.starts_with("Q-")) =>
                {
                    &mut questions_revisited
                }
                Some("exploit" | "revisit") => &mut research,
                Some("verify") => &mut verify,
                _ => &mut unknown,
            };
            row[column] += 1;
        }
    }
    html.push_str(r#"<table class="origins" aria-label="질문과 가설의 첫 등록"><thead><tr><th scope="col">처음 등록한 과제</th><th scope="col">질문</th><th scope="col">가설</th></tr></thead><tbody>"#);
    for (label, [q, h], always_show) in [
        ("기존 가설 연구", research, true),
        ("질문 재검토", questions_revisited, false),
        ("발굴 과제", discovery, true),
        ("근거 확인", verify, false),
        ("과제 미확인", unknown, false),
    ] {
        if !always_show && q + h == 0 {
            continue;
        }
        write!(
            html,
            r#"<tr><th scope="row">{label}</th><td>{q}</td><td>{h}</td></tr>"#
        )?;
    }
    html.push_str("</tbody></table>");
    Ok(())
}

fn question_list(html: &mut String, questions: &[Value]) -> Result<()> {
    if questions.is_empty() {
        html.push_str("<section>아직 등록된 질문이 없습니다.</section>");
        return Ok(());
    }
    write!(
        html,
        r#"<div class="research"><h2>연구 질문 {}개</h2>"#,
        questions.len()
    )?;
    for q in questions {
        let count = q["hypotheses"]
            .as_array()
            .context("질문에 연결된 가설 목록 없음")?
            .len();
        let answer = if count == 0 {
            "아직 연결된 가설이 없습니다.".to_owned()
        } else {
            format!("가설 {count}개")
        };
        write!(
            html,
            r#"<article class="question" data-question="{}">
        <h3><span class="kind">연구 질문 <code>{}</code><small>{answer}</small></span>
        <a href="{}">{}</a></h3>
        {}<details><summary>질문 배경</summary><p>{}</p></details>{}</article>"#,
            text(q, "id"),
            text(q, "id"),
            text(q, "url"),
            text(q, "title"),
            answer_summary(q),
            text(q, "description"),
            record_notice(q)
        )?;
    }
    html.push_str("</div>");
    Ok(())
}

fn assessment(html: &mut String, name: &str, h: &Value) -> Result<()> {
    html.push_str(r#"<div class="assessment"><strong>현재 판단</strong>"#);
    if let Some(id) = h["assessment_task"].as_str() {
        write!(
            html,
            r#" · <a href="/?lab={name}&amp;id={0}">{0} 검토 기록</a>"#,
            esc(id)
        )?;
    }
    write!(html, "<p>{}</p></div>", text(h, "assessment"))?;
    Ok(())
}

fn hypothesis_list(
    html: &mut String,
    name: &str,
    [evidence, availability, cursor]: [Option<&str>; 3],
    page: &mut crate::api::PageData<'_>,
) -> Result<()> {
    let [questions, hypotheses] = page.origins()?;
    if hypotheses.is_empty() {
        if !questions.is_empty() {
            idea_origins(html, &questions, &hypotheses)?;
        }
        html.push_str(
            "<section>아직 등록된 가설이 없습니다. 연구 질문 탭에서 질문을 확인하세요.</section>",
        );
        return Ok(());
    }
    let mut words = vec!["list", "hypotheses"];
    let mut base = format!("/?lab={name}");
    let mut controls = String::new();
    for (key, label, choices, active) in [
        (
            "evidence",
            "근거 상태",
            crate::control::EVIDENCE.as_slice(),
            evidence,
        ),
        (
            "availability",
            "연구 가능 여부",
            &[("ready", "지금 연구 가능"), ("held", "추가 연구 보류")][..],
            availability,
        ),
    ] {
        write!(
            controls,
            r#"<label>{label}<select name="{key}"><option value="">전체</option>"#
        )?;
        for &(value, title) in choices {
            let selected = if Some(value) == active {
                words.extend([
                    if key == "evidence" {
                        "--evidence"
                    } else {
                        "--availability"
                    },
                    value,
                ]);
                write!(base, "&amp;{key}={value}")?;
                " selected"
            } else {
                ""
            };
            write!(
                controls,
                r#"<option value="{value}"{selected}>{title}</option>"#
            )?;
        }
        controls.push_str("</select></label>");
    }
    let (start, data) = list_page(page, &words, cursor)?;
    let items = data["items"].as_array().context("가설 목록 없음")?;
    let total = data["total"].as_u64().context("가설 수 없음")?;
    html.push_str(r#"<div class="summary">"#);
    idea_origins(html, &questions, &hypotheses)?;
    write!(
        html,
        r#"<div><h2>가설 {}개</h2><div class="filters">{controls}</div></div></div>"#,
        hypotheses.len()
    )?;
    if evidence.is_some() || availability.is_some() {
        write!(
            html,
            r#"<p class="meta">조건에 맞는 가설 {total}개 · <a href="/?lab={name}">필터 해제</a></p>"#
        )?;
    }
    html.push_str(r#"<div class="research">"#);
    for h in items {
        let hold = if h["hold"] == true { " · 보류" } else { "" };
        let hid = text(h, "id");
        write!(
            html,
            r#"<article data-hypothesis="{hid}" class="hypothesis">
        <span class="evidence" data-state="{}">{}{hold}</span>
        <a class="claim-link" href="{}" aria-labelledby="title-{hid}">
        <h3><span class="kind">가설 <code>{hid}</code></span>
        <span id="title-{hid}" class="title">{}</span></h3>
        <p>{}</p></a>"#,
            text(h, "evidence"),
            text(h, "evidence"),
            text(h, "url"),
            text(h, "title"),
            text(h, "description")
        )?;
        html.push_str(&record_notice(h));
        assessment(html, name, h)?;
        write!(
            html,
            r#"<small class="cycles">완료 {}회</small><div class="tags">"#,
            h["cycles"]
        )?;
        for q in h["questions"]
            .as_array()
            .context("가설이 답하는 질문 목록 없음")?
        {
            let qid = text(q, "id");
            write!(
                html,
                r#"<a href="/?lab={name}&amp;id={qid}&amp;at={}">질문 <code>{qid}</code> {}</a>"#,
                text(h, "commit"),
                text(q, "title")
            )?;
        }
        html.push_str("</div></article>");
    }
    html.push_str("</div>");
    pagination(html, &base, "가설", start, &data)
}

const PAGE_SIZE: usize = 20;
fn list_page(
    page: &mut crate::api::PageData<'_>,
    args: &[&str],
    cursor: Option<&str>,
) -> Result<(usize, Value)> {
    let size = PAGE_SIZE.to_string();
    let mut words = args.to_vec();
    words.extend(["--limit", &size]);
    let mut start = cursor.and_then(|n| n.parse::<usize>().ok()).unwrap_or(0);
    let offset = start.to_string();
    // 조회 사이에 조건에 맞는 기록이 줄면 마지막 페이지가 사라질 수 있다.
    let filters = words.len();
    words.extend(["--cursor", &offset]);
    let data = match page.get(&words) {
        Ok(data) if start == 0 || !data["items"][0].is_null() => data,
        Err(e) if start == 0 => return Err(e),
        requested => {
            let first = page.get(&words[..filters])?;
            if first["total"].as_u64().context("목록 크기 없음")? <= start as u64 {
                start = 0;
                first
            } else {
                requested?
            }
        }
    };
    Ok((start, data))
}

fn pagination(
    html: &mut String,
    base: &str,
    label: &str,
    start: usize,
    data: &Value,
) -> Result<()> {
    let total = data["total"].as_u64().context("목록 크기 없음")?;
    let count = data["items"].as_array().context("목록 없음")?.len();
    if start > 0 || data["next"].is_number() {
        write!(
            html,
            r#"<nav class="pages" aria-label="{label} 목록 이동">"#
        )?;
        if start > 0 {
            write!(
                html,
                r#"<a href="{base}&amp;cursor={}">이전</a>"#,
                start.saturating_sub(PAGE_SIZE)
            )?;
        }
        write!(
            html,
            "<span>{}–{} / {total}</span>",
            start + 1,
            start + count
        )?;
        if let Some(n) = data["next"].as_u64() {
            write!(html, r#"<a href="{base}&amp;cursor={n}">다음</a>"#)?;
        }
        html.push_str("</nav>");
    }
    Ok(())
}

fn origin_link(html: &mut String, name: &str, d: &Value) -> Result<()> {
    if let Some(id) = d["origin"]["task"].as_str() {
        write!(
            html,
            r#"<a class="origin" href="/?lab={name}&amp;id={}">처음 등록한 과제 · {} · {}</a>"#,
            esc(id),
            esc(id),
            label(&d["origin"]["action"])
        )?;
    } else if matches!(d["type"].as_str(), Some("Literature" | "Experiment")) {
        html.push_str(r#"<span class="origin meta">처음 등록한 과제를 확인할 수 없습니다.</span>"#);
    }
    Ok(())
}

fn literature_list(
    html: &mut String,
    name: &str,
    query: &str,
    cursor: Option<&str>,
    page: &mut crate::api::PageData<'_>,
) -> Result<()> {
    let mut words = vec!["list", "literature"];
    let mut base = format!("/?lab={name}&amp;id=literature");
    let mut clear = String::new();
    if !query.is_empty() {
        words.extend(["--query", query]);
        clear = format!(r#" · <a href="{base}">전체 보기</a>"#);
        write!(
            base,
            "&amp;q={}",
            form_urlencoded::byte_serialize(query.as_bytes()).collect::<String>()
        )?;
    }
    let (start, data) = list_page(page, &words, cursor)?;
    let items = data["items"].as_array().context("선행연구 목록 없음")?;
    write!(
        html,
        r#"<h2>선행연구</h2><p class="meta">검토를 마친 조사 기록입니다. 한 기록에 여러 논문이 포함될 수 있습니다.</p>
    <form class="literature-search" role="search"><input name="q" type="search" aria-label="선행연구 검색" placeholder="논문명, 저자, URL, 기록 ID" value="{}"><button>검색</button></form>
    <p class="meta">조사 기록 {}건 · 최근 등록순{clear}</p><div class="research">"#,
        esc(query),
        data["total"]
    )?;
    if items.is_empty() {
        let note = if query.is_empty() {
            "아직 등록된 조사 기록이 없습니다."
        } else {
            "일치하는 조사 기록이 없습니다."
        };
        write!(
            html,
            r#"<section>{note} 제출한 자료는 <a href="/?lab={name}&amp;id=proposals">연구 단서</a>에서 확인하세요.</section>"#
        )?;
    }
    for record in items {
        let id = text(record, "id");
        write!(
            html,
            r#"<article data-literature="{id}"><a class="claim-link" href="{}" aria-labelledby="title-{id}"><h3><span class="kind">선행연구 <code>{id}</code></span><span id="title-{id}" class="title">{}</span></h3><p>{}</p></a>"#,
            text(record, "url"),
            text(record, "title"),
            text(record, "description")
        )?;
        html.push_str(&record_notice(record));
        origin_link(html, name, record)?;
        html.push_str("</article>");
    }
    html.push_str("</div>");
    pagination(html, &base, "선행연구", start, &data)
}

// 원문에 들어// 원문에 들어 있는 HTML은 글자로만 읽는다. 링크는 검증한 판본과 인용 목록으로 만든다.
fn prose(body: &str, title: &str) -> String {
    use pulldown_cmark::{Event, Options, Parser, Tag, TagEnd, html};
    let body = body.trim();
    let body = match body.split_once('\n') {
        Some((heading, rest)) if heading.strip_prefix("# ").map(str::trim) == Some(title) => rest,
        _ => body,
    };
    let events = Parser::new_ext(body, Options::ENABLE_TABLES).filter_map(|event| match event {
        Event::Html(t) | Event::InlineHtml(t) => Some(Event::Text(t)),
        Event::Start(Tag::Link { .. } | Tag::Image { .. })
        | Event::End(TagEnd::Link | TagEnd::Image) => None,
        other => Some(other),
    });
    let mut out = String::new();
    html::push_html(&mut out, events);
    out
}

fn related_research(
    html: &mut String,
    name: &str,
    commit: &str,
    links: &Value,
    heading: &str,
) -> Result<()> {
    let peers = links.as_array().context("연결 정보 없음")?;
    write!(html, r#"<div class="connected"><h2>{heading}</h2>"#)?;
    if peers.is_empty() {
        html.push_str("<p>아직 연결된 가설이 없습니다.</p>");
    }
    for peer in peers {
        let id = text(peer, "id");
        write!(
            html,
            r#"<div><code>{id}</code><a href="/?lab={name}&amp;id={id}&amp;at={commit}">{}</a></div>"#,
            text(peer, "title")
        )?;
        if peer["cycles"].is_number() {
            write!(
                html,
                "<small>{}{} · 완료 {}회</small>",
                text(peer, "evidence"),
                if peer["hold"] == true {
                    " · 추가 연구 보류"
                } else {
                    ""
                },
                peer["cycles"]
            )?;
        }
        if let Some(background) = peer["description"].as_str() {
            write!(html, "<p>{}</p>", esc(background))?;
        }
    }
    html.push_str("</div>");
    Ok(())
}

fn research_record(html: &mut String, name: &str, d: &Value, review: &Value) -> Result<()> {
    let kind = match d["type"].as_str() {
        Some("Question") => "연구 질문",
        Some("Hypothesis") => "가설",
        Some("Literature") => "선행연구",
        Some("Experiment") => "실험",
        _ => anyhow::bail!("연구 기록 유형 확인 필요"),
    };
    let commit = text(d, "commit");
    let links = text(d, "related_commit");
    let title = d["title"].as_str().context("제목 없음")?;
    write!(
        html,
        r#"<div class="record" data-kind="{}"><h1><span class="kind">{kind} <code>{}</code></span>{}</h1>"#,
        text(d, "type"),
        text(d, "id"),
        esc(title)
    )?;
    html.push_str(&record_notice(d));
    if let Some(reference) = d["reference"].as_str() {
        write!(
            html,
            r#"<p class="meta">인용한 원문 {} · 인용처는 이 판본에 한정합니다. <a href="/?lab={name}&amp;id={}&amp;at={}">조회 시점의 모든 인용처 보기</a></p>"#,
            esc(reference),
            text(d, "id"),
            text(d, "links_commit")
        )?;
    }
    origin_link(html, name, d)?;
    if d["type"] == "Hypothesis" {
        related_research(html, name, &links, &d["questions"], "이 가설이 답하는 질문")?;
        html.push_str(r#"<h2 class="claim">가설의 내용</h2>"#);
    }
    write!(html, "<p>{}</p>", text(d, "description"))?;
    if let Some(task) = review["task"].as_str() {
        let id = esc(task);
        write!(
            html,
            r#"<details class="approval"><summary>해당 판본을 승인한 검토 원문 · {id}</summary><p class="meta">이 문서를 반영한 과제 전체에 대한 검토입니다. <a href="/?lab={name}&amp;id={id}">{id} 이력 보기</a></p>"#
        )?;
        for (label, value) in [
            ("판정 범위", &review["finding"]["scope"]),
            ("승인 사유", &review["reason"]),
            ("검토 보고", &review["text"]),
            ("권고", &review["advice"]),
        ] {
            if let Some(s) = value.as_str() {
                write!(html, "<p><b>{label}</b> {}</p>", esc(s))?;
            }
        }
        if let Some(checks) = review["checks"].as_array().filter(|a| !a.is_empty()) {
            write!(
                html,
                "<details><summary>최종 검토에서 직접 확인한 내용 {}건</summary>",
                checks.len()
            )?;
            for check in checks {
                write!(html, "<p><b>{}</b></p>", text(check, "source"))?;
                if let Some(alt) = check["alternative"].as_str() {
                    write!(html, "<p>검토한 다른 설명 · {}</p>", esc(alt))?;
                }
                write!(
                    html,
                    "<p>{}</p><p>{}</p>",
                    text(check, "test"),
                    text(check, "text")
                )?;
            }
            html.push_str("</details>");
        }
        html.push_str("</details>");
    }
    if d["type"] == "Question" {
        html.push_str(&answer_summary(d));
        related_research(html, name, &links, &d["hypotheses"], "이 질문에 대한 가설")?;
    }
    if d["type"] == "Hypothesis" {
        let status = text(d, "evidence");
        let meaning = match status.as_str() {
            "미판별" => "아직 이 예측이 맞는지 판단할 근거가 부족합니다.",
            "조건부 지지" => "지금까지 확인한 조건에서는 예측과 맞는 결과가 나왔습니다.",
            "근거 상충" => "예측과 맞는 결과와 어긋나는 결과가 함께 있습니다.",
            "반증" => "가설을 기각하기로 한 조건에 해당하는 결과가 나왔습니다.",
            _ => "",
        };
        let hold = if d["hold"] == true {
            " · 추가 연구 보류"
        } else {
            ""
        };
        write!(
            html,
            r#"<div class="verdict"><span class="evidence" data-state="{status}">{status}{hold}</span><span>{meaning}</span></div>"#
        )?;
    }
    if d["type"] == "Hypothesis" {
        assessment(html, name, d)?;
    }
    relationships(html, name, d)?;
    let raw = d["text"].as_str().context("원문 없음")?;
    let (_, body) = crate::store::header(raw)?;
    let open = if matches!(d["type"].as_str(), Some("Question" | "Hypothesis")) {
        ""
    } else {
        " open"
    };
    write!(
        html,
        r#"<section class="reading"><details{open}><summary>연구 과정과 근거</summary><div class="prose">{}</div></details>
        <details><summary>Markdown 원문과 판본</summary><code>{commit}</code><pre>{}</pre></details></section></div>"#,
        prose(body, title),
        esc(raw)
    )?;
    Ok(())
}

fn pi_request(v: &Value) -> String {
    let direction = text(v, "direction");
    if direction.trim().is_empty() {
        String::new()
    } else {
        format!("<p><b>PI의 추가 요청</b> {direction}</p>")
    }
}

const ROLES: [(&str, &str); 3] = [
    (crate::api::DIRECTOR, "연구 방향과 과제 배정"),
    (crate::api::RESEARCHER, "문헌 조사와 실험"),
    (crate::api::REVIEWER, "근거 검토와 병합 판단"),
];

fn role_model(v: &Value) -> String {
    match v["worker"].as_str() {
        Some("codex") => {
            let setting = |key: &str| esc(v[key].as_str().unwrap_or("기본값"));
            format!("{} · Effort {}", setting("model"), setting("effort"))
        }
        Some("external") => "외부 실행기 · 설정 미확인".into(),
        Some("off") => "실행기 미연결".into(),
        _ => "당시 모델·Effort 기록 없음".into(),
    }
}

fn prompt_page(
    html: &mut String,
    name: &str,
    role: &str,
    instructions: &Value,
    owner: bool,
) -> Result<()> {
    let role_name = label(&Value::from(role));
    let version = &instructions["version"];
    write!(
        html,
        r#"<div class="prompts" data-prompt="{role}"><h1>역할별 프롬프트</h1>
    <p class="meta">설정 {version}판 · 다음 실행에 적용될 내용{}</p>
    <nav class="tabs roles" aria-label="역할 선택">"#,
        if owner { "" } else { " · 읽기 전용" }
    )?;
    for (r, _) in ROLES {
        write!(
            html,
            r#"<a href="/?lab={name}&amp;id=prompt-{r}"{}>{}</a>"#,
            current(r == role),
            label(&Value::from(r))
        )?;
    }
    let profile = &instructions["role_model"];
    write!(
        html,
        r#"</nav><div class="run-model">다음 실행 설정 · {}</div>"#,
        role_model(profile)
    )?;
    if owner && profile["worker"] == "codex" {
        write!(
            html,
            r#"<form class="model-settings" data-cmd="set model {role}" data-version="{version}" data-model="{}" data-effort="{}">
          <div class="row"><b>{role_name} 모델 설정</b><button type="button" class="reload">목록 새로고침</button></div>
          <div class="model-options">
            <label>모델<select name="model" required disabled></select></label>
            <label>Effort<select name="effort" required disabled></select></label>
          </div>
          <p role="status"></p>
          <div class="row"><button type="submit" disabled>모델 설정 저장</button>"#,
            esc(profile["model"].as_str().unwrap_or("")),
            esc(profile["effort"].as_str().unwrap_or(""))
        )?;
        if profile["model"].is_string() {
            html.push_str(
                r#"<button type="submit" value="clear" formnovalidate>Codex 기본값 사용</button>"#,
            );
        }
        html.push_str("</div></form>");
    }
    html.push_str(r#"<div class="prompt-layout"><aside><b>이 페이지에서</b>"#);
    let parts = [
        ("startup", "시작 지침"),
        ("common", "역할 지침"),
        ("extra", "추가 지침"),
        ("launch", "시작 명령"),
    ];
    for (part, title) in parts {
        write!(
            html,
            r#"<button type="button" data-jump="{part}">{title}</button>"#
        )?;
    }
    html.push_str("</aside><div>");
    for (part, title) in parts {
        let custom = instructions["custom"]
            .as_array()
            .is_some_and(|v| v.iter().any(|p| p == part));
        let state = if part == "launch" {
            "실행기 고정"
        } else if custom {
            "직접 작성"
        } else if part == "extra" {
            "미설정"
        } else {
            "기본값"
        };
        write!(
            html,
            r#"<section data-part="{part}"><div class="row"><h2>{title} <small>{state}</small></h2>"#
        )?;
        if owner && part != "launch" {
            write!(
                html,
                r#"<button type="button" data-edit="{part}" data-title="{title}" data-custom="{custom}">크게 편집</button>"#
            )?;
        }
        html.push_str("</div>");
        if part == "launch" {
            html.push_str(r#"<p class="meta">Codex가 시작할 때 이 명령으로 연구 목적과 위 지침을 가져옵니다.</p>"#);
        }
        write!(
            html,
            r#"<div class="prompt-copy" tabindex="0">{}</div></section>"#,
            text(instructions, part)
        )?;
    }
    html.push_str("</div></div>");
    if owner {
        write!(
            html,
            r#"<dialog id="editor" aria-labelledby="editor-title">
        <form data-version="{version}">
          <div class="editor-head"><div><small>{role_name} · 설정 {version}판</small><h2 id="editor-title"></h2></div>
          <button type="button" data-cancel>취소</button><button type="submit">저장</button></div>
          <textarea name="text" aria-labelledby="editor-title" spellcheck="false" required></textarea>
          <div class="editor-end"><button type="submit" value="clear" formnovalidate>기본값 복원</button>
          <span role="alert"></span><small>다음 실행부터 적용</small></div>
        </form></dialog>"#
        )?;
    }
    html.push_str("</div>");
    Ok(())
}

fn settings(html: &mut String, c: &Value, owner: bool, name: &str) -> Result<()> {
    let version = &c["version"];
    write!(
        html,
        r#"<h1>설정</h1><p class="meta">설정 {version}판 · {} · 연구자 {}/{}</p>"#,
        label(&c["mode"]),
        c["usage"]["researchers"],
        c["researchers"]
    )?;
    html.push_str(r#"<section class="prompt-list"><h2>역할별 프롬프트</h2><p class="meta">역할을 선택하면 모델, Effort와 지침을 확인하고 바꿀 수 있습니다. 변경은 다음 실행부터 적용됩니다.</p>"#);
    for (role, note) in ROLES {
        let profile = role_model(&c["role_models"][role]);
        let title = label(&Value::from(role));
        write!(
            html,
            r#"<a href="/?lab={name}&amp;id=prompt-{role}" aria-label="{title} 프롬프트"><b>{title}</b><span><small>{note}</small><span class="run-model">{profile}</span></span></a>"#
        )?;
    }
    html.push_str("</section>");
    let model = match c["provider"].as_str() {
        Some("codex") => "연결됨 · Codex",
        Some("local") => "연결됨 · 로컬 모델 API",
        _ => "연결 안 됨",
    };
    if !owner {
        write!(
            html,
            "<section>읽기 전용 · 연구 모델 {model}<p>연구 범위 {}</p>{}<p>Exploration 목표 {}%</p><p>설계 비교 추적 {}</p></section>",
            text(c, "scope"),
            pi_request(c),
            c["exploration"],
            if c["comparison"] == true {
                "켜짐"
            } else {
                "꺼짐"
            }
        )?;
        return Ok(());
    }
    write!(
        html,
        r#"<section><h2>연구 모델</h2><p>{model}</p>
    <small>다음 실행부터 적용됩니다. Codex를 선택하면 역할의 요청과 연구 문맥이 구독 제공자에게 전송됩니다. 서버에서 허용한 연결만 사용할 수 있습니다.</small>
    <form data-cmd="connect codex" data-version="{version}"><button>기존 Codex 구독 연결</button></form>
    <form data-cmd="connect local" data-version="{version}"><button>로컬 모델 API 연결</button></form>
    <form data-cmd="connect off" data-version="{version}"><button>연결 해제</button></form></section>"#
    )?;
    let (op, title) = if c["mode"] == "running" {
        ("paused", "일시정지")
    } else {
        ("running", "연구 시작")
    };
    write!(
        html,
        r#"<form data-cmd="set mode {op}" data-version="{version}"><button>{title}</button></form>
    <form data-cmd="set scope" data-version="{version}"><label>연구 범위<textarea name="text" required>{}</textarea></label><button>범위 저장</button></form>
    <form data-cmd="set limits" data-version="{version}"><h2>연구자</h2>
    <label>동시에 실행할 연구자 수<input type="number" name="researchers" min="1" required value="{}"></label>
    <button>연구자 수 저장</button></form>
    <form data-cmd="set direction" data-version="{version}"><label>PI의 추가 요청 (선택)<textarea name="text" required>{}</textarea></label>
    <small>연구 목적에 없는 요청만 적어 주세요. 지울 때까지 유지됩니다.</small>
    <div><button>요청 저장</button><button value="clear" formnovalidate>요청 지우기</button></div></form>
    <form data-cmd="set comparison" data-version="{version}"><label>설계 비교 추적<select name="positional"><option value="off"{}>끄기</option><option value="on"{}>켜기</option></select></label><small>다음 새 배정부터 비교할 방법과 실행 결과를 이어서 봅니다.</small><button>비교 설정 저장</button></form>
    <form data-cmd="set exploration" data-version="{version}"><label>Exploration 목표 (%)<input type="number" min="0" step="any" max="100" name="positional" value="{}" required></label><small>Director가 연구를 고를 때 참고합니다. 멈추려면 일시정지를 사용하세요.</small><button>목표 저장</button></form>"#,
        text(c, "scope"),
        c["researchers"],
        text(c, "direction"),
        if c["comparison"] == true {
            ""
        } else {
            " selected"
        },
        if c["comparison"] == true {
            " selected"
        } else {
            ""
        },
        c["exploration"]
    )?;
    Ok(())
}

fn answer_summary(q: &Value) -> String {
    let field = |key: &str, none: &str| {
        if q[key].as_str().is_some_and(|v| !v.trim().is_empty()) {
            text(q, key)
        } else {
            none.into()
        }
    };
    format!(
        r#"<p><b>현재 답</b> {}</p><p><b>남은 의문</b> {}</p>"#,
        field("answer", "아직 검토된 답이 없습니다."),
        field("open", "아직 기록하지 않았습니다.")
    )
}

fn strategy(html: &mut String, value: &Value) -> Result<()> {
    let body = value["text"].as_str().unwrap_or_default().trim();
    if let Some(lead) = body.lines().next() {
        let task = value["task"].as_str().map_or_else(String::new, |id| {
            format!("<small>{} 배정 기준</small>", esc(id))
        });
        write!(
            html,
            r#"<details class="strategy"><summary><strong>Director의 현재 전략</strong>{task}<span aria-hidden="true">{}</span></summary><p>{}</p></details>"#,
            esc(lead),
            esc(body)
        )?;
    } else {
        html.push_str(r#"<p class="meta">아직 확정된 전략이 없습니다.</p>"#);
    }
    Ok(())
}

fn citation(html: &mut String, name: &str, commit: &str, item: &Value) -> Result<()> {
    let source = item["ref"].as_str().context("인용 ID 필요")?;
    let route: String = form_urlencoded::byte_serialize(source.as_bytes()).collect();
    write!(
        html,
        r#"<p>{} · <a href="/?lab={name}&amp;id={route}&amp;at={commit}">{}</a> {}</p>"#,
        text(item, "role"),
        esc(source),
        text(item, "title")
    )?;
    Ok(())
}

fn relationships(html: &mut String, name: &str, d: &Value) -> Result<()> {
    let args = d["arguments"].as_object().into_iter().flatten();
    let reverse = d["used_by"].as_array().into_iter().flatten();
    let others = d["uses"]
        .as_array()
        .into_iter()
        .flatten()
        .filter(|l| d["type"] != "Hypothesis" || l["role"] == "발상");
    let causal = d["causal"].as_array().into_iter().flatten();
    let count = d["uses"].as_array().map_or(0, Vec::len);
    let incoming = reverse.clone().count();
    if count == 0 && incoming == 0 && causal.clone().next().is_none() {
        if d["type"] == "Literature" {
            html.push_str(
                r#"<p class="meta">이 판본까지 직접 인용으로 연결된 기록이 없습니다.</p>"#,
            );
        }
        return Ok(());
    }
    let commit = text(d, "links_commit");
    let id = text(d, "id");
    let title = if d["type"] == "Hypothesis" {
        "논증과 연결된 기록"
    } else {
        "연구 기록의 연결"
    };
    write!(
        html,
        r#"<details class="graph"><summary><span>{title}</span> <small>인용 {count}건 · 인용된 횟수 {incoming}건</small></summary>"#
    )?;
    if causal.clone().next().is_some() {
        html.push_str(r#"<div class="argument"><h3>어떤 변화가 어떤 결과를 낳는지 묻습니다</h3><small>화살표는 검토하는 방향입니다. 효과가 입증됐는지는 본문에서 확인하세요.</small>"#);
        for pair in causal {
            let result = pair["result"]
                .as_str()
                .map_or(String::new(), |v| format!("{} · ", esc(v)));
            write!(
                html,
                "<p>{result}{} → {}</p>",
                text(pair, "cause"),
                text(pair, "effect")
            )?;
        }
        html.push_str("</div>");
    }
    if others.clone().next().is_some() {
        html.push_str(r#"<div class="argument"><h3>이 기록에서 인용한 자료</h3>"#);
        for link in others {
            citation(html, name, &commit, link)?;
        }
        html.push_str("</div>");
    }
    for (number, links) in args {
        write!(html, r#"<div class="argument"><h3>논증 {number}</h3>"#)?;
        for item in links.as_array().into_iter().flatten() {
            let source = text(item, "ref");
            citation(html, name, &commit, item)?;
            if item["current_evidence"].is_string() {
                let target = source.split('@').next().unwrap_or_default();
                let (style, note) = if item["refuted"] == true {
                    (r#" class="warn""#, " · 이 논증의 전제를 확인하세요.")
                } else {
                    ("", "")
                };
                write!(
                    html,
                    r#"<p{style}>인용 당시 {} → <a href="/?lab={name}&amp;id={target}&amp;at={commit}">현재 {}</a>{note}</p>"#,
                    text(item, "cited_evidence"),
                    text(item, "current_evidence")
                )?;
            }
        }
        write!(html, "<strong>↓ 예측 {id}</strong></div>")?;
    }
    if incoming > 0 {
        html.push_str(r#"<div class="argument"><h3>이 기록을 인용한 곳</h3>"#);
        for other in reverse {
            let target = text(other, "id");
            let rev = &other["version"];
            let argument = other["argument"]
                .as_u64()
                .map_or(String::new(), |n| format!(" · 논증 {n}"));
            let kind = match target.split('-').next() {
                Some("Q") => "연구 질문",
                Some("H") => "가설",
                Some("LIT") => "선행연구",
                _ => "실험",
            };
            write!(
                html,
                r#"<p class="citation"><small>{kind} · {} · 용도 {}{argument}</small><br><a href="/?lab={name}&amp;id={target}&amp;at={commit}">{target}@{rev} · {}</a></p>"#,
                text(other, "ref"),
                text(other, "role"),
                text(other, "title")
            )?;
        }
        html.push_str("</div>");
    }
    if d["used_by"]
        .as_array()
        .into_iter()
        .flatten()
        .chain(d["uses"].as_array().into_iter().flatten())
        .any(|item| item["role"] == "발상")
    {
        html.push_str(
            "<small>‘발상’은 아이디어의 출처입니다. 결론의 근거에는 포함하지 않습니다.</small>",
        );
    }
    html.push_str("</details>");
    Ok(())
}

fn comparison(h: &mut String, name: &str, data: &Value, detail: bool) -> Result<()> {
    if !detail && data["enabled"] != true {
        return Ok(());
    }
    let r = &data["current"];
    h.push_str(r#"<section class="comparison"><h2>설계 비교</h2>"#);
    if let Some(tid) = r["task"].as_str() {
        let status = match r["finding"].as_str() {
            Some("미확인") | None if r["recheck"].is_array() => "현재 판정 보류",
            None if r["stage"] == "approved" => "승인 · 반영 대기",
            None if r["phase"] == "측정 보고" => "판정 미확정",
            Some("미확인") | None => "아직 직접 비교하지 않음",
            Some(label) => label,
        };
        write!(
            h,
            r#"<div class="row"><a href="/?lab={name}&amp;id={tid}">{tid} · {}</a><strong>{}</strong></div>"#,
            text(r, "phase"),
            esc(status)
        )?;
        if r["candidate"].is_string() {
            write!(
                h,
                "<p><b>후보</b> {}<br><b>기준</b> {}</p>",
                text(r, "candidate"),
                text(r, "baseline")
            )?;
        }
        write!(h, "<p>{}</p>", text(r, "question"))?;
        if r["resume"].is_string() {
            write!(h, "<p>다시 비교할 조건 · {}</p>", text(r, "resume"))?;
        }
        if r["review_is_report"] == true && r["review"].is_string() {
            write!(
                h,
                "<details><summary>판정 범위 확인 · 검토 원문</summary><p>{}</p></details>",
                text(r, "review")
            )?;
        } else if r["review"].is_string() {
            write!(h, "<p><b>판정 범위</b> {}</p>", text(r, "review"))?;
        }
        if r["next"].is_string() {
            write!(h, "<p><b>후속 질문</b> {}</p>", text(r, "next"))?;
        }
        if let Some(prev) = r["after"].as_str() {
            let title = if r["design"] == "parallel" {
                "배정 당시 주 과제"
            } else {
                "직전 주 과제"
            };
            write!(
                h,
                r#"<a href="/?lab={name}&amp;id={prev}">{title} {prev}</a>"#
            )?;
        }
        for follow in data["followups"].as_array().into_iter().flatten() {
            let id = text(follow, "task");
            let title = if follow["design"] == "parallel" {
                "병행 배정"
            } else {
                "후속 배정"
            };
            write!(
                h,
                r#"<p><a href="/?lab={name}&amp;id={id}">{title} {id}</a> · {}</p>"#,
                text(follow, "reason")
            )?;
        }
        for exp in r["recheck"].as_array().into_iter().flatten() {
            write!(
                h,
                r#"<a href="/?lab={name}&amp;id={}">{} 근거 다시 보기</a> "#,
                val(exp),
                val(exp)
            )?;
        }
        let attempts = r["attempts"].as_array().context("시도 목록 필요")?;
        if !detail && !attempts.is_empty() {
            write!(
                h,
                "<details><summary>시도별 결과 요약 · {}건</summary>",
                attempts.len()
            )?;
        }
        for a in attempts.iter().rev() {
            let exp = text(a, "experiment");
            let link = if r["merged"].is_string() {
                format!(
                    r#"<a href="/?lab={name}&amp;id={exp}&amp;at={}">{exp}</a>"#,
                    text(r, "merged")
                )
            } else {
                exp
            };
            let badge = if r["recheck"].is_array() {
                "과거 자료"
            } else if !r["merged"].is_string() {
                "판정 미확정"
            } else if r["measured"]
                .as_array()
                .is_some_and(|ids| ids.contains(&a["id"]))
            {
                "판정 근거"
            } else {
                "판정 외"
            };
            let state = if let Some(outcome) = a["outcome"].as_str() {
                esc(outcome)
            } else if a["execution"] == "ended" {
                "실행 종료 · 결과 보고 대기".into()
            } else if a["unknown"] == true {
                "실행 종료 확인 필요".into()
            } else {
                "실행 중".into()
            };
            write!(h, "<h3>{link} · {} · {state} · {badge}</h3>", text(a, "id"))?;
            if a["result"].is_string() {
                write!(h, "<p>{}</p>", text(a, "result"))?;
            }
            if !detail {
                continue;
            }
            let rows = a["table"]["rows"].as_array().map_or(&[][..], Vec::as_slice);
            let title = if rows.is_empty() {
                "계획과 실행 기록".to_string()
            } else {
                format!("측정표 {}행 · 조건과 원자료", rows.len())
            };
            write!(
                h,
                "<details><summary>{title}</summary><p>{}</p><p>{}</p>",
                text(a, "input"),
                text(&a["plan"], "criterion")
            )?;
            for row in rows {
                write!(
                    h,
                    r#"<div class="measurement"><strong>{}</strong><small>{}</small><p>품질 · {}<br>비용 · {}<br>불확실성 · {}<br>작동 확인 · {}</p></div>"#,
                    text(row, "method"),
                    text(row, "setup"),
                    text(row, "quality"),
                    text(row, "cost"),
                    text(row, "uncertainty"),
                    text(row, "check")
                )?;
            }
            for (label, value) in [
                ("실행 기록", &a["log"]),
                ("측정표", &a["table"]["path"]),
                ("코드", &a["code_commit"]),
                ("결과", &a["result_commit"]),
            ] {
                if value.is_string() {
                    write!(h, "<small>{label} {}</small>", val(value))?;
                }
            }
            h.push_str("</details>");
        }
        if !detail && !attempts.is_empty() {
            h.push_str("</details>");
        }
        if detail {
            write!(h, "<code>orf show comparison {tid} --json</code>")?;
        }
    } else {
        h.push_str("<p>아직 직접 비교하지 않음</p>");
    }
    if data["last"]["task"].is_string() && data["last"]["task"] != r["task"] {
        let last = &data["last"];
        let id = text(last, "task");
        write!(
            h,
            r#"<p><a href="/?lab={name}&amp;id={id}">직전 비교 {id}</a> · {} {}<br>{}</p>"#,
            text(last, "phase"),
            text(last, "finding"),
            text(last, "review")
        )?;
    }
    if data["attention"].is_string() {
        write!(h, "<p class=\"warn\">{}</p>", text(data, "attention"))?;
    }
    h.push_str("</section>");
    Ok(())
}
