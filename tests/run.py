"""독립 프로세스로 CLI, HTTP, Git을 검사한다. 과거 판정은 읽지 않는다."""
import argparse
import collections
import inspect
import json
from pathlib import Path
import re
import platform
import subprocess as sp
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return sp.check_output(["git", *args], cwd=ROOT, text=True).strip()


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("cases", nargs="*", help="예시 A 또는 1.02 1.04")
    parser.add_argument('--live',action='store_true',help='기존 구독과 로컬 모델 API 및 공개 원문을 사용하는 시험 포함')
    args = parser.parse_args()
    (ROOT/'target'/'live.json').unlink(missing_ok=True)
    if args.live:
        import lab
        lab.allow_live=True
    for ext in ('json','md'):
        (ROOT / 'target' / ('trace.'+ext)).unlink(missing_ok=True)
    ids = {}
    for f in (ROOT / "spec").glob("*.md"):
        for key in re.findall(r"^### ((?:SYS|ARC)-[A-Z]+-\d+)\s*$", f.read_text(), re.M):
            if key in ids:
                raise SystemExit("중복 ID " + key)
            ids[key] = str(f.relative_to(ROOT))
    if not ids:
        raise SystemExit("명세 ID를 찾지 못했습니다")
    tests = {}
    for suite in unittest.defaultTestLoader.discover(str(ROOT / "tests"), "test_*.py"):
        for group in suite:
            for test in group:
                fn = getattr(test, test._testMethodName)
                cid, keys = fn.trace
                if cid in tests or not keys or set(keys) - ids.keys():
                    raise SystemExit(f"시험 ID 또는 연결 오류 {cid} {keys}")
                tests[cid] = (test, dict(stage=test.stage, ids=keys, test=test.id(),
                                        location=f"tests/{Path(inspect.getfile(fn)).name}:{inspect.getsourcelines(fn)[1]}",
                                        status="미실행"))
    selected = {cid for cid, (_, t) in tests.items() if (args.live or t['stage']!='실환경')
                and (not args.cases or cid in args.cases or t["stage"] in args.cases)}
    if not args.live and ('실환경' in args.cases or any(t['stage']=='실환경' and k in args.cases for k,(_,t) in tests.items())):
        raise SystemExit('외부 원문·기존 구독 사용 시험에는 --live가 필요합니다')
    if not selected or set(args.cases) - tests.keys() - {t["stage"] for _, t in tests.values()}:
        raise SystemExit("시험 선택 오류")
    commit = git("rev-parse", "HEAD")
    dirty = bool(git("status", "--porcelain"))
    start = time.monotonic()
    built = sp.run(["cargo", "build", "--locked"], cwd=ROOT).returncode == 0
    seconds = time.monotonic() - start
    for cid in sorted(selected) if built else []:
        test, t = tests[cid]
        st = time.monotonic()
        res = test.run()
        t["seconds"] = round(time.monotonic() - st, 3)
        t["status"] = ("실패" if not res.wasSuccessful() or res.expectedFailures else
                       "미실행" if res.skipped or res.testsRun != 1 else "통과")
        print(t["status"], cid, t["test"], t["seconds"], flush=True)
        for _, trace in res.failures + res.errors:
            print(trace)
    cases = {cid: t for cid, (_, t) in tests.items()}
    requirements = {}
    for key, source in sorted(ids.items()):
        links = [cid for cid, t in cases.items() if key in t["ids"]]
        states = [cases[cid]["status"] for cid in links]
        status = next((s for s in ("실패", "미실행", "통과") if s in states), "미연결")
        requirements[key] = dict(source=source, cases=links, status=status)
    counts = dict(collections.Counter(x["status"] for x in requirements.values()))
    changed = commit != git("rev-parse", "HEAD") or bool(git("status", "--porcelain"))
    report = dict(live=args.live,commit=commit, dirty=dirty or changed, built=built, build_seconds=round(seconds, 3),
                  system=platform.system(), architecture=platform.machine(), python=platform.python_version(),
                  rust=sp.check_output(['rustc','--version'],text=True).strip(),
                  git=sp.check_output(['git','--version'],text=True).strip(),
                  tests_seconds=round(time.monotonic()-start-seconds, 3),
                  counts=counts, requirements=requirements, cases=cases)
    out = ROOT / "target"
    out.mkdir(exist_ok=True)
    elapsed = [(t["seconds"], cid) for cid, t in cases.items() if "seconds" in t]
    duration, longest = max(elapsed, default=(0, None))
    report["longest_case"] = longest
    summary = f"빌드 {report['build_seconds']}초 · 시험 {report['tests_seconds']}초"
    if longest:
        summary += f" · 가장 긴 시험 {longest} ({duration}초)"
    print(summary)
    (out / "trace.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    rows = [f"# ORF 요구사항별 검증 결과\n\n{commit}" + (" (작업본)" if report["dirty"] else ""),
            "\n" + summary,
            "\n" + " · ".join(f"{s} {n}" for s, n in counts.items()),
            "\n통과는 이 실행에서 연결된 시험을 모두 통과했다는 뜻이다. 미연결과 미실행은 미검증이다. 개별 사례가 연구의 일반적 품질을 보장하지 않는다.",
            "\n|요구사항|판정|시험|\n|---|---|---|"]
    rows += [f"|{k}|{v['status']}|{', '.join(v['cases'])}|" for k,v in requirements.items()]
    rows += ["\n|시험|판정|구현|초|\n|---|---|---|---|"]
    rows += [f"|{k}|{v['status']}|{v['location']} {v['test']}|{v.get('seconds','')}|" for k,v in sorted(cases.items())]
    (out / "trace.md").write_text("\n".join(rows)+"\n")
    print(commit[:10], len(selected), "시험", counts, "target/trace.md")
    if '미연결' in counts:
        print('시험에 연결되지 않은 요구사항이 있습니다.')
    return int(not built or '미연결' in counts or any(cases[x]["status"] != "통과" for x in selected)
               or (args.live and not args.cases and counts!={"통과":len(ids)})
               or git("rev-parse","HEAD") != commit)


if __name__ == "__main__":
    raise SystemExit(run())
