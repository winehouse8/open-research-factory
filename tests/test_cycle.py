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
        self.assertEqual((t['action'],t['target']),('exploit','H-001'))
        self.assertTrue(t['choice']['reason'])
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
assert call('show','research-goal')['text']==ctx['research_goal']
observe(ctx['research_goal'],ctx['commit'])
if author:
    if task['submitted']:
        git('merge','--no-edit',task['base'])
        assert '새로운 목적 전문' in Path('research_goal.md').read_text()
    submit()
else: revise()
""")
        self.study()
        self.run_agent('write','assigned')
        with open(self.root/'research_goal.md','a') as f:
            f.write('새로운 목적 전문')
        latest=self.commit()
        self.run_agent('review','assigned')
        t=self.run_agent('fix','assigned')
        seen=[e['detail'] for e in t['history'] if e['event']=='observation']
        self.git('merge-base','--is-ancestor',latest,t['submitted'])
        self.assertEqual([x['source'] for x in seen],[first,latest,latest])
        self.assertEqual(seen[-1]['text'],(self.root/'research_goal.md').read_text())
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
call('agent','submit',first.upper(),'--text','판본 지정','--study',json.dumps(synthetic_study('판본 지정')))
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
        with open(self.root/'research_goal.md','a') as f:
            f.write('이미 반영')
        changed=self.commit()
        t=self.run_agent('review','done')
        reports=[e for e in t['history'] if e['event']=='report']
        self.assertEqual(len(reports),2)
        review=reports[1]
        self.assertEqual(review['role'],'research-reviewer')
        self.assertEqual(review['detail'],dict(base=changed,submitted=submitted,decision='approve',
                                              text='내용과 구조 확인',checked=True,reason=None))
        self.assertIn('이미 반영',(self.root/'research_goal.md').read_text())

    @case("2.06", "ARC-CYCLE-005 ARC-CYCLE-006 ARC-CYCLE-035 ARC-CYCLE-036 ARC-CYCLE-024 ARC-PICK-012 ARC-FRAME-025 SYS-CYCLE-021 SYS-CYCLE-043")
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
        # 완료 뒤 목록에서 해당 과제만 열어 첫 보완의 근거와 당시 판본을 찾는다.
        summary,=self.cli('list','tasks')['items']
        self.assertNotIn('history',summary)
        self.assertNotIn('review_timing',summary)
        self.assertEqual([x['registered'] for x in t['review_timing']],
                         [e['time'] for e in t['history'] if e['event']=='registered'])
        self.assertEqual([x['started']-x['handoff'] for x in t['review_timing']],t['review_wait_ms'])
        self.assertEqual(len(t['review_timing']),2)
        page=self.overview(page='T-1')
        self.assertEqual(page.count('인계 전 '),2)
        self.assertEqual(page.count('인계 후 '),2)
        self.assertIsNone(t['waiting_since'])
        past=self.cli('show',summary['id'],'--history')['history']
        revisions=[e['detail'] for e in past if e['detail'].get('decision')=='revise']
        self.assertEqual(revisions,[report])
        self.assertEqual([e['detail']['decision'] for e in past
                          if e['event']=='report' and e['role']=='research-reviewer'],
                         ['revise','approve'])
        self.assertEqual(self.cli('status')['tasks'],1)

    @case("2.08", "ARC-MERGE-005 ARC-MERGE-009 SYS-STORE-013")
    def test_gate(self):
        self.seed()
        source=self.doc('LIT-001','x-rf-results: [R1]\n')
        self.commit()
        self.worker((ROOT/'tests/study.py').read_text()+"""
if author:
    with open("research_goal.md","a") as f:f.write("허용되지 않은 목적 수정")
    git('add','research_goal.md')
    assert 'research_goal.md' in offer(draft(),fail=True)
    git('restore','--source='+task['base'],'--staged','--worktree','research_goal.md')
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2')+'[인용](../literature/LIT-001.md)\\n')
    git('commit','-qam','수정')
    call('agent','submit',git('rev-parse','HEAD'),'--text','허용 범위 수정','--study',json.dumps(synthetic_study('허용 범위 수정')))
else:
    call('agent','approve',*pair,'--checked','--text','승인')
