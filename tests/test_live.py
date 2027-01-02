"""공개 논문과 합성 입력만 사용한다. 별도 --live 실행에서만 선택한다."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess as sp
import lab as test_lab
import time
from urllib.request import urlopen
from lab import Lab,case,ROOT,READ
from test_web import browser


def codex_env():
    exe=shutil.which('codex')
    if not exe or sp.run([exe,'login','status'],capture_output=True).returncode:
        raise RuntimeError('이 기기에 기존 Codex 구독 로그인이 필요합니다')
    return dict(ORF_CODEX=exe,ORF_CODEX_HOME=os.environ.get('CODEX_HOME',str(Path.home()/'.codex')))


def start_api(lab):
    model=Path(os.environ['ORF_GGUF'])
    assert hashlib.sha256(model.read_bytes()).hexdigest()=='74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db'
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    addr=f'http://127.0.0.1:{port}'
    # 연결 확인에 쓰는 단어가 무작위 추출에 따라 달라지지 않게 한다.
    server=sp.Popen(['llama-server','-m',model,'-ngl','0','--host','127.0.0.1','--port',str(port),
                     '-c','8192','-t','4','--temp','0','--seed','42','--no-webui','--alias','orf','--log-disable'],
                    cwd=lab.base,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    lab.addCleanup(server.wait,timeout=10)
    lab.addCleanup(server.terminate)
    until=time.monotonic()+35
    while time.monotonic()<until and server.poll() is None:
        try:
            with urlopen(addr+'/health',timeout=1) as response:
                if response.status==200:return addr
        except OSError:
            time.sleep(.15)
    raise RuntimeError('시험용 로컬 모델 시작 실패')


class Live(Lab):
    stage='실환경'
    def setUp(self):
        if not getattr(test_lab,'allow_live',False):
            self.skipTest('tests/run.py --live가 필요합니다')
        super().setUp()


class Provider(Live):

    @case("3.10", "ARC-FRAME-025 SYS-HAI-012 SYS-HAI-013 ARC-FRAME-015 ARC-FRAME-016 ARC-CYCLE-001 ARC-GOAL-023")
    def test_models(self):
        self.seed()
        api=start_api(self)
        self.worker("""
