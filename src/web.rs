//! HAI 읽기 화면. 웹과 CLI가 같은 권한 검사와 조회를 거친다.
use crate::api::{Command, ServerState};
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
        let mut read = |words: &[&str]| {
            state.execute(
                token,
                Command {
                    lab: lab.clone(),
                    args: words.iter().map(|w| w.to_string()).collect(),
                },
            )
        };
        if let Ok(s) = read(&["status"]) {
            content = view(&s, get("id"), get("at"), &mut read).unwrap_or_else(|e| {
                format!(
                    "<h1>조회 보류</h1><p class=\"warn\">{}</p>",
                    esc(&e.to_string())
                )
            });
        }
    }
    PAGE.replace("<!--content-->", &content)
}
fn view(
    s: &Value,
    id: Option<&str>,
    at: Option<&str>,
    read: &mut impl FnMut(&[&str]) -> Result<Value>,
) -> Result<String> {
    let name = text(s, "lab");
    let mut html = format!(r#"<a href="/?lab={name}">{name} 연구실</a>"#);
    match id {
        Some(task) if task.starts_with("T-") => {
            let t = read(&["show", task, "--history", "--limit", "1000000"])?;
            let action = label(&t["action"]);
            let target = text(&t, "target");
            write!(
                html,
                r#"<div class="top"><h1>{} · {action} {target}</h1><span class="pill">{}</span></div>
    <p>{}</p>{}<section><h2>선택 근거</h2><p>설정 {}판 · 추첨값 {:.4}</p>"#,
                text(&t, "id"),
                label(&t["stage"]),
                text(&t, "condition"),
                alert(&t["problem"]),
                t["choice"]["version"],
                t["sample"].as_f64().unwrap_or_default()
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
                for field in ["reason", "text", "source", "resume"] {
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
        None => {
            let intent = read(&["show", "intent"])?;
            let purpose = intent["text"]
                .as_str()
                .and_then(|s| s.split_once("\n---\n"))
                .map_or("", |s| s.1);
            write!(
                html,
                r#"<div class="top"><h1>연구 현황</h1><span class="pill">{}</span></div>
    <div class="meta">실행 중 {} · 대기 {} · 누적 과제 {} · <a href="/?lab={name}&amp;id=intent">목적 원문</a></div>{}
    <div class="purpose"><h2>연구 목적</h2><p>{}</p></div><div class="grid"><section><h2>연구 질문과 가설</h2>"#,
                label(&s["mode"]),
                s["active"],
                s["waiting"],
                s["tasks"],
                alert(&s["problem"]),
                esc(purpose.trim())
            )?;
            let qs = read(&["list", "questions"])?;
            if qs["total"] == 0 {
                html.push_str("<p>아직 등록된 질문이 없습니다.</p>")
            }
            for q in qs["items"].as_array().into_iter().flatten() {
                write!(
                    html,
                    r#"<div class="entry"><a href="{}">{}</a><p>{}</p></div>"#,
                    text(q, "url"),
                    text(q, "title"),
                    text(q, "description")
                )?;
                let hs = read(&["list", "hypotheses", "--related", q["id"].as_str().unwrap()])?;
                for h in hs["items"].as_array().into_iter().flatten() {
                    write!(
                        html,
                        r#"<div class="entry"><div class="row"><a href="{}">{}</a><span class="pill">{}{}</span></div>
         <p>{}</p><div class="stats"><span>중요도 <b>{}위</b></span><span>신규성 <b>{}위</b></span><span>완료 <b>{}회</b></span></div>{}</div>"#,
                        text(h, "url"),
                        text(h, "title"),
                        text(h, "evidence"),
                        if h["hold"] == true { " · 보류" } else { "" },
                        text(h, "description"),
                        h["importance"],
                        h["novelty"],
                        h["cycles"],
                        alert(&h["restricted_by"])
                    )?;
                }
            }
            html.push_str("</section><div>");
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
    write!(
        html,
        "<footer>로컬 Git · main<br><code>{}</code></footer>",
        text(s, "root")
    )?;
    Ok(html)
}
