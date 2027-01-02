"""서버가 기동한 역할 프로세스만 배정한다. PI는 공개 CLI로만 관측하고 제어한다."""
import time
from lab import Lab, case, ROOT

ASSIGN = """
def assign(action='discover-question',target=None,question='관측이 독립적인가?',why='반복 측정과 새 표본 구별',fail=False):
    return call('agent','assign',action,*(['--target',target] if target else []),
        '--question',question,'--reason',why,'--observation','다른 표본에서 결과가 달라짐',fail=fail)
def defer():
    defer_during_work('독립 대조 자료를 모두 사용함','다음 자료 도착')
"""
class Director(Lab):
    stage='Director'

    def run_lab(self,script,worker="wait_for_input('표본 요청함')",slots=2):
        self.cli('set','limits','--researchers',slots)
        self.worker(worker,director=ASSIGN+script,automatic=True)
        self.cli('set','mode','running')

    def until(self,read,predicate):
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            result=read()
            if predicate(result):
                return result
            time.sleep(.08)
        self.fail(str(result)[:440]+' '+(self.base/'server.log').read_text()[-800:])

    def tasks(self,count):
        return self.until(lambda:self.cli('list','tasks'),lambda x:x['total']>=count)['items']

    @case('7.01','SYS-CLI-038 ARC-PICK-065 ARC-PICK-066 SYS-PICK-064 ARC-PICK-060 ARC-PICK-062 ARC-PICK-063 ARC-PICK-068 ARC-PICK-070 ARC-RUN-017 ARC-RUN-018 ARC-FRAME-024 ARC-STORE-027 ARC-STORE-028 ARC-STORE-029 ARC-FRAME-025 ARC-FRAME-026')
    def test_parallel(self):
        self.seed(0,12)
        self.cli('propose','question','--text','처음 제시한 질문')
        self.cli('propose','literature','--source','문헌')
        self.cli('set','direction','--text','분포가 바뀌어도 성립하는지 확인')
        self.cli('set','exploration',0)
        self.cli('agent','assign','discover-question',fail=True)
        self.run_lab("""
if ctx['recent']['total']:
    assert ctx['strategy']=='가'*1000 and ctx['recent']['total']==2
    defer()
else:
    assert 'strategy' not in ctx and ctx['slots']==2 and ctx['questions']==12
    assert ctx['leads']['by_kind']=={'question':1,'literature':1}
    assert [item['id'] for item in ctx['leads']['items']]==['P-2','P-1']
    assert call('list','proposals','--kind','question')['items'][0]['id']=='P-1'
    assert ctx['recent']['percent'] is None and ctx['recent']['goal']==0 and '분포' in ctx['recent']['direction']
    assert '독립성' in str(ctx['research_goal']) and 'research_goal' in str(ctx['instructions'])
    for op in [('set','mode','paused'), ('agent','approve','--current'), ('agent','record-id','Q',1)]:
        call(*op,fail=True)
    q=call('list','questions','--limit',3)
    assert 'hypotheses' not in q['items'][0] and 'text' not in q['items'][0]
    assert 'Q-012@1' in call('show','graph','--at',q['items'][0]['commit'])
    assert 'hypotheses' in call('show', q['items'][0]['id'],'--at',q['items'][0]['commit'])
    assert len(q['items'])==3 and q['next']==3 and q['total']==12
    assert call('list','questions','--cursor',q['next'])['items'][0]['id']=='Q-004'
    assert 'agent strategy' in assign(fail=True)
    assert call('status')['tasks']==0
    assert '전략' in call('list','rejected')['items'][0]['reason']
    call('agent','strategy','--text','   ',fail=True)
    call('agent','strategy','--text','가'*1000)
    call('agent','strategy','--text','나'*1001,fail=True)
    call('agent','assign','revisit','--target','Q-001','--reason','의문 누락',fail=True)
    assign('exploit','Q-001',fail=True)
    time.sleep(.4)
    assert assign('revisit','Q-001','평균이 같은가?','다른 질문보다 표본 의존성이 결론을 바꾼다')['remaining']==1
    assert 'agent strategy' in assign('discover-hypothesis','Q-001',fail=True)
    assert call('show','strategy')['task']=='T-1'
    call('agent','strategy','--text','가'*1000)
    assert assign('discover-hypothesis','Q-001','편향이 생기는가?','평균과 독립적으로 분포 변화의 영향을 확인')['remaining']==0
    assign(fail=True)
    # 뒤이은 Director가 과제의 새 보고를 보고 보류를 다시 판단할 수 있다.
    rejected=call('list','rejected')
    assert rejected['total']==4
    assert [(r['round'],r['action']) for r in reversed(rejected['items'])]==[
        (1,'discover-question'),(1,'exploit'),(1,'discover-hypothesis'),(1,'discover-question')]
""")
        rows=self.tasks(2)
        self.assertEqual([r['target'] for r in rows],['Q-001']*2)
        self.assertEqual([r['choice']['round'] for r in rows],[1,1])
        self.assertIn('평균과 독립',rows[1]['choice']['reason'])
        self.assertIn('표본',rows[0]['choice']['observation'])
        self.assertEqual(self.cli('show','strategy')['text'],'가'*1000)
        self.until(lambda:self.cli('list','inbox'),lambda x:'모두 사용함' in str(x))
        self.assertEqual(self.cli('show','strategy')['task'],'T-2')
        for r in rows:
            self.assertNotIn('strategy',r['choice'])
            self.assertEqual(self.cli('show',r['id'])['choice']['strategy'],'가'*1000)
        self.assertEqual(self.cli('show','assignments')['percent'],100)
        self.assertEqual(self.cli('status')['tasks'],2)

    @case('7.01b','SYS-CLI-002 SYS-HAI-059 SYS-HAI-044 ARC-STORE-027')
    def test_director_before_first_task(self):
        gate=self.base/'finish'
        self.worker('',director=ASSIGN+f"""
call('agent','strategy','--text','첫 전략 초안')
import sys
print('초안 접수 확인',file=sys.stderr,flush=True)
deadline=time.monotonic()+10
while not Path({str(gate)!r}).exists() and time.monotonic()<deadline:
    time.sleep(.05)
defer()
""")
        self.start('other='+str(self.install('other')),automatic=True,ORF_WORKER=str(self.base/'actor'))
        self.cli('set','mode','running')
        try:
            self.wait_log('초안 접수 확인')
            status=self.cli('status')
            self.assertIs(status['director_active'],True)
            self.assertEqual((status['active'],status['tasks']),(0,0))
            page=self.overview()
            self.assertIn('Director 실행 중',page)
            self.assertIn('실행 중인 과제 0',page)
            self.assertIn('아직 확정된 전략이 없습니다.',page)
            self.assertNotIn('첫 전략 초안',page)
            self.assertIs(self.cli('status',lab='other')['director_active'],False)
            self.assertNotIn('Director 실행 중',self.overview('other'))
        finally:
            gate.touch()
        status=self.until(lambda:self.cli('status'),lambda s:not s['director_active'])
        self.assertEqual((status['director_runs'],status['tasks']),(1,0))
        page=self.overview()
        self.assertNotIn('Director 실행 중',page)
        self.assertIn('첫 전략 초안',page)

    @case('7.02','ARC-STORE-011 ARC-STORE-027 ARC-STORE-029 ARC-RUN-019 ARC-PICK-065 ARC-PICK-066 ARC-PICK-051 ARC-PICK-063 SYS-PICK-043')
    def test_partial_and_stale(self):
        self.seed(2)
        self.run_lab("""
n=ctx['recent']['total']
if n==0:
    call('agent','strategy','--text','첫 가설부터 확인한다')
    assign('exploit','H-001')
    call('agent','strategy','--text','배정 전 중단된 초안')
    raise SystemExit(7)
elif n==1 and ctx['recent']['goal']!=19:
    assert ctx['strategy']=='첫 가설부터 확인한다'
    assert ctx['slots']==1 and ctx['ongoing']['items'][0]['target']=='H-001'
    assert '중단' in str(call('list','inbox'))
    call('agent','strategy','--text','다른 가설 검토 중')
    assign('exploit','H-001',fail=True)  # 중복 제안 거절 뒤에도 이전 전략을 유지한다.
    assert '중단' in str(call('list','inbox'))
    while call('show','settings')['exploration']!=19: time.sleep(.05)
    assign('exploit','H-002',fail=True)
elif n==1:
    assert ctx['strategy']=='첫 가설부터 확인한다'
    assert 'agent strategy' in assign('exploit','H-002',fail=True)
    assert [h['id'] for h in call('list','hypotheses','--availability','ready','--evidence','unknown')['items']]==['H-002']
    call('agent','strategy','--text','새 설정에 따라 두 번째 가설을 검토한다')
    assign('exploit','H-002')
else: defer()
""",worker="""
assert '허용' in call('agent','assign','discover-question',fail=True)
while call('status')['tasks']<2:time.sleep(.06)
wait_for_input('입력 대기')
""")
        self.until(lambda:self.cli('list','rejected'),lambda x:x['total']==2)
        self.assertEqual(self.cli('show','strategy'),{'task':'T-1','text':'첫 가설부터 확인한다'})
        self.assertEqual((self.base/'state/strategies/demo/strategy.md').read_text(),'첫 가설부터 확인한다')
        self.cli('set','exploration',19)
        rows=self.tasks(2)
        self.assertEqual([r['target'] for r in rows],['H-001','H-002'])
        self.assertEqual([r['choice']['round'] for r in rows],[1,3])
        rejected=self.cli('list','rejected')['items']
        self.assertEqual(len(rejected),4)
        self.assertEqual(rejected[-1]['accepted'],1)
        self.assertIn('변경',rejected[1]['reason'])
        self.assertEqual(rejected[1]['proposal']['strategy'],'다른 가설 검토 중')
        self.assertEqual(rejected[0]['target'],'H-002')
        self.assertEqual(self.cli('show','assignments')['total'],2)
        self.until(lambda:self.cli('list','inbox'),lambda x:'다음 자료' in str(x))

    @case('7.02g','ARC-PICK-077 ARC-PICK-065 ARC-PICK-066 ARC-RUN-018 ARC-STORE-011 ARC-STORE-027')
    def test_director_refresh(self):
        original=self.seed(2)
        self.run_lab("""
if not ctx['recent']['total']:
    call('agent','strategy','--text','먼저 첫 가설을 검토한다')
    assign('exploit','H-001')
    call('agent','strategy','--text','새 논문을 읽기 전의 초안')
    import sys
    print('두 번째 초안 접수',file=sys.stderr,flush=True)
    while call('status')['commit']==ctx['commit']: time.sleep(.05)
    assign('exploit','H-002',fail=True)
    updated=call('agent','context','--refresh')
    assert updated['slots']==1 and updated['commit']!=ctx['commit']
    again=call('agent','context','--summary')
    assert updated['literature']==1 and updated==again
    assert updated['strategy']=='먼저 첫 가설을 검토한다'
    assert 'agent strategy' in assign('exploit','H-002',fail=True)
    call('agent','strategy','--text','새 논문에서 빠진 대조를 확인한다')
    assign('exploit','H-002')
else:
    defer()
""",worker='time.sleep(8)')
        self.wait_log('두 번째 초안 접수')
        self.doc('LIT-009','x-rf-results: [R1]\n','새로 검토한 논문')
        latest=self.commit()
        self.until(lambda:self.cli('list','rejected'),lambda x:x['total']>=1)
        rows=self.cli('list','rejected')['items']
        first=rows[-1]
        self.assertEqual((first.get('commit'),first.get('current_commit')),(original,latest))
        self.assertTrue(first.get('time') and first['version']==first['current_version'])
        self.assertEqual(first['proposal']['strategy'],'새 논문을 읽기 전의 초안')
        before,after=self.tasks(2)
        before_retry,stale=self.cli('list','rejected')['items']
        self.assertEqual(first,stale)
        self.assertIsNone(before_retry['proposal']['strategy'])
        self.assertEqual((before_retry['commit'],before_retry['current_commit']),(latest,latest))
        self.assertEqual([v['choice']['round'] for v in (before,after)],[1,1])
        self.assertEqual([v['choice']['commit'] for v in (before,after)],[original,latest])
        self.assertEqual(self.cli('show','strategy'),{'task':'T-2','text':'새 논문에서 빠진 대조를 확인한다'})
        self.assertFalse(self.cli('status')['inbox'])

    @case('7.02h','ARC-PICK-077 ARC-PICK-066 ARC-RUN-018')
    def test_refresh_goal_changed(self):
        original=self.seed()
        self.run_lab(f"""
if ctx['commit']=={original!r}:
    while call('status')['commit']==ctx['commit']: time.sleep(.04)
    call('agent','strategy','--text','목적 변경 전 전략',fail=True)
    assert '목적 변경' in call('agent','context','--refresh',fail=True)
else:
    assert '새 연구 목적' in ctx['research_goal']
    call('agent','strategy','--text','바뀐 목적을 다룰 질문을 찾는다')
    assign()
""",worker='time.sleep(5)',slots=1)
        self.until(lambda:self.cli('status')['director_runs'],lambda x:x==1)
        with (self.root/'research_goal.md').open('a') as f:
            f.write('새 연구 목적\n')
        latest=self.commit()
        row,=self.tasks(1)
        self.assertEqual((row['choice']['round'],row['choice']['commit']),(2,latest))
        self.assertEqual(self.cli('show','strategy')['text'],'바뀐 목적을 다룰 질문을 찾는다')

    @case('7.02f','ARC-PICK-077 ARC-STORE-011 ARC-STORE-027 ARC-PICK-066 ARC-PICK-023')
    def test_changed_before_assignment(self):
        original=self.seed()
        self.run_lab(f"""
if ctx['recent']['goal']!=19:
    while call('show','settings')['exploration']!=19: time.sleep(.04)
    call('agent','strategy','--text','접수되지 않은 첫 초안',fail=True)
    assert '설정 변경' in call('agent','context','--refresh',fail=True)
elif ctx['commit']=={original!r}:
    while call('status')['commit']==ctx['commit']: time.sleep(.04)
    call('agent','defer','--reason','이전 자료만 확인','--resume','새 논문',fail=True)
else:
    assert 'strategy' not in ctx
    call('agent','strategy','--text','새 논문과 설정을 반영한 계획')
    assign('exploit','H-001')
""",worker='time.sleep(5)',slots=1)
        self.until(lambda:self.cli('status')['director_runs'],lambda x:x==1)
        self.cli('set','exploration',19)
        self.until(lambda:self.cli('status')['director_runs'],lambda x:x==2)
        self.doc('LIT-009','x-rf-results: [R1]\n','새로 검토한 논문')
        latest=self.commit()
        row,=self.tasks(1)
        self.assertEqual((row['choice']['round'],row['choice']['commit']),(3,latest))
        self.assertEqual(self.cli('show','strategy')['text'],'새 논문과 설정을 반영한 계획')
        self.assertFalse(self.cli('status')['inbox'])
        rejected=self.cli('list','rejected')['items']
        self.assertEqual([(v['round'],v['action']) for v in rejected],[(2,'defer'),(1,'strategy')])
        self.assertTrue(all(v['time'] and not v.get('interrupted') for v in rejected))
        self.assertEqual((rejected[0]['commit'],rejected[0]['current_commit']),(original,latest))
        self.assertNotEqual(rejected[1]['version'],rejected[1]['current_version'])
        page=self.overview()
        for v,change in zip(rejected,['연구 기록','설정']):
            self.assertIn(change,v['reason'])
            self.assertIn(v['reason'],page)
            self.assertIn(f"Director 실행 {v['round']}",page)
        self.assertNotIn('접수되지 않은 첫 초안',str(rejected)+page)

    @case('7.02e','ARC-RUN-018 ARC-RUN-019 SYS-HAI-019 ARC-STORE-011')
    def test_interrupt_after_slot_filled(self):
        self.seed()
        self.run_lab("""
if not ctx['recent']['total']:
    call('agent','strategy','--text','먼저 관측을 구분한다')
    assign('exploit','H-001')
    call('agent','strategy','--text','확정하지 않은 두 번째 초안')
else:
    time.sleep(3)
""",worker="""
time.sleep(3)
""")
        notice=self.until(lambda:self.cli('status')['inbox'],lambda r:bool(r))
        self.assertEqual(notice[0]['id'],'director')
        self.cli('set','limits','--researchers',1)
        self.assertFalse(self.cli('status')['inbox'])
        self.cli('set','limits','--researchers',2)
        self.assertFalse(self.cli('status')['inbox'])
        row=self.cli('list','rejected')['items'][0]
        self.assertEqual(row['accepted'],1)
        self.assertIn('초안',row['reason'])
        self.assertNotIn('확정하지 않은 두 번째 초안',str(row))
        self.assertIn('1',notice[0]['reason'])
        self.assertEqual(self.cli('show','strategy')['task'],'T-1')

    @case('7.02a','ARC-STORE-011 ARC-STORE-027 ARC-STORE-029 ARC-PICK-065 ARC-PICK-066')
    def test_rejection_then_defer(self):
        self.seed(1)
        path=self.base/'state/strategies/demo/strategy.md'
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('예전 실행이 남긴 미확정 초안')
        self.assertIsNone(self.cli('show','strategy')['text'])
        self.start()
        self.assertFalse(path.exists())
        self.assertEqual(next(path.parent.glob('strategy.unconfirmed-*.md')).read_text(),'예전 실행이 남긴 미확정 초안')
        self.run_lab("""
if not ctx['recent']['total']:
    assert 'strategy' not in ctx
    call('agent','strategy','--text','첫 과제를 진행한다')
    assign('exploit','H-001')
    call('agent','strategy','--text','중복 과제의 초안')
    assign('exploit','H-001',fail=True)
else:
    assert ctx['strategy']=='첫 과제를 진행한다'
    assert ctx['slots']==2
defer()
""",worker="""
while not call('list','inbox')['items']: time.sleep(.05)
wait_for_input('자료 요청')
""")
        # 연구자가 자료를 요청하고 자리가 다시 비면 첫 보류가 해제된다.
        # 짧은 첫 보류를 폴링하지 않고 두 번째 판단이 끝난 상태에서 대조한다.
        self.until(lambda:self.cli('status'),lambda x:x['director_runs']>=2 and not x['director_active'])
        self.assertIn('다음 자료',str(self.cli('list','inbox')))
        self.assertEqual(self.cli('list','rejected')['total'],1)
        self.assertEqual(self.cli('show','strategy'),{'task':'T-1','text':'첫 과제를 진행한다'})
        self.stop()
        path.write_text('중복 과제의 초안')
        self.start()
        self.assertEqual(path.read_text(),'첫 과제를 진행한다')
        self.assertEqual(self.cli('show','strategy')['text'],'첫 과제를 진행한다')

    @case('7.02d','ARC-STORE-027 ARC-PICK-065')
    def test_invalid_assignment_then_defer(self):
        self.run_lab("""
call('agent','strategy','--text','필수 항목을 빠뜨린 제안')
call('agent','assign','discover-question','--reason','의문 누락',fail=True)
defer()
""")
        self.until(lambda:self.cli('list','inbox'),lambda x:'다음 자료' in str(x))
        self.assertIsNone(self.cli('show','strategy')['text'])
        self.assertFalse((self.base/'state/strategies/demo/strategy.md').exists())

    @case('7.02b','ARC-PICK-023 ARC-PICK-066 ARC-PICK-069 ARC-RUN-016')
    def test_observation_during_assignment(self):
        self.run_lab("""
if not ctx['recent']['total']:
    call('agent','strategy','--text','두 표본이 다른지 확인한다')
    assign()
    while not call('show','T-1')['problem']: time.sleep(.05)
    call('agent','defer','--reason','표본 요청 중','--resume','관측 도착',fail=True)
else:
    assert any(item['summary']=='두 표본이 같다' for item in ctx['updates']['items'])
    call('agent','strategy','--text','중복 표본 대조')
    defer()
""",worker="""
observe('두 표본이 같다')
wait_for_input('새 표본 요청')
""")
        self.until(lambda:self.cli('show','strategy'),lambda x:x['text']=='중복 표본 대조')
        refusal,=self.cli('list','rejected')['items']
        self.assertEqual((refusal['round'],refusal['action']),(1,'defer'))
        self.assertIn('과제 이력 변경',refusal['reason'])
        self.assertFalse(refusal.get('interrupted'))
        hold,=[r for r in self.cli('status')['inbox'] if r['id']=='R-0']
        self.assertEqual(hold['resume'],'다음 자료 도착')
        self.assertEqual(self.cli('show','assignments')['total'],1)

    @case('7.02c','ARC-STORE-027 ARC-PICK-023 ARC-PICK-069 ARC-RUN-016')
    def test_defer_until_result(self):
        from test_resources import PLAN
        self.seed()
        self.run_lab("""
if not ctx['recent']['total']:
    call('agent','strategy','--text','실험으로 두 설명을 구분한다')
    assign('exploit','H-001')
else:
    result=next(u for u in ctx['updates']['items'] if u['event']=='finished')
    assert not result['reviewed'] and result['summary']=='차이 없음' and result['source'].startswith('logs/')
    call('agent','strategy','--text','실험 결과 도착')
defer()
""",worker=PLAN+"""
while not any(r['id']=='R-0' for r in call('list','inbox')['items']): time.sleep(.05)
trial=begin()
# 시작만으로는 Director를 다시 부르지 않는다. 서버의 배정 확인 주기를 여러 차례 지난다.
time.sleep(1)
end(trial)
while call('show','strategy')['text']!='실험 결과 도착': time.sleep(.05)
""")
        self.until(lambda:self.cli('show','strategy'),lambda x:x['text']=='실험 결과 도착' or self.cli('status')['director_runs']>2)
        self.assertEqual(self.cli('status')['director_runs'],2)
        self.assertEqual(self.cli('show','strategy')['text'],'실험 결과 도착')
        path=self.base/'state/strategies/demo/strategy.md'
        self.stop()
        path.write_text('갱신 전에 중단된 파일')
        self.start()
        self.assertEqual(self.cli('show','strategy')['text'],'실험 결과 도착')
        self.assertEqual(path.read_text(),'실험 결과 도착')
        self.assertEqual(self.cli('list','rejected')['total'],0)

    @case('7.03','SYS-PICK-059 SYS-PICK-067 SYS-CLI-033 ARC-PICK-037 ARC-PICK-012')
    def test_recent(self):
        self.seed(10)
        self.cli('set','limits','--researchers',12)
        self.cli('set','mode','running')
        self.assertIsNone(self.cli('show','assignments')['percent'])
        for i in range(12):
            self.prefer={0:'discover-question',3:'revisit',5:'discover-hypothesis',10:'discover-hypothesis'}.get(i,'exploit')
            self.prefer_target='Q-001' if i==3 else None
            signal=str(i)
            first=self.pulse(signal)
            self.assertEqual(self.pulse(signal),first)
            if i==2:
                v=self.cli('show','assignments')
                self.assertAlmostEqual(v['percent'],100/3)
                self.cli('set','exploration',100)
        v=self.cli('show','assignments')
        self.assertEqual([i['task'] for i in v['items']],['T-'+str(n) for n in range(12,2,-1)])
        self.assertEqual((v['total'],v['explored'],v['percent'],v['goal']),(10,3,30,100))
        self.assertTrue(all(i['reason'] for i in v['items']))

    @case('7.04','ARC-PICK-070 ARC-PICK-062 SYS-PICK-064 SYS-HAI-007 ARC-PICK-071 ARC-GOAL-025 SYS-GOAL-016 SYS-GOAL-026 ARC-GOAL-027 SYS-HAI-015 ARC-FRAME-024 ARC-PICK-060 SYS-HAI-043 SYS-HAI-044 SYS-HAI-045 SYS-HAI-046 SYS-HAI-047')
    def test_paper(self):
        from test_web import browser
        self.seed(1,2)
        self.doc('Q-001','x-rf-answer: 중복 측정에 영향을 받는다.\nx-rf-open: 별도 집단에서도 같은가?\n')
        self.doc('LIT-001','x-rf-results: [R1]\n','R1 같은 사람을 여러 번 측정하고 모두 다른 표본으로 계산했다.')
        self.doc('LIT-002','x-rf-results: []\n','검색 결과 없음')
        self.doc('EXP-001','x-rf-results: [A, B]\n',
                 '독립된 두 합성 집단 A와 B 모두 100명씩 세 번 측정했다. 집단 내 개인별 세 값이 같았다.')
        self.commit()
        self.cli('set','direction','--text','표본 수에 따른 편향 조사')
        self.run_lab("""
if not ctx['recent']['total']:
    guide=ctx['instructions']['common']
    for cue in ('Novelty','Importance','다음 질문','핵심 반론','--review','--sources','--novelty','--importance'):
        assert cue in guide,cue
    for cue in ('`research_goal.md`의 최종 목표','중간 목표','진행 중인 연구','방향을 바꿀지','배정 한 건마다','어느 단계','무엇을 알게 되면',
                '옳은 질문','선행연구와 우리 결과','다른 설명, 반례','같은 측정법','능력 없이도','확인된 효과','공개 benchmark','새 능력','전제부터 확인','다음 결정','실제 선택에 영향을 준 이유만'):
        assert cue in guide,cue
    call('agent','strategy','--text','먼저 표본 수에 따른 편향을 확인한다.')
    assign('exploit','H-001')
elif ctx['recent']['items'][0]['stage']=='done' and ctx['recent']['total']==1:
    r=next(u for u in ctx['updates']['items'] if u['reviewed'])
    assert r['paper']=='H-001' and r['next']=='다른 분포에서도 재현될까?'
    proposal=['agent','paper','--text','독립 표본에서 반복한 관측','--reason','독립된 두 집단 모두 세 값이 완전히 같아 추가 정보를 주지 않았다. 다른 분포는 미검증']
    basis=['--sources','H-001,LIT-001,EXP-001','--review','T-1']
    n=['--novelty','기존 실험의 표본 중복 편향을 분리했다.']
    i=['--importance','중복 기록이 있는 두 집단의 모집 인원 기준을 측정 수에서 고유 참여자 수로 바꾼다.']
    for args in (n,i,[],n+['--importance',' ']):
        call(*proposal,*basis,*args,fail=True)
    for ids in ('H-555,LIT-001','H-001','H-001,LIT-002','Q-001,LIT-001','LIT-001'):
        call(*proposal,*n,*i,'--review','T-1','--sources',ids,fail=True)
    call(*proposal,*basis,*n,*i,'--preview')
    assert not call('list','inbox')['items']
    p=call(*proposal,*basis,*n,*i)
    assert p==call(*proposal,*basis,*n,*i)
    proposal[3]='제목만 바꾼 제안'
    assert p==call(*proposal,*basis,*n,*i)
    call('agent','strategy','--text','다른 분포에서도 재현될지 조사한다.')
    assign('revisit','Q-002',r['next'])
elif ctx['recent']['total']==1:
    # 첫 과제의 검토가 끝나기 전에는 후속 전략을 제출하지 않는다.
    defer()
else:
    call('agent','strategy','--text','반복 측정 때문에 결과가 달라졌을까?\\n\\n집단을 바꿔서 대조한다. <표본 A & B>')
    defer()
""",slots=1,worker=(ROOT/'tests/study.py').read_text()+"""
if task['id']=='T-2':
    wait_for_input('표본 요청함')
elif author:
    p=Path('research/hypotheses/H-001.md')
    obs='독립된 두 집단 모두 300건에서 중복된 측정을 빼면 100명이 남았다.'
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2').replace('미판별','조건부 지지')
        .replace('표본을 바꿔도 효과가 남는지 확인해야 한다.',obs+' 일부 중복은 미검증이다.')
        +'\\n[두 집단](../experiments/EXP-001/experiment.md)과 [기존 계산](../literature/LIT-001.md)을 비교했다.')
    offer(draft(observation=obs,evidence='EXP-001의 A와 B를 LIT-001의 R1 계산과 비교했다.',
        counter='세 값이 다르면 반복 측정도 유용할 수 있다.',limit='완전히 같은 측정에 한정',next='다른 분포에서도 재현될까?'))
else:
    guide=ctx['instructions']['common']+ctx['instructions']['startup']
    assert '--paper' in guide and 'Novelty' in guide and 'Importance' in guide
    approve('추천하지 않은 판본','--paper','Q-001',fail=True)
    call('agent','revise',*pair,'--text','보완','--reason','근거 부족','--paper','H-001',fail=True)
    approve('기존 연구가 놓친 편향이 모집 인원을 바꾼다','--paper','H-001')
""")
        self.tasks(2)
        self.await_task(lambda t:t['problem'],'T-2')
        r=self.cli('show','R-1')
        self.assertEqual((r['task'],r['commit'],r['related']),(None,self.git('rev-parse','main'),['H-001','LIT-001','EXP-001']))
        self.assertIn('독립된 두 집단',self.cli('show','H-001','--at',r['commit'])['assessment'])
        self.assertEqual(r['paper']['review'],'T-1')
        self.assertIn('표본 중복',r['paper']['novelty'])
        self.assertIn('모집 인원',r['paper']['importance'])
        self.until(lambda:self.cli('list','inbox'),lambda x:'다음 자료' in str(x))
        browser(self,'decisions')
        self.assertEqual(self.cli('show','R-1')['answer'],'거절')
        self.assertTrue(self.task('T-2')['problem'])
        self.assertEqual(self.cli('status')['tasks'],2)

    @case('7.04c','SYS-GOAL-016 SYS-GOAL-026 ARC-GOAL-027 ARC-PICK-069 ARC-PICK-071 SYS-CYCLE-014')
    def test_early_result_is_not_a_paper(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n','R1 기존 관측')
        self.commit()
        self.run_lab("""
if not ctx['recent']['total']:
    call('agent','strategy','--text','효과가 같은 조건에서 반복되는지 확인한다')
    assign('exploit','H-001')
elif ctx['recent']['items'][0]['stage']=='done':
    row=next(u for u in ctx['updates']['items'] if u['reviewed'])
    assert row['next'].startswith('고정한 표현을 바꿔도 성립할까?') and len(row['next'])==201
    assert not row.get('paper')
    p=['agent','paper','--text','초기 발견','--reason','작은 예시만 검증','--sources','H-001,LIT-001']
    call(*p,fail=True)
    assert '추천' in call(*p,'--review','T-1','--novelty','새 관측','--importance','설계 변경',fail=True)
    assert not call('list','inbox')['items']
    call('agent','strategy','--text','다른 표현도 비교한다')
    assign('revisit','H-001',row['next'],'표현을 고정했다는 한계')
else: defer()
""",slots=1,worker=(ROOT/'tests/study.py').read_text()+"""
if task['id']=='T-2':
    wait_for_input('새 표본 대기')
elif author:
    assert '다음 질문' in ctx['instructions']['common']
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2'))
    offer(draft(next='고정한 표현을 바꿔도 성립할까?'+'가'*210))
else: approve('좁은 조건에 한해 승인')
""")
        self.tasks(2)
        self.assertEqual(self.task()['stage'],'done')
        self.assertIn('표현을 바꿔도',self.task('T-2')['choice']['question'])
        self.assertFalse(any(i.get('commit') for i in self.cli('list','inbox')['items']))

    @case('7.04d','SYS-GOAL-026 ARC-GOAL-027 ARC-PICK-069 ARC-GOAL-025')
    def test_paper_revision(self):
        """최종 검토 때 추천한 질문의 답이 바뀌면 그 추천으로 논문을 요청할 수 없다."""
        self.paper_revision(False)

    @case('7.04e','ARC-GOAL-025 ARC-GOAL-027 SYS-HAI-017')
    def test_paper_answer_persists(self):
        """정정 전에 접수한 제안을 다시 보내면 당시 요청과 PI 답변을 반환한다."""
        self.paper_revision(True)

    def paper_revision(self,registered):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n','R1 독립된 표본에서 관측')
        self.commit()
        self.run_lab(f"registered={registered}\n"+"""
n=ctx['recent']['total']
if ctx['ongoing']['total']:
    defer()
elif not n:
    call('agent','strategy','--text','독립 표본으로 확인한다')
    assign('revisit','Q-001')
else:
    rows=ctx['updates']['items']
    assert rows[0]['reviewed'] and call('agent','updates','--limit',1)['items']==rows[:1]
    p=['agent','paper','--text','독립 결과','--review','T-1','--sources','Q-001,LIT-001',
       '--novelty','가정이 바뀌면 결론이 뒤집힌다','--importance','표본 설계를 바꾼다','--reason','다른 집단에서 반복한 결과']
    if n==1:
        assert call(*p,'--preview')['paper']['review']=='T-1'
        if registered: assert call(*p)['id']=='R-1'
        call('agent','strategy','--text','먼저 다른 근거를 확인한다')
        assign('revisit','Q-001')
    else:
        if registered:
            old=call(*p)
            assert old['answer']=='거절' and old['commit']!=ctx['commit'] and old['id']=='R-1'
        else: assert '판본이 바뀌었' in call(*p,fail=True)
        defer()
""",slots=1,worker=(ROOT/'tests/study.py').read_text()+f"\nregistered={registered}\n"+"""
first=task['id']=='T-1'
if author:
    if not first and registered:
        while not call('show','R-1')['answer']:time.sleep(.05)
    p=Path('research/questions/Q-001.md')
    src=p.read_text()
    if first: src=src.replace('x-rf-rev: 1','x-rf-rev: 2\\nx-rf-answer: 독립된 관측')
    else: src=src.replace('x-rf-rev: 2','x-rf-rev: 3').replace('독립된 관측','중복된 관측')
    p.write_text(src)
    offer(draft(observation='독립된 관측' if first else '중복된 관측으로 정정',limit='다른 집단에서는 미확인'))
elif first: approve('설계에 미치는 영향 확인','--paper','Q-001')
else: approve('정정만 승인')
""")
        self.tasks(2)
        if registered:self.cli('reply','R-1','--decline')
        self.await_task(lambda t:t['stage']=='done','T-2')
        self.until(lambda:self.cli('list','inbox'),lambda v: any(r['id']=='R-0' for r in v['items']))
        self.assertEqual(sorted(r['id'] for r in self.cli('list','inbox')['items']),['R-0','R-1'] if registered else ['R-0'])

    @case('7.04b','ARC-PICK-069 ARC-PICK-072 ARC-FRAME-025')
    def test_unlinked_evidence(self):
        self.seed()
        self.doc('EXP-001','','기존 결과는 8%p 개선')
        self.doc('EXP-002','','중복을 제거한 대조에서는 0%p 개선')
        self.doc('LIT-001','x-rf-results: [R1]\n','동일 개체를 나누어 평가한 논문')
        self.commit()
        self.run_lab("""
if not ctx['recent']['total']:
    assert (ctx['experiments'],ctx['literature'])==(2,1)
    assert '0%p' not in str(ctx)
    assert '연결되지' in ctx['instructions']['common']
    for kind,term in [('experiments','중복'),('literature','동일 개체')]:
        assert 'list '+kind in ctx['lookup'] and '--query' in ctx['lookup']
        row,=call('list',kind,'--query',term)['items']
        assert 'text' not in row and row['commit']==ctx['commit']
        record=call('show',row['id'],'--at',row['commit'])
        assert term in record['text']
        if kind=='experiments':
            assert '0%p' in record['text'] and row['id']=='EXP-002'
    call('agent','strategy','--text','가설에 아직 연결되지 않은 반례를 먼저 살핀다')
    assign('revisit','H-001',why='EXP-002에서 중복 제거 후 차이가 사라졌다')
else: defer()
""",slots=1)
        self.tasks(1)
        self.assertIn('EXP-002',self.task()['choice']['reason'])
        self.assertEqual(self.cli('list','rejected')['total'],0)

    @case('7.05','SYS-PICK-064 ARC-PICK-069 ARC-PICK-071 ARC-PICK-072 SYS-CYCLE-042 SYS-CYCLE-043 SYS-METHOD-011 SYS-METHOD-012 ARC-METHOD-010 SYS-QUESTION-008')
    def test_revisit_question(self):
        self.seed(1,questions=2)
        self.doc('EXP-001','','반복 관측을 묶으면 차이가 사라짐')
        self.commit()
        self.run_lab("""
n=ctx['recent']['total']
if n==0:
    call('agent','strategy','--text','먼저 두 집단이 독립적인지 확인한다')
    assign('revisit','Q-001','집단별 평균이 달라지는가?','독립성 가정이 아직 검토되지 않음')
    call('agent','strategy','--text','두 집단을 비교하면서 중복도 확인한다')
    assign('revisit','Q-002','중복을 어떻게 찾는가?','ID를 대조해 중복 원인을 구분')
elif n==2 and any(row['reviewed'] and row['task']=='T-1' for row in ctx['updates']['items']):
    result=next(row for row in ctx['updates']['items'] if row['reviewed'] and row['task']=='T-1')
    assert result['commit']==ctx['commit'] and '차이가 사라짐' in result['summary']
    assert result['next']=='Q-1-1에서 장비별로 구별' and not result.get('paper')
    clue=next(row for row in call('agent','updates')['items'] if row['event']=='observation' and row['task']=='T-2')
    assert not clue['reviewed'] and clue['source']=='EXP-001@1'
    reason='Q-001에서 평균 차이를 예상했지만 '+result['summary']+' · Q-002의 '+clue['summary']+'도 원본에서 확인한다'
    call('agent','strategy','--text',reason)
    assign('revisit','Q-1-1','중복 발생 조건을 독립적으로 확인할 수 있는가?',reason)
else: defer()
""",worker=(ROOT/'tests/study.py').read_text()+"""
if task['id']=='T-2':
    observe('중복 의심','EXP-001@1')
    wait_for_input('추가 표본 확인')
elif task['id']=='T-1' and author:
    def lookup():
        return [u for u in call('agent','updates')['items'] if u['event']=='observation']
    while not lookup():time.sleep(.05)
    assert lookup()[0]['task']=='T-2' and not lookup()[0]['reviewed']
    assert '차이가 사라짐' in call('show','EXP-001@1')['text']
    observe('독립성 전제부터 조사함','EXP-001@1')
    add_doc('Q-1-1','관측이 언제 중복되는가?','x-rf-open: 장비별 대조 필요\\nx-rf-uses: [{ref: "EXP-001@1", role: 전제}]\\n',
        '[평균 차이](Q-001.md)로는 집단 효과와 중복을 구별할 수 없다. [관측](../experiments/EXP-001/experiment.md)을 구분할 조건을 묻는다.')
    assert lookup()[0]['source']=='EXP-001@1'
    offer(draft(discovery=prior_work(),observation='중복을 제거하니 차이가 사라짐',counter='독립성 가정 위반',limit='다른 장비 미확인',next='Q-1-1에서 장비별로 구별'))
elif task['id']=='T-1':
    assert not author
    approve('독립성을 가정하지 않아도 같은 평균이 나와 중복 효과를 먼저 확인해야 한다')
else:
    wait_for_input('다른 장비 자료 요청')
""")
        self.tasks(3)
        q=self.cli('show','Q-1-1')
        self.assertIn('Q-001.md',q['text'])
        self.assertIn('Q-001',q['related'])
        self.assertIn('Q-1-1',self.cli('show','Q-001')['related'])
        self.assertEqual(q['uses'][0]['ref'],'EXP-001@1')
        self.assertEqual(q['origin']['target'],'Q-001')
        t=self.task()
        self.assertEqual(t['stage'],'done')
        self.assertEqual(len(t['review_wait_ms']),1)
        review=next(e for e in t['history'] if e['event']=='report' and e['role']=='research-reviewer')
        self.assertIn('독립성을 가정하지 않아도',review['detail']['text'])
        self.assertIn('평균',t['choice']['question'])
        follow=self.task('T-3')['choice']['reason']
        self.assertIn('차이가 사라짐',follow)
        self.assertIn('중복 의심',follow)
        self.assertEqual(self.cli('show','strategy')['text'],follow)
        self.assertEqual(self.task('T-3')['choice']['strategy'],follow)
        self.assertEqual(t['choice']['strategy'],'먼저 두 집단이 독립적인지 확인한다')
        self.assertEqual(self.cli('show','H-001')['cycles'],0)

    @case("7.07", "SYS-CLI-040 ARC-PICK-074 SYS-PICK-075")
    def test_design(self):
        self.assertFalse(self.cli("show","comparison")["enabled"])
        v=self.cli("show","settings")["version"]
        self.assertEqual(self.cli("set","comparison","on","--preview")["effective"],"다음 새 배정부터")
        self.assertFalse(self.cli("show","comparison")["enabled"])
        self.cli("set","comparison","on","--if-version",v)
        self.cli("set","comparison","off","--if-version",v,fail=True)
        self.run_lab("""
if not ctx['recent']['total']:
    assert ctx['comparison']['enabled']
    call('agent','strategy','--text','먼저 센서 보정 오류를 확인한다')
    args=['agent','assign','discover-question','--question','보정할 수 있나','--reason','입력 단위 불명','--observation','단위 확인 후 정밀도 비교']
    call(*args,fail=True)
    call(*args,'--design','unblock',fail=True)
    call(*args,'--design','unblock','--resume','동일 단위로 변환되면 다시 비교')
    call('agent','strategy','--text','독립적으로 측정 범위를 검토한다')
    call(*args,'--design','parallel','--after','T-2',fail=True)
    call(*args,'--design','parallel','--after','T-1')
else:defer()
""")
        self.tasks(2)
        self.until(lambda:self.cli('list','inbox'),lambda x:{'R-1','R-2'}<={r['id'] for r in x['items']})
        self.cli('set','mode','paused')
        row=self.cli('show','comparison')
        self.assertEqual(row['current']['task'],'T-1')
        self.assertEqual(row['parallel'][0]['task'],'T-2')
        for item in ['R-2','R-1']:
            self.cli('reply',item,'--text','확인 '+item)
        feedback=self.cli('show','comparison')['feedback']
        self.assertEqual([r['id'] for r in feedback],['R-1','R-2'])
        self.assertTrue(all(r['task'] for r in feedback))
        self.cli('set','comparison','off')
        self.start()
        self.assertFalse(self.cli('show','comparison')['enabled'])
        self.assertIn('다시 비교',self.cli('show','comparison','T-1')['current']['resume'])
        self.cli('show','comparison','T-1',lab='absent',fail=True)

    @case("7.07a", "SYS-PICK-076 SYS-CLI-003 SYS-HAI-007")
    def test_assignment_mentions(self):
        self.cli("set","comparison","on")
        self.run_lab("""
if ctx['recent']['total']:
    defer()
else:
    for i,reason in enumerate(['계획 중인 T-2', '독립 측정', 'T-2에서 나온 오차와 (T-2)를 대조. GPT-1 / T-1x / T-10 / T-1-2 / T-3 / T-99']):
        call('agent','strategy','--text','비교 계획')
        call('agent','assign','discover-question','--question',f'다른 표본 {i}인가','--reason',reason,'--observation','독립된 관측',
             *(['--design','parallel','--after','T-1'] if i else ['--design','unblock','--resume','표본 도착']))
""",slots=3)
        self.tasks(3)
        self.cli('set','mode','paused')
        self.assertEqual(self.task('T-1')['mentioned_by'],[])
        self.assertEqual(self.task('T-1')['mentions'],[])
        self.assertEqual(self.task('T-3')['mentions'],['T-2'])
        self.assertEqual(self.cli('show','T-2')['mentioned_by'],['T-3'])
        self.assertEqual([r['id']for r in self.cli('list','tasks','--related','T-2')['items']],['T-3'])
        self.assertEqual(self.cli('show','comparison','T-3')['current']['after'],'T-1')
        self.assertEqual(self.cli('show','comparison','T-2')['followups'],[])
        self.assertIn('배정 당시 주 과제 T-1',self.overview(page='T-3'))
        for current,peer,caption in [('T-2','T-3','이 과제를 언급한 배정'),('T-3','T-2','선택 이유에 나온 과제')]:
            page=self.overview(page=current)
            self.assertIn(caption,page)
            self.assertIn(f'&amp;id={peer}"', page)

    @case("7.08", "SYS-CLI-041 SYS-HAI-034 SYS-HAI-062 SYS-HAI-061 ARC-PICK-074 SYS-PICK-075 ARC-EXP-013 ARC-EXP-014")
    def test_design_measurement(self):
        from test_web import browser
        self.cli('set','comparison','on')
        self.run_lab("""
if ctx['recent']['total'] and ctx['comparison']['current']['stage']!='done':
    # 연구자가 제출한 직후, 검토자가 판정하기 전에도 배정 자리가 난다.
    assert 'last' not in ctx['comparison'] and 'review' not in ctx['comparison']['current']
    defer()
elif ctx['recent']['total']:
    # 현재 과제와 마지막 비교가 같으면 첫 요약에서만 중복을 뺀다.
    assert 'last' not in ctx['comparison']
    assert call('show','comparison')['last']==ctx['comparison']['current']
    assert ctx['comparison']['current']['finding']=='불리'
    assert ctx['comparison']['current']['review']=='저온의 두 표본에서만 오차가 크다. '+'측정 범위 설명. '*24+'상온은 미확인.'
    assert '센서 교체' in ctx['comparison']['current']['next']
    assert call('show','EXP-1-1','--review')['review']['text'].endswith('원문 끝')
    defer_during_work('센서 판정 범위 확인','다음 자료 도착')
else:
    call('agent','strategy','--text','측정 오차에 따라 센서를 교체한다')
    args=['agent','assign','discover-question','--question','같은 신호에서 오차가 작은가','--reason','원래 센서의 오차가 크다','--observation','오차가 크면 교체','--design','direct','--candidate','보정 센서']
    call(*args,fail=True)
    call(*args,'--baseline','원 센서')
""",(ROOT/'tests/study.py').read_text()+r"""
assert 'comparison_guide' in task
if author:
    folder=Path('research/experiments/EXP-1-1')
    folder.mkdir(parents=True)
    table=folder/'pair.csv'
    args=['agent','start','EXP-1-1','--code','센서','--input','fixture-v1','--gap','측정','--compare','신호','--control','기준','--criterion','오차 0.1']
    table.write_text('old')
    call(*args,fail=True)
    table.unlink()
    a=call(*args)
    end=['agent','finish',a['id'],'--log','run.log','--result','중단']
    call(*end,'--outcome','실행 실패','--table','pair.csv',fail=True)
    call(*end,'--outcome','실행 실패')
    a=call(*args)
    end=['agent','finish',a['id'],'--log','run2.log','--result','오차가 더 크다','--outcome','관측','--table']
    call(*end,'../pair.csv',fail=True)
    table.write_text('method,setup,quality,cost,uncertainty,check\n기준,신호1,0/2,10ms,같은 두 표본,값 재계산\n보정,신호1,2/2,25ms,같은 두 표본,보정 제거\n')
    call(*end,'pair.csv',fail=True)
    git('add',str(table));git('commit','-qm','실험 결과')
    call(*end,'pair.csv')
    (folder/'experiment.md').write_text('---\ntype: Experiment\ntitle: 센서\ndescription: 보정 오차\nx-rf-id: EXP-1-1\nx-rf-rev: 1\nx-rf-results: [A-2]\n---\nA-1 실패. A-2에서 보정 뒤 오차가 커졌다.\n')
    with (folder.parent/'index.md').open('a') as f:
        f.write('- [비교](EXP-1-1/experiment.md)\n')
    offer(draft(method='실험',next='센서 교체 후 확인',observation='오차 증가'))
else:
    call('agent','observe','--source','EXP-1-1','--alternative','센서 입력이 다르다','--test','두 행의 신호 대조','--text','둘 다 동일')
    approve(fail=True)
    approve('대조','--finding','유리','--measured','A-1','--reason','기준보다 오차가 작다',fail=True)
    approve('대조','--finding','불리','--reason','기준보다 오차가 크다',fail=True)
    assert '--reason' in task['comparison_guide']
    assert call('show','T-1','--review')['review'] is None
    approve('검산','--finding','불리','--measured','A-2',fail=True)
    approve('검산','--finding','불리','--measured','A-2','--reason',' ',fail=True)
    approve('대조 완료. '*70+'원문 끝','--finding','불리','--measured','A-2','--reason','저온의 두 표본에서만 오차가 크다. '+'측정 범위 설명. '*24+'상온은 미확인.')
""",slots=1)
        self.tasks(1)
        self.await_task(lambda t:t['stage']=='done',timeout=19)
        self.until(lambda:self.cli('status'),lambda s:not s['director_active'] and any(
            r['id']=='R-0' and r['reason']=='센서 판정 범위 확인' for r in s['inbox']))
        self.cli('set','mode','paused')
        self.start()
        c=self.cli('show','comparison')['current']
        self.assertEqual(c['finding'],'불리')
        self.assertEqual(c['measured'],['A-2'])
        self.assertEqual(c['review'],'저온의 두 표본에서만 오차가 크다. '+'측정 범위 설명. '*24+'상온은 미확인.')
        self.assertNotIn('원문 끝',str(c))
        task=self.task()
        event=next(e for e in task['history'] if e['detail'].get('decision')=='approve')
        expected=dict(task='T-1',submitted=task['submitted'],base=task['base'],commit=task['candidate'],
                      seq=event['seq'],text=event['detail']['text'])
        self.assertTrue(expected['text'].endswith('원문 끝'))
        checks=self.cli('show','T-1','--review')['review']['checks']
        self.assertEqual(len(checks),1)
        self.assertEqual([checks[0][k] for k in ('source','alternative','test','text')],
                         ['EXP-1-1','센서 입력이 다르다','두 행의 신호 대조','둘 다 동일'])
        self.assertEqual(checks[0]['source_commit'],task['candidate'])
        expected.update(checks=checks,finding=event['detail']['finding'])
        for key in ('T-1','EXP-1-1','EXP-1-1@1#A-2'):
            self.assertEqual(self.cli('show',key,'--review'),{'review':expected})
        self.assertIsNone(self.cli('show','T-1','--review','--at',task['base'])['review'])
        self.assertEqual(self.cli('show','EXP-1-1')['origin']['task'],'T-1')
        self.assertNotIn('원문 끝',str(self.cli('show','EXP-1-1','--links')))
        summary=c['attempts']
        self.assertNotIn('rows',str(summary))
        self.assertEqual(summary[1]['result'],'오차가 더 크다')
        a,b=self.cli('show','comparison','T-1')['current']['attempts']
        self.assertEqual([v['id'] for v in summary],[a['id'],b['id']])
        self.assertEqual(a['outcome'],'실행 실패')
        self.assertEqual(b['table']['rows'][1]['cost'],'25ms')
        self.assertIn('25ms',self.git('show',b['result_commit']+':'+b['table']['path']))
        browser(self,'comparison',revision=b['result_commit'])
        # 이전 판본에서는 승인에 일반적인 이유를 적을 수 있었다. 조건 요약으로 해석하지 않는다.
        import json, sqlite3
        self.stop()
        with sqlite3.connect(self.base/'state/lab.db') as db:
            doc=json.loads(db.execute("select data from lab where name='demo'").fetchone()[0])
            record=next(e['detail'] for e in doc['tasks'][0]['history'] if e['detail'].get('decision')=='approve')
            record['finding']={'label':'불리','measured':['A-2']}
            record['reason']='독립 계산 완료'
            db.execute("update lab set data=? where name='demo'", (json.dumps(doc),))
        db.close()
        self.start()
        legacy=self.cli('show','comparison')['current']
        self.assertIn('검토 원문',legacy['review'])
        self.assertNotIn(record['reason'],legacy['review'])
        self.assertEqual(self.cli('show','comparison','T-1')['current']['review'],record['text'])
        self.assertIn('원문 끝',self.overview(page='T-1'))
        expected.update(finding=record['finding'],reason=record['reason'])
        self.doc('EXP-1-1','x-rf-results: [A-2]\nx-rf-changes: [{ref: "EXP-1-1@1#A-2", kind: 무효}]\n','측정 오류',2)
        self.commit()
        row=self.cli('show','comparison')['current']
        self.assertIsNone(self.cli('show','EXP-1-1','--review')['review'])
        self.assertEqual(self.cli('show','EXP-1-1@1','--review')['review'],expected)
        self.assertEqual(self.cli('show','EXP-1-1','--review','--at',task['candidate'])['review'],expected)
        self.assertEqual(row['recheck'],['EXP-1-1'])
        self.assertNotIn('finding',row)
        self.assertNotIn('저온의 두 표본',str(row.get('review')))
        # 같은 이력에 남은 다른 실행·판본의 검산이나 다른 제출·기준의 승인은 쓰지 않는다.
        obs=next(e for e in doc['tasks'][0]['history'] if e['detail'].get('test'))
        for obj,key,value in [(obs,'run',0),(obs['detail'],'review_commit','0'*40),
                              (record,'submitted','0'*40),(record,'base','0'*40)]:
            self.stop()
            previous=obj[key]
            obj[key]=value
            with sqlite3.connect(self.base/'state/lab.db') as db:
                db.execute("update lab set data=? where name='demo'", (json.dumps(doc),))
            db.close()
            obj[key]=previous
            self.start()
            for q in ('T-1','EXP-1-1@1'):
                review=self.cli('show',q,'--review')['review']
                if obj is record:
                    self.assertIsNone(review)
                else:
                    self.assertEqual(review,dict(expected,checks=[]))

    @case("7.08a", "SYS-HAI-061 SYS-HAI-006 SYS-HAI-007 ARC-RUN-015")
    def test_design_report_pending(self):
        self.cli('set','comparison','on')
        self.run_lab("""
if not ctx['recent']['total']:
    call('agent','strategy','--text','센서 비교')
    call('agent','assign','discover-question','--question','오차가 줄었나','--reason','측정','--observation','비슷하면 유지','--design','direct','--candidate','새 센서','--baseline','기존 센서')
else:defer()
""","""
a=call('agent','start','EXP-1-1','--code','센서','--input','신호','--gap','오차','--compare','부품','--control','기존','--criterion','온도')
for state in ['running','ended']:
    call('agent','execution',a['id'],'--state',state)
wait_for_input('결과 파일 읽기 권한')
""",slots=1)
        self.until(lambda:self.cli('status'),lambda v:'합성 자료 요청' in str(v['inbox']) and not v['active'])
        self.cli('set','mode','paused')
        page=self.overview(page='T-1')
        block=page.split('class="comparison">')[1].split('</section>')[0]
        self.assertIn('실행 종료 · 결과 보고 대기',block)
        self.assertIn('판정 미확정',block)
        self.assertNotIn('판정 외',block)
        self.assertNotIn('실행 중',block)
        self.assertEqual(self.cli('show','comparison')['current']['attempts'][0]['execution'],'ended')

    @case("7.08b", "SYS-PICK-075 ARC-PICK-069 ARC-EXP-014")
    def test_parallel_review_summary(self):
        self.cli('set','comparison','on')
        self.run_lab("""
if not ctx['recent']['total']:
    for role in ('direct','parallel'):
        call('agent','strategy','--text','신호의 잡음과 온도를 따로 확인한다')
        extra=['--candidate','필터','--baseline','원본'] if role=='direct' else ['--after','T-1']
        call('agent','assign','discover-question','--question','온도 변화인가 '+role,
             '--reason','잡음 확인','--observation','독립 표본에서 다르면 분리','--design',role,*extra)
elif any(row['task']=='T-2' and row['reviewed'] for row in ctx['updates']['items']):
    row=ctx['updates']['items'][0]
    assert row['task']=='T-2' and row['summary']=='필터의 오차가 작다'
    assert row==call('agent','updates','--limit','1')['items'][0]
    assert row['comparison']==dict(phase='검토 완료',finding='비교불가',review='같은 표본이다. '*32+'온도 영향은 미확인.')
    assert '상세 검토' not in str(row)
    assert ctx['comparison']['current']['task']=='T-1' and not ctx['comparison']['parallel']
    assert call('show','comparison','T-2')['current']['review']==row['comparison']['review']
    defer_during_work('검토 범위 확인','독립 표본 도착')
else:
    assert all('comparison' not in u for u in ctx['updates']['items'])
    defer()
""","""
if task['id']=='T-1':
    wait_for_input('온도 측정 대기')
elif author:
    submit('필터의 오차가 작다')
else:
    call('agent','approve',*pair,'--checked','--text','상세 검토','--finding','비교불가',
         '--reason','같은 표본이다. '*32+'온도 영향은 미확인.')
""")
        self.tasks(2)
        self.until(lambda:self.cli('status'),lambda s:any(
            r['id']=='R-0' and r['reason']=='검토 범위 확인' for r in s['inbox']))
        self.cli('set','mode','paused')
        self.assertEqual(self.task('T-2')['stage'],'done')

    @case("7.09", "ARC-PICK-074 SYS-PICK-075 ARC-EXP-014")
    def test_unresolved(self):
        self.cli('set','comparison','on')
        self.run_lab("""
n=ctx['recent']['total']
if n and ctx['comparison']['current']['stage']!='done':
    defer()
    raise SystemExit()
if n==2:
    assert '두 차례' in ctx['comparison']['attention']
    if not ctx['leads']['total']:
        call('agent','strategy','--text','보류로 기존 비교를 바꾸려는 초안')
        defer()
        raise SystemExit()
if n<3:
    call('agent','strategy','--text','교정 장비 도착 여부를 확인한다')
    args=['agent','assign','discover-question','--question','교정 후 오차인가','--reason','새 표본 확보','--observation','단위를 확인한다']
    if n:args+=['--after',f'T-{n}']
    if n==1:
        call(*args,'--design','unblock','--resume','교정 단위',fail=True)
    if n<2:
        call(*args,'--design','unblock','--resume',['교정 단위','기준치 도착'][n])
    else:
        call(*args,'--design','direct','--baseline','상온','--candidate','저온')
else:defer()
""","""
if task['id']=='T-3':
    wait_for_input('별도 온도 측정')
elif author:
    submit('측정 전제 검토 '+task['id'])
else:
    call('agent','approve',*pair,'--checked','--finding','미확인','--text','검토 내용. '*60+'전제에 관한 판단만 승인')
""",slots=1)
        self.until(lambda:self.cli('status'),lambda x:x['tasks']==2 and not x['director_active'] and '다음 자료 도착' in str(x['inbox']) and self.task('T-2')['stage']=='done')
        self.assertEqual(self.cli('show','strategy')['task'],'T-2')
        self.cli('propose','question','--text','재개할 수 있는가')
        self.tasks(3)
        self.cli('set','mode','paused')
        v=self.cli('show','comparison')
        self.assertEqual(v['current']['after'],'T-2')
        self.assertIn('전제에 관한 판단만 승인',str(self.cli('show','comparison','T-2')['current']))
        self.assertIn('검토 원문',self.overview(page='T-2'))
        self.assertNotIn('attention',v)
        self.assertEqual(self.cli('show','comparison','T-2')['followups'][0]['task'],'T-3')
        self.assertEqual(self.cli('show','comparison','T-1')['current']['finding'],'미확인')

    @case("7.09a", "ARC-PICK-074 SYS-PICK-075 ARC-PICK-066")
    def test_blocked_comparison(self):
        self.cli("set","comparison","on")
        self.run_lab("""
n=ctx['recent']['total']
if not n or (n==1 and ctx['comparison']['current']['problem']):
    call('agent','strategy','--text','표본을 대체한다' if n else '원래 표본을 측정한다')
    call('agent','assign','discover-question','--question','다른 표본으로 가능한가','--reason','표본 부족','--observation','비슷하면 교체','--candidate','새 표본','--baseline','원 표본','--design',*(['replace','--after','T-1'] if n else ['direct']))
else:defer()
""", slots=1)
        self.tasks(2)
        self.cli('set','mode','paused')
        self.assertEqual(self.cli('show','comparison')['current']['after'],'T-1')
        self.assertTrue(self.task("T-1")["problem"])
        self.assertEqual(self.cli('show','strategy')['task'],'T-2')

    @case("7.09b", "ARC-PICK-066 SYS-CLI-040")
    def test_changed_comparison_setting(self):
        self.cli('set','comparison','on')
        self.run_lab("""
if ctx.get("comparison",{}).get("enabled"):
    call('agent','strategy','--text','동일 조건 비교')
    call('agent','assign','discover-question','--question','새 표본이 충분한가','--reason','비용','--observation','교체',fail=True)
    while call('show','settings')['comparison']:time.sleep(.03)
    error=call('agent','assign','discover-question','--question','측정할까','--reason','비용','--observation','교체','--design','direct','--candidate','A','--baseline','B',fail=True)
    assert '설정 변경' in error
else:defer()
""",slots=1)
        self.until(lambda:self.cli("list","rejected"),lambda x:x['total']==1)
        self.cli("set","comparison","off")
        data=self.until(lambda:self.cli("list","rejected"),lambda x:x['total']>=2)
        self.assertTrue(any(i['round']==1 and '설정 변경' in i['reason'] for i in data['items']))
        self.assertEqual(self.cli('status')['tasks'],0)