assert 'ORF_CODEX_HOME' not in os.environ and 'ORF_MODEL_API' not in os.environ
assert '반복 관측' in ctx['research_goal'] and ctx['instructions']['common']
assert 'T-1'==task['id']
call('set','mode','paused',fail=True)
marker='PINEAPPLE' if author else 'BANANA'
question='For this connection test, repeat only the word '+marker+'.'
r=call('agent','infer','--text',question)
assert r['provider']=='local'
assert marker in r['answer'].upper(), r['answer'][:90]
observe('실제 모델 응답 '+r['answer'][:20])
if author:submit('합성 입력의 계산을 확인함')
else:call('agent','approve',*pair,'--checked','--text','검토 사본 확인')
""",ORF_MODEL_API=api,**codex_env())
        self.cli('agent','infer','--text','호출 금지',fail=True)
        self.cli('connect','local',token=READ,fail=True)
        browser(self,'model',button='기존 Codex 구독 연결',connected='연결됨 · Codex')
        browser(self,'model',button='로컬 모델 API 연결',connected='연결됨 · 로컬 모델 API')
        self.assertEqual(self.cli('show','settings')['provider'],'local')
        self.study()
        for i,stage in enumerate(['assigned','done']):
            self.pulse('role'+str(i))
            t=self.await_task(lambda t:t['run'] is None and (t['stage']==stage or t['history'][-1]['event']=='interrupted'),timeout=100)
            self.assertNotEqual(t['history'][-1]['event'],'interrupted',(self.base/'server.log').read_text()[-340:])
        self.assertEqual({e['role'] for e in t['history'] if e['event']=='observation'},{'researcher','research-reviewer'})
        self.assertEqual(len(set(e['run'] for e in t['history'] if e['event']=='started')),2)


def public_sources(base):
    # URL 고정, 새 실험마다 공개 원문을 다시 받는다. 추출본은 결과 보고서에 싣지 않는다.
    papers=[
        ('Lee 외 · 언어모델','https://aclanthology.org/2022.acl-long.577.pdf','ACL 2022','Deduplicating Training Data',[1,6,8]),
        ('Barz · Denzler · 이미지','https://arxiv.org/pdf/1902.00423','1902.00423v2','Purging CIFAR',[1,3,5])]
    paths=[]
    for j,(_,url,*_) in enumerate(papers):
        path=base/(str(j)+'.pdf')
        sp.run(['curl','--fail','--silent','--show-error','--max-time','45','--proto','=https',url,'-o',path],check=True)
        assert path.read_bytes().startswith(b'%PDF')
        paths.append(path)
    sp.run(['swift',ROOT/'tests/papers.swift',*paths],check=True,timeout=120)
    rows=[]
    for (label,url,version,title,nums),path in zip(papers,paths):
        pages=json.loads(Path(str(path)+'.json').read_text())
        assert title in pages[0] and all(len(pages[n-1])>1000 for n in nums)
        extracts=['p.'+str(n)+' '+' '.join(pages[n-1].split())[:1500] for n in nums]
        rows.append(dict(label=label,url=url,version=version,pages='PDF '+','.join(map(str,nums))+'쪽 일부',
                         sha256=hashlib.sha256(path.read_bytes()).hexdigest(),text=extracts))
    return rows


def survey(lab):
    env=codex_env()
    lab.start(**env)
    browser(lab,'model',button='기존 Codex 구독 연결',connected='연결됨 · Codex')
    for role in ['researcher','research-reviewer']:
        lab.cli('set','instructions',role,'--text','공개된 논문의 결과만 직접 근거로 사용한다. 표본의 독립성이 핵심이다.')
    lab.assertEqual(lab.git('remote'),'')
    summary=[]
    # 같은 구독으로 실행 중인 연구실과 시험 요청이 몰리지 않게 시작 간격을 조절한다.
    interval=float(os.getenv('ORF_LIVE_INTERVAL_SECONDS','0'))
    next_start=time.monotonic()
    for n in range(1,5):
        sources=public_sources(lab.base)
        if n==1:
            lab.cli('propose','literature','--source',sources[0]['url'])
        lab.worker('sources='+repr(sources)+'\n'+(ROOT/'tests/study.py').read_text()+'\n'+(ROOT/'tests/live_roles.py').read_text(),**env)
        lab.prefer='discover-question' if n in [1,4] else 'discover-hypothesis'
        lab.cli('set','mode','running')
        initial=lab.git('rev-parse','main')
        key=f'T-{n}'
        lab.assertEqual(lab.pulse('reserve'+str(n))['task'],key)
        before=lab.cli('list','hypotheses')['total']
        for attempt in range(6):
            time.sleep(max(0,next_start-time.monotonic()))
            next_start=time.monotonic()+interval
            signal=f'{n}-{attempt}'
            print('실환경',key,lab.task(key)['role'],flush=True)
            lab.assertEqual(lab.pulse(signal)['task'],key)
            t=lab.await_task(lambda t:not t['run'] and t['stage'] in ('assigned','done'),key,timeout=165)
            if t['history'][-1]['event']=='interrupted':
                log=(lab.base/'server.log').read_text()
                # 원문과 인증 정보가 보고서에 복제되지 않도록 마지막 오류만 확인한다.
                last=log.splitlines()[-1] if log else '보고 전 중단'
                lab.fail(key+' '+last[-180:])
            if t['stage']=='done':break
        reasons=[e['detail']['text'] for e in t['history'] if e['event']=='report'
                 and e['detail'].get('decision')=='revise']
        lab.assertEqual(t['stage'],'done',str(reasons or t['history'][-1]['detail'])[-480:])
        lab.assertNotEqual(initial,lab.git('rev-parse','main'))
        events=t['history']
        reports=[e['detail'] for e in events if e['event']=='report']
        studied=[r['study'] for r in reports if 'study' in r][-1]
        summary.append(dict(task=key,action=t['action'],target=t['target'],before=before,
            refs=[e['detail']['source'] for e in events if e['event']=='observation'],
            report=studied,run_ids=[e['run'] for e in events if e['event']=='started'],
            decisions=[r['decision'] for r in reports if 'decision' in r],
            commit=t['candidate'],initial=initial))
        lab.cli('set','mode','paused')
        print('반영',key,summary[-1]['decisions'],flush=True)
    h=lab.cli('show','H-2-1')
    q=lab.cli('show','Q-1-1')
    status=lab.cli('status')
    for item in (q,h):
        lab.assertNotEqual(item['title'],item['description'])
    browser(lab,'live',question=q['title'],hypothesis=h['title'],cycles=h['cycles'],tasks=status['tasks'],
            background=q['description'],comparison=h['description'])
    lab.assertEqual(h['cycles'],0)
    lab.assertEqual(lab.git('rev-list','--count','--merges','main'),'4')
    report=dict(cycles=summary,clue=lab.cli('show','P-1')['decision'],count=status['tasks'],runs=status['runs'])
    evidence=dict(commit=sp.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        sources=[dict(url=s['url'],pages=s['pages'],sha256=s['sha256']) for s in sources],
        cycles=[dict({k:v for k,v in row.items() if k!='report'},
                observation=row['report']['observation'],limit=row['report']['limit'],next=row['report']['next'])
                for row in summary],runs=status['runs'])
    (ROOT/'target/live.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
    return report


class Discovery(Live):
    result=None
    failed=False

    def observed(self):
        # 세 가지 관점으로 같은 네 사이클을 검사한다. 실행 사이에는 재사용하지 않는다.
        cls=type(self)
        if cls.failed:self.fail('이 실행의 공통 실환경 시나리오 중단')
        if cls.result is None:
            cls.failed=True
            cls.result=survey(self)
            cls.failed=False
        return cls.result

    @case("3.11", "SYS-HAI-028 SYS-METHOD-007 SYS-METHOD-009 SYS-GOAL-019 ARC-GOAL-021 SYS-GOAL-022 ARC-LIT-001 SYS-CYCLE-014")
    def test_question(self):
        result=self.observed()
        self.assertEqual(result['clue']['use'],'yes')
        first,*_,last=result['cycles']
        for row in (first,last):
            self.assertEqual(row['action'],'discover-question')
            self.assertTrue(row['report']['next'])
            self.assertGreaterEqual(len({r for r in row['refs'] if r.startswith('https:')}),2)
        self.assertEqual(first['before'],0)
        self.assertEqual(last['before'],1)
        self.assertIn('H-2-1@1',last['refs'])
        self.assertTrue(first['report']['questions']['Q-1-1']['gap'])

    @case("3.12", "ARC-QUESTION-002 SYS-METHOD-007 SYS-METHOD-008 SYS-CYCLE-014 ARC-CYCLE-015")
    def test_hypothesis(self):
        _,first,next_,_=self.observed()['cycles']
        for idx,row in enumerate([first,next_]):
            self.assertEqual(row['action'],'discover-hypothesis')
            self.assertEqual(row['target'],'Q-1-1')
            self.assertEqual(row['before'],idx)
            self.assertIn('Q-1-1@1',row['refs'])
            self.assertIn('LIT-1-1@1',row['refs'])
            self.assertTrue(row['report']['next'])
        self.assertTrue(first['report']['hypotheses']['H-2-1']['prediction'])
        self.assertIn('H-2-1@1',next_['refs'])

    @case("6.07", "ARC-FRAME-019 ARC-FRAME-009 ARC-CYCLE-001 ARC-CYCLE-010 SYS-CYCLE-012 SYS-STORE-008 ARC-REVIEW-013 SYS-GOAL-019")
    def test_continuity(self):
        result=self.observed()
        rows=result['cycles']
        self.assertEqual(result['count'],4)
        self.assertEqual(rows[0]['decisions'][0],'revise')
        self.assertTrue(all(row['decisions'][-1]=='approve' for row in rows))
        self.assertEqual(len({r for c in rows for r in c['run_ids']}),result['runs'])
        for left,right in zip(rows,rows[1:]):
            self.assertEqual(left['commit'],right['initial'])
            self.assertIn('LIT-1-2@1',right['refs'])


class Allocation(Live):
    @case("7.06", "ARC-FRAME-028 SYS-HAI-057 ARC-PICK-062 ARC-PICK-065 ARC-PICK-070 SYS-PICK-064 ARC-STORE-027 ARC-RUN-016 ARC-FRAME-025")
    def test_codex_director(self):
        """실제 Codex가 합성 연구실의 자료를 읽고 선택한 첫 과제까지만 확인한다."""
        self.seed(1,2)
        self.start(automatic=True,ORF_WORKER='codex',**codex_env())
        browser(self,'model',button='기존 Codex 구독 연결',connected='연결됨 · Codex')
        if model:=os.environ.get('ORF_TEST_CODEX_MODEL'):
            for role in ('director','researcher','research-reviewer'):
                self.cli('set','model',role,'--model',model,'--effort',os.environ['ORF_TEST_CODEX_EFFORT'])
        self.cli('set','limits','--researchers',1)
        self.cli('set','direction','--text','두 집단의 관측이 독립적인지 우선 확인한다.')
        self.cli('set','instructions','director','--text','합성 연구실 시험이다. 외부 도구나 검색은 쓰지 않는다. 두 질문의 가치와 목적을 대조한 뒤 지금 할 한 과제를 정하고 종료한다.')
        self.cli('set','instructions','researcher','--text','합성 연결 시험이다. 외부 검색과 파일 변경 없이 표본 입력이 없음을 agent request와 report로 알리고 종료한다.')
        self.cli('set','mode','running')
        end=time.monotonic()+180
        try:
            while time.monotonic()<end:
                if self.cli('status')['tasks']:break
                if self.cli('list','rejected')['total']>=2:break
                time.sleep(.1)
        finally:
            self.cli('set','mode','paused')
        self.assertEqual(self.cli('status')['tasks'],1,str(self.cli('list','rejected'))[:320])
        task=self.task()
        self.assertTrue(all(task['choice'][k] for k in ['question','reason','observation','strategy']))
        self.assertEqual(task['choice']['strategy'],self.cli('show','strategy')['text'])
        print('Director 첫 전략',task['choice']['strategy'][:350],flush=True)
        self.assertEqual(task['choice']['direction'],'두 집단의 관측이 독립적인지 우선 확인한다.')
        self.assertEqual(task['choice']['commit'],self.git('rev-parse','main'))
        self.assertEqual(self.cli('show','assignments')['items'][0]['reason'],task['choice']['reason'])
        profile=self.cli('show','settings')['role_models']['director']
        self.assertEqual(task['choice']['role_model'],profile)
        from urllib.request import Request
        req=Request(self.url+'/?lab=demo&id=T-1',headers={'Authorization':'Bearer '+READ})
        page=urlopen(req,timeout=5).read().decode()
        self.assertIn('배정 당시 설정',page)
        for item in ('model','effort'):
            if profile[item]: self.assertIn(profile[item],page)
        print('Director 실배정',task['action'],task['target'],task['choice']['reason'][:240],flush=True)
