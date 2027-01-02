from lab import Lab, case

PLAN="""
def begin(uid='EXP-1-1',resource='bench',criterion='처리량 > 4',previous=None,fail=False):
    return call('agent','start',uid,*(['--resource',resource] if resource else []),
                '--gap','기존 자료에 저온 대조군이 없다','--compare','온도별 차이',
                '--control','상온','--criterion',criterion,
                '--code',task['base'],'--input','fixture-1',
                *(['--previous',previous] if previous else []),fail=fail)
def end(attempt,outcome='관측',observation='차이 없음',fail=False):
    return call('agent','finish',attempt['id'],'--outcome',outcome,'--log','logs/'+attempt['id'],
                '--result',observation,fail=fail)
"""

class Resources(Lab):
    stage='운영'

    @case("5.10", "SYS-METHOD-003 SYS-EXP-001 ARC-EXP-002 ARC-EXP-003 ARC-EXP-004")
    def test_plan(self):
        self.seed()
        self.worker(PLAN+"""
call('agent','start','EXP-1-1','--resource','bench',fail=True)
for verdict in ['실행 실패','중단','관측']:
    a=begin()
    assert a['plan']['control']=='상온' and a['plan']['gap']
    end(a,verdict)
    end(a,fail=True)
begin(criterion='기준 변경',fail=True)
b=begin('EXP-1-2',criterion='기준 변경',previous='EXP-1-1')
end(b)
wait_for_input('실험 네 차례')
""")
        self.study()
        self.run_agent('start','assigned')
        self.start()
        a=self.cli('list','attempts','--related','EXP-1-1')['items']
        self.assertEqual([r['outcome'] for r in a],['실행 실패','중단','관측'])
        self.assertEqual(len(set(r['id'] for r in a)),3)
        self.assertTrue(all(r['log'] and r['result'] and r['input']=='fixture-1'
                            and r['code']==self.git('rev-parse','main') for r in a))
        self.assertEqual(self.cli('list','attempts','--related','EXP-1-2')['items'][0]['previous'],'EXP-1-1')

    @case("5.10f","SYS-EXP-015 SYS-EXP-001 ARC-EXP-003 ARC-CYCLE-032")
    def test_parallel_versions(self):
        self.seed(2)
        self.cli('set','limits','--researchers',2)
        self.worker(PLAN+r"""
folder=Path('research/experiments/EXP-1-1')
fetch=['agent','fetch','A-1']
if task['id']=='T-1' and author:
    (folder/'code').mkdir(parents=True)
    (folder/'code/count.py').write_text('print(2)')
    git('add','research');git('commit','-qm','코드')
    a=begin()
    (folder/'rows.csv').write_text('측정\n2\n')
    git('add','research');git('commit','-qm','결과')
    end(a)
    call(*fetch,fail=True)
    observe('등록 전')
    while call('status')['tasks']<2 or not any(e['event']=='observation' for e in call('show','T-2','--history')['history']):
        time.sleep(.06)
    (folder/'experiment.md').write_text('---\ntype: Experiment\ntitle: 측정\ndescription: 표본 수\nx-rf-id: EXP-1-1\nx-rf-rev: 1\nx-rf-results: [A-1]\n---\n두 표본\n')
    git('add',str(folder))
    submit('[측정](EXP-1-1/experiment.md)','research/experiments/index.md')
elif task['id']=='T-2' and author:
    observe('병행 조사')
    while not call('show','T-1')['submitted']:time.sleep(.06)
    old=call('list','attempts','--related','T-1')['items'][0]
    assert old['submission'] and not old['task_merge']
    assert sp.run(['git','cat-file','-e',old['result_commit']],capture_output=True).returncode
    note=Path('research/index.md')
    note.write_text(note.read_text()+'\n미제출 작업\n')
    git('add','research/index.md')
    note.write_text(note.read_text()+'추가 수정\n')
    def state():
        return [git(*args) for args in [('rev-parse','HEAD','refs/orf/base'),('diff',),('diff','--cached')]]
    before=state()
    for bad in ['A-9',old['result_commit'],'../../main']:
        call('agent','fetch',bad,fail=True)
    call(*fetch,'--at',old['result_commit'],fail=True)
    got=call(*fetch)
    assert call(*fetch)==got and state()==before and not folder.exists()
    assert got['submission']==old['submission']
    assert git('show',got['code_commit']+':'+str(folder/'code/count.py'))=='print(2)'
    assert git('show',got['result_commit']+':'+str(folder/'rows.csv'))=='측정\n2'
    git('commit','-am','병행 시도','-q')
    end(begin('EXP-2-1',resource=None),'중단')
    other=folder.parent/'EXP-2-1'
    other.mkdir()
    (other/'experiment.md').write_text('---\ntype: Experiment\ntitle: 중단\ndescription: 실험 중단\nx-rf-id: EXP-2-1\nx-rf-rev: 1\n---\n실험 중단\n')
    git('add',str(other))
    submit('[중단](EXP-2-1/experiment.md)','research/experiments/index.md')
else:
    assert task['id']=='T-1'
    def refs():return git('rev-parse','HEAD','refs/orf/candidate','refs/orf/base')
    before=refs()
    peer=call('show','T-2')['submitted']
    old=call('list','attempts','--related','T-2')['items'][0]
    assert peer and sp.run(['git','cat-file','-e',old['code_commit']],capture_output=True).returncode
    got=call('agent','fetch','A-2')
    assert refs()==before and got['submission']==peer and got['result_commit'] is None
    assert git('show',got['code_commit'] + ':research/index.md').endswith('추가 수정')
    revise()
""")
        self.study()
        head=self.git('rev-parse','main')
        self.pulse('one')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.assertEqual(self.pulse('second')['task'],'T-2')
        self.pulse('two')
        self.await_task(lambda t:t['role']=='research-reviewer')
        self.await_task(lambda t:t['role']=='research-reviewer','T-2')
        self.assertEqual(self.pulse('judge')['task'],'T-1')
        self.await_task(lambda t:t['role']=='researcher' and not t['run'])
        self.assertEqual(self.git('rev-parse','main'),head)
        self.assertIsNone(self.cli('list','attempts')['items'][0]['task_merge'])
        self.cli('agent','fetch','A-1',fail=True)

    @case("5.11", "SYS-EXP-005 SYS-CYCLE-007")
    def test_four_outcomes(self):
        self.seed()
        self.worker(PLAN+"""
for outcome,detail in [('관측','효과 없음'),('판별력 부족','표본 1건'),('실행 실패','의존성 없음'),('무효','자료 누출')]:
    a=begin()
    end(a,'성공',fail=True)
    end(a,outcome,detail)
wait_for_input('상온 대조군과 비교했다. 차이가 없었고 표본이 적다.')
""")
        self.study()
        self.run_agent('classify','assigned')
        rows=self.cli('list','attempts')['items']
        self.assertEqual({r['outcome']:r['result'] for r in rows},
            {'관측':'효과 없음','판별력 부족':'표본 1건','실행 실패':'의존성 없음','무효':'자료 누출'})
        self.assertEqual(self.cli('show','H-001')['evidence'],'미판별')

    @case("5.08", "ARC-RUN-010 ARC-RUN-011 ARC-RUN-003 ARC-RUN-014")
    def test_two_slots(self):
        self.seed(3)
        self.cli('set','limits','--researchers',2)
        self.worker(PLAN+"""
if task['id']=='T-1':
    a=begin()
else:
    begin('EXP-2-1',fail=True)
    a=begin('EXP-2-1',resource='bench2')
observe('점유 완료')
while call('status')['mode']=='running':
    time.sleep(.08)
end(begin('EXP-'+task['id'].split('-')[1]+'-2',resource=None))
end(a)
wait_for_input('종료')
""")
        self.study()
        for n in [1,2]:
            if n==2:self.pulse('reserve2')
            self.pulse('fire'+str(n))
            self.await_task(lambda t:t['history'][-1]['event']=='observation','T-'+str(n))
        self.cli('set','limits','--researchers',1)
        self.assertIsNone(self.pulse('over')['task'])
        usage=self.cli('show','settings')['usage']
        self.assertEqual((usage['researchers'],usage['experiments']),(2,2))
        self.assertEqual(self.cli('status')['tasks'],2)
        self.cli('set','mode','paused')
        for n in [1,2]:
            self.await_task(lambda t:t['history'][-1]['event']=='report','T-'+str(n))
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],0)
        self.assertEqual(self.cli('list','attempts')['total'],4)

    @case("5.08b", "ARC-RUN-010 ARC-RUN-003 ARC-RUN-014 SYS-GOAL-017 ARC-CLI-001")
    def test_only_researchers_are_limited(self):
        self.seed()
        self.cli('set','limits','--researchers',1)
        self.assertNotIn('experiments',self.cli('show','settings'))
        self.cli('set','limits','--experiments',3,fail=True)
        self.worker(PLAN+"""
a=begin(resource=None)
b=begin('EXP-1-2',resource=None)
c=begin('EXP-1-3')
begin('EXP-1-4',fail=True)
assert a['resource'] is None and b['resource'] is None
for row in (a,b,c):
    end(row)
wait_for_input('종료')
""")
        self.study()
        self.run_agent('parallel','assigned')
        self.assertEqual(self.cli('list','attempts')['total'],3)

    @case("5.09", "ARC-RUN-015 ARC-RUN-003 SYS-HAI-019")
    def test_disconnect(self):
        self.seed(2)
        self.worker(PLAN+"""
if task['run']==1:
    begin()
    raise SystemExit(1)
if task['id']=='T-1':
    a=call('list','attempts','--related','EXP-1-1')['items'][0]
    observe('종료 여부 확인 중')
    while call('status')['mode']=='running':
        time.sleep(.06)
    end(a,'중단')
else:
    begin('EXP-2-1',fail=True)
    end({'id':'A-1'},fail=True)
    end(begin('EXP-2-1','other'))
wait_for_input('확인')
""")
        self.study()
        self.pulse('crash')
        self.await_task(lambda t:t['history'][-1]['event']=='interrupted')
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],1)
        self.assertIn('bench',str(self.cli('list','inbox')))
        self.pulse('resume')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.pulse('next')
        self.run_agent('other','assigned','T-2')
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],1)
        self.cli('set','mode','paused')
        self.await_task(lambda t:t['history'][-1]['event']=='report')
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],0)
        self.assertNotIn('bench',str(self.cli('list','inbox')))

    @case("5.09a", "ARC-RUN-015 ARC-RUN-003 ARC-EXP-010 SYS-EXP-011 SYS-HAI-007 SYS-HAI-019")
    def test_execution_confirmation(self):
        """실행 도구가 맡은 시도는 담당자 교체 뒤에도 종료 신호부터 확인한다."""
        from urllib.request import Request, urlopen
        from lab import READ
        self.seed(2)
        self.worker(PLAN+"""
def signal(state,fail=False):
    return call('agent','execution','A-1','--state',state,fail=fail)
if task['id']=='T-2':
    signal('ended',fail=True)
    begin('EXP-2-1',fail=True)
    end(begin('EXP-2-1','other'))
    wait_for_input('다른 자원 사용')
elif not any(e['event']=='reply' for e in task['history']):
    a=begin()
    signal('ended',fail=True)
    signal('running')
    for verdict in ('중단','실행 실패','무효','관측','판별력 부족'):
        assert 'A-1' in end(a,verdict,fail=True)
    assert '실행 도구' in call('agent','submit','HEAD','--preview',fail=True)
    wait_for_input('연결 종료 후 같은 시도 확인')
else:
    a,=call('agent','context','--summary')['task']['unfinished_attempts']
    assert a['id']=='A-1'
    if a['execution']=='ended':
        assert not a['unknown']
        end(a,'관측')
        signal('ended',fail=True)
        end(begin('EXP-1-2'),'실행 실패')
        wait_for_input('회수 완료')
        raise SystemExit()
    assert a['execution']=='running'
    assert '실행 도구' in end(a,'중단',fail=True)
    signal('ended')
    signal('ended')
    signal('running',fail=True)
    assert '결과 보고 대기' in begin(fail=True)
    msg=call('agent','submit','HEAD','--preview',fail=True)
    assert '결과 보고 대기' in msg and '종료 미확인' not in msg
    wait_for_input('로그 확인')
""")
        self.study()
        self.run_agent('watch','assigned')
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],1)
        self.pulse('new-task')
        self.run_agent('other','assigned','T-2')
        self.assertEqual(self.task('T-2')['history'][-1]['event'],'report')
        self.cli('reply','R-1','--text','같은 실행의 종료를 확인하세요')
        self.run_agent('recover','assigned')
        inbox=str(self.cli('list','inbox'))
        self.assertIn('실행 종료 확인 · 결과 보고 대기 · 자원 반납',inbox)
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],0)
        self.assertNotIn('종료 미확인',inbox)
        self.cli('reply','R-3','--text','결과 회수 확인')
        self.run_agent('report','assigned')
        self.assertNotIn('결과 보고 대기',str(self.cli('list','inbox')))
        a=self.cli('list','attempts','--related','T-1')['items']
        self.assertEqual([(r.get('execution'),r['outcome']) for r in a],[('ended','관측'),(None,'실행 실패')])
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],0)
        req=Request(self.url+'/?lab=demo&id=T-1',headers={'Authorization':'Bearer '+READ})
        page=urlopen(req,timeout=3).read().decode()
        events=['A-1 · 실행 도구가 시작을 알림','A-1 · 실행 도구가 종료를 확인함','A-1 · 관측']
        self.assertEqual([page.count(x) for x in events],[1,1,1])
        self.assertLess(page.index(events[0]),page.index(events[1]))
        self.assertLess(page.index(events[1]),page.index(events[2]))

    @case("5.09b", "ARC-RUN-003 ARC-RUN-014 ARC-RUN-015 ARC-EXP-010 SYS-EXP-011 SYS-CLI-009 SYS-HAI-019")
    def test_resource_return_before_result(self):
        """두 번째 과제가 자원을 다시 쓰는 동안 첫 번째 과제가 뒤늦게 보고한다."""
        self.seed(2)
        self.worker(PLAN+"""
pending=call('agent','context','--summary')['task']['unfinished_attempts']
if task['id']=='T-1':
    if not pending:
        a=begin()
        for state in ('running','ended'):
            call('agent','execution',a['id'],'--state',state)
        wait_for_input('저장된 결과 분석 중')
    else:
        a,=pending
        assert (a['experiment'],a['id'],a['execution'])==('EXP-1-1','A-1','ended')
        call('agent','execution',a['id'],'--state','ended')
        end(a)
        assert '전용 자원' in begin('EXP-1-2',fail=True)
        wait_for_input('첫 실험 보고 완료')
elif not pending:
    begin('EXP-2-1')
    wait_for_input('두 번째 과제 점유 중')
else:
    a,=pending
    end(a)
    end(begin('EXP-2-2'))
    wait_for_input('수동 확인 뒤 반납')
""")
        self.study()
        self.run_agent('first-measurement','assigned')
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.pulse('next-task')
        self.run_agent('reuse','assigned','T-2')
        notices={a['id']:a['text'] for a in self.cli('list','inbox')['items'] if a['id'].startswith('A-')}
        self.assertIn('자원 반납',notices['A-1'])
        self.assertIn('점유 유지',notices['A-2'])
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],1)
        self.cli('reply','R-1','--text','보고하세요')
        self.run_agent('late-report','assigned')
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],1)
        self.cli('reply','R-2','--text','종료를 확인하세요')
        self.run_agent('manual','assigned','T-2')
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],0)
        ids=[a['id'] for a in self.cli('list','attempts')['items'] if a.get('outcome')]
        self.assertEqual(ids,['A-1','A-2','A-3'])

    @case("5.06b", "ARC-CYCLE-044 ARC-CYCLE-005 ARC-CYCLE-020")
    def test_reply_context(self):
        self.seed()
        self.worker("""
answers=call('agent','context','--summary')['task']['replies']
assert answers==task['replies']
if not any(e['event']=='reply' for e in task['history']):
    assert not answers
    for item in ('수정할 표','추가 열람'):
        call('agent','request','--text',item,'--reason','표 확인','--resume','답변 필요')
    call('agent','report','--text','자료 요청')
elif task['run']==2 or not author:
    assert [(a['id'],a['text'],a['answer']) for a in answers]==[('R-2','추가 열람','거절'),('R-1','수정할 표','표 <A>')]
    if author: submit('표 수정')
    else: revise()
else:
    assert not answers
    assert len([e for e in task['history'] if e['event']=='reply'])==2
    wait_for_input('다른 조건')
""")
        self.study()
        self.run_agent('ask','assigned')
        self.cli('reply','R-2','--decline')
        self.cli('reply','R-1','--text','표 <A>')
        self.assertEqual(self.run_agent('resume','assigned')['role'],'research-reviewer')
        self.assertEqual(self.run_agent('review','assigned')['role'],'researcher')
        self.assertTrue(self.run_agent('follow','assigned')['problem'])

    @case("5.06", "ARC-CYCLE-028 ARC-CYCLE-029 ARC-CYCLE-030 SYS-CYCLE-019 ARC-CYCLE-020 ARC-RUN-004")
    def test_waiting(self):
        self.seed(3)
        self.cli('set','limits','--researchers',1)
        self.worker("""
if task['id']=='T-1' and task['run']==1:
    for field in ['분류 기준','자료 권한']:
        call('agent','request','--text',field,'--reason','추가 분석 중단','--resume','권한과 판단 필요')
elif task['id']=='T-2':
    observe('독립 연구')
    while call('status')['mode']=='running':
        time.sleep(.04)
else:
    assert task['id']=='T-1' and len([e for e in task['history'] if e['event']=='reply'])==2
if task['id']=='T-1' and task['run']==1:
    call('agent','report','--text','진행 상황')
else:
    wait_for_input('진행 상황')
""")
        self.study()
        self.run_agent('ask','assigned')
        self.assertEqual(self.cli('status')['active'],0)
        self.assertTrue(self.task()['problem'])
        self.pulse('other')
        self.pulse('start-other')
        self.await_task(lambda t:t['history'][-1]['event']=='observation','T-2')
        self.cli('reply','R-1','--text','규칙 A')
        self.assertTrue(self.task()['problem'])
        self.cli('set','active','H-001','false')
        self.cli('reply','R-2','--text','권한 부여')
        self.assertIn('H-001',self.task()['problem'])
        self.cli('set','active','H-001','true')
        self.assertIsNone(self.pulse('still-full')['task'])
        self.cli('set','mode','paused')
        self.await_task(lambda t:t['stage']=='assigned','T-2')
        self.cli('set','mode','running')
        back=self.run_agent('restart','assigned')
        self.assertEqual(back['id'],'T-1')
        self.assertEqual(self.cli('status')['tasks'],2)

    @case("5.04", "ARC-REVIEW-004 ARC-MERGE-007 ARC-MERGE-008 ARC-MERGE-002 ARC-CYCLE-006")
    def test_sequential_merge(self):
        self.seed(2)
        self.cli('set','limits','--researchers',2)
        self.worker("""
if author:
    if task['id']=='T-1':
        observe('첫 작성')
        while call('status')['tasks']<2:time.sleep(.06)
    if task['id']=='T-2' and task['submitted']:
        assert '충돌' in str(task['history'])
        git('reset','--hard',task['base'])
        assert '반영 T-1' in Path('research/index.md').read_text()
        submit('수정 T-2')
    else:
        submit('반영 '+task['id'])
else:
    if task['id']=='T-1':
        observe('판정 대기')
        while call('show','settings')['scope']!='판정':time.sleep(.06)
    else:
        assert '수정 T-2' in ctx['diff'] and '반영 T-2' not in ctx['diff']
    call('agent','approve',*pair,'--checked','--text','최종판 대조')
""")
        self.study()
        self.pulse('author1')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.assertEqual(self.pulse('second')['task'],'T-2')
        self.pulse('parallel')
        self.await_task(lambda t:t['role']=='research-reviewer')
        if not self.task()['run']:
            self.pulse('judge')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        if not self.task('T-2')['run'] and self.task('T-2')['role']=='researcher':
            self.pulse('author2')
        old=self.await_task(lambda t:t['role']=='research-reviewer','T-2')['submitted']
        self.assertEqual(self.cli('show','settings')['usage']['reviewers'],1)
        self.assertIsNone(self.pulse('blocked',resume_only=True)['task'])
        self.cli('set','scope','--text','판정')
        self.await_task(lambda t:t['stage']=='done')
        head=self.git('rev-parse','main')
        self.pulse('conflict')
        back=self.await_task(lambda t:t['role']=='researcher','T-2')
        self.assertIn('충돌',str(back['history'][-1]))
        self.assertEqual(self.git('rev-parse','main'),head)
        self.run_agent('rewrite','assigned','T-2')
        t=self.run_agent('reread','done','T-2')
        self.assertNotEqual(old,t['submitted'])
        self.assertEqual(t['base'],head)
        data=(self.root/'research/index.md').read_text()
        self.assertIn('반영 T-1',data)
        self.assertIn('수정 T-2',data)
        self.assertNotIn('반영 T-2',data)
        self.assertEqual([self.cli('show',h)['cycles'] for h in ['H-001','H-002']],[1,1])

    @case("5.12", "ARC-GOAL-005 SYS-GOAL-006 SYS-GOAL-015")
    def test_pi_decision(self):
        self.seed()
        self.doc('EXP-001','','독립 표본 1개')
        self.commit()
        self.cli('set','scope','--text','공개 표본만')
        self.worker("""
assert '독립 표본' in call('show','EXP-001')['text']
call('set','scope','--text','비공개 포함',fail=True)
observe('공개 근거는 한 표본뿐','EXP-001')
call('agent','request','--text','비공개 접근 여부','--reason','공개 표본 부족','--resume','범위 변경 전에는 추가 조사 보류')
call('agent','request','--text','연구 범위 재확인','--reason','EXP-001 대상 외 다른 집단도 연구할지 결정 필요','--resume','PI가 대상 집단을 결정하면 계속')
call('agent','report','--text','승인 전 대기')
""")
        self.study()
        t=self.run_agent('ask','assigned')
        self.assertTrue(t['problem'])
        self.assertEqual(self.cli('show','settings')['scope'],'공개 표본만')
        self.assertEqual([e['event'] for e in t['history']][-4:],['observation','request','request','report'])
        self.assertIn('EXP-001',self.cli('show','R-2')['reason'])
        self.cli('reply','R-2','--decline')
        self.assertTrue(self.task()['problem'])
        self.assertEqual(self.cli('list','attempts')['items'],[])

    @case("5.10b","SYS-EXP-001 ARC-EXP-004")
    def test_experiment_ownership(self):
        self.seed()
        self.worker(PLAN+"""
begin('EXP-2-1',fail=True)
end(begin())
with open('research/index.md','a') as f:f.write('문서 누락')
git('commit','-qam','문서 누락')
call('agent','submit',git('rev-parse','HEAD'),'--text','문서 누락','--study',json.dumps(synthetic_study('실험 보고')),fail=True)
wait_for_input('확인')
""")
        self.study()
        self.run_agent('invalid','assigned')

    @case("5.10c","ARC-STORE-025 ARC-RUN-014 SYS-HAI-046")
    def test_disabled_while_running(self):
        from lab import READ
        from urllib.request import Request,urlopen
        def check(kind,state):
            req=Request(self.url+'/?lab=demo&id=T-1',headers={'Authorization':'Bearer '+READ})
            with urlopen(req,timeout=4) as res:
                self.assertIn(f'data-state="{kind}">{state}</span>',res.read().decode())
        self.seed()
        self.worker(PLAN+f"""
a=begin()
observe('점유')
deadline=time.monotonic()+15
while not Path({str(self.base/'stop')!r}).exists() and time.monotonic()<deadline:time.sleep(.05)
end(a,'중단')
begin(fail=True)
call('agent','report','--text','재시작 불허')
""")
        self.study()
        self.pulse('start')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.cli('set','active','H-001','false')
        self.await_task(lambda t:t['problem'] and t['run'])
        check('active','연구자')
        (self.base/'stop').touch()
        self.await_task(lambda t:t['history'][-1]['event']=='report' and not t['run'])
        check('pending','확인 필요')
        self.assertEqual(self.cli('list','attempts')['total'],1)
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],0)

    @case("5.10d","ARC-EXP-002 ARC-EXP-003 ARC-EXP-004")
    def test_reuse_plan(self):
        self.seed()
        self.worker(PLAN+"""
a=begin()
end(a,'중단')
def again(*args,fail=False):
    return call('agent','start','EXP-1-1','--code',task['base'],'--input','fixture-2',*args,fail=fail)
again('--control','새 대조군',fail=True)
again('--criterion','다른 판정',fail=True)
for args in [(),('--gap','기존 자료에 저온 대조군이 없다.')]:
    b=again(*args)
    assert b['plan']==a['plan'] and b['input']=='fixture-2'
    end(b)
call('agent','request','--text','제공자 확인','--reason','다음 자료 필요','--resume','수신')
call('agent','report','--text','시도 종료')
""")
        self.study()
        self.run_agent('retry','assigned')
        self.assertEqual(self.cli('list','attempts')['total'],3)

    @case("5.10e","ARC-EXP-003 ARC-EXP-010 SYS-EXP-011 ARC-RUN-014 ARC-RUN-015")
    def test_unfinished_attempts_are_actionable(self):
        """시도 도중 인계돼도 다른 실험과 구별하고 같은 과제에서 복구한다."""
        self.seed()
        self.worker(PLAN+"""
def pending():
    return call('agent','context','--summary')['task']['unfinished_attempts']
if not any(e['event']=='reply' for e in task['history']):
    a=begin(resource=None)
    b=begin('EXP-1-2',resource='bench')
    err=begin(resource=None,fail=True)
    assert 'A-1' in err and 'EXP-1-1' in err and 'agent finish' in err and 'A-2' not in err
    assert [a['id'] for a in pending()]==['A-1','A-2']
    for tail in ([], ['--preview']):
        msg=call('agent','submit','HEAD',*tail,fail=True)
        assert all(k in msg for k in ['A-1','A-2','EXP-1-1','EXP-1-2','agent finish'])
    wait_for_input('두 시도의 종료 확인이 필요함')
else:
    a,b=pending()
    assert a['unknown'] and b['resource']=='bench'
    assert a['id']=='A-1' and a['experiment']=='EXP-1-1'
    end(a,'중단')
    c=begin(resource=None)
    assert c['id']=='A-3'
    end(c,'관측')
    msg=call('agent','submit','HEAD','--preview',fail=True)
    assert 'A-2' in msg and 'A-1' not in msg and 'A-3' not in msg
    end(b,'실행 실패')
    assert not pending()
    wait_for_input('종료 확인')
""")
        self.study()
        self.run_agent('start','assigned')
        self.assertEqual(self.cli('list','attempts')['total'],2)
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.cli('reply','R-1','--text','두 작업 모두 중단 확인')
        self.run_agent('resume','assigned')
        self.assertEqual([a['outcome'] for a in self.cli('list','attempts')['items']],
                         ['중단','실행 실패','관측'])
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],0)
