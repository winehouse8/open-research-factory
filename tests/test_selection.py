from concurrent.futures import ThreadPoolExecutor
from lab import Lab, case


class Selection(Lab):
    @case("3.01", "ARC-PICK-017 ARC-PICK-021 ARC-PICK-023 ARC-LIT-001")
    def test_cold(self):
        self.assertEqual(self.probabilities(),{('discover-question',None):1})
        self.weights(90,0,10,0)
        self.cli('set','mode','running')
        self.assertEqual(self.probabilities(),{})
        self.assertIsNone(self.pulse('new')['task'])
        self.assertTrue(self.cli('list','inbox')['items'])
        self.weights(0,100,0,0)
        self.assertEqual(self.cli('list','inbox')['items'],[])
        self.worker("""
assert task['action']=='discover-question' and not task['focus']
observe('기존 질문 없는 자료 조사', 'synthetic://survey')
call('agent','report','--text','검색 범위 정리')
""")
        self.pulse('fresh')
        t=self.run_agent('scan','assigned')
        self.assertTrue(any(e['event']=='observation' for e in t['history']))
        self.weights(90,0,10,0)
        self.seed(0,2)
        self.assertEqual(self.probabilities(),{('discover-hypothesis','Q-001'):.5,
                                              ('discover-hypothesis','Q-002'):.5})

    @case("3.02", "ARC-PICK-008 ARC-PICK-021 ARC-PICK-022 ARC-PICK-023 SYS-PICK-027 ARC-PICK-053")
    def test_renormalize(self):
        self.cli('set','mode','running')
        self.pulse('x')
        self.seed()
        data=self.probabilities()
        self.assertAlmostEqual(data['exploit','H-001'],7/9)
        self.assertAlmostEqual(data['revisit','H-001'],1/9)
        self.assertAlmostEqual(data['discover-hypothesis','Q-001'],1/9)
        self.weights(-1,1,100,0,fail=True)
        self.weights(1,1,1,1,fail=True)
        self.weights(0,0,0,0)
        self.assertFalse(self.probabilities())
        self.assertEqual(self.cli('status')['tasks'],1)

    @case("3.03", "ARC-PICK-049 ARC-PICK-048 ARC-PICK-033")
    def test_minimax(self):
        self.seed(4,order=[2,4,3,1],evidence={2:'반증'},hold=[4])
        self.weights(100,0,0,0)
        for uid in ['H-002','H-004']:
            self.cli('set','priority',uid,4)
        self.assertEqual(self.probabilities(),{('exploit','H-003'):1})
        self.assertEqual(self.cli('show','H-001')['novelty'],4)
        self.cli('set','active','H-003','false')
        self.assertEqual(self.probabilities(),{('exploit','H-001'):1})
        self.cli('set','active','Q-001','false')
        self.assertEqual(self.probabilities(),{})

    @case("3.04", "ARC-PICK-026 ARC-PICK-030 ARC-PICK-033 ARC-PICK-047 ARC-PICK-050")
    def test_ties(self):
        self.seed(3,questions=2,order=[2,1,3],multi=True)
        self.cli('set','priority','H-003',-2)
        p=self.probabilities()
        self.assertEqual(len(p),8)
        for i in ('001','002'):
            self.assertAlmostEqual(p['exploit','H-'+i],.35)
            self.assertAlmostEqual(p['discover-hypothesis','Q-'+i],.05)
        for i in ('001','002','003'):
            self.assertAlmostEqual(p['revisit','H-'+i],.1/3)
        self.assertAlmostEqual(sum(p.values()),1.)

    @case("3.05", "ARC-PICK-009 ARC-PICK-012 SYS-PICK-052 SYS-CLI-006 ARC-CLI-007")
    def test_one_draw(self):
        commit=self.seed()
        self.start(ORF_SAMPLE='0.5')
        self.weights(50,0,0,50)
        self.cli('set','mode','running')
        preview=self.cli('show','selection')
        self.assertEqual(self.cli('status')['tasks'],0)
        hit=self.pulse('same')
        self.assertEqual(self.pulse('same')['task'],hit['task'])
        t=self.cli('show',hit['task'])
        self.assertEqual(t['action'],'revisit')
        self.assertEqual(t['choice'],preview)
        self.assertEqual(t['choice']['commit'],commit)
        self.assertTrue(t['choice']['excluded'])
        self.assertEqual(t['choice']['version'],self.cli('show','settings')['version'])
        self.assertEqual(self.cli('status')['tasks'],1)

    @case("3.06", "SYS-PICK-038 SYS-PICK-039 ARC-PICK-040 ARC-PICK-047 SYS-CLI-019")
    def test_priority(self):
        self.seed(2)
        self.assertEqual(self.cli('show','H-002')['priority'],0)
        p=self.cli('set','priority','H-002',2,'--preview')
        self.assertEqual(p['exploit_probability_percent'],{'before':0,'after':70})
        self.assertEqual(self.cli('show','H-002')['priority'],0)
        self.cli('set','priority','H-001',-1)
        self.cli('set','priority','H-002',2)
        self.start()
        self.assertEqual(self.cli('show','H-001')['priority'],-1)
        self.assertAlmostEqual(self.probabilities()['revisit','H-001'],.05)
        self.assertEqual(self.probabilities()['exploit','H-002'],.7)
        self.weights(100,0,0,0)
        self.cli('set','mode','running')
        for i in [1,2]:
            self.pulse(str(i))
        self.assertEqual(self.cli('show','H-002')['priority'],2)

    @case("4.01", "SYS-EVID-001 SYS-EVID-002 SYS-PICK-044 ARC-PICK-049")
    def test_evidence(self):
        states=['미판별','조건부 지지','근거 상충','반증']*2
        self.seed(8,evidence=dict(enumerate(states,1)),hold=[5,6,7,8])
        self.weights(0,0,0,100)
        p=self.probabilities()
        for i,state in enumerate(states,1):
            name=f'H-{i:03}'
            record=self.cli('show',name)
            self.assertEqual((record['evidence'],record['hold']),(state,i>4))
            self.assertEqual(('revisit',name) in p,i<=3)
        for i in range(5,9):
            f=self.root/f'research/hypotheses/H-{i:03}.md'
            f.write_text(f.read_text().replace('x-rf-hold: true','x-rf-hold: false').replace('x-rf-rev: 1','x-rf-rev: 2'))
        self.commit()
        p=self.probabilities()
        for i in range(5,9):
            uid=f'H-{i:03}'
            self.assertEqual(self.cli('show',uid)['evidence'],states[i-1])
            self.assertEqual(('revisit',uid) in p,i!=8)
        self.weights(100,0,0,0)
        self.cli('set','priority','H-008',99)
        self.assertEqual(self.probabilities(),{('exploit','H-001'):1})

    def race(self,prefix):
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(self.pulse,[prefix+'1',prefix+'2']))

    @case("5.01", "ARC-PICK-051 ARC-CYCLE-038 ARC-RUN-002")
    def test_atomic_claim(self):
        self.seed()
        self.weights(50,0,0,50)
        self.cli('set','mode','running')
        self.start(ORF_FAULT='before_reservation_commit')
        self.pulse('fail',fail=True)
        self.assertEqual(self.cli('status')['tasks'],0)
        self.start()
        self.assertEqual(sum(bool(x['task']) for x in self.race('a')),1)
        self.assertEqual([t['target'] for t in self.cli('list','tasks')['items']],['H-001'])
        self.seed(2)
        self.race('b')
        self.assertEqual(sorted(t['target'] for t in self.cli('list','tasks')['items']),['H-001','H-002'])

    @case("5.02", "ARC-PICK-054 ARC-STORE-019")
    def test_discovery_claim(self):
        self.cli('set','mode','running')
        self.race('q')
        self.assertEqual(self.cli('status')['tasks'],1)
        self.seed(0)
        self.weights(0,0,100,0)
        self.race('h')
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
assert '새 목적' in ctx['intent']
call('agent','report','--text',task['target'])
""")
        self.study()
        self.cli('set','active','H-001','false')
        self.assertTrue(self.task()['problem'])
        self.assertEqual(self.pulse('other')['task'],'T-2')
        p=self.root/'intent.md'
        old=p.read_text()
        p.write_text(old.split('demo')[0])
        self.commit()
        self.pulse('no-intent',fail=True)
        self.assertEqual(self.cli('status')['runs'],0)
        p.write_text(old+'새 목적')
        self.commit()
        self.run_agent('resume','assigned','T-2')
        self.cli('set','active','H-001','true')
        self.assertFalse(self.task()['problem'])
        self.run_agent('first-again','assigned')
