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
fn label(v: &Value) -> String {
    match v.as_str().unwrap_or("") {
        "researcher" => "연구자",
        "research-reviewer" => "검토자",
        "assigned" => "배정",
        "started" => "착수",
        "observation" => "관측",
        "request" => "응답 요청",
        "reply" => "답변",
        "report" => "보고",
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
fn alert(s: &Value) -> String {
    if s.is_string() {
        format!("<p class=\"warn\">{}</p>", val(s))
    } else {
        String::new()
    }
}
pub fn page(state: &mut ServerState, req: &Request, addr: &str) -> String {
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
        let get = |key: &str| {
            query
                .split('&')
                .filter_map(|kv| kv.split_once('='))
                .find(|(k, v)| *k == key && !v.is_empty())
                .map(|p| p.1)
        };
        let lab = get("lab").map(str::to_owned);
        if let Ok(mut page) = state.page_data(token, lab) {
            let route = get("id").map(|x| x.replace("%23", "#"));
            let s = page.info();
            let mut read = |words: &[&str]| page.get(words);
            let name = text(&s, "lab");
            let nav = format!(
                r#"<nav data-lab="{name}"><a href="/?lab={name}">{name} 연구실</a>
    <a href="/?lab={name}&amp;id=intent">연구 목적</a>
    <a href="/?lab={name}&amp;id=inbox">받은 편지함</a>
    <a href="/?lab={name}&amp;id=proposals">연구 단서</a>
    <a href="/?lab={name}&amp;id=settings">설정</a></nav><p role="alert"></p>"#
            );
            content =
                view(&s, route.as_deref(), get("at"), get("diff"), &mut read).unwrap_or_else(|e| {
                    format!(
                        "<h1>조회 보류</h1><p class=\"warn\">{}</p>",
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
    PAGE.replace("<!--content-->", &content)
}
fn view(
    s: &Value,
    id: Option<&str>,
    at: Option<&str>,
    diff: Option<&str>,
    read: &mut impl FnMut(&[&str]) -> Result<Value>,
) -> Result<String> {
    let name = text(s, "lab");
    let owner = s["account"] == "operator";
    let mut html = String::new();
    match id {
        Some("settings") => settings(&mut html, &read(&["show", "settings"])?, owner)?,
        Some("inbox") => {
            html.push_str("<h1>받은 편지함</h1>");
            let inbox = read(&["list", "inbox", "--limit", "1000000"])?;
            let items = inbox["items"].as_array().context("편지함 없음")?;
            if items.is_empty() {
                html.push_str("<section>도착한 소식이 없습니다.</section>");
            }
            for item in items.iter().rev() {
                let rid = text(item, "id");
                let request = rid.starts_with("R-");
                let kind = if !request {
                    "알림"
                } else if item["answer"].is_null() {
                    "답변 필요"
                } else {
                    "답변 완료"
                };
                write!(
                    html,
                    r#"<section><small>{rid}</small><h2>{}</h2><p>{}</p><p>{}</p>"#,
                    text(item, "text"),
                    text(item, "reason"),
                    text(item, "resume")
                )?;
                if let Some(tid) = item["task"].as_str() {
                    let t = read(&["show", tid])?;
                    write!(
                        html,
                        r#"<div class="meta"><a href="/?lab={name}&amp;id={tid}">{tid}</a> · 과제 {}</div>{}"#,
                        label(&t["stage"]),
                        alert(&t["problem"])
                    )?;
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
                for (kind, title, field) in [
                    ("literature", "문헌", "source"),
                    ("question", "질문", "text"),
                    ("hypothesis", "가설", "text"),
                ] {
                    write!(
                        html,
                        r#"<form data-cmd="propose {kind}"><label>{title} 제안<textarea name="{field}" required></textarea></label><button>{title} 보내기</button></form>"#
                    )?;
                }
            }
            for p in read(&["list", "proposals", "--limit", "1000000"])?["items"]
                .as_array()
                .into_iter()
                .flatten()
                .rev()
            {
                write!(
                    html,
                    "<section><b>{} · {}</b><p>{}</p><p>{}</p>",
                    text(p, "id"),
                    if p["cancelled"] == true {
                        "취소"
                    } else if p["task"].is_null() {
                        "접수"
                    } else if p["decision"].is_null() {
                        "미검토"
                    } else if p["decision"]["use"] == "yes" {
                        "사용"
                    } else {
                        "미사용"
                    },
                    text(p, "source"),
                    text(p, "text")
                )?;
                if let Some(task) = p["decision"]["task"].as_str() {
                    write!(
                        html,
                        r#"<a href="/?lab={name}&amp;id={task}">{task}</a> · {}"#,
                        text(&p["decision"], "reason")
                    )?;
                }
                html.push_str("</section>");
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
        Some("intent") => {
            write!(
                html,
                "<h1>연구 목적</h1><p class=\"meta\">{}/intent.md</p>",
                text(s, "root")
            )?;
            match read(&["show", "intent"]) {
                Ok(d) => write!(html, "<section><pre>{}</pre></section>", text(&d, "text"))?,
                Err(e) => write!(html, "<p class=\"warn\">{}</p>", esc(&e.to_string()))?,
            }
        }
        Some(task) if task.starts_with("T-") => {
            if let Some(seq) = diff {
                let d = read(&["show", task, "--diff", seq])?;
                return Ok(format!(
                    r#"<h1>{} · 검토한 변경</h1><a href="/?lab={name}&amp;id={}">과제 이력으로 돌아가기</a><pre>{}</pre>"#,
                    text(&d, "task"),
                    text(&d, "task"),
                    text(&d, "diff")
                ));
            }
            let t = read(&["show", task, "--history", "--limit", "1000000"])?;
            let action = label(&t["action"]);
            let target = text(&t, "target");
            write!(
                html,
                r#"<div class="top"><h1>{} · {action} {target}</h1><span class="pill">{}</span></div>
    <p>{}</p>{}<section><h2>선택 근거</h2><p>설정 {}판 · {}</p>"#,
                text(&t, "id"),
                label(&t["stage"]),
                text(&t, "condition"),
                alert(&t["problem"]),
                t["choice"]["version"],
                t["sample"].as_f64().map_or_else(
                    || "추첨 없이 근거 확인".to_string(),
                    |x| format!("추첨값 {x:.4}")
                )
            )?;
            for x in t["choice"]["choices"]
                .as_array()
                .context("선택 이력 없음")?
            {
                write!(
                    html,
                    "<span class=\"meta\">{} {} {:.2}%　</span>",
                    label(&x["action"]),
                    text(x, "target"),
                    x["probability"].as_f64().unwrap_or_default() * 100.
                )?;
            }
            write!(
                html,
                "<div class=\"meta\">기준 {}</div></section><section><h2>과제 이력</h2><ol class=\"history\">",
                text(&t["choice"], "commit")
            )?;
            for e in t["history"].as_array().context("이력 없음")? {
                let detail = &e["detail"];
                let run = e["run"]
                    .as_u64()
                    .map(|n| format!(" · 실행 {n}"))
                    .unwrap_or_default();
                write!(
                    html,
                    r#"<li data-seq="{}" data-event="{}"><b>{} {}</b> <small>{}{run}</small>"#,
                    e["seq"],
                    text(e, "event"),
                    label(&e["event"]),
                    label(&detail["decision"]),
                    label(&e["role"])
                )?;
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
                        ("discovery", "발굴 조사"),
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
                research_record(&mut html, &name, &d)?;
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
            let commit = text(&d, "commit");
            for link in d["uses"].as_array().into_iter().flatten() {
                let source = text(link, "ref");
                let route = source.replace('#', "%23");
                write!(
                    html,
                    r#"<p>{} · <a href="/?lab={name}&amp;id={route}&amp;at={commit}">{source}</a></p>"#,
                    text(link, "role")
                )?;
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
                if d["type"] == "Hypothesis" {
                    write!(
                        html,
                        r#"<form data-cmd="set priority {key}" data-version="{version}"><label>활용 우선순위<input type="number" name="positional" value="{}" required></label><button>우선순위 저장</button></form>"#,
                        d["priority"]
                    )?;
                }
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
        None => {
            let s = read(&["status"])?;
            let intent = read(&["show", "intent"]).unwrap_or_else(
                |e| serde_json::json!({"text":format!("---\n---\n연구 목적 확인 불가 · {e}")}),
            );
            let purpose = intent["text"]
                .as_str()
                .and_then(|s| s.split_once("\n---\n"))
                .map_or("", |s| s.1);
            write!(
                html,
                r#"<div class="top"><h1>연구 현황</h1><span class="pill">{}</span></div>
    <div class="meta">실행 중 {} · 대기 {} · 누적 과제 {}</div>{}
    <details class="mission"><summary>연구 목적</summary><p>{}</p><a href="/?lab={name}&amp;id=intent">목적 원문</a></details><div class="grid">"#,
                label(&s["mode"]),
                s["active"],
                s["waiting"],
                s["tasks"],
                alert(&s["problem"]),
                esc(purpose.trim())
            )?;
            let qs = read(&["list", "questions", "--limit", "1000000"])?;
            let hs = read(&["list", "hypotheses", "--limit", "1000000"])?;
            question_map(&mut html, &qs, &hs)?;
            html.push_str("<div>");
            if let Some(requests) = s["inbox"].as_array().filter(|r| !r.is_empty()) {
                html.push_str("<section><h2>받은 요청</h2>");
                for r in requests {
                    write!(
                        html,
                        "<div class=\"entry\"><b>{}</b><p>{}</p><small>{}</small></div>",
                        text(r, "id"),
                        text(r, "text"),
                        text(r, "reason")
                    )?;
                }
                html.push_str("</section>");
            }
            html.push_str("<section><h2>과제 이력</h2>");
            let tasks = read(&["list", "tasks", "--limit", "1000000"])?;
            if tasks["total"] == 0 {
                html.push_str("<p>첫 과제를 기다리고 있습니다.</p>")
            }
            for t in tasks["items"].as_array().into_iter().flatten().rev() {
                write!(
                    html,
                    r#"<div class="entry"><div class="row"><a href="/?lab={name}&amp;id={}">{} · {} {}</a><b>{}</b></div>
       <small>{} · {}건의 선택지</small>{}</div>"#,
                    text(t, "id"),
                    text(t, "id"),
                    label(&t["action"]),
                    text(t, "target"),
                    label(&t["stage"]),
                    label(&t["role"]),
                    t["choice"]["choices"].as_array().map_or(0, Vec::len),
                    alert(&t["problem"])
                )?;
            }
            html.push_str("</section></div></div>");
        }
    }
    Ok(html)
}

// 질문별 목록을 펼치기 전, 문서 하나를 한 번만 센다.
fn idea_origins(html: &mut String, questions: &[Value], hypotheses: &[Value]) -> Result<()> {
    let mut discovery = [0, 0];
    let mut research = [0, 0];
    let mut verify = [0, 0];
    let mut unknown = [0, 0];
    for (column, docs) in [questions, hypotheses].into_iter().enumerate() {
        for doc in docs {
            let row = match doc["origin"]["action"].as_str() {
                Some("discover-question" | "discover-hypothesis") => &mut discovery,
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

// 한 가설이 여러 질문에 답해도 가설 수와 연구 횟수는 원래 기록을 기준으로 한다.
fn question_map(html: &mut String, qs: &Value, hs: &Value) -> Result<()> {
    let questions = qs["items"].as_array().context("질문 목록 없음")?;
    let items = hs["items"].as_array().context("가설 목록 없음")?;
    let hypotheses = items
        .iter()
        .map(|h| (h["id"].as_str().unwrap(), h))
        .collect::<std::collections::BTreeMap<_, _>>();
    write!(
        html,
        r#"<div class="research"><div class="map-title"><h2>연구 질문과 가설</h2><span>질문 {}개 · 가설 {}개</span></div>"#,
        questions.len(),
        hypotheses.len()
    )?;
    if !questions.is_empty() || !items.is_empty() {
        idea_origins(html, questions, items)?;
    }
    if questions.is_empty() {
        html.push_str("<section>아직 등록된 질문이 없습니다.</section>");
    }
    for q in questions {
        let qid = text(q, "id");
        let links = q["hypotheses"]
            .as_array()
            .context("질문에 연결된 가설 목록 없음")?;
        write!(
            html,
            r#"<article data-question="{qid}">
          <div class="question">
            <h3><span class="kind">연구 질문 <code>{qid}</code></span>
              <a href="{}">{}</a></h3>
            <p>{}</p>{}
          </div>"#,
            text(q, "url"),
            text(q, "title"),
            text(q, "description"),
            alert(&q["restriction"])
        )?;
        if links.is_empty() {
            html.push_str(r#"<p class="empty">아직 연결된 가설이 없습니다.</p>"#);
        }
        for item in links {
            let h = hypotheses
                .get(item["id"].as_str().unwrap())
                .context("가설 정보 없음")?;
            let hid = text(h, "id");
            let hold = if h["hold"] == true { " · 보류" } else { "" };
            let rank = |key: &str| {
                h[key]
                    .as_u64()
                    .map_or_else(|| "확인 필요".to_string(), |n| format!("{n}위"))
            };
            write!(
                html,
                r#"<div data-hypothesis="{hid}" class="hypothesis">
              <span class="evidence" data-state="{}">{}{hold}</span>
              <h4><span class="kind">가설 <code>{hid}</code></span>
                <a href="{}">{}</a></h4>
              <p>{}</p>
              <div class="metrics"><span>Importance <b>{}</b></span><span>Novelty <b>{}</b></span><span>완료 <b>{}회</b></span></div>{}
            </div>"#,
                text(h, "evidence"),
                text(h, "evidence"),
                text(h, "url"),
                text(h, "title"),
                text(h, "description"),
                rank("importance"),
                rank("novelty"),
                h["cycles"],
                alert(&h["restriction"])
            )?;
        }
        html.push_str("</article>");
    }
    html.push_str("</div>");
    Ok(())
}

// 원문에 들어 있는 HTML은 글자로만 읽는다. 링크는 검증한 판본과 인용 목록으로 만든다.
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
        if let Some(background) = peer["description"].as_str() {
            write!(html, "<p>{}</p>", esc(background))?;
        }
    }
    html.push_str("</div>");
    Ok(())
}

fn research_record(html: &mut String, name: &str, d: &Value) -> Result<()> {
    let kind = match d["type"].as_str() {
        Some("Question") => "연구 질문",
        Some("Hypothesis") => "가설",
        Some("Literature") => "선행연구",
        Some("Experiment") => "실험",
        _ => anyhow::bail!("연구 기록 유형 확인 필요"),
    };
    let commit = text(d, "commit");
    let title = d["title"].as_str().context("제목 없음")?;
    write!(
        html,
        r#"<div class="record" data-kind="{}"><h1><span class="kind">{kind} <code>{}</code></span>{}</h1>"#,
        text(d, "type"),
        text(d, "id"),
        esc(title)
    )?;
    if let Some(id) = d["origin"]["task"].as_str() {
        write!(
            html,
            r#"<a class="origin" href="/?lab={name}&amp;id={}">처음 등록한 과제 · {} · {}</a>"#,
            esc(id),
            esc(id),
            label(&d["origin"]["action"])
        )?;
    }
    if d["type"] == "Hypothesis" {
        related_research(
            html,
            name,
            &commit,
            &d["questions"],
            "이 가설이 답하는 질문",
        )?;
        html.push_str(r#"<h2 class="claim">가설의 내용</h2>"#);
    }
    write!(html, "<p>{}</p>", text(d, "description"))?;
    if d["type"] == "Question" {
        related_research(html, name, &commit, &d["hypotheses"], "이 질문에 대한 가설")?;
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

fn settings(html: &mut String, c: &Value, owner: bool) -> Result<()> {
    let version = &c["version"];
    write!(
        html,
        r#"<h1>설정</h1><p class="meta">설정 {version}판 · {} · 연구자 {}/{}</p>"#,
        label(&c["mode"]),
        c["usage"]["researchers"],
        c["researchers"]
    )?;
    if !owner {
        write!(
            html,
            "<section>읽기 전용 · 연구 범위<p>{}</p></section>",
            text(c, "scope")
        )?;
        return Ok(());
    }
    let model = match c["provider"].as_str() {
        Some("codex") => "연결됨 · Codex",
        Some("local") => "연결됨 · 로컬 모델 API",
        _ => "연결 안 됨",
    };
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
    <form data-cmd="set selection" data-version="{version}"><h2>연구 선택 비율</h2><small>합계 100% 또는 모두 0%</small>"#,
        text(c, "scope"),
        c["researchers"]
    )?;
    for key in crate::control::ACTIONS {
        write!(
            html,
            r#"<label>{} (%)<input type="number" min="0" step="any" max="100" name="{key}" value="{}" required></label>"#,
            label(&Value::from(key)),
            c["selection"][key]
        )?;
    }
    html.push_str("<button>비율 저장</button></form>");
    for role in [crate::api::RESEARCHER, crate::api::REVIEWER] {
        write!(
            html,
            r#"<form data-cmd="set instructions {role}" data-version="{version}"><label>{} 추가 지침<textarea name="text" required>{}</textarea></label><button>지침 저장</button><button value="clear" formnovalidate>지침 지우기</button></form>"#,
            label(&Value::from(role)),
            text(&c["instructions"], role)
        )?;
    }
    Ok(())
}
