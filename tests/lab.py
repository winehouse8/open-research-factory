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
        self.addCleanup(self.stop)
        self.start()

    def install(self, name):
        path = self.base / name
        intent = self.base / 'purpose'
        intent.write_text(f'{name} 반복 관측의 독립성을 조사한다.\n')
        for block in re.findall(r'```sh\n(.*?)```', (ROOT/'content/install.md').read_text(), re.S):
            r = sp.run(['/bin/sh','-c',block], env=dict(self.env, LAB_DIR=str(path), INTENT_FILE=str(intent)),
                       cwd=self.base, text=True, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        return path

    def start(self, *labs, **overrides):
        self.stop()
        self.log = open(self.base / 'server.log','a+')
        env = dict(self.env, ORF_TOKEN=PI, ORF_READER=READ, ORF_DRIVER=ENGINE, **overrides)
        self.server = sp.Popen([BIN, 'serve', '--state', self.base/'state', 'demo='+str(self.root), *labs],
                               cwd=self.base, env=env, stdout=sp.PIPE, stderr=self.log, text=True)
        self.url = self.server.stdout.readline().strip()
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

    def web(self):
        return urlopen(self.url, timeout=3).read().decode()

    def doc(self, uid, extra='', text='본문', rev=1):
        folder, kind = {'H':('hypotheses','Hypothesis'),'Q':('questions','Question'),
                        'LIT':('literature','Literature'),'EXP':('experiments','Experiment')}[uid.split('-')[0]]
        directory = self.root/'research'/folder
        name = uid+'/experiment.md' if kind == 'Experiment' else uid+'.md'
        path = directory/name
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            with open(directory/'index.md','a') as f:
                f.write(f'- [{uid}]({name}) — 관측 {uid}\n')
        path.write_text(f'---\ntype: {kind}\ntitle: {uid}\ndescription: 관측 {uid}\n'
                        f'x-rf-id: {uid}\nx-rf-rev: {rev}\n{extra}---\n{text}\n')
        return path

    def seed(self, count=1, questions=1, order=None, evidence=None, hold=(), multi=False):
        for i in range(1,questions+1):
            self.doc(f'Q-{i:03}')
        hs = [f'H-{i:03}' for i in range(1,count+1)]
        for i, uid in enumerate(hs):
            qs = '[Q-001, Q-002]' if multi else '[Q-001]'
            state = (evidence or {}).get(i+1,'미판별')
            self.doc(uid,f'x-rf-questions: {qs}\nx-rf-evidence: {state}\n'
                         f'x-rf-hold: {str(i+1 in hold).lower()}\n', '[질문](../questions/Q-001.md)')
        path = self.root/'research/ranking.md'
        text = path.read_text()
        for key, ids in [('importance',hs),('novelty',hs if not order else [hs[j-1] for j in order])]:
            text = re.sub('x-rf-'+key+': .*','x-rf-'+key+': '+json.dumps(ids),text)
        path.write_text(text)
        return self.commit()
