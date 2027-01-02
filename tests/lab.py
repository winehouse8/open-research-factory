import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile
import unittest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'target/debug/orf'
PI = 'synthetic-private-operator'
READ = 'synthetic-reader'
ENGINE = 'synthetic-test-scheduler'


def case(cid, keys):
    def decorate(test):
        test.trace = cid, keys.split()
        return test
    return decorate


class Lab(unittest.TestCase):
    stage = 'A'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.env = dict(PATH='/usr/bin:/bin:/usr/sbin', HOME=str(self.base),
                        GIT_CONFIG_NOSYSTEM='1', GIT_AUTHOR_NAME='Lab', GIT_COMMITTER_NAME='Lab',
                        GIT_AUTHOR_EMAIL='lab@example.invalid', GIT_COMMITTER_EMAIL='lab@example.invalid')
        self.root = self.install('demo')
        self.addCleanup(self.check_actor_assertions)
        self.addCleanup(self.stop)
        self.start()

    def check_actor_assertions(self):
        # 합성 역할이 검사에 실패해도 다음 실행이 같은 과제를 끝낼 수 있다.
        log=(self.base/'server.log').read_text(errors='replace')
        failure=re.search(r'(?m)^AssertionError(?::.*)?$',log)
        if failure:
            self.fail('합성 역할의 검사 실패 · '+failure[0][:240])

    def install(self, name):
        path = self.base / name
        research_goal = self.base / 'purpose'
        research_goal.write_text(f'{name} 반복 관측의 독립성을 조사한다.\n')
        for block in re.findall(r'```sh\n(.*?)```', (ROOT/'content/install.md').read_text(), re.S):
            r = sp.run(['/bin/sh','-c',block], env=dict(self.env, LAB_DIR=str(path), RESEARCH_GOAL_FILE=str(research_goal)),
                       cwd=self.base, text=True, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        return path

    def start(self, *labs, expect_exit=None, automatic=False, **overrides):
        self.stop()
        self.log = open(self.base / 'server.log','a+')
        env = dict(self.env, ORF_TOKEN=PI, ORF_READER=READ, ORF_DRIVER=ENGINE, **overrides)
        if automatic:
            del env['ORF_DRIVER']
        self.server = sp.Popen([BIN, 'serve', '--state', self.base/'state', 'demo='+str(self.root), *labs],
                               cwd=self.base, env=env, stdout=sp.PIPE, stderr=self.log, text=True)
        self.url = self.server.stdout.readline().strip()
        if expect_exit is not None:
            self.assertEqual(self.server.wait(timeout=6),expect_exit)
            return
        self.assertTrue(self.url.startswith('http://127.0.0.1:'), (self.base/'server.log').read_text())

    def stop(self):
        if getattr(self,'server',None):
            self.server.kill()
            self.server.wait(timeout=5)
            self.server.stdout.close()
            self.log.close()
            self.server = None

    def git(self, *args, path=None):
        return sp.check_output(['git',*args], cwd=path or self.root, env=self.env, text=True,
                               stderr=sp.PIPE).strip()

    def commit(self, msg='기록', path=None):
        self.git('add','-A',path=path)
        self.git('commit','-qm',msg,path=path)
        return self.git('rev-parse','HEAD',path=path)

    def cli(self, *args, token=PI, lab='demo', fail=False):
        proc = sp.run([BIN, *(['--lab',lab] if lab else []), *map(str,args),'--json'],
                      env=dict(self.env, ORF_URL=self.url, ORF_TOKEN=token), cwd=self.base,
                      text=True, capture_output=True, timeout=15)
        self.assertNotIn(token, proc.stdout+proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual((proc.returncode != 0, data['ok']), (fail, not fail), str(args)+str(data)[:400])
        if fail:
            self.assertTrue(data['error'])
            return data['error']
        return data['data']

    def overview(self,lab='demo',page='tasks'):
        from urllib.request import Request
        req=Request(self.url+'/?lab='+lab+'&id='+page,headers={'Authorization':'Bearer '+READ})
        with urlopen(req,timeout=4) as response:
            return response.read().decode()

    def web(self):
        return urlopen(self.url, timeout=3).read().decode()

    def doc(self, uid, extra='', text='본문', rev=1):
        folder, kind = {'H':('hypotheses','Hypothesis'),'Q':('questions','Question'),
                        'LIT':('literature','Literature'),'EXP':('experiments','Experiment')}[uid.split('-')[0]]
        directory = self.root/'research'/folder
        name = uid+'/experiment.md' if kind == 'Experiment' else uid+'.md'
        path = directory/name
        path.parent.mkdir(exist_ok=True)
        title, summary = getattr(self, 'descriptions', {}).get(uid, (uid, f'관측 {uid}'))
        if not path.exists():
            with open(directory/'index.md','a') as f:
                f.write(f'- [{uid}]({name}) — {summary}\n')
        path.write_text(f'---\ntype: {kind}\ntitle: {title}\ndescription: {summary}\n'
                        f'x-rf-id: {uid}\nx-rf-rev: {rev}\n{extra}---\n{text}\n')
        return path

    def seed(self, count=1, questions=1, evidence=None, hold=(), multi=False):
        for i in range(1,questions+1):
            self.doc(f'Q-{i:03}')
        hs = [f'H-{i:03}' for i in range(1,count+1)]
        for i, uid in enumerate(hs):
            qs = '[Q-001, Q-002]' if multi else '[Q-001]'
            state = (evidence or {}).get(i+1,'미판별')
            self.doc(uid,f'x-rf-assessment: 표본을 바꿔도 효과가 남는지 확인해야 한다.\nx-rf-questions: {qs}\nx-rf-evidence: {state}\n'
                         f'x-rf-hold: {str(i+1 in hold).lower()}\n', '[질문](../questions/Q-001.md)')
        return self.commit()

    # 수동 신호 시험에서만 Director의 제안을 외부에서 제공한다.
    prefer = 'exploit'
    def pulse(self, signal, **kw):
        if kw.pop('resume_only',False):
            return self.cli('pulse',signal,token=ENGINE,**kw)
        choices=self.choices()
        match=next(((a,t) for a,t in choices if a==self.prefer and (not getattr(self,'prefer_target',None) or t==self.prefer_target)),None)
        if not match and getattr(self,'allow_discovery',True):
            match=next(((a,t) for a,t in choices if a=='discover-question'),None)
        return self.cli('pulse',signal,*(match if match and match[1] else match[:1] if match else ()),token=ENGINE,**kw)

    def choices(self):
        return [(x['action'],x['target']) for x in self.cli('show','selection')['choices']]

    def worker(self, code, director=None, **overrides):
        script=self.base/'actor'
        actor=(ROOT/'tests/actor.py').read_text()
        if director:
            import textwrap
            actor=actor.replace("task=ctx['task']", "if ctx.get('role')=='director':\n"+textwrap.indent(director,'    ')+"\n    raise SystemExit\ntask=ctx['task']")
        script.write_text('#!/usr/bin/python3 -IB\n'+actor+'\n'+code+'\n')
        script.chmod(0o700)
        self.start(ORF_WORKER=str(script),**overrides)

    def task(self,uid='T-1'):
        return self.cli('show',uid,'--history')

    def await_task(self, condition, uid='T-1', timeout=8):
        import time
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            t=self.task(uid)
            if condition(t):
                return t
            time.sleep(.045)
        self.fail(str(t['history'])[-500:]+' '+str(t.get('problem'))+' '+(self.base/'server.log').read_text()[-480:])

    def study(self):
        self.prefer='exploit'
        self.cli('set','mode','running')
        self.assertEqual(self.pulse('first')['task'],'T-1')

    def run_agent(self,signal,until,task='T-1'):
        self.assertEqual(self.pulse(signal)['task'],task)
        result=self.await_task(lambda t:t['stage']==until and t['run'] is None,task)
        self.assertNotEqual(result['history'][-1]['event'],'interrupted',(self.base/'server.log').read_text()[-480:])
        return result
    def wait_log(self,needle):
        import time
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if needle in (self.base/'server.log').read_text():
                return
            time.sleep(.04)
        self.fail((self.base/'server.log').read_text()[-450:])
