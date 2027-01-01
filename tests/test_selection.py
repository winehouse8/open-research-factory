from concurrent.futures import ThreadPoolExecutor
from lab import Lab, case


class Selection(Lab):
    @case("3.01", "ARC-PICK-017 ARC-LIT-001 ARC-PICK-058 SYS-PICK-057")
    def test_cold(self):
        self.cli('set','exploration',0)
        self.assertEqual(self.choices(),[('discover-question',None)])
        self.cli('set','mode','running')
        self.worker("""
assert task['action']=='discover-question' and not task['focus']
observe('기존 질문 없는 자료 조사', 'synthetic://survey')
wait_for_input('검색 범위 정리')
""")
        self.pulse('fresh')
        t=self.run_agent('scan','assigned')
        self.assertTrue(any(e['event']=='observation' for e in t['history']))
        self.seed(0,2)
        self.assertEqual(set(self.choices()),{('discover-question',None),
              ('discover-hypothesis','Q-001'), ('discover-hypothesis','Q-002'),
              ('revisit','Q-001'),('revisit','Q-002')})

    @case("3.02", "ARC-PICK-008 SYS-PICK-057 ARC-PICK-058")
    def test_target_is_guidance(self):
        self.seed()
        self.cli('set','mode','running')
        actions=self.choices()
        for goal in (0,50,100):
            self.cli('set','exploration',goal)
            self.assertEqual(self.choices(),actions)
            self.assertEqual(self.cli('show','settings')['exploration'],goal)
        for invalid in (-1,101,'NaN'):
            self.cli('set','exploration',invalid,fail=True)
        self.assertEqual(self.cli('status')['tasks'],0)
        self.assertEqual(self.pulse('zero')['task'],'T-1')
        self.assertEqual(self.task()['action'],'exploit')

    @case("3.02b", "SYS-PICK-073 SYS-CLI-032 ARC-PICK-049")
    def test_hypothesis_filters(self):
        self.seed(5,evidence={2:'반증',3:'조건부 지지',4:'근거 상충',5:'조건부 지지'},hold=[3])
        def ids(*args):
            return [h['id'] for h in self.cli('list','hypotheses',*args)['items']]
        self.assertEqual(ids('--evidence','supported','--limit',1),['H-003'])
        self.assertEqual(ids('--availability','ready','--evidence','supported','--limit',1),['H-005'])
        self.assertEqual(ids('--evidence','supported','--availability','held'),['H-003'])
        self.assertEqual(ids('--evidence','refuted'),['H-002'])
        self.assertEqual(ids('--evidence','mixed','--query','H-004','--related','Q-001'),['H-004'])
        self.assertEqual(ids('--availability','ready'),['H-001','H-004','H-005'])
        for flag in ['--evidence','--availability']:
            self.cli('list','hypotheses',flag,'invalid',fail=True)

    @case("3.03", "ARC-PICK-049 SYS-CLI-032")
    def test_eligible(self):
        self.seed(4,evidence={2:'반증'},hold=[4])
        allowed=self.cli('show','selection')
        self.assertEqual(allowed['excluded']['H-002'],'반증')
        self.assertEqual(allowed['excluded']['H-004'],'추가 연구 보류')
        self.assertEqual([t for a,t in self.choices() if a=='exploit'],['H-001','H-003'])
        self.assertEqual([h['id'] for h in self.cli('list','hypotheses','--availability','ready')['items']],['H-001','H-003'])
        self.cli('set','active','H-003','false')
        self.assertEqual([t for a,t in self.choices() if a=='exploit'],['H-001'])
        self.cli('set','active','Q-001','false')
        self.assertEqual(self.choices(),[('discover-question',None)])

    @case("3.04", "ARC-PICK-050 ARC-CYCLE-015")
    def test_revisit_question(self):
        self.seed(3,questions=2,multi=True)
        self.assertEqual({t for a,t in self.choices() if a=='revisit'},
            {'Q-001','Q-002','H-001','H-002','H-003'})
        self.prefer='revisit'
        self.prefer_target='Q-001'
        self.cli('set','mode','running')
        self.pulse('revisit')
        self.assertEqual(self.task()['target'],'Q-001')
        self.assertIsNone(self.task()['focus'])
        self.assertIn(('revisit','Q-001'),self.choices())

    @case("3.05", "ARC-PICK-012 SYS-PICK-064 SYS-CLI-032 ARC-CLI-007")
    def test_reason_survives_changes(self):
        commit=self.seed()
        self.cli('set','direction','--text','처음의 판단')
        self.cli('set','mode','running')
        preview=self.cli('show','selection')
        self.assertEqual(self.cli('status')['tasks'],0)
        hit=self.pulse('same')
        self.assertEqual(self.pulse('same')['task'],hit['task'])
        self.cli('set','direction','--clear')
        self.cli('set','exploration',96)
        t=self.cli('show',hit['task'])
        self.assertEqual(t['choice']['direction'],'처음의 판단')
        self.assertEqual(t['choice']['commit'],commit)
        self.assertEqual(t['choice']['version'],preview['version'])
        self.assertEqual(self.cli('status')['tasks'],1)

    @case("3.06", "SYS-GOAL-024 SYS-CLI-034")
    def test_direction(self):
        self.seed(2)
        self.cli('set','priority','H-001',2,fail=True)
        self.cli('set','selection','--exploit',100,fail=True)
        self.assertNotIn('priority',self.cli('show','H-001'))
        self.assertIsNone(self.cli('show','strategy')['text'])
        self.cli('set','direction','--text','저장 여부를 먼저 확인')
        self.start()
        self.assertEqual(self.cli('show','settings')['direction'],'저장 여부를 먼저 확인')
        self.cli('set','direction','--clear')
        self.assertFalse(self.cli('show','settings')['direction'])

    @case("4.01", "SYS-EVID-001 SYS-EVID-002 SYS-PICK-044 ARC-PICK-049")
    def test_evidence(self):
        states=['미판별','조건부 지지','근거 상충','반증']*2
        self.seed(8,evidence=dict(enumerate(states,1)),hold=[5,6,7,8])
        self.prefer='revisit'
        p=self.choices()
        for i,state in enumerate(states,1):
            name=f'H-{i:03}'
            record=self.cli('show',name)
            self.assertEqual((record['evidence'],record['hold']),(state,i>4))
            self.assertEqual(('revisit',name) in p,i<=3)
        for i in range(5,9):
            f=self.root/f'research/hypotheses/H-{i:03}.md'
            f.write_text(f.read_text().replace('x-rf-hold: true','x-rf-hold: false').replace('x-rf-rev: 1','x-rf-rev: 2'))
        self.commit()
        p=self.choices()
        for i in range(5,9):
            uid=f'H-{i:03}'
            self.assertEqual(self.cli('show',uid)['evidence'],states[i-1])
            self.assertEqual(('revisit',uid) in p,i!=8)
        self.prefer='exploit'
        self.assertEqual(sum(a=='exploit' for a,_ in self.choices()),6)

    def race(self,prefix):
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(self.pulse,[prefix+'1',prefix+'2']))

    @case("5.01", "ARC-PICK-051 ARC-CYCLE-038 ARC-RUN-002")
    def test_atomic_claim(self):
        self.seed()
        self.prefer='exploit'
        self.cli('set','mode','running')
        self.allow_discovery=False
        self.start(ORF_FAULT='before_reservation_commit')
        self.pulse('fail',fail=True)
        self.assertEqual(self.cli('status')['tasks'],0)
        self.start()
        self.assertEqual(sum(bool(x['task']) for x in self.race('a')),1)
        self.assertEqual([t['target'] for t in self.cli('list','tasks')['items']],['H-001'])
        self.seed(2)
        self.race('b')
        self.assertEqual(sorted(t['target'] for t in self.cli('list','tasks')['items']),['H-001','H-002'])

    @case("5.02", "ARC-PICK-051 ARC-STORE-019")
    def test_discovery_claim(self):
        self.cli('set','mode','running')
        self.pulse('q')
        self.assertEqual(self.cli('status')['tasks'],1)
        self.seed(0)
        self.prefer='discover-hypothesis'
        self.pulse('h')
        items=self.cli('list','tasks')['items']
        self.assertEqual([t['target'] for t in items],[None,'Q-001'])
        self.assertEqual(len({t['id'] for t in items}),2)
        self.assertEqual([t['focus'] for t in items],[None,None])
        ids = [self.cli('show',t['id'])['record_prefix'] for t in items]
        self.assertEqual(ids,['1','2'])
        self.start()
        self.assertEqual(self.cli('show','T-1')['record_prefix'],'1')
        self.worker("""
uid=call('agent','record-id','LIT',1)['id']
assert call('agent','record-id','LIT',1)['id']==uid
call('agent','request','--text','출처','--reason','원문','--resume','확인')
call('agent','report','--text',uid)
""")
        for i in (1,2):
            r=self.run_agent('id'+str(i),'assigned',f'T-{i}')
            self.assertEqual(r['history'][-1]['detail']['text'],f'LIT-{i}-1')

    @case("5.01b", "ARC-PICK-051 ARC-CYCLE-038 ARC-RUN-002 ARC-STORE-018 SYS-GOAL-019")
    def test_inactive_does_not_block_others(self):
        self.seed(2)
        self.worker("""
assert '새 목적' in ctx['research_goal']
wait_for_input(task['target'])
""")
        self.study()
        self.cli('set','active','H-001','false')
        self.assertTrue(self.task()['problem'])
        self.assertEqual(self.pulse('other')['task'],'T-2')
        p=self.root/'research_goal.md'
        old=p.read_text()
        p.write_text(old.split('demo')[0])
        self.commit()
        self.pulse('no-research_goal',fail=True,resume_only=True)
        self.assertEqual(self.cli('status')['runs'],0)
        p.write_text(old+'새 목적')
        self.commit()
        self.run_agent('resume','assigned','T-2')
        self.cli('set','active','H-001','true')
        self.assertFalse(self.task()['problem'])
        self.run_agent('first-again','assigned')
