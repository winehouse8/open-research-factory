mod api;
mod comparison;
mod control;
mod director;
mod evidence;
mod graph;
mod merge;
mod provider;
mod resources;
mod runtime;
mod selection;
mod store;
mod submission;
mod task;
mod web;
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::{
    env, fs,
    io::{self, Read, Write},
    path::PathBuf,
};
use tiny_http::{Header, Method, Request, Response, Server};

const MANUAL: &str = include_str!("../content/personal-ai.md");

fn main() {
    let mut args: Vec<_> = env::args().skip(1).collect();
    if args.first().map(String::as_str) == Some("serve") {
        if let Err(e) = serve(&args[1..]) {
            eprintln!("서버 시작 실패 · {e}");
            std::process::exit(1)
        }
        return;
    }
    let machine = args.last().is_some_and(|x| x == "--json");
    if machine {
        args.pop();
    }
    let result = client(args).unwrap_or_else(error);
    if machine {
        println!("{result}")
    } else if let Some(s) = result["data"].as_str() {
        println!("{s}")
    } else {
        println!("{}", serde_json::to_string_pretty(&result).unwrap());
    }
    if result["ok"] != true {
        std::process::exit(1)
    }
}
fn error(err: anyhow::Error) -> Value {
    json!({"ok":false,"error":err.to_string()})
}
fn client(mut args: Vec<String>) -> Result<Value> {
    if args.is_empty() || args.iter().any(|s| s == "--help") {
        return Ok(
            json!({"ok":true,"data":format!("orf serve --state DIR demo=/절대/경로\norf [--lab 이름] status [--json]\n{MANUAL}")}),
        );
    }
    let mut lab = env::var("ORF_LAB").ok();
    if args.first().is_some_and(|x| x == "--lab") {
        ensure!(args.len() >= 3, "연구실과 명령 필요");
        lab = Some(args.remove(1));
        args.remove(0);
    }
    if let Some(i) = args.iter().position(|x| x == "--file") {
        let file = args.get(i + 1).context("파일 경로 필요")?;
        let mut buf = String::new();
        if file == "-" {
            io::stdin().read_to_string(&mut buf)?;
        } else {
            buf = fs::read_to_string(file)?;
        }
        args[i] = "--text".into();
        args[i + 1] = buf;
    }
    ensure!(
        !args.first().is_some_and(|s| s == "connect"),
        "모델은 웹 설정에서 연결하세요"
    );
    let url = env::var("ORF_URL").context("ORF_URL 필요")?;
    let port = url
        .strip_prefix("http://127.0.0.1:")
        .context("로컬 서버만 사용")?
        .parse::<u16>()?;
    let token = env::var("ORF_TOKEN").context("ORF_TOKEN 필요")?;
    let config = ureq::Agent::config_builder()
        .proxy(None)
        .max_redirects(0)
        .timeout_global(Some(std::time::Duration::from_secs(155)))
        .build();
    let agent: ureq::Agent = config.into();
    let mut response = agent
        .post(format!("http://127.0.0.1:{port}/api"))
        .header("Authorization", format!("Bearer {token}"))
        .send_json(json!({"lab":lab,"args":args}))
        .map_err(|_| anyhow::anyhow!("로컬 API 연결 실패"))?;
    // 로컬에서 명시적으로 요청한 변경 원문은 단일 CSV도 클 수 있다.
    if args.iter().any(|a| a == "--diff") || args.starts_with(&["agent".into(), "context".into()]) {
        let input = io::BufReader::new(response.body_mut().as_reader());
        return Ok(serde_json::from_reader(input)?);
    }
    Ok(response.body_mut().read_json()?)
}
fn serve(args: &[String]) -> Result<()> {
    ensure!(
        args.len() >= 3 && args[0] == "--state",
        "orf serve --state DIR name=/path"
    );
    let state = PathBuf::from(&args[1]);
    let mut server_state = api::ServerState::open(&state, &args[2..])?;
    let server = Server::http("127.0.0.1:0").map_err(|_| anyhow::anyhow!("로컬 포트 열기 실패"))?;
    let addr = server.server_addr().to_string();
    server_state.runtime.url = format!("http://{addr}");
    server_state.maintain(false)?;
    println!("http://{addr}");
    io::stdout().flush()?;
    let (send, receive) = std::sync::mpsc::channel::<(Request, String, api::Command, Result<()>)>();
    let mut auto = std::time::Instant::now();
    // 서버는 판본과 권한을 확정한다. 원문을 전송하는 동안 DB나 실행기를 점유하지 않는다.
    let mut downloads = Vec::<std::thread::JoinHandle<()>>::new();
    let mut busy = std::collections::HashMap::<String, std::thread::JoinHandle<()>>::new();
    loop {
        let tick = auto.elapsed().as_millis() >= 250;
        if tick {
            auto = std::time::Instant::now();
        }
        server_state.maintain(tick)?;
        while let Ok((req, token, input, connected)) = receive.try_recv() {
            respond(
                req,
                connected.and_then(|_| server_state.execute(&token, input)),
            );
        }
        let Some(mut req) = server.recv_timeout(std::time::Duration::from_millis(80))? else {
            continue;
        };
        let (mime, body, review) = if req.method() == &Method::Get
            && req.url().split('?').next() == Some("/")
        {
            let (body, review) = web::page(&mut server_state, &req, &addr);
            ("text/html", body, review)
        } else {
            busy.retain(|_, h| !h.is_finished());
            let result = parse(&mut req, &addr).and_then(|(token, mut input)| {
                if let [a, b, k, question] = input.args.as_slice()
                    && a == "agent"
                    && b == "infer"
                    && k == "--text"
                {
                    ensure!(!busy.contains_key(&token), "이미 모델 실행 중");
                    let text = question.clone();
                    input.args = vec!["agent".into(), "context".into(), "--summary".into()];
                    let ctx = server_state.execute(&token, input)?;
                    return Ok(Reply::Model(token, ctx, text));
                }
                if let [verb, noun, ..] = input.args.as_slice()
                    && matches!(
                        (verb.as_str(), noun.as_str()),
                        ("list", "models") | ("set", "model")
                    )
                {
                    let choice = server_state.check_models(&token, &mut input)?;
                    ensure!(!busy.contains_key(&token), "모델 목록 조회 중");
                    return Ok(Reply::Catalog(token, input, choice));
                }
                if input.args.first().is_some_and(|x| x == "connect") {
                    server_state.check_connection(&token, &input)?;
                    ensure!(!busy.contains_key(&token), "모델 연결 확인 중");
                    return Ok(Reply::Connection(token, input));
                }
                server_state.execute(&token, input).map(Reply::Ready)
            });
            let data = match result {
                Ok(Reply::Catalog(key, input, choice)) => {
                    let queue = send.clone();
                    busy.insert(
                        key.clone(),
                        std::thread::spawn(move || {
                            if input.args[0] == "list" {
                                respond(req, provider::catalog());
                            } else {
                                let checked = choice.as_ref().map_or(Ok(()), provider::check_model);
                                let _ = queue.send((req, key, input, checked));
                            }
                        }),
                    );
                    continue;
                }
                Ok(Reply::Connection(key, input)) => {
                    let queue = send.clone();
                    busy.insert(
                        key.clone(),
                        std::thread::spawn(move || {
                            let outcome = provider::connect(&input.args[1]);
                            let _ = queue.send((req, key, input, outcome));
                        }),
                    );
                    continue;
                }
                Ok(Reply::Model(key, ctx, text)) => {
                    busy.insert(
                        key,
                        std::thread::spawn(move || {
                            respond(req, provider::infer(ctx, text));
                        }),
                    );
                    continue;
                }
                Ok(Reply::Ready(v)) => json!({"ok":true,"data":v}),
                Err(e) => error(e),
            };
            let review = data["data"]["diff_seq"].is_u64();
            ("application/json", data.to_string(), review)
        };
        if review {
            // 느린 연결이 붙잡을 수 있는 원문 사본 수를 제한한다.
            downloads.retain(|job| !job.is_finished());
            if downloads.len() < 4 {
                downloads.push(std::thread::spawn(move || deliver(req, mime, body)));
            } else {
                let msg = "다른 변경 원문을 전송 중입니다. 잠시 뒤 다시 열어 주세요.";
                if mime == "text/html" {
                    deliver(
                        req,
                        mime,
                        format!("<!doctype html><html lang=ko><main>{msg}</main></html>"),
                    );
                } else {
                    respond(req, Err(anyhow::anyhow!(msg)));
                }
            }
        } else {
            deliver(req, mime, body);
        }
    }
}
fn deliver(req: Request, mime: &str, body: String) {
    let _ = req.respond(
        Response::from_string(body)
            .with_header(
                Header::from_bytes("Content-Type", format!("{mime}; charset=utf-8")).unwrap(),
            )
            .with_header(Header::from_bytes("Cache-Control", "no-store").unwrap()),
    );
}
fn respond(req: Request, value: Result<Value>) {
    let body = value
        .map(|v| json!({"ok":true,"data":v}))
        .unwrap_or_else(error);
    deliver(req, "application/json", body.to_string());
}
enum Reply {
    Connection(String, api::Command),
    Catalog(String, api::Command, Option<Value>),
    Model(String, Value, String),
    Ready(Value),
}
fn parse(req: &mut Request, addr: &str) -> Result<(String, api::Command)> {
    if req.method() != &Method::Post || req.url() != "/api" {
        bail!("지원하지 않는 API")
    }
    let header = |name: &'static str| {
        req.headers()
            .iter()
            .find(|h| h.field.equiv(name))
            .map(|h| h.value.as_str())
    };
    ensure!(header("Host") == Some(addr), "로컬 호스트 필요");
    let token = header("Authorization")
        .and_then(|s| s.strip_prefix("Bearer "))
        .context("인증 필요")?
        .to_owned();
    let input: api::Command =
        serde_json::from_reader(req.as_reader().take(1048576)).context("요청 형식 오류")?;
    Ok((token, input))
}
