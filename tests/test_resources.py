from lab import Lab, case

PLAN="""
def begin(uid='EXP-1-1',resource='bench',criterion='처리량 > 4',previous=None,fail=False):
    return call('agent','start',uid,'--resource',resource,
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
call('agent','report','--text','실험 네 차례')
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

    @case("5.11", "SYS-EXP-005 SYS-CYCLE-007")
    def test_four_outcomes(self):
        self.seed()
        self.worker(PLAN+"""
for outcome,detail in [('관측','효과 없음'),('판별력 부족','표본 1건'),('실행 실패','의존성 없음'),('무효','자료 누출')]:
    a=begin()
    end(a,'성공',fail=True)
    end(a,outcome,detail)
call('agent','report','--text','상온 대조군과 비교했다. 차이가 없었고 표본이 적다.')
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
        self.cli('set','limits','--researchers',2,'--experiments',2)
        self.worker(PLAN+"""
if task['id']=='T-1':
    a=begin()
else:
    begin('EXP-2-1',fail=True)
    a=begin('EXP-2-1',resource='bench2')
observe('점유 완료')
while call('status')['mode']=='running':
    time.sleep(.08)
begin('EXP-2-2',resource='bench3',fail=True)
end(a)
call('agent','report','--text','종료')
""")
        self.study()
        for n in [1,2]:
            if n==2:self.pulse('reserve2')
            self.pulse('fire'+str(n))
            self.await_task(lambda t:t['history'][-1]['event']=='observation','T-'+str(n))
        self.cli('set','limits','--researchers',1,'--experiments',1)
        self.assertIsNone(self.pulse('over')['task'])
        usage=self.cli('show','settings')['usage']
        self.assertEqual((usage['researchers'],usage['experiments']),(2,2))
        self.assertEqual(self.cli('status')['tasks'],2)
        self.cli('set','mode','paused')
        for n in [1,2]:
            self.await_task(lambda t:t['history'][-1]['event']=='report','T-'+str(n))
        self.assertEqual(self.cli('show','settings')['usage']['experiments'],0)
        self.assertEqual(self.cli('list','attempts')['total'],2)

    @case("5.09", "ARC-RUN-015 ARC-RUN-003 SYS-HAI-019")
    def test_disconnect(self):
        self.seed(2)
        self.cli('set','limits','--experiments',2)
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
call('agent','report','--text','확인')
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
call('agent','report','--text','진행 상황')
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
