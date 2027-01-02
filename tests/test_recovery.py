import json
import sqlite3
from lab import Lab,case
from test_cycle import APPROVE


class Recovery(Lab):
    stage='B'

    def snapshot(self):
        con=sqlite3.connect((self.base/'state/lab.db').as_uri()+'?mode=ro',uri=True)
        try:
            return json.loads(con.execute("select data from lab where name='demo'").fetchone()[0])
        finally:
            con.close()

    def crash(self,signal):
        self.pulse(signal)
        self.assertEqual(self.server.wait(timeout=5),86)
        return self.snapshot()['tasks'][-1]

    def count(self,n):
        self.assertEqual(self.cli('show','H-001')['cycles'],n)
        self.assertEqual(int(self.git('rev-list','--merges','--count','main')),n)

    @case("2.07", "ARC-MERGE-001 ARC-MERGE-002 ARC-REVIEW-013")
    def test_base_and_submission(self):
        self.seed()
        self.worker(APPROVE,ORF_FAULT='before_merge')
        self.study()
        t=self.run_agent('first-run','assigned')
        old=self.crash('approve')
        self.assertEqual(old['stage'],'approved')
        path=self.root/'research_goal.md'
        path.write_text(path.read_text()+'연구 범위를 갱신함')
        latest=self.commit()
        self.worker(APPROVE,ORF_FAULT='before_merge')
        self.assertEqual(self.task()['stage'],'assigned')
        self.count(0)
        again=self.crash('after_change')
        self.assertEqual(again['base'],latest)
        self.assertNotEqual(old['candidate'],again['candidate'])
        self.git('update-ref','refs/orf/T-1/latest',latest)
        self.worker(APPROVE)
        self.assertIn('불일치',self.task()['problem'])
        self.count(0)
        self.git('update-ref','refs/orf/T-1/latest',t['submitted'])
        self.await_task(lambda t:t['stage']=='assigned')
        self.count(0)
        end=self.run_agent('after_restore','done')
        self.assertEqual([r['event'] for r in end['history']].count('report'),4)
        self.count(1)

    @case("2.09", "SYS-REVIEW-006 ARC-MERGE-001 ARC-MERGE-003 SYS-MERGE-004 ARC-CYCLE-010 SYS-CYCLE-012")
    def test_verified_only(self):
        self.seed(2)
        self.worker(APPROVE + """
if not author:
    call('agent','approve',*pair,'--checked','--text','중복',fail=True)
    print('중복 판정 거절',file=__import__('sys').stderr,flush=True)
""")
        self.study()
        self.run_agent('write','assigned')
        self.count(0)
        t=self.run_agent('read','done')
        self.wait_log('중복 판정 거절')
        self.assertEqual(t['candidate'],self.git('rev-parse','main'))
        self.assertEqual(self.pulse('read')['task'],'T-1')
        self.count(1)
        self.assertEqual(self.cli('show','H-002')['cycles'],0)
        self.assertEqual([e['event'] for e in self.task()['history']].count('merged'),1)
        self.assertIn('분석 결과',(self.root/'research/index.md').read_text())

    @case("2.10", "ARC-REVIEW-017 ARC-MERGE-003 SYS-MERGE-004 ARC-CYCLE-013 ARC-CYCLE-010 SYS-CYCLE-012")
    def test_crashes(self):
        self.seed()
        self.worker(APPROVE,ORF_FAULT='before_register')
        self.study()
        before=self.crash('write')
        self.assertEqual(before['stage'],'register')
        self.assertFalse(self.git('for-each-ref','refs/orf'))
        # 동일 의도를 이어받아 Git 등록 직후, DB 저장 전에 다시 종료한다.
        self.worker(APPROVE,ORF_FAULT='after_register',expect_exit=86)
        self.assertEqual(self.snapshot()['tasks'][0]['stage'],'register')
        self.assertEqual(self.git('rev-parse','refs/orf/T-1/latest'),before['staged'])
        self.worker(APPROVE,ORF_FAULT='after_merge')
        self.assertEqual(self.task()['role'],'research-reviewer')
        accepted=self.crash('review')
        self.assertEqual(accepted['stage'],'approved')
        self.assertNotIn('merged',[e['event'] for e in accepted['history']])
        actual=self.git('rev-parse','main')
        self.assertEqual(actual,accepted['candidate'])
        for _ in range(2):
            self.worker(APPROVE)
            self.assertEqual(self.git('rev-parse','main'),actual)
            t=self.task()
            self.assertEqual(t['stage'],'done')
            for kind in ('registered','merged'):
                self.assertEqual([e['event'] for e in t['history']].count(kind),1)
            self.count(1)
        self.worker(APPROVE,ORF_FAULT='after_ref')
        self.pulse('second')
        self.run_agent('write2','assigned','T-2')
        self.assertEqual(self.crash('review2')['stage'],'approved')
        self.worker(APPROVE)
        self.assertEqual(self.git('status','--porcelain'),'')
        self.count(2)

    @case("2.11", "ARC-MERGE-011 ARC-MERGE-012")
    def test_preserve_workspace(self):
        self.seed()
        self.worker(APPROVE)
        self.study()
        self.run_agent('write','assigned')
        path=self.root/'research_goal.md'
        previous=path.read_text()
        path.write_text(previous+'PI 미커밋')
        self.git('add','research_goal.md')
        old_tree=self.git('write-tree')
        (self.root/'draft').write_text('초안')
        self.pulse('review')
        t=self.await_task(lambda t:t['problem'] is not None)
        self.assertIn('미커밋',t['problem'])
        self.assertEqual(path.read_text(),previous+'PI 미커밋')
        self.assertEqual(self.git('write-tree'),old_tree)
        self.assertEqual((self.root/'draft').read_text(),'초안')
        self.count(0)
        self.git('restore','--staged','--worktree','research_goal.md')
        (self.root/'draft').unlink()
        self.await_task(lambda t:t['stage']=='done')
        self.count(1)
        self.assertEqual(self.git('status','--porcelain'),'')
        self.assertEqual(self.git('write-tree'),self.git('rev-parse','main^{tree}'))
        self.assertEqual(path.read_text(),previous)

    @case("2.12", "SYS-CYCLE-026 ARC-CYCLE-027 ARC-CYCLE-033 ARC-CYCLE-004 ARC-CYCLE-013 ARC-CYCLE-017")
    def test_preserve_interrupted(self):
        self.seed()
        self.worker("""
if author and task['run']==1:
    Path('scratch').write_text('미등록 메모')
    observe('반례','EXP-001@1')
    raise SystemExit(42)
if author:
    assert Path('scratch').read_text()=='미등록 메모'
    assert task['history'][2]['detail']==dict(source='EXP-001@1',text='반례',reviewed=False)
    submit()
    call('agent','submit',git('rev-parse','HEAD'),'--text','중복 보고',fail=True)
    print('중복 보고 차단',file=__import__('sys').stderr,flush=True)
""")
        self.study()
        self.pulse('cut')
        self.await_task(lambda t:t['history'][-1]['event']=='interrupted')
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.run_agent('retry','assigned')
        self.wait_log('중복 보고 차단')
        t=self.task()
        self.assertEqual([e['event'] for e in t['history']],
                         ['assigned','started','observation','interrupted','started','report','registered','handoff'])
        self.assertEqual([e['seq'] for e in t['history']],list(range(1,9)))
        self.worker(APPROVE)
        self.run_agent('approve','done')
        self.assertEqual((self.base/'state/copies/demo/T-1/scratch').read_text(),'미등록 메모')

    @case("5.05", "SYS-RUN-006 ARC-RUN-007 ARC-RUN-008 ARC-RUN-009 ARC-RUN-012 ARC-RUN-004 ARC-PICK-012")
    def test_pause_between_roles(self):
        self.seed(2)
        self.worker("""
if author:
    observe('진행 중')
    while call('status')['mode']=='running':
        time.sleep(.04)
    submit()
else:
    revise()
""")
        self.study()
        self.pulse('launch')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.cli('set','mode','paused')
        paused=self.await_task(lambda t:t['stage']=='review')
        self.assertEqual(paused['role'],'researcher')
        self.assertIsNone(self.pulse('while-paused')['task'])
        self.assertIsNone(self.pulse('retry')['task'])
        self.assertEqual(self.cli('status')['tasks'],1)
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.assertIsNone(self.pulse('restart-paused')['task'])
        self.cli('set','mode','running')
        resumed=self.run_agent('start-review','assigned')
        self.assertEqual(resumed['choice'],paused['choice'])
        self.assertEqual(resumed['role'],'researcher')
        self.assertEqual([e['role'] for e in resumed['history'] if e['event']=='started'],
                         ['researcher','research-reviewer'])
        self.assertEqual(self.cli('status')['tasks'],1)

    def paused_reviews(self):
        self.seed(2)
        self.worker("""
if author:
    observe('제출 준비')
    while call('status')['mode']=='running':
        time.sleep(.04)
    if task['id']=='T-1':
        while not any(e['event']=='registered' for e in call('show','T-2','--history')['history']):
            time.sleep(.04)
    submit()
else:
    revise()
""")
        self.study()
        self.pulse('launch-first')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.assertEqual(self.pulse('second')['task'],'T-2')
        self.pulse('launch-second')
        self.await_task(lambda t:t['history'][-1]['event']=='observation','T-2')
        self.cli('set','mode','paused')
        second=self.await_task(lambda t:t['stage']=='review','T-2')
        first=self.await_task(lambda t:t['stage']=='review')
        stamp=second['history'][-1]['time']
        self.assertLess(stamp,first['history'][-1]['time'])
        self.assertEqual(second['review_timing'],[dict(registered=stamp,handoff=None,started=None)])
        self.assertIsNone(second['waiting_since'])
        self.assertIn('제출 등록 후 대기 중',self.overview(page='T-2'))
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.assertIsNone(self.pulse('keep-paused')['task'])
        self.cli('set','mode','running')
        return stamp

    @case("5.05c", "ARC-REVIEW-028 SYS-CYCLE-043 SYS-HAI-007 ARC-RUN-009 ARC-RUN-004")
    def test_review_queue_after_pause(self):
        stamp=self.paused_reviews()
        self.assertEqual(self.pulse('next')['task'],'T-2')
        t=self.await_task(lambda t:t['role']=='researcher' and t['stage']=='assigned','T-2')
        hand=next(e['time'] for e in t['history'] if e['event']=='handoff')
        start=next(e['time'] for e in t['history'] if e['event']=='started' and e['role']=='research-reviewer')
        self.assertEqual(t['review_wait_ms'],[start-hand])
        self.assertEqual(t['review_timing'],[dict(registered=stamp,handoff=hand,started=start)])
        self.assertEqual(self.task('T-1')['waiting_since'],self.task('T-1')['review_timing'][0]['handoff'])
        page=self.overview(page='T-2')
        self.assertIn('등록부터 검토 시작까지',page)
        self.assertIn('인계 전 ',page)
        self.assertIn('인계 후 ',page)
        self.assertEqual(self.pulse('other')['task'],'T-1')
        self.await_task(lambda t:t['role']=='researcher' and t['stage']=='assigned')

    @case("5.05d", "ARC-REVIEW-028 ARC-REVIEW-004 ARC-RUN-004")
    def test_review_skips_held_copy(self):
        import fcntl
        self.paused_reviews()
        with (self.base/'state/demo-T-2.lock').open('r+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.assertEqual(self.pulse('available')['task'],'T-1')
            self.await_task(lambda t:t['role']=='researcher' and t['stage']=='assigned')
            self.assertIsNone(self.task('T-2')['run'])


    @case("5.03b", "ARC-CYCLE-017 ARC-CYCLE-018 ARC-CYCLE-025 ARC-RUN-002 SYS-CYCLE-019")
    def test_repeat_interruption(self):
        self.seed(2)
        self.worker("""
if task['target']=='H-001':
    raise SystemExit(42)
call('agent','request','--text','권한','--reason','접근','--resume','접근 가능')
call('agent','report','--text','중단과 무관한 연구 진행')
""")
        self.study()
        for signal in ['attempt','second']:
            self.pulse(signal)
            self.await_task(lambda t:t['run'] is None)
        self.assertTrue(self.task()['problem'])
        self.assertIn('42',self.cli('show','R-1')['reason'])
        self.assertEqual(self.pulse('next')['task'],'T-2')
        t=self.run_agent('independent','assigned','T-2')
        self.assertIn('무관한 연구',str(t))
        self.assertEqual(self.task()['stage'],'assigned')
        self.assertEqual(self.cli('status')['runs'],3)

    @case("5.05b", "ARC-RUN-007 ARC-RUN-008 ARC-RUN-009 ARC-MERGE-013")
    def test_pause_during_review_blocks_automatic_return(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n')
        self.commit()
        self.worker(r"""
if author:
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2\nx-rf-uses: [{ref: "LIT-001@1#R1", role: 전제, argument: 1}]'))
    submit('[근거](../literature/LIT-001.md)',str(p))
else:
    observe('검토 중')
    while call('status')['mode']=='running':
        time.sleep(.04)
    call('agent','approve',*pair,'--checked','--text','승인 보고')
""")
        self.study()
        base=self.git('rev-parse','main')
        self.run_agent('submit','assigned')
        self.pulse('review')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.cli('set','active','LIT-001','false')
        self.cli('set','mode','paused')
        paused=self.await_task(lambda t:t['run'] is None)
        self.assertEqual(paused['role'],'research-reviewer')
        self.assertEqual([e['event'] for e in paused['history']].count('handoff'),1)
        self.assertEqual(paused['history'][-1]['detail']['decision'],'approve')
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.assertEqual(self.task()['role'],'research-reviewer')
        self.assertIsNone(self.pulse('still-paused')['task'])
        self.cli('set','mode','running')
        back=self.await_task(lambda t:t['role']=='researcher')
        self.assertEqual([e['event'] for e in back['history']].count('handoff'),2)
        self.assertIn('제한',back['history'][-1]['detail']['reason'])
        self.assertEqual(self.git('rev-parse','main'),base)
        self.assertEqual(self.cli('status')['runs'],2)
