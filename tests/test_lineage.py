"""인용 판본과 설정을 바꿔 과거와 현재의 연구 가능 여부를 대조한다."""
from lab import Lab, case
import json

class Lineage(Lab):
    stage='근거'

    def source(self,change=False):
        self.doc('LIT-001','x-rf-results: [R1, R2]\n'+
                 ('x-rf-changes: [{ref: "LIT-001@1#R1", kind: 철회}]\n' if change else ''),
                 '원인 · 원자료 누락' if change else '결과 R1과 R2',2 if change else 1)

    def record(self,uid,uses,rev=1,state='반증',body='근거 비교',questions='[Q-001]'):
        meta=''
        if uid.startswith('H-'):
            meta=f'x-rf-assessment: 표본을 바꿔도 효과가 남는지 확인해야 한다.\nx-rf-questions: {questions}\nx-rf-evidence: {state}\nx-rf-hold: false\n'
            body+='\n[질문](../questions/Q-001.md)'
        meta+='x-rf-uses: '+json.dumps([dict(ref=k,role=v,argument=1) for k,v in uses],ensure_ascii=False)+'\n'
        for ref,_ in uses:
            folder={'EXP':'experiments','H':'hypotheses','LIT':'literature'}[ref.split('-')[0]]
            rid=ref.split('@')[0]
            path=rid+'/experiment.md' if folder=='experiments' else rid+'.md'
            body+=f'\n[{ref}]({"../" if uid.startswith("EXP") else ""}../{folder}/{path})'
        self.doc(uid,meta,body,rev)

    def build(self):
        self.seed(5,questions=2)
        self.source()
        self.record('H-001',[('LIT-001@1#R1','반례')])
        self.record('H-002',[('LIT-001@1#R1','전제'),('EXP-001@1','반례')])
        self.doc('EXP-001','','독립 반례')
        self.record('H-003',[('H-001@1','전제'),('H-002@1','전제')],state='조건부 지지')
        self.record('H-004',[('LIT-001@1#R1','발상')],state='미판별')
        self.record('H-005',[('LIT-001@1#R2','전제')],state='미판별')
        self.record('Q-001',[('H-001@1','전제')])
        self.record('Q-002',[('LIT-001@1#R1','전제')])
        self.commit()
        self.assertFalse(self.cli('status')['problem'])

    def retract(self):
        self.source(True)
        self.commit()
        self.assertFalse(self.cli('status')['problem'])

    @case("4.08", "SYS-CLI-028 ARC-CLI-029 SYS-CLI-030 ARC-STORE-021 ARC-STORE-022")
    def test_preview(self):
        self.build()
        self.study()
        # 기존 성과를 삭제하거나 덮어쓰는 대신 사용 가능 여부만 전환한다.
        main=self.git('rev-parse','main')
        focus=self.task()['target']
        for doc in ('Q-001',focus,'LIT-001'):
            for op in ('edit','delete'):
                self.assertIn('set active',self.cli(op,doc,fail=True))
            p=self.cli('set','active',doc,'false','--preview')
            self.assertIn(doc,p['affected_records'])
            if doc==focus:
                self.assertIn('T-1',p['affected_tasks'])
            self.assertTrue(self.cli('show',doc)['active'])
            self.cli('set','active',doc,'false')
            self.start()
            self.assertFalse(self.cli('show',doc)['active'])
            self.assertEqual(self.git('rev-parse','main'),main)
            self.cli('set','active',doc,'true')

    @case("4.09", "ARC-STORE-022 ARC-STORE-023 SYS-STORE-024 ARC-HYP-002 ARC-HYP-003")
    def test_previous_edition(self):
        self.build()
        self.cli('set','active','LIT-001','false')
        self.record('H-001',[],2,state='미판별')
        self.record('H-002',[],2,state='미판별')
        self.commit()
        self.cli('propose','literature','--source','https://example.org/paper','--related','LIT-001')
        self.start()
        for item in ('H-003','H-001@1','LIT-001@1#R1'):
            v=self.cli('show',item)
            self.assertEqual(v['restricted_by'],'LIT-001')
            self.assertIn('비활성',v['restriction'])
            self.assertIn('text',v)
        for uid in ['H-001','H-002','H-004']:
            self.assertIsNone(self.cli('show',uid)['restricted_by'])
        self.assertNotIn(('revisit','H-003'),self.choices())
        self.cli('set','active','LIT-001','true')
        self.assertIn(('revisit','H-003'),self.choices())

    @case("4.10", "ARC-PICK-055 ARC-PICK-008 ARC-STORE-025 ARC-STORE-021 SYS-CYCLE-019 ARC-CYCLE-020")
    def test_multiple_questions(self):
        self.seed(3,2,multi=True,evidence={2:'반증'},hold=[3])
        self.study()
        self.cli('set','active','Q-001','false')
        self.assertFalse(self.task()['problem'])
        self.cli('set','active','Q-002','false')
        self.assertIn('Q-002',self.task()['problem'])
        self.assertIn('재개',self.task()['problem'])
        self.assertFalse([t for _,t in self.choices() if t and t.startswith("H-")])
        self.cli('set','active','Q-002','true')
        self.assertFalse(self.task()['problem'])
        self.assertEqual(self.task()['target'],'H-001')
        self.assertFalse([t for _,t in self.choices() if t and t.startswith("H-")])

    @case("4.11", "ARC-MERGE-013 ARC-MERGE-002 ARC-STORE-022 ARC-STORE-023 ARC-CYCLE-006")
    def test_recheck_before_merge(self):
        self.seed()
        self.source()
        self.commit()
        self.worker(r"""
if author:
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2\nx-rf-uses: [{ref: "LIT-001@1#R1", role: 전제, argument: 1}]')+'\n[근거](../literature/LIT-001.md)\n')
    git('add',str(p))
    submit()
else:
    observe('대조 완료')
    while not call('show','LIT-001')['restricted_by']:
        time.sleep(.03)
    call('agent','approve',*pair,'--checked','--text','기존 판본 승인')
""")
        self.study()
        old=self.git('rev-parse','main')
        self.run_agent('write','assigned')
        self.pulse('review')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.cli('set','active','LIT-001','false')
        end=self.await_task(lambda t:t['role']=='researcher')
        self.assertIn('제한',end['history'][-1]['detail']['reason'])
        self.assertEqual(self.git('rev-parse','main'),old)

    @case("4.04", "SYS-EVID-005 ARC-EVID-009 SYS-METHOD-004 SYS-HYP-006 ARC-STORE-007")
    def test_common_inputs(self):
        self.seed()
        self.source()
        for uid in ('EXP-001','EXP-002'):
            self.record(uid,[('LIT-001@1#R1','원자료')])
        self.record('H-001',[('EXP-001@1','전제'),('EXP-002@1','반례'),('LIT-001@1#R2','발상')],2,
                    body='반복 분석으로 독립 표본이 늘지 않아 판정 변경')
        self.commit()
        h=self.cli('show','H-001')
        self.assertEqual(h['observations'],['LIT-001@1#R1'])
        self.assertEqual([x['role'] for x in h['uses']],['전제','반례','발상'])
        self.assertIn('판정 변경',h['text'])
        self.assertIn('R2',self.cli('show',h['uses'][-1]['ref'])['text'])

    @case("4.05", "ARC-EVID-006 ARC-EVID-007 SYS-EVID-010 ARC-MERGE-010")
    def test_retraction(self):
        self.build()
        self.retract()
        self.assertIn('원자료 누락',self.cli('show','LIT-001')['text'])
        self.assertIn('결과 R1',self.cli('show','LIT-001@1#R1')['text'])
        for i in range(1,6):
            self.assertEqual(bool(self.cli('show',f'H-{i:03}')['recheck']),i<=3)
        self.assertEqual(self.cli('show','H-001')['evidence'],'반증')
        self.assertNotIn(('revisit','H-003'),self.choices())
        self.assertEqual(set(self.cli('show','LIT-001')['affected']),
                         {'H-001','H-002','H-003','Q-001','Q-002'})

    @case("4.06", "ARC-EVID-013 ARC-EVID-014 ARC-EVID-015 ARC-EVID-016 ARC-PICK-037 SYS-CYCLE-012")
    def test_target_dedup(self):
        self.build()
        self.retract()
        for _ in range(2):
            self.start()
            tasks=self.cli('list','tasks')['items']
            self.assertEqual(len(tasks),4)
            self.assertEqual({t['focus'] for t in tasks},{'H-001','H-002','H-003',None})
            self.assertTrue(all(t['action']=='verify' and 'round' not in t['choice'] for t in tasks))
            self.assertEqual([t['target'] for t in tasks if 'Q-001' in t['related']],['H-001'])
            self.assertEqual([t['target'] for t in tasks if t['focus'] is None],['Q-002'])
            self.assertEqual(self.cli('show','H-001')['cycles'],0)

    @case("4.07", "ARC-EVID-008 ARC-EVID-003 ARC-EVID-004 SYS-EVID-010 SYS-HYP-006")
    def test_changed_counterexample(self):
        self.build()
        self.retract()
        self.worker(r"""
if author:
    assert task['action']=='verify'
    uid=task['target']
    from re import sub
    p=Path(f'research/hypotheses/{uid}.md')
    keep='EXP-001' in p.read_text() and '독립 반례' in call('show','EXP-001')['text']
    evidence='반증' if keep else '미판별'
    reason='별도 실험의 반례가 남았다' if keep else '유일한 반례가 철회됐다'
    s=p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2')
    s=s.replace('x-rf-evidence: 반증','x-rf-evidence: '+evidence)
    s=sub('x-rf-uses: .*','x-rf-uses: '+('[{ref: "EXP-001@1", role: 반례, argument: 1}]' if keep else '[]'),s)
    p.write_text(s+'\nLIT-001@1#R1 철회 · '+reason)
    if 'Q-001' in task['related']:
        p=Path('research/questions/Q-001.md')
        p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2').replace('H-001@1','H-001@2')+'\n기존 답 보류')
    git('add','research')
    git('commit','-qm',reason)
    d=dict(pairs={uid:dict(importance=uid+' > H-005 | 적용 범위 유지',novelty=uid+' > H-005 | 철회가 예측의 선후를 바꾸지 않음')},
           method='재분석',reason=reason,cost='기록 대조',evidence='남은 근거 확인',counter=reason,observation=evidence,limit='한 표본',next='추가 관측')
    call('agent','submit',git('rev-parse','HEAD'),'--text',reason,'--study',json.dumps(d))
else:
    uid=task['target']
    proof=call('show',uid,'--at',task['submitted'])
    assert proof['evidence']==('반증' if uid=='H-002' else '미판별')
    assert '원자료 누락' in call('show','LIT-001')['text']
    call('agent','approve',*pair,'--text','남은 독립 근거를 원문과 대조했다','--checked','--rank-checked')
""")
        self.cli('set','mode','running')
        for i in (1,2):
            t=f'T-{i}'
            self.run_agent('write'+t,'assigned',t)
            self.assertEqual(self.cli('show',f'H-{i:03}')['evidence'],'반증')
            self.run_agent('check'+t,'done',t)
            h=self.cli('show',f'H-{i:03}')
            self.assertEqual(h['evidence'],'반증' if i==2 else '미판별')
            self.assertFalse(h['recheck'])
            self.assertEqual(h['cycles'],1)
        self.assertTrue(self.cli('show','H-003')['recheck'])
        self.assertFalse(self.cli('show','Q-001')['recheck'])
        self.assertEqual(self.cli('status')['tasks'],4)

    @case("4.05b", "ARC-EVID-006 ARC-EVID-007 ARC-MERGE-010")
    def test_withdrawn_premise_cannot_merge(self):
        self.seed()
        self.source()
        self.commit()
        self.retract()
        old=self.git('rev-parse','main')
        self.worker(r"""
if author:
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2\nx-rf-uses: [{ref: "LIT-001@1#R1", role: 전제, argument: 1}]')+'\n[근거](../literature/LIT-001.md)')
    git('add',str(p))
    submit()
else:
    call('agent','approve',*pair,'--checked','--text','철회를 놓친 판정')
""")
        self.study()
        self.run_agent('write','assigned')
        end=self.run_agent('stale','assigned')
        self.assertEqual(end['role'],'researcher')
        self.assertIn('철회',end['history'][-1]['detail']['reason'])
        self.assertEqual(self.git('rev-parse','main'),old)

    @case("4.06b","ARC-EVID-013 ARC-EVID-014 ARC-CYCLE-038 ARC-MERGE-013")
    def test_verify_waits_for_original(self):
        self.seed()
        self.source()
        self.record('H-001',[('LIT-001@1#R1','전제')],state='미판별')
        self.commit()
        self.worker("""
if author:
    submit('색인만 바뀜')
else:
    call('agent','approve',*pair,'--checked','--text','제출본 확인')
""")
        self.study()
        self.retract()
        self.assertEqual(self.task('T-2')['action'],'verify')
        self.assertEqual(self.task('T-2')['focus'],'H-001')
        self.run_agent('update','assigned')
        self.run_agent('review','done')
        self.run_agent('verify','assigned','T-2')
        old=self.git('rev-parse','main')
        t=self.run_agent('cannot-approve','assigned','T-2')
        self.assertEqual(t['role'],'researcher')
        self.assertIn('재검토',str(t['history'][-1]))
        self.start()
        self.assertEqual(self.git('rev-parse','main'),old)
        self.assertEqual(self.cli('status')['tasks'],2)
        self.assertEqual(self.cli('show','H-001')['cycles'],1)

    @case("4.11b","ARC-STORE-025 ARC-MERGE-013")
    def test_inactive_focus_cannot_merge(self):
        self.seed()
        self.worker("""
if author:submit()
else:
    observe('판정 중')
    while call('show','H-001')['active']:time.sleep(.05)
    call('agent','approve',*pair,'--checked','--text','확인')
""")
        self.study()
        old=self.git('rev-parse','main')
        self.run_agent('write','assigned')
        self.pulse('review')
        self.await_task(lambda t:t['history'][-1]['event']=='observation')
        self.cli('set','active','H-001','false')
        self.await_task(lambda t:not t['run'] and t['problem'])
        self.assertEqual(self.git('rev-parse','main'),old)
        self.assertEqual(self.cli('show','H-001')['cycles'],0)
        self.cli('set','active','H-001','true')
        self.await_task(lambda t:t['stage']=='done')

    @case("4.05c","ARC-EVID-007 SYS-EVID-010")
    def test_whole_citation_retracted_part(self):
        self.seed()
        self.doc('EXP-001','x-rf-results: [R1, R2]\n')
        self.record('H-001',[('EXP-001@1','전제')])
        self.commit()
        self.doc('EXP-001','x-rf-results: [R1, R2]\nx-rf-changes: [{ref: "EXP-001@1#R1", kind: 무효}]\n','입력 오류',2)
        self.commit()
        self.assertTrue(self.cli('show','H-001')['recheck'])
        self.assertEqual(self.task()['action'],'verify')

    @case("4.06c","ARC-CYCLE-028 ARC-CYCLE-039 ARC-RUN-016")
    def test_waiting_verification_has_no_slot(self):
        self.seed(2)
        self.source()
        self.record('H-001',[('LIT-001@1#R1','전제')],state='미판별')
        self.commit()
        self.cli('set','limits','--researchers',1)
        self.worker("""
call('agent','request','--text','판단','--reason','한도','--resume','조정 후')
call('agent','report','--text','응답 대기')
""")
        self.study()
        self.run_agent('ask','assigned')
        self.retract()
        self.assertEqual(self.task('T-2')['action'],'verify')
        self.assertEqual(self.pulse('other')['task'],'T-3')
        self.assertEqual(self.task('T-3')['target'],'H-002')

    @case('4.06d','ARC-PICK-008 ARC-RUN-004 ARC-EVID-016')
    def test_question_is_not_reserved(self):
        self.seed(0)
        self.source()
        self.record('Q-001',[('LIT-001@1#R1','전제')])
        self.commit()
        self.cli('set','limits','--researchers',1)
        self.worker("wait_for_input('PI 응답 필요')")
        self.prefer='revisit'
        self.cli('set','mode','running')
        self.assertEqual(self.pulse('first')['task'],'T-1')
        self.assertEqual(self.task()['target'],'Q-001')
        self.run_agent('ask','assigned')
        self.retract()
        self.assertEqual(self.task('T-2')['action'],'verify')
        self.assertEqual(self.pulse('verify')['task'],'T-2')
        self.assertTrue(self.task('T-1')['problem'])

    @case('4.22','SYS-CLI-031 ARC-CLI-001 ARC-REVIEW-022 ARC-EVID-008')
    def test_reported_counterexample(self):
        from lab import READ
        self.build()
        self.worker(r"""
assert task['action']=='verify' and task['focus']=='H-001' and '표본 중복' in task['condition']
if author:
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2')+'\n같은 표본이라 한 번만 센다.\n')
    git('add',p)
    git('commit','-qm','근거 확인')
    call('agent','submit','HEAD','--text','중복 확인','--study',json.dumps(synthetic_study('대조')))
else:
    assert ctx['review_checks']==['LIT-001@1#R1']
    call('agent','approve','--current','--checked','--rank-checked','--text','표 일치',fail=True)
    call('agent','observe','--source','LIT-001','--test','다른 판본','--text','전체 논문만 대조',fail=True)
    call('agent','observe','--source','LIT-001@1#R1','--test','두 논문의 표본 ID 대조','--text','같은 표본을 확인')
    call('agent','approve','--current','--checked','--rank-checked','--text','중복 집계 없음')
""")
        args=('recheck','H-001','--source','LIT-001@1#R1','--reason','표본 중복')
        self.cli(*args,token=READ,fail=True)
        self.cli(*args[:3],'LIT-001@1#R2',*args[4:],fail=True)
        self.cli(*args[:-1],'  ',fail=True)
        self.cli('recheck','H-004',*args[2:],fail=True)
        head=self.git('rev-parse','main')
        self.assertEqual(self.cli(*args)['task'],'T-1')
        self.assertEqual(self.cli(*args)['task'],'T-1')
        self.assertEqual(self.cli('status')['tasks'],1)
        self.assertNotIn('round',self.task()['choice'])
        self.assertEqual(self.git('rev-parse','main'),head)
        self.assertEqual(self.cli('status')['mode'],'paused')
        self.cli('set','mode','running')
        self.run_agent('reassess','assigned')
        self.run_agent('check','done')
        self.assertEqual(self.cli('show','H-001')['version'],2)

    @case('4.23','SYS-CLI-031 ARC-REVIEW-022')
    def test_original_and_changed_experiment(self):
        self.seed(1)
        self.doc('EXP-001','x-rf-results: [R1]\n','입력 오류')
        self.record('H-001',[('EXP-001@1#R1','반례')])
        self.commit()
        old=self.git('rev-parse','main')
        self.worker(r"""
if author:
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2').replace('@1#R1','@2#R2')+'\n새 입력을 확인했다.\n')
    x=Path('research/experiments/EXP-001/experiment.md')
    x.write_text(x.read_text().replace('x-rf-rev: 1','x-rf-rev: 2').replace('R1','R2').replace('입력 오류','수정된 입력'))
    git('add',p,x)
    git('commit','-qm','실험 입력 정정')
    call('agent','submit','HEAD','--text','수정 확인','--study',json.dumps(synthetic_study('대조')))
else:
    assert ctx['review_checks']==['EXP-001','EXP-001@1#R1']
    call('agent','observe','--source','EXP-001','--test','수정본 입력','--text','수정 확인')
    call('agent','approve','--current','--checked','--text','수정본만 대조',fail=True)
    call('agent','observe','--source','EXP-001@1#R1','--test','원래 입력','--text','오류 확인')
    call('agent','approve','--current','--checked','--text','두 판본 차이 대조')
""")
        self.assertIn('recheck',self.cli('show','H-001')['allowed'])
        self.cli('recheck','H-001','--source','EXP-001@1#R1','--reason','입력 오류')
        self.cli('set','mode','running')
        self.run_agent('reassess','assigned')
        self.run_agent('check','done')
        new,original=[e['detail'] for e in self.task()['history'] if e['event']=='observation' and 'test' in e['detail']]
        self.assertEqual(original['source_commit'],old)
        self.assertEqual(new['source_commit'],self.git('rev-parse','main'))
        self.assertEqual(original['review_commit'],new['source_commit'])

    @case('4.12','SYS-EVID-017 ARC-EVID-018 SYS-EVID-019 SYS-EVID-020 ARC-EVID-021 ARC-EVID-022 SYS-HYP-010 SYS-PICK-061')
    def test_arguments(self):
        self.seed(3)
        self.source()
        self.record('H-001',[],state='조건부 지지')
        self.record('H-003',[('H-001@1','전제'),('H-002@1','전제'),('LIT-001@1#R1','반례')],
            state='근거 상충',body='논증 1. 표본이 독립적이고 측정 기준이 같다면 평균 차이가 남는다.\n논증 2. 다른 장비에서도 차이가 나야 했으나 관측되지 않았다.')
        path=self.root/'research/hypotheses/H-003.md'
        old=path.read_text().replace('"role": "반례", "argument": 1','"role": "반례", "argument": 2')
        for invalid in [old.replace('x-rf-assessment:', 'unrelated:'),old.replace('"argument": 2','"argument": 0')]:
            path.write_text(invalid)
            self.commit()
            self.cli('show','H-003',fail=True)
        path.write_text(old)
        before=self.commit()
        self.assertFalse(self.cli('status')['problem'])
        self.record('H-001',[],state='반증',rev=2)
        after=self.commit()
        r=self.cli('show','H-003')
        self.assertEqual((r['importance'],r['novelty'],r['evidence']),(3,3,'근거 상충'))
        self.assertIn('표본',r['assessment'])
        self.assertIn('논증 2',r['text'])
        self.assertEqual(set(r['arguments']),{'1','2'})
        one,two=r['arguments']['1']
        self.assertEqual([one['ref'],one['cited_evidence'],one['current_evidence'],one['current_version']],['H-001@1','조건부 지지','반증',2])
        self.assertTrue(one['refuted'])
        self.assertFalse(two['refuted'])
        self.assertEqual(r['arguments']['2'][0]['ref'],'LIT-001@1#R1')
        self.assertEqual(r['commit'],after)
        self.assertFalse(self.cli('show','H-003','--at',before)['arguments']['1'][0]['refuted'])
        self.assertEqual(self.cli('show','H-001@1','--at',after)['evidence'],'조건부 지지')
        self.assertEqual(self.cli('show','H-001')['used_by'][0],
             dict(id='H-003',version=1,argument=1,ref='H-001@1',role='전제'))
        self.assertEqual(self.cli('status')['tasks'],0)
        self.assertIn(('exploit','H-003'),self.choices())
