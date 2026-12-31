from lab import Lab,case,ROOT


APPROVE="""
if author:
    submit()
else:
    assert task['submitted'] and '분석 결과' in ctx['diff']
    call('agent','approve',*pair,'--checked','--text','검토 완료')
"""

CORRECT="""
reports=[e['detail'] for e in task['history'] if e['event']=='report']
if author:
    if not reports:
        submit('결함 원문')
    else:
        assert len(reports)==2 and reports[1]['decision']=='revise'
        assert reports[1]['submitted']==task['submitted'] and reports[0]['text']=='결함 원문'
        assert '독립 대조군' in reports[1]['text']
        submit('분석 결과')
else:
    if len(reports)==1:
        revise()
    else:
        assert '분석 결과' in ctx['diff']
        call('agent','approve',*pair,'--checked','--text','수정 확인')
"""


class Cycle(Lab):
    stage='B'

    @case("2.01", "ARC-CYCLE-023 SYS-CYCLE-003 ARC-CYCLE-011 ARC-GOAL-003")
    def test_assignment(self):
        self.seed()
        self.worker(APPROVE)
        self.study()
        t=self.task()
        self.assertEqual((t['role'],t['stage'],t['focus'],t['run']),('researcher','assigned','H-001',None))
        self.assertTrue(t['condition'])
        self.assertEqual(t['choice']['choices'],[{'action':'exploit','target':'H-001','probability':1}])
        self.assertEqual(self.cli('status')['runs'],0)
        self.assertIsNone(self.pulse('start').get('approval'))
        self.assertTrue(self.await_task(lambda t:t['run'] is None)['submitted'])

    @case("2.02", "ARC-CYCLE-001 ARC-STORE-014 ARC-STORE-016 ARC-FRAME-006")
    def test_fresh(self):
        first=self.seed()
        self.worker("""
import builtins
assert not hasattr(builtins,'memory')
builtins.memory='이전 세션'
assert '연구 색인' in ctx['index'] and 'index.md' in ctx['instructions']['common']
assert 'T-1' in ctx['history_command']
assert call('show','intent')['text']==ctx['intent']
observe(ctx['intent'],ctx['commit'])
if author: submit()
else: revise()
""")
        self.study()
        self.run_agent('write','assigned')
        with open(self.root/'intent.md','a') as f:
            f.write('새로운 목적 전문')
        latest=self.commit()
        self.run_agent('review','assigned')
        t=self.run_agent('fix','assigned')
        seen=[e['detail'] for e in t['history'] if e['event']=='observation']
        self.assertEqual([x['source'] for x in seen],[first,latest,latest])
        self.assertEqual(seen[-1]['text'],(self.root/'intent.md').read_text())
        self.assertEqual([e['detail']['commit'] for e in t['history'] if e['event']=='started'],
                         [first,latest,latest])

    @case("2.04", "ARC-REVIEW-001 ARC-REVIEW-018 ARC-REVIEW-012 ARC-REVIEW-015 ARC-STORE-020")
    def test_exact_commit(self):
        self.seed()
        self.worker("""
p=Path('research/index.md')
p.write_text(p.read_text()+'등록 원문')
git('commit','-qam','original')
first=git('rev-parse','HEAD')
p.write_text(p.read_text()+'다른 커밋')
git('commit','-qam','not submitted')
p.write_text('미제출 원문')
call('agent','submit',first,'--text','판본 지정','--study',json.dumps(synthetic_study('판본 지정')))
""")
        self.study()
        self.cli('set','mode','paused')
        self.cli('set','mode','running')
        t=self.run_agent('submit','assigned')
        self.assertEqual(t['role'],'research-reviewer')
        sha=self.git('rev-parse','refs/orf/T-1/latest')
        self.assertEqual(t['submitted'],sha)
        text=self.git('show',sha+':research/index.md')
        self.assertIn('등록 원문',text)
        self.assertNotIn('다른 커밋',text)
        self.assertNotIn('미제출',text)
        self.assertEqual([e['event'] for e in t['history']].count('handoff'),1)
        self.git('update-ref','refs/orf/T-1/latest','main')
        self.pulse('next')
        self.assertIn('불일치',self.task()['problem'])
        self.assertIsNone(self.task()['run'])
        self.git('update-ref','refs/orf/T-1/latest',sha)
        self.worker("revise()")
        self.assertEqual(self.run_agent('next2','assigned')['role'],'researcher')

    @case("2.05", "ARC-REVIEW-013 ARC-REVIEW-009 SYS-REVIEW-007")
    def test_review(self):
        self.seed()
        self.worker("""
if author:
    submit('실제 변경')
else:
    assert '실제 변경' in ctx['diff'] and '이미 반영' not in ctx['diff']
    call('agent','approve',*pair,'--text','규칙 누락',fail=True)
    call('agent','approve',task['base'],task['base'],'--checked','--text','잘못된 판본',fail=True)
    observe('검사 확인',task['base'])
    call('agent','approve',*pair,'--checked','--text','내용과 구조 확인')
""")
        self.study()
        submitted=self.run_agent('write','assigned')['submitted']
        with open(self.root/'intent.md','a') as f:
            f.write('이미 반영')
        changed=self.commit()
        t=self.run_agent('review','done')
        reports=[e for e in t['history'] if e['event']=='report']
        self.assertEqual(len(reports),2)
        review=reports[1]
        self.assertEqual(review['role'],'research-reviewer')
        self.assertEqual(review['detail'],dict(base=changed,submitted=submitted,decision='approve',rank_checked=False,
                                              text='내용과 구조 확인',checked=True,reason=None))
        self.assertIn('이미 반영',(self.root/'intent.md').read_text())

    @case("2.06", "ARC-CYCLE-005 ARC-CYCLE-006 ARC-CYCLE-035 ARC-CYCLE-036 ARC-CYCLE-024 ARC-PICK-012")
    def test_return(self):
        self.seed()
        self.worker(CORRECT)
        self.study()
        before=self.task()
        a=self.run_agent('one','assigned')
        b=self.run_agent('two','assigned')
        c=self.run_agent('three','assigned')
        t=self.run_agent('four','done')
        self.assertEqual(before['choice'],t['choice'])
        self.assertNotEqual(a['submitted'],c['submitted'])
        report=[e['detail'] for e in b['history'] if e['event']=='report'][-1]
        self.assertEqual((report['base'],report['submitted']),(a['base'],a['submitted']))
        self.assertEqual((report['reason'],report['text']),('동일 표본 중복','독립 대조군을 추가하세요'))
        self.assertEqual([e['role'] for e in t['history'] if e['event']=='started'],
                         ['researcher','research-reviewer']*2)
        self.assertEqual(self.cli('status')['tasks'],1)

    @case("2.08", "ARC-MERGE-005 ARC-MERGE-009 SYS-STORE-013")
    def test_gate(self):
        self.seed()
        source=self.doc('LIT-001','x-rf-results: [R1]\n')
        self.commit()
        self.worker("""
if author:
    submit("허용되지 않은 목적 수정","intent.md")
else:
    call('agent','approve',*pair,'--checked','--text','승인')
""")
        self.study()
        original=self.git('rev-parse','main')
        self.run_agent('write','assigned')
        rejected=self.run_agent('review','assigned')
        self.assertEqual(rejected['role'],'researcher')
        self.assertIn('범위',str(rejected['history'][-1]))
        self.assertEqual(self.git('rev-parse','main'),original)
        # 해당 인용과 문헌 제거가 각각 유효하지만 함께 반영하면 링크가 깨진다.
        self.worker("""
if author:
    git('restore','--source='+task['base'],'--staged','--worktree','intent.md')
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2')+'[인용](../literature/LIT-001.md)\\n')
    git('commit','-qam','수정')
    call('agent','submit',git('rev-parse','HEAD'),'--text','허용 범위 수정','--study',json.dumps(synthetic_study('허용 범위 수정')))
else:
    call('agent','approve',*pair,'--checked','--text','승인')
""")
        t=self.run_agent('resubmit','assigned')
        self.assertEqual(t['role'],'research-reviewer')
        self.assertEqual(self.cli('show','H-001')['version'],1)
        source.unlink()
        (source.parent/'index.md').write_text('# 문헌\n')
        base=self.commit()
        self.assertFalse(self.cli('status')['problem'])
        result=self.run_agent('bad-link','assigned')
        self.assertEqual(result['role'],'researcher')
        self.assertIn('LIT-001.md',str(result['history'][-1]))
        self.assertEqual(self.git('rev-parse','main'),base)

    @case("3.09", "ARC-CYCLE-011 SYS-CYCLE-012 ARC-CYCLE-015 ARC-CYCLE-023")
    def test_no_direct_hypothesis(self):
        self.seed()
        self.worker(APPROVE)
        self.weights(0,0,100,0)
        self.cli('set','mode','running')
        self.pulse('first')
        t=self.run_agent('author','assigned')
        self.assertEqual(t['target'],'Q-001')
        self.assertIsNone(t['focus'])
        self.run_agent('review','done')
        self.assertEqual(self.cli('show','H-001')['cycles'],0)

    @case("2.08b", "ARC-MERGE-005 ARC-MERGE-009 SYS-STORE-013")
    def test_experiment_code_scope(self):
        self.seed()
        self.doc('EXP-001')
        original=self.commit()
        self.worker((ROOT/'tests/study.py').read_text()+"""
if author:
    paths=['research/questions/code/notes.py',
           'research/experiments/EXP-999/code/main.py',
           'research/experiments/EXP-001/code/train.py']
    prior=sum(e['event']=='registered' for e in task['history'])
    if prior:
        git('rm',paths[prior-1])
    else:
        note=Path('research/questions/code/notes.md')
        note.parent.mkdir(parents=True,exist_ok=True)
        note.write_text('# 표본 수 집계')
        assert str(note) in offer(draft(),fail=True)
        git('rm',str(note))
    p=Path(paths[prior])
    p.parent.mkdir(parents=True,exist_ok=True)
    submit('# 표본 수 집계',str(p))
else:
    call('agent','approve',*pair,'--checked','--text','구조 확인')
""")
        self.study()
        for i in range(3):
            self.run_agent(f'code-{i}','assigned')
            self.pulse(f'review-{i}')
            t=self.await_task(lambda t:t['stage']=='done' or
                                t['stage']=='assigned' and t['role']=='researcher')
            if i<2:
                self.assertEqual(t['role'],'researcher',t['history'][-1])
                self.assertNotEqual(t['stage'],'done')
                self.assertEqual(self.git('rev-parse','main'),original)
                self.assertEqual(self.cli('show','H-001')['cycles'],0)
            else:
                self.assertEqual(t['stage'],'done',t['history'][-1])
                self.assertIn('표본 수 집계', self.git('show','main:research/experiments/EXP-001/code/train.py'))
                self.assertEqual(self.cli('show','H-001')['cycles'],1)

    @case("3.09b", "ARC-CYCLE-011 SYS-CYCLE-012 ARC-CYCLE-015 ARC-CYCLE-023")
    def test_only_original_target_gets_credit(self):
        self.seed()
        self.worker((ROOT/'tests/study.py').read_text()+r"""
reports=[e for e in task['history'] if e['event']=='report']
if author:
    uid=call('agent','record-id','H',1)['id']
    h=create_hyp(uid,direction='예측 '+uid)
    ids=['H-001']+[f'H-{j}-1' for j in range(1,int(task['id'][2:])+1)]
    ranking(ids,ids)
    if reports:
        assert reports[-1]['detail']['decision']=='revise'
        with open('research/index.md','a') as f:f.write('\n독립 대조군 추가\n')
    pairs={k:f'H-001 > {uid} | 선행 관측' for k in ['importance','novelty']}
    offer(draft(hypotheses={uid:h},pairs={uid:pairs}))
elif len(reports)==1:
    revise()
else:
    assert '독립 대조군 추가' in ctx['diff']
    approve('수정 확인','--rank-checked')
""")
        self.study()
        for i in (1,2):
            task=f'T-{i}'
            if i==2:
                self.weights(0,0,100,0)
                self.assertEqual(self.pulse('discovery')['task'], task)
            for k in range(4):
                out=self.run_agent(f'{i}-{k}','done' if k==3 else 'assigned', task)
            self.assertEqual(out['focus'],'H-001' if i==1 else None)
            self.assertEqual(self.cli('show','H-001')['cycles'],1)
            for j in range(1,i+1):
                self.assertEqual(self.cli('show',f'H-{j}-1')['cycles'],0)
        self.assertEqual(self.cli('status')['runs'],8)
