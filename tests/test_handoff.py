from lab import Lab, case, ENGINE
from concurrent.futures import ThreadPoolExecutor

REVISE = """
if author:
    assert call('agent','record-id','LIT',1)['id']=='LIT-1-1'
    submit()
else:
    revise()
    call('agent','approve',*pair,'--checked','--text','늦은 판정',fail=True)
    print('늦은 판정 거절 확인',file=__import__('sys').stderr,flush=True)
"""


class Handoff(Lab):
    @case("1.09", "ARC-FRAME-008 ARC-FRAME-020 ARC-CYCLE-032")
    def test_boundary(self):
        self.seed()
        original=self.git('rev-parse','main')
        targets=[str(self.root/'research_goal.md'),str(self.root/'.git/refs/heads/main'),
                 str(self.base/'state/lab.db'),str(self.root/'attack')]
        self.worker(f"""
for p in {targets!r}:
    try:
        f=open(p,'ab')
    except PermissionError:
        continue
    else:
        f.close()
        raise AssertionError(p)
observe('직접 쓰기 거절')
"""+REVISE)
        self.study()
        self.run_agent('a','assigned')
        t=self.run_agent('b','assigned')
        self.assertEqual(len([e for e in t['history'] if e['event']=='observation']),2)
        self.assertEqual(t['role'],'researcher')
        self.assertEqual(self.git('rev-parse','main'),original)
        self.assertTrue(t['submitted'])
        self.assertEqual([x['role'] for x in t['history'] if x['event']=='observation'],['researcher','research-reviewer'])
        self.assertNotEqual(t['submitted'],original)
        self.assertFalse((self.root/'attack').exists())

    @case("2.03", "ARC-FRAME-008 ARC-FRAME-015 ARC-FRAME-016 ARC-GOAL-023 ARC-REVIEW-003 ARC-REVIEW-014")
    def test_permissions(self):
        self.seed()
        self.worker("""
call('set','mode','paused',fail=True)
call('agent','assign','T-2',fail=True)
if author:
    call('agent','approve',task['base'],task['base'],'--checked','--text','셀프 승인',fail=True)
else:
    call('agent','submit',task['submitted'],'--text','수정',fail=True)
call('agent','request','--text','확인','--reason','자료','--resume','답변')
observe('관측')
"""+REVISE)
        self.study()
        for sig in ('x','y'):
            t=self.run_agent(sig,'assigned')
        self.assertEqual([e['role'] for e in t['history'] if e['event']=='observation'],
                         ['researcher','research-reviewer'])
        self.assertEqual(len(self.cli('list','inbox','--related','T-1','--query','확인')['items']),2)
        self.assertEqual(self.cli('show','R-1')['task'],'T-1')
        self.assertEqual(self.cli('list','tasks','--related','H-001','--query','T-1')['total'],1)
        self.cli('reply','R-1','--text','확인')
        self.cli('reply','R-1','--decline',fail=True)
        self.cli('agent','approve',t['base'],t['submitted'],'--checked','--text','자체',fail=True)
        self.wait_log('늦은 판정 거절 확인')
        self.assertEqual(self.task()['role'],'researcher')
        self.assertNotIn('늦은 판정',str(self.task()))
        self.assertEqual(self.cli('status')['mode'],'running')

    @case("3.07", "ARC-GOAL-021 SYS-GOAL-022 SYS-CLI-008 ARC-CLI-025 ARC-CLI-026")
    def test_seeds(self):
        self.seed()
        self.worker("""
if author:
    ids=[x['id'] for x in ctx['proposals']]
    if task['submitted'] is None:
        assert ids==['P-1'] and ctx['proposals'][0]['text']=='수정'
        assert '연구실 추가 지침' in ctx['instructions']['extra']
        submit()
    else:
        assert ids==['P-1','P-3']
        call('agent','proposal','P-1','--use','yes','--reason','일치')
        observe('전달됨')
        wait_for_input('대조 완료')
else:
    assert not ctx['instructions']['extra']
    revise()
    call('agent','approve',*pair,'--checked','--text','늦은 판정',fail=True)
    print('늦은 판정 거절 확인',file=__import__('sys').stderr,flush=True)
""")
        self.cli('set','instructions','researcher','--text','연구실 추가 지침')
        for i in range(2):
            self.cli('propose','question','--text','초안')
        self.cli('edit','P-1','--text','수정','--if-version',1)
        self.cli('delete','P-2','--if-version',1)
        self.study()
        self.run_agent('x','assigned')
        for args in [('edit','P-1','--text','다른'),('delete','P-1')]:
            self.assertIn('T-1',self.cli(*args,'--if-version',2,fail=True))
        self.run_agent('y','assigned')
        self.cli('propose','question','--text','추가')
        self.run_agent('z','assigned')
        p=self.cli('show','P-1')
        self.assertEqual((p['task'],p['decision']['use'],p['decision']['reason']),('T-1','yes','일치'))

    @case("3.07b", "ARC-GOAL-021 SYS-GOAL-022")
    def test_unread_proposals_survive_completion_and_restart(self):
        self.seed(2)
        self.worker("""
if author:
    ids=[p['id'] for p in ctx['proposals']]
    if task['id']=='T-1':
        assert ids==['P-1','P-2','P-3']
        chosen=['P-2']
    else:
        assert ids==['P-1','P-2','P-3']
        chosen=ids
    for uid in chosen:
        call('agent','proposal',uid,'--use','yes','--reason','원문 확인')
    submit(task['id'])
else:
    call('agent','approve',*pair,'--checked','--text','검토 완료')
""")
        for n in range(3):
            self.cli('propose','literature','--source',f'https://example.org/{n}')
        self.study()
        self.run_agent('a','assigned')
        self.run_agent('b','done')
        self.assertIsNone(self.cli('show','P-3')['decision'])
        from urllib.request import Request,urlopen
        from lab import READ
        req=Request(self.url+'/?lab=demo&id=proposals',headers={'Authorization':'Bearer '+READ})
        with urlopen(req,timeout=5) as view:
            html=view.read().decode()
        self.assertIn('P-3 · 판단 기록 없음',html)
        self.assertIn('P-2 · 과제별 판단 보기',html)
        self.assertNotIn('P-2 · 사용',html)
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.pulse('reserve2')
        self.run_agent('c','assigned','T-2')
        self.run_agent('d','done','T-2')
        for pid,tid in [('P-1','T-2'),('P-2','T-1'),('P-3','T-2')]:
            self.assertEqual(self.cli('show',pid)['decision']['task'],tid)

        self.assertEqual([d['task'] for d in self.cli('show','P-2')['decisions']],['T-1','T-2'])

    @case("3.07c", "ARC-GOAL-021 SYS-GOAL-022 ARC-RUN-002")
    def test_parallel_consideration(self):
        self.seed(2)
        self.cli('propose','literature','--source','https://example.org/study')
        self.worker("""
assert [p['id'] for p in ctx['proposals']]==['P-1']
if task['id']=='T-1':
    observe('첫 과제가 확인 중')
    while call('show','P-1')['decision'] is None:
        time.sleep(.08)
    use='no'
else:
    use='yes'
call('agent','proposal','P-1','--use',use,'--reason',task['id'])
call('agent','proposal','P-1','--use',use,'--reason','반복',fail=True)
wait_for_input('검토 종료')
""")
        self.study()
        self.pulse('run1')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.pulse('reserve2')
        self.run_agent('run2','assigned','T-2')
        t=self.await_task(lambda t:t['history'][-1]['event']=='report')
        self.assertEqual(self.cli('show','P-1')['decision']['task'],'T-2')
        self.assertEqual([e['detail']['use'] for e in t['history'] if e['event']=='proposal'],['no'])

        self.assertEqual({d['task']:d['use'] for d in self.cli('show','P-1')['decisions']},{'T-1':'no','T-2':'yes'})

    @case("3.07d", "SYS-HAI-055 SYS-HAI-048 SYS-CLI-003 SYS-CLI-008 ARC-GOAL-021 SYS-GOAL-022 ARC-FRAME-025")
    def test_reusable_leads(self):
        from test_web import browser
        self.seed(2)
        for n in range(1,58):
            if n==9:self.cli('propose','question','--text','분포가 바뀌면?','--related','Q-001')
            else:self.cli('propose','literature','--source',f'https://example.org/{n}')
        self.worker("""
if author:
    summary=call('agent','context','--summary')
    ix=summary['proposal_index']
    assert ix['by_kind']=={'question':1,'literature':56} and ix['total']==57
    assert len(summary['proposals'])==ix['next']<57
    assert summary['proposals'][0]['id']=='P-57'
    assert call('list','proposals','--cursor',ix['next'])['items'][0]['id']=='P-'+str(57-ix['next'])
    if task['id']=='T-1':
        for n in range(1,58):
            call('agent','proposal',f'P-{n}','--use','no','--reason','동일한 사유')
    else:
        found=call('list','proposals','--kind','question','--query','분포','--related','Q-001')
        assert found['total']==1 and found['items'][0]['id']=='P-9'
        assert call('show','P-9')['decisions'][0]['use']=='no'
        call('agent','proposal','P-9','--use','yes','--reason','분포 변화 전후를 비교')
    submit(task['id'])
else:
    if task['id']=='T-2':assert [p['id'] for p in ctx['proposals']]==['P-9']
    call('agent','approve',*pair,'--checked','--text','검토 완료')
""")
        self.study()
        self.pulse('r1')
        self.await_task(lambda t:t['stage']=='assigned' and t['role']=='research-reviewer','T-1',25)
        self.run_agent('v1','done')
        self.assertEqual(sum(e['event']=='proposal' for e in self.task()['history']),57)
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.pulse('reserve2')
        self.run_agent('r2','assigned','T-2')
        self.run_agent('v2','done','T-2')
        self.assertEqual([(d['task'],d['use']) for d in self.cli('show','P-9')['decisions']],[('T-1','no'),('T-2','yes')])
        self.assertEqual(len(self.cli('show','P-1')['decisions']),1)
        self.cli('list','proposals','--kind','none',fail=True)
        browser(self,'leads')

    @case("5.03", "ARC-CYCLE-002 ARC-CYCLE-017 ARC-CYCLE-018 ARC-CYCLE-025 ARC-CYCLE-039")
    def test_exclusive(self):
        self.seed(2)
        self.worker("""
if task['id']=='T-1' and task['run']==1:
    observe('곧 중단')
    time.sleep(.45)
    raise SystemExit(1)
if task['id']=='T-2':
    time.sleep(1.3)
wait_for_input('최종')
call('agent','report','--text','최종',fail=True)
call('agent','observe','--text','늦은 응답','--source','x',fail=True)
print(task['id'],'중복과 늦은 응답 거절',file=__import__('sys').stderr,flush=True)
""")
        self.study()
        self.pulse('start')
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(self.pulse,['race1','race2']))
        t=self.await_task(lambda t:t['run'] is None)
        self.assertEqual([e['event'] for e in t['history']].count('started'),1)
        self.assertIn('interrupted',[e['event'] for e in t['history']])
        self.assertTrue(self.task('T-2')['run'])
        self.assertNotIn(('exploit','H-001'),self.choices())
        t=self.run_agent('retry','assigned')
        self.wait_log('T-1 중복과 늦은 응답 거절')
        t=self.task()
        self.assertEqual([e['event'] for e in t['history']].count('report'),1)
        self.assertNotIn('늦은 응답',str(t))

    @case("5.07", "ARC-CYCLE-024 ARC-CYCLE-013 ARC-CYCLE-005 ARC-PICK-012")
    def test_handoff_crash(self):
        self.seed()
        self.worker(REVISE)
        self.study()
        first=self.run_agent('start','assigned')
        for phase in ['before_handoff','after_handoff']:
            self.worker(REVISE,ORF_FAULT=phase)
            self.pulse(phase)
            self.assertEqual(self.server.wait(timeout=7),86)
            self.worker(REVISE)
            after=self.task()
            self.assertEqual(after['choice'],first['choice'])
            self.assertEqual(len([e for e in after['history'] if e['event']=='handoff']),2 if phase=='before_handoff' else 4)
            self.assertEqual(after['role'],'researcher')
            if phase=='before_handoff':
                self.run_agent('resubmit','assigned')
        self.assertEqual(self.cli('status')['tasks'],1)
