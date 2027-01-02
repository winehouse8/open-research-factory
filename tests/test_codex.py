"""모델을 호출하지 않고 두 실행의 권한, 통신, 실제 Git 반영을 확인한다."""
from lab import Lab, case, ROOT, READ
from test_web import browser


class NativeAgent(Lab):
    @case("3.10b", "ARC-CYCLE-034 ARC-RUN-015 ARC-FRAME-028 SYS-HAI-056 SYS-HAI-057 SYS-HAI-058 SYS-CLI-035 SYS-CLI-036 ARC-CLI-001 ARC-FRAME-009 ARC-FRAME-025 SYS-METHOD-007 SYS-METHOD-003 ARC-REVIEW-023 ARC-FRAME-015 ARC-FRAME-016 ARC-CYCLE-001 ARC-FRAME-013 ARC-METHOD-006 SYS-METHOD-001 ARC-EVID-004 SYS-EXP-008 ARC-EVID-023 SYS-CYCLE-041")
    def test_codex_worker(self):
        self.seed()
        import json
        catalog=self.base/'catalog.json'
        def entry(slug,efforts,visibility='list'):
            return dict(slug=slug,visibility=visibility,supported_reasoning_levels=[dict(effort=v) for v in efforts],
                        default_reasoning_level=efforts[0],instructions='PRIVATE')
        models=[entry('example-model',['low','xhigh']),entry('hidden',['high'],'hide')]
        catalog.write_text(json.dumps(dict(models=models)))
        exe=self.base/'codex-mock'
        exe.write_text("""#!/usr/bin/python3 -IB
import sys
if sys.argv[1:]==['login','status']:
    print('Logged in using ChatGPT')
    sys.exit()
if sys.argv[1:]==['debug','models']:
    import pathlib
    print(pathlib.Path(sys.argv[0]).with_name('catalog.json').read_text())
    sys.exit()
assert sys.argv[1]=='exec'
assert sys.argv[sys.argv.index('--model')+1]=='example-model'
assert 'model_reasoning_effort="xhigh"' in sys.argv
if sys.argv[-1]=='-':
    import json
    message=sys.stdin.read()
    data=json.loads(message.splitlines()[1])
    assert '반복 관측' in data['목적'] and '범위' in data
    assert '개별 실행 지침' not in message and 'startup' not in data['지침']
    assert '코드와 설정' in data['지침']['common'] and data['지침']['extra']=='추가 안내'
    assert message.endswith('분석 전용 확인')
    print(json.dumps(dict(type='item.completed',item=dict(type='agent_message',text=data['역할']))))
    sys.exit()
"""+(ROOT/'tests/actor.py').read_text()+"""
assert sys.argv[1]=='exec' and '--ephemeral' in sys.argv
assert os.environ['PYTHONDONTWRITEBYTECODE']=='1'
assert any(a.startswith('shell_environment_policy.include_only=') and '"PYTHONDONTWRITEBYTECODE"' in a for a in sys.argv)
assert 'web_search="live"' in sys.argv and 'shell_tool' not in sys.argv
assert 'default_permissions="orf"' in sys.argv and 'permissions.orf.network.enabled=true' in sys.argv
assert 'agent context' in sys.argv[-1] and ctx['instructions']['extra']=='추가 안내'
assert os.environ['ORF_TOKEN'] not in str(sys.argv) and os.environ['ORF_TOKEN']!='synthetic-private-operator'
guide=call('agent','guide')['text']
assert 'x-rf-assessment' in guide and 'argument' in guide and 'x-rf-assessment' not in sys.argv[-1]
boot=ctx['instructions']['startup']
assert boot.endswith('개별 실행 지침') and '개별 실행 지침' not in str(sys.argv)
assert 'code_commit' in boot and 'result_commit' in boot
assert 'agent guide' in boot
assert call('agent','infer','--text','분석 전용 확인')['answer']==task['role']
assert ('agent submit HEAD' in boot) == author
assert ('agent approve --current' in boot) != author
if author:
    assert all(k in boot for k in ('refs/orf/base','agent guide experiment','확인한 내용과 남은 의문','새 질문·가설을 추가','같은 제출본'))
    experiment=call('agent','guide','experiment')['text']
    assert all(k in experiment for k in ('agent start','--gap','--previous','본 측정 전에','agent observe --source 시도ID','agent finish','--outcome','equal_columns'))
    assert all(k in experiment for k in ('같은 도구','종료(ended)','대신 보내지 않는다'))
    assert 'agent execution' not in experiment
    assert all(k not in str(ctx['instructions']) for k in ('--gap','--previous','--criterion','--outcome'))
    assert call('agent','guide')['text']==guide
else:
    call('agent','guide','experiment',fail=True)
    assert all(k in boot for k in ('refs/orf/candidate','agent revise --current','task.discovery'))
guide=ctx['instructions']['common']
assert 'origin_discovery' in boot
assert '코드와 설정' in guide and '가장 가까운' in guide
if author:
    assert all(k in guide for k in ('최신 논문','결과표','평가 코드','dataset','split','metric','baseline','예비 실험','본 평가','benchmark가 없'))
else:
    assert all(k in guide for k in ('benchmark','원 논문','split','metric','예비 실험','본 평가'))
assert ('대조군과 판정 기준' if author else '실험 중 추가한') in guide
assert ('독립된 표본' if author else '근거의 독립성') in ctx['instructions']['common']
policy=next(a for a in sys.argv if a.startswith('permissions.orf.filesystem='))
assert '":minimal"="read"' in policy
assert ('"."="write"' if author else '"."="read"') in policy
for name,expected in [('shared tools',True),('author tools',author)]:
    directory=str(Path(sys.argv[0]).parent/name)
    assert (directory in os.environ['PATH'].split(os.pathsep))==expected, name
    assert ((json.dumps(directory)+'="read"') in policy)==expected, name
    assert (directory in policy)==expected, name
assert all('danger-full-access' not in v for v in sys.argv)
call('set','mode','paused',fail=True)
if author:
    call('agent','approve',task['base'],task['base'],'--checked','--text','거절',fail=True)
    submit('자율 조사 기록')
else:
    call('agent','submit',task['submitted'],'--text','거절',fail=True)
    call('agent','approve','--current','--checked','--text','독립 검토')
""")
        exe.chmod(0o700)
        common,private=self.base/'shared tools',self.base/'author tools'
        common.mkdir()
        private.mkdir()
        self.start(ORF_WORKER='codex', ORF_CODEX=str(exe),
                   ORF_TOOLS=str(common), ORF_RESEARCHER_TOOLS=str(private))
        expected=dict(worker='codex',model='example-model',effort='xhigh')
        initial=dict(worker='codex',model=None,effort=None)
        def profiles():
            return self.cli('show','settings')['role_models']
        roles=['director','researcher','research-reviewer']
        self.assertEqual(profiles(),dict.fromkeys(roles,initial))
        self.cli('set','mode','running',fail=True)
        self.cli('list','models',fail=True)
        browser(self,'model',button='기존 Codex 구독 연결',connected='연결됨 · Codex')
        self.assertEqual(self.cli('list','models',token=READ)['items'],
            [dict(model='example-model',efforts=['low','xhigh'],default_effort='low')])
        def set_model(role='researcher',model='example-model',effort='xhigh',*flags,**options):
            return self.cli('set','model',role,'--model',model,'--effort',effort,*flags,**options)
        set_model(token=READ,fail=True)
        set_model(role='unknown',fail=True)
        set_model(model='hidden',effort='high',fail=True)
        set_model(effort='high',fail=True)
        set_model('researcher','example-model','xhigh','--clear',fail=True)
        set_model('researcher','example-model','xhigh','--preview')
        self.assertEqual(profiles(),dict.fromkeys(roles,initial))
        old=self.cli('show','settings')['version']
        set_model('director')
        set_model('researcher','example-model','xhigh','--if-version',old,fail=True)
        self.assertEqual(profiles()['researcher'],initial)
        for role in roles[1:]:set_model(role)
        self.assertEqual(profiles(),dict.fromkeys(roles,expected))
        for role in ['researcher','research-reviewer']:
            self.cli('set','instructions',role,'--text','추가 안내')
            boot=self.cli('show','instructions',role)['startup']
            self.cli('set','instructions',role,'--part','startup','--text',boot+'개별 실행 지침')
        self.study()
        nested=common/'sub'
        nested.mkdir()
        for role,stage in [('author','assigned'),('review','done')]:
            private.rmdir()
            private.symlink_to(nested)
            self.assertIn('도구 폴더',self.pulse(role+'-nested',fail=True))
            private.unlink()
            private.mkdir()
            self.run_agent(role,stage)
        self.assertIn('자율 조사 기록',self.git('show','main:research/index.md'))
        starts=[e for e in self.task()['history'] if e['event']=='started']
        self.assertEqual([e['role'] for e in starts],['researcher','research-reviewer'])
        self.assertTrue(all(e['detail']['role_model']==expected for e in starts))
        self.start(ORF_WORKER='codex',ORF_CODEX=str(exe))
        self.assertEqual(profiles(),dict.fromkeys(roles,expected))
        models.append(entry('other-model',['high']))
        catalog.write_text(json.dumps(dict(models=models)))
        self.assertEqual(len(self.cli('list','models')['items']),2)
        for role in roles:set_model(role,'other-model','high')
        browser(self,'role-model')
        self.assertEqual(profiles()['researcher'],expected)
        self.assertEqual(profiles()['director']['model'],'other-model')
        catalog.write_text('{}')
        set_model(fail=True)
        self.assertEqual(profiles()['researcher'],expected)
        self.cli('set','model','researcher','--clear')
        self.assertEqual(profiles()['researcher'],initial)

    @case("3.10c","ARC-FRAME-022 ARC-FRAME-013 SYS-HAI-012")
    def test_private_instructions_stay_out(self):
        import json
        from urllib.request import Request,urlopen
        from lab import PI
        def connect():
            data=json.dumps(dict(lab='demo',args=['connect','codex','--if-version','1'])).encode()
            return json.load(urlopen(Request(self.url+'/api',data,headers={'Authorization':'Bearer '+PI}),timeout=7))
        self.seed()
        stub=self.base/'fake-codex'
        stub.write_text("""#!/usr/bin/python3 -IB
import sys,os
from pathlib import Path
assert Path(os.environ['CODEX_HOME']) == Path(sys.argv[0]).parent/'lab-profile'
if sys.argv[1:]==['login','status']:
    print('Logged in using ChatGPT')
    sys.exit()
"""+(ROOT/'tests/actor.py').read_text()+"""
assert 'project_doc_max_bytes=0' in sys.argv and '--ignore-user-config' in sys.argv
assert '개인용 지시 표식' not in str(ctx)
if author: submit()
else: call('agent','approve',*pair,'--checked','--text','독립 검토')
""")
        stub.chmod(0o700)
        personal=self.base/'.codex'
        personal.mkdir()
        note=personal/'AGENTS.md'
        note.write_text('개인용 지시 표식')
        self.start(ORF_WORKER='codex', ORF_CODEX=str(stub))
        result=connect()
        self.assertFalse(result['ok'])
        self.assertIn('ORF_CODEX_HOME',result['error'])
        self.assertNotIn('개인용 지시 표식',str(result))
        profile=self.base/'lab-profile'
        profile.mkdir()
        self.start(ORF_WORKER='codex', ORF_CODEX=str(stub), ORF_CODEX_HOME=str(profile))
        self.assertTrue(connect()['ok'])
        self.study()
        for i,stage in enumerate(('assigned','done')):
            path=profile/('AGENTS.md' if i==0 else 'AGENTS.override.md')
            path.write_text('개인용 지시 표식')
            runs=self.cli('status')['runs']
            self.assertIn('ORF_CODEX_HOME',self.cli('status')['problem'])
            self.pulse('blocked'+str(i))
            self.assertEqual(self.cli('status')['runs'],runs)
            path.unlink()
            self.assertFalse(self.cli('status')['problem'])
            self.run_agent('clean'+str(i),stage)
        self.assertEqual(note.read_text(),'개인용 지시 표식')
        # 별도 역할 프로그램도 같은 Codex 연결로 추론을 요청할 수 있다.
        self.worker("submit()",ORF_CODEX=str(stub),ORF_CODEX_HOME=str(profile))
        runs=self.cli('status')['runs']
        path.write_text('개인용 지시 표식')
        self.assertIsNone(self.pulse('next-blocked')['task'])
        self.assertEqual(self.cli('status')['tasks'],1)
        path.unlink()
        self.assertEqual(self.pulse('next-clean')['task'],'T-2')
        self.run_agent('next-work','assigned','T-2')
        self.assertEqual(self.cli('status')['runs'],runs+1)

    @case('5.03d','SYS-CYCLE-019 ARC-CYCLE-018 ARC-CYCLE-037 ARC-FRAME-016')
    def test_codex_exit(self):
        self.seed()
        stub=self.base/'failing-codex'
        stub.write_text("""#!/usr/bin/python3 -IB
import json,sys
if sys.argv[1:]==['login','status']:
    print('Logged in using ChatGPT')
    sys.exit()
print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'usage limit'}}))
print(json.dumps({'type':'turn.failed','error':{'message':'stream disconnected before completion: PRIVATE_INPUT'}}))
sys.exit(1)
""")
        stub.chmod(0o700)
        self.start(ORF_WORKER='codex',ORF_CODEX=str(stub))
        browser(self,'model',button='기존 Codex 구독 연결',connected='연결됨 · Codex')
        self.study()
        for key in ('failed-once','failed-twice'):
            self.assertEqual(self.pulse(key)['task'],'T-1')
            task=self.await_task(lambda t:t['run'] is None)
        req=self.cli('show','R-1')
        self.assertIn('연결',req['reason'])
        stops=[e['detail'] for e in task['history'] if e['event']=='interrupted']
        self.assertEqual(len(stops),2)
        self.assertTrue(all('연결' in e['reason'] for e in stops))
        self.assertNotIn('PRIVATE_INPUT',str([req,task]))
        self.assertNotIn('사용 한도',str(req))