""")
        self.study()
        original=self.git('rev-parse','main')
        t=self.run_agent('resubmit','assigned')
        self.assertEqual(t['role'],'research-reviewer')
        self.assertEqual(len([e for e in t['history'] if e['event']=='registered']),1)
        self.assertEqual(self.git('rev-parse','main'),original)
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
        self.prefer='discover-hypothesis'
        self.cli('set','mode','running')
        self.pulse('first')
        t=self.run_agent('author','assigned')
        self.assertEqual(t['target'],'Q-001')
        self.assertIsNone(t['focus'])
        self.run_agent('review','done')
        self.assertEqual(self.cli('show','H-001')['cycles'],0)

    @case("2.08b", "ARC-EVID-023 ARC-MERGE-005 ARC-MERGE-009 ARC-REVIEW-020 SYS-STORE-013 ARC-EXP-006")
    def test_experiment_code_scope(self):
        self.seed()
        self.doc('EXP-001')
        original=self.commit()
        self.worker((ROOT/'tests/study.py').read_text()+r"""
if author:
    for name in ('questions/code/notes.md','questions/code/notes.py','literature/results.csv',
                 'experiments/EXP-999/code/main.py','experiments/EXP-999/results.csv',
                 'experiments/EXP-001/.hidden.csv','experiments/EXP-001/run.sh'):
        p=Path('research')/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text('미허용 변경')
        assert str(p) in offer(draft(),fail=True)
        git('rm',str(p))
    d=Path('research/experiments/EXP-001')
    (d/'code').mkdir()
    submit('# 표본 수 집계',str(d/'code/train.py'))
else:
    assert '미허용 변경' not in ctx['diff']
    assert '표본 수 집계' in ctx['diff']
    call('agent','observe','--source','EXP-001','--alternative','계획이 실제 관측으로 오인될 가능성','--test','추가 코드 확인','--text','계획 주석만 있고 실행문 없음')
    approve()
""")
        self.study()
        t=self.run_agent('code','assigned')
        self.assertEqual(t['role'],'research-reviewer')
        self.assertEqual(self.git('rev-parse','main'),original)
        self.assertEqual(self.cli('show','H-001')['cycles'],0)
        self.run_agent('review','done')
        self.assertEqual(self.cli('show','H-001')['assessment_task'],'T-1')
        self.assertEqual(self.cli('show','H-001')['assessment'],'# 표본 수 집계')
        self.assertIn('표본 수 집계', self.git('show','main:research/experiments/EXP-001/code/train.py'))
        self.assertEqual(self.cli('show','H-001')['cycles'],1)

    @case("3.09b", "ARC-CYCLE-011 SYS-CYCLE-012 ARC-CYCLE-015 ARC-CYCLE-023 SYS-CYCLE-041 SYS-HAI-033 SYS-STORE-008")
    def test_only_original_target_gets_credit(self):
        self.seed()
        self.worker((ROOT/'tests/study.py').read_text()+r"""
reports=[e for e in task['history'] if e['event']=='report']
if author:
    uid=call('agent','record-id','H',1)['id']
    h=create_hyp(uid,direction='예측 '+uid)
    if reports:
        assert reports[-1]['detail']['decision']=='revise'
        with open('research/index.md','a') as f:f.write('\n독립 대조군 추가\n')
    d=prior_work() if reports else dict(scope='초기 조사', prior='기존 기록', date='2026-01-10', no_hits='찾지 못함')
    offer(draft(discovery=d,hypotheses={uid:h}))
elif len(reports)==1:
    summary=call('agent','context','--summary')['task']['discovery']
    assert summary['date']=='2026-01-10' and summary['no_hits']=='찾지 못함'
    revise()
else:
    assert '독립 대조군 추가' in ctx['diff']
    approve('수정 확인')
""")
        self.study()
        for i in (1,2):
            task=f'T-{i}'
            if i==2:
                self.prefer='discover-hypothesis'
                self.assertEqual(self.pulse('discovery')['task'], task)
            for k in range(4):
                out=self.run_agent(f'{i}-{k}','done' if k==3 else 'assigned', task)
            self.assertEqual(out['focus'],'H-001' if i==1 else None)
            records=[e['detail']['study'] for e in out['history']
                     if e['event']=='report' and e['role']=='researcher']
            self.assertEqual(len(records),2)
            for study in records:
                self.assertEqual(set(study['hypotheses']),{f'H-{i}-1'})
            self.assertEqual(self.cli('show','H-001')['cycles'],1)
            for j in range(1,i+1):
                h=self.cli('show',f'H-{j}-1')
                self.assertEqual(h['cycles'],0)
                self.assertEqual(h['origin_discovery']['implementation'],'합성 입력만 비교한다')
                self.assertNotIn('no_hits',h['origin_discovery'])
                self.assertEqual(h['origin'],dict(task=f'T-{j}',action='exploit' if j==1 else 'discover-hypothesis',target='H-001' if j==1 else 'Q-001'))
        self.assertEqual(self.cli('status')['runs'],8)
