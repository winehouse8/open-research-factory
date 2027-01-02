"""서로 다른 기준 판본에서 같은 색인에 기록을 추가하는 실제 Git 경로."""
from lab import Lab, ROOT, case

STUDY = (ROOT/'tests/study.py').read_text()


class Integration(Lab):
    stage = 'B'

    @case('2.15', 'ARC-STORE-020 ARC-STORE-017 SYS-CLI-038 ARC-REVIEW-013 ARC-MERGE-007 ARC-MERGE-009 ARC-MERGE-014 SYS-STORE-013')
    def test_distinct_entries(self):
        self.seed()
        self.worker(STUDY + r"""
if author:
    add_doc('LIT-1-1', '조건 비교', 'x-rf-results: [R1]\n', '첫 문헌')
    add_doc('LIT-1-2', '독립 대조', 'x-rf-results: [R1]\n', '둘째 문헌')
    add_doc('Q-1-1', '후속 질문', '', '어떤 조건에서 달라지는가?')
    offer(draft(discovery=prior_work()))
else:
    # 첫 검산 전에, 병합할 판본에서만 동시 변경과 새 제출본이 함께 보여야 한다.
    candidate=task['candidate']
    joined=call('show','graph','--at',candidate)
    assert joined.startswith(candidate) and 'LIT-002@1' in joined and 'LIT-1-1@1' in joined
    assert 'LIT-002@1' not in call('show','graph','--at',task['submitted'])
    assert 'LIT-1-1@1' not in call('show','graph')
    assert '첫 문헌' in call('show','LIT-1-1','--at',candidate)['text']
    assert call('show','LIT-002','--links','--at',candidate)['commit']==candidate
    assert call('show','LIT-1-1','--review','--at',candidate)['review'] is None
    assert '첫 문헌' in ctx['diff'] and '후속 질문' in ctx['diff']
    assert '- [LIT-1-1]' in ctx['diff'] and '- [Q-1-1]' in ctx['diff']
    assert '<<<<<<<' not in ctx['diff'] and '-# 문헌' not in ctx['diff']
    approve()
""")
        self.study()
        sub = self.run_agent('submit','assigned')['submitted']
        self.doc('LIT-002','x-rf-results: [R1]\n','먼저 반영한 결과')
        self.doc('Q-002')
        base = self.commit()
        t = self.run_agent('review','done')
        self.assertEqual(self.git('rev-parse','main'),t['candidate'])
        self.assertEqual(self.git('show','-s','--format=%P','main'),f'{base} {sub}')
        self.assertEqual(self.git('status','--porcelain'),'')
        self.assertEqual(len([e for e in t['history'] if e['event']=='started']),2)
        for folder, ids in [('literature',['LIT-002','LIT-1-1','LIT-1-2']),
                            ('questions',['Q-001','Q-002','Q-1-1'])]:
            index = f'research/{folder}/index.md'
            text = self.git('show','main:'+index)
            self.assertTrue(text.startswith(self.git('show',base+':'+index)))
            for name in ids:
                self.assertEqual(text.count(f'({name}.md)'),1)
                self.assertTrue(self.cli('show',name)['text'])

    @case('2.15a', 'ARC-STORE-020 ARC-REVIEW-013')
    def test_review_candidate_scope(self):
        self.seed()
        self.worker("""
if author:
    submit()
else:
    assert call('show','graph','--at',task['candidate']).startswith(task['candidate'])
    revise()
""")
        self.study()
        self.run_agent('draft','assigned')
        t=self.run_agent('return','assigned')
        previous=next(e['detail']['candidate'] for e in t['history']
                      if e['event']=='started' and e['role']=='research-reviewer')
        # 검산의 출처로 기록하지 않은 이전 후보는 반영본도 제출본도 아니다.
        self.cli('show','graph','--at',previous,fail=True)
        self.worker("previous="+repr(previous)+"""
assert '판본 없음' in call('show','graph','--at',previous,fail=True)
if author:
    submit('수정한 제출본')
else:
    assert task['candidate']!=previous
    assert call('show','graph','--at',task['candidate']).startswith(task['candidate'])
    call('agent','approve',*pair,'--checked','--text','수정한 후보 확인')
""")
        self.run_agent('fix','assigned')
        self.run_agent('recheck','done')

    @case('2.16', 'ARC-MERGE-008 ARC-REVIEW-021 ARC-REVIEW-019 ARC-CYCLE-006')
    def test_real_conflict_and_stale_resubmit(self):
        self.seed()
        index = 'research/questions/index.md'
        self.worker(STUDY + r"""
if author:
    p=Path('research/questions/index.md')
    if not task['submitted']:
        p.write_text(p.read_text().replace('관측 Q-001','내 설명'))
        offer(draft())
    else:
        assert str(p) in task['history'][-2]['detail']['reason']
        # 기준 파일만 복사해서 새 커밋을 만든 경우에도 같은 충돌을 반복하면 안 된다.
        p.write_text(git('show',task['base']+':'+str(p))+' 보완\n')
        error=offer(draft(),fail=True)
        assert task['base'] in error and 'merge' in error
        git('reset','--hard',task['base'])
        p.write_text(p.read_text().replace('다른 설명','두 결과를 대조한 설명'))
        offer(draft())
else:
    assert '두 결과를 대조한 설명' in ctx['diff']
    approve()
""")
        self.study()
        first = self.run_agent('first-sub','assigned')['submitted']
        p=self.root/index
        p.write_text(p.read_text().replace('관측 Q-001','다른 설명'))
        current=self.commit()
        self.pulse('both-edited')
        t=self.await_task(lambda t:t['role']=='researcher')
        self.assertIn(index, t['history'][-1]['detail']['reason'])
        self.assertEqual(self.git('rev-parse','main'),current)
        self.run_agent('repair','assigned')
        t=self.run_agent('read-again','done')
        self.assertEqual(len([e for e in t['history'] if e['event']=='registered']),2)
        self.assertIn('내 설명',self.git('show',first+':'+index))
        self.assertIn('두 결과를 대조한 설명',self.git('show','main:'+index))

    @case('2.17', 'SYS-EXP-001 SYS-EXP-012 ARC-EXP-006 ARC-REVIEW-013 ARC-MERGE-009')
    def test_result_csv(self):
        self.seed()
        self.worker(STUDY + r"""
if author:
    a=call('agent','start','EXP-1-1','--gap','계측값','--compare','반복 비교','--control','무처리',
           '--criterion','증가','--code',task['base'],'--input','합성')
    d=Path('research/experiments/EXP-1-1')
    d.mkdir()
    csv=d/'results.csv'
    csv.write_bytes(b'seed,value\r\n1,0.75\r\n')
    pairs=d/'pairs.csv'
    pairs.write_bytes(b'seed,"held,out",correction,other,c1,c2\r\n1,0.75,0.75,0.75,5,5\r\n2,"0.1",0.1,0.1,5,5\r\n3,0.25,0.25,0.75,5,5\r\n')
    git('add',str(csv),str(pairs))
    git('commit','-qm','관측값 저장')
    result=call('agent','finish',a['id'],'--outcome','관측','--log',str(csv),'--result','0.75')
    assert result['equal_columns']==[dict(file='pairs.csv',columns=['held,out','correction'])]
    with (d.parent/'index.md').open('a') as index:
        index.write('- [EXP-1-1](EXP-1-1/experiment.md) — 반복 관측\n')
    (d/'experiment.md').write_text('---\ntype: Experiment\nx-rf-id: EXP-1-1\nx-rf-rev: 1\ntitle: 관측\ndescription: 단일 관측\nx-rf-results: [A-1]\n---\n[원자료](results.csv)\n')
    offer(draft())
else:
    assert ctx['review_attempts'][0]['equal_columns']==[dict(file='pairs.csv',columns=['held,out','correction'])]
    assert 'results.csv' in ctx['diff'] and '+1,0.75' in ctx['diff']
    call('agent','observe','--source','EXP-1-1','--alternative','반복 관측이 독립 표본으로 집계됨','--test','원자료 행과 분모를 대조','--text','반복 표본은 하나뿐이다')
    approve()
""")
        self.study()
        t=self.run_agent('record','assigned')
        self.assertEqual(t['role'],'research-reviewer')
        self.assertEqual(self.cli('list','experiments')['total'],0)
        a=self.cli('list','attempts')['items'][0]
        self.assertEqual(a['resource'],None)
        self.run_agent('judge','done')
        self.assertEqual((self.root/a['log']).read_bytes(),b'seed,value\r\n1,0.75\r\n')
        self.assertIn('results.csv',self.cli('show','EXP-1-1')['text'])
        self.assertEqual(self.cli('list','experiments')['total'],1)

    @case('2.18','ARC-MERGE-014 ARC-REVIEW-013 ARC-MERGE-009')
    def test_existing_index_order_and_identical_entry(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n')
        self.doc('LIT-002','x-rf-results: [R1]\n')
        self.commit()
        self.worker(STUDY + r"""
if author:
    add_doc('LIT-1-1','별도 결과','x-rf-results: [R1]\n','공통 문헌')
    add_doc('LIT-1-2','추가 결과','x-rf-results: [R1]\n','새 문헌')
    p=Path('research/literature/index.md')
    rows=p.read_text().splitlines()
    rows.insert(2,rows.pop())  # 새 항목을 중간에 삽입
    p.write_text('\n'.join(rows)+'\n')
    offer(draft())
else:
    assert '새 문헌' in ctx['diff'] and '+- [LIT-1-1]' not in ctx['diff']
    approve()
""")
        self.study()
        sub = self.run_agent('write','assigned')['submitted']
        index = 'research/literature/index.md'
        path = self.root/index
        # 기존 두 항목을 재정렬하고 한 건만 동일하게 먼저 반영한다.
        title,first,second = path.read_text().splitlines()
        extra = self.git('show',sub+':'+index).splitlines()[-1]
        self.git('restore','--source='+sub,'--','research/literature/LIT-1-1.md')
        path.write_text('\n'.join([title,second,first,extra,'']))
        before = path.read_text()
        self.commit()
        self.run_agent('merge','done')
        self.assertEqual(path.read_text(),before+'- [LIT-1-2](LIT-1-2.md) — 추가 결과\n')

    @case('2.19','ARC-MERGE-008 ARC-MERGE-002')
    def test_conflicting_assessments_return_to_researcher(self):
        self.seed(3)
        self.worker(STUDY + r"""
assert author
add_doc('LIT-1-1','뒤늦은 결과','x-rf-results: [R1]\n','새 결과')
p=Path('research/hypotheses/H-001.md')
p.write_text(p.read_text().replace('rev: 1','rev: 2').replace('표본을 바꿔도','시기를 바꿔도'))
offer(draft())
""")
        self.study()
        self.run_agent('write','assigned')
        self.doc('LIT-002','x-rf-results: [R1]\n')
        p=self.root/'research/hypotheses/H-001.md'
        p.write_text(p.read_text().replace('rev: 1','rev: 2').replace('표본을 바꿔도','환경을 바꿔도'))
        first=self.commit()
        self.pulse('conflicting-assessments')
        t = self.await_task(lambda t:t['role']=='researcher')
        self.assertIn('research/hypotheses/H-001.md',t['history'][-1]['detail']['reason'])
        self.assertIsNone(t['candidate'])
        self.assertEqual(first,self.git('rev-parse','main'))
        self.assertFalse((self.root/'research/literature/LIT-1-1.md').exists())

    def submit_after_main_moves(self, script, change, restart=False):
        # 미리 보기와 실제 제출 사이에 다른 연구 결과를 main에 반영한다.
        self.worker(STUDY + r"""
def concurrent_commit(study):
    git('add','research')
    git('commit','-qm','연구자 변경')
    args=['agent','submit','HEAD','--text','연구 보고','--study',json.dumps(study)]
    assert call(*args,'--preview')['preview']
    observe('제출 준비')
    marker=Path('new-main')
    until=time.monotonic()+8
    while not marker.exists() and time.monotonic()<until:
        time.sleep(.02)
    return args,marker.read_text()
""" + script, **({'ORF_FAULT':'before_register'} if restart else {}))
        self.study()
        self.pulse('author')
        t=self.await_task(lambda t:t['history'][-1]['event']=='observation')
        head=change()
        work=self.base/'state/copies/demo/T-1'
        marker=work/'new-main'
        marker.with_suffix('.tmp').write_text(head)
        marker.with_suffix('.tmp').rename(marker)
        if restart:
            self.assertEqual(self.server.wait(timeout=8),86)
            self.start(ORF_WORKER=str(self.base/'actor'))
        submitted=self.await_task(lambda t:t['run'] is None)
        self.assertEqual(submitted['role'],'research-reviewer',(self.base/'server.log').read_text()[-650:])
        self.assertEqual(self.git('rev-parse','main'),head)
        done=self.run_agent('review','done')
        starts=[e for e in done['history'] if e['event']=='started']
        self.assertEqual([e['role'] for e in starts],['researcher','research-reviewer'])
        self.assertEqual(starts[0]['run'],t['run'])
        registered=[e['detail']['records'] for e in done['history'] if e['event']=='registered']
        self.assertEqual(len(registered),1)
        self.assertNotIn('LIT-2-1',registered[0])
        self.assertNotIn('LIT-2-1',done['related'])
        return registered[0]

    @case('2.19b','ARC-REVIEW-017 ARC-REVIEW-024 ARC-REVIEW-021 ARC-REVIEW-020 ARC-FRAME-023')
    def test_submit_conflict_same_run(self):
        self.seed(3)
        def concurrent():
            self.doc('LIT-2-1','x-rf-results: [R1]\n','다른 과제의 새 문헌')
            p=self.root/'research/hypotheses/H-001.md'
            p.write_text(p.read_text().replace('rev: 1','rev: 2').replace('표본을 바꿔도','환경을 바꿔도'))
            return self.commit()
        self.submit_after_main_moves(r"""
if author:
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('rev: 1','rev: 2').replace('표본을 바꿔도','시기를 바꿔도'))
    args,main=concurrent_commit(draft())
    before=git('show-ref')
    for option in (['--preview'],[]):
        error=call(*args,*option,fail=True)
        assert 'research/hypotheses/H-001.md' in error and 'git merge --no-edit '+main in error,error
        assert before==git('show-ref') and git('diff','HEAD')==''
        current=call('agent','context')['task']
        assert current['run']==task['run'] and not current['submitted']
        assert not any(e['event']=='report' for e in current['history'])
    assert '같은 실행' in ctx['instructions']['common'] and '통합 충돌' in ctx['instructions']['common']
    assert sp.run(['git','merge','--no-edit',main]).returncode==1
    assert git('diff','--name-only','--diff-filter=U')=='research/hypotheses/H-001.md'
    p.write_text(git('show',main+':'+str(p)).replace('rev: 2','rev: 3').replace('환경을 바꿔도','환경과 시기를 바꿔도')+'\n')
    offer(draft())
else:
    assert '다른 과제의 새 문헌' not in ctx['diff']
    assert 'research/hypotheses/H-001.md' in ctx['diff']
    approve('환경과 시기를 모두 확인했다')
""",concurrent,restart=True)
        self.assertIn('다른 과제의 새 문헌',self.cli('show','LIT-2-1')['text'])
        self.assertIn('환경과 시기',self.cli('show','H-001')['assessment'])

    @case('2.19c','ARC-REVIEW-024 ARC-MERGE-014 ARC-FRAME-023')
    def test_submit_with_independent_index_entry(self):
        self.seed()
        def concurrent():
            self.doc('LIT-2-1','x-rf-results: [R1]\n','먼저 병합')
            return self.commit()
        docs=self.submit_after_main_moves(r"""
if author:
    add_doc('LIT-1-1','다른 항목','x-rf-results: [R1]\n','새 문헌')
    args,main=concurrent_commit(draft())
    assert call(*args,'--preview')['preview']
    call(*args)
else:
    assert '먼저 병합' not in ctx['diff'] and '새 문헌' in ctx['diff']
    approve()
""",concurrent)
        self.assertEqual(docs,['LIT-1-1'])
        index=self.git('show','main:research/literature/index.md')
        for uid in ('LIT-1-1','LIT-2-1'):
            self.assertEqual(index.count(f'({uid}.md)'),1)

    def concurrent_links(self, different, alternate_path=False):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n')
        self.doc('LIT-002','x-rf-results: [R1]\n')
        self.commit()
        self.worker(STUDY + r"""
if author:
    add_doc('LIT-1-1','제출 설명','x-rf-results: [R1]\n','공통 문헌')
    add_doc('LIT-1-2','추가 결과','x-rf-results: [R1]\n','새 문헌')
    offer(draft())
else:
    approve()
""")
        self.study()
        sub = self.run_agent('write','assigned')['submitted']
        index = 'research/literature/index.md'
        p = self.root/index
        rows = p.read_text().splitlines()
        link = self.git('show',sub+':'+index).splitlines()[-2]
        self.git('restore','--source='+sub,'--','research/literature/LIT-1-1.md')
        if alternate_path:link=link.replace('(LIT-1-1.md)','(./LIT-1-1.md)')
        rows.insert(1,link.replace('제출 설명','선행 설명') if different else link)
        p.write_text('\n'.join(rows)+'\n')
        base = self.commit()
        # Git은 두 줄이 떨어져 있어 충돌 없이 같은 문서를 두 번 넣는다.
        tree = self.git('merge-tree','--write-tree',base,sub)
        self.assertEqual(self.git('show',tree+':'+index).count('LIT-1-1.md)'),2)
        self.pulse('clean')
        t = self.await_task(lambda t:t['stage']=='done' or t['role']=='researcher')
        if different:
            self.assertEqual(t['role'],'researcher')
            self.assertIn(index,t['history'][-1]['detail']['reason'])
            self.assertEqual(self.git('rev-parse','main'),base)
        else:
            self.assertEqual(t['stage'],'done')
            self.assertEqual(p.read_text().count('(LIT-1-1.md)'),1)
            self.assertIn('추가 결과',p.read_text())

    @case('2.18b','ARC-MERGE-014 ARC-REVIEW-013')
    def test_clean_merge_same_link(self):
        self.concurrent_links(False)

    @case('2.18c','ARC-MERGE-008 ARC-MERGE-014')
    def test_clean_merge_different_description(self):
        self.concurrent_links(True)

    @case('2.18e','ARC-MERGE-008 ARC-MERGE-014')
    def test_clean_merge_same_file_different_paths(self):
        self.concurrent_links(True, alternate_path=True)

    @case('2.18d','ARC-REVIEW-020 ARC-REVIEW-024 ARC-FRAME-023 ARC-MERGE-014')
    def test_duplicate_inside_submission(self):
        self.seed()
        self.doc('EXP-001','','처음 대조한 결과')
        self.commit()
        self.worker(STUDY + r"""
if author:
    p=Path('research/experiments/index.md')
    original=p.read_text()
    link='EXP-001/experiment.md'
    first=next(i for i,s in enumerate(original.splitlines(),1) if link in s)
    last=len(original.splitlines())+2
    for url in (link,'./'+link):
        p.write_text(original+f'\n- [EXP-001]({url}) — 다른 설명\n')
        git('add',str(p))
        git('commit','-qm','Git 충돌 없이 같은 항목이 두 번 들어갔다')
        ref=git('rev-parse','HEAD')
        for option in (['--preview'],[]):
            err=call('agent','submit','HEAD','--text','정리','--study',json.dumps(draft()),*option,fail=True)
            assert str(p) in err and link in err and '중복' in err and 'git merge' not in err,err
            assert f'{first}행' in err and f'{last}행' in err,err
            assert git('rev-parse','HEAD')==ref and git('diff','HEAD')==''
            assert not call('agent','context')['task']['submitted']
    p.write_text(original)
    add_doc('LIT-1-1','독립 결과','x-rf-results: [R1]\n','확인한 관측')
    offer(draft())
else:
    assert '다른 설명' not in ctx['diff'] and '독립 결과' in ctx['diff']
    approve()
""")
        self.study()
        self.run_agent('correct','assigned')
        t=self.run_agent('review','done')
        self.assertEqual([e['event'] for e in t['history']].count('started'),2)
        self.assertEqual([e['event'] for e in t['history']].count('registered'),1)

    @case('2.17d','SYS-CYCLE-042 SYS-CYCLE-045 ARC-PICK-069 SYS-METHOD-003 ARC-REVIEW-023 ARC-EXP-003 SYS-EXP-001 ARC-EXP-006 ARC-EXP-007 ARC-REVIEW-022 ARC-REVIEW-026 ARC-EXP-002')
    def test_changed_output_requires_distinct_attempt(self):
        self.seed()
        self.worker(STUDY + r"""
import sys
guide=ctx['instructions']['common']
for cue in ('기억과 재학습','새 시도 ID','재분석'):
    assert cue in guide,cue
if author:
    assert '다른 실행 환경' in guide
    d=Path('research/experiments/EXP-1-1')
    code=d/'code/run.py'
    table=d/'results.csv'
    doc=d/'experiment.md'
    first=not task['submitted']
    n=1 if first else 2
    if sum(e['event']=='registered' for e in task['history'])==2:
        doc.write_text(doc.read_text().replace('A-2','A-99'))
        assert 'A-2' in offer(draft(),fail=True)
        doc.write_text(doc.read_text().replace('A-99','A-2'))
        table.write_text('value\n2.0\n')
        assert '재분석' in offer(draft(reanalysis={'EXP-1-1':' '}),fail=True)
        offer(draft(reanalysis={'EXP-1-1':'A-2의 정수를 소수로 표시'}))
        sys.exit(0)
    if first:
        code.parent.mkdir(parents=True)
        with (d.parent/'index.md').open('a') as f:
            f.write('- [실험](EXP-1-1/experiment.md)\n')
    code.write_text('print(%d)\n'%n)
    args=['agent','start','EXP-1-1','--code','run.py','--input','자료 v2 · 공식 test split']
    if first:
        args+=['--gap','LIT-1 표 3 · 표본이 바뀌어도 효과가 남는가','--compare','반복','--control','공개 baseline','--criterion','정확도']
    assert 'commit' in call(*args,fail=True)
    git('add',str(code))
    git('commit','-qm','실행 코드')
    if not first:
        table.write_text('value\n2\n')
        assert 'agent start' in offer(draft(),fail=True)
    a=call(*args)
    assert a['code_commit']==git('rev-parse','HEAD')
    table.write_text('value\n%d\n'%n)
    git('add',str(table))
    if git('status','--porcelain'):
        git('commit','-qm','관측값 저장')
    call('agent','finish',a['id'],'--outcome','관측','--log',str(table),'--result',str(n))
    if first:
        doc.write_text('---\ntype: Experiment\nx-rf-id: EXP-1-1\nx-rf-rev: 1\ntitle: 관측\ndescription: 비교\nx-rf-results: [A-1]\n---\n[관측](results.csv)\n')
    else:
        assert a['id']=='A-2' and 'A-2' in offer(draft(),fail=True)
        doc.write_text(doc.read_text().replace('A-1','A-2'))
        table.write_text('value\n999\n')
        assert '재분석' in offer(draft(),fail=True)
        table.write_text('value\n2\n')
    if first:
        code.write_text('print(999)\n')
        git('add',str(code))
        git('commit','-qm','관측 이후 같은 경로에서 코드 수정')
    offer(draft())
elif sum(e['event']=='registered' for e in task['history'])<3:
    if sum(e['event']=='registered' for e in task['history'])==1:
        measured=call('agent','context','--summary')['review_attempts'][0]
        assert measured['id']=='A-1' and measured['experiment']=='EXP-1-1'
        assert measured['gap']=='LIT-1 표 3 · 표본이 바뀌어도 효과가 남는가'
        attempt=next(row for row in call('list','attempts','--related','T-1')['items'] if row['id']==measured['id'])
        assert attempt['input']=='자료 v2 · 공식 test split'
        assert attempt['submission'] and attempt['task_merge'] is None
        assert attempt['listed_in_main'] is False
        event=next(u for u in call('list','updates')['items'] if u['event']=='finished')
        assert event['attempt']=='A-1' and event['task']=='T-1' and not event['reviewed']
        assert attempt['plan']['control']=='공개 baseline' and attempt['plan']['criterion']=='정확도'
        assert measured['changed']==['research/experiments/EXP-1-1/code/run.py']
        assert git('show',measured['code_commit']+':research/experiments/EXP-1-1/code/run.py')=='print(1)'
        assert git('show',measured['result_commit']+':research/experiments/EXP-1-1/results.csv')=='value\n1'
    revise()
else:
    call('agent','observe','--source','EXP-1-1','--alternative','이전 판본의 출력이 남았을 수 있음','--test','코드와 표 대조','--text','출력 2')
    approve()
""")
        self.study()
        for sig in ('draft','revise','amend','second-review','reformat'):
            self.run_agent(sig,'assigned')
        self.run_agent('review','done')
        self.start()
        rows=self.cli('list','attempts')['items']
        self.assertEqual([r['id'] for r in rows],['A-1','A-2'])
        merged=self.git('rev-parse','main')
        self.assertEqual([a['task_merge'] for a in rows],[merged,merged])
        self.assertEqual([a['listed_in_main'] for a in rows],[False,True])
        for i,a in enumerate(rows,1):
            folder=':research/experiments/EXP-1-1/'
            self.assertEqual(self.git('show',a['code_commit']+folder+'code/run.py'),f'print({i})')
            self.assertEqual(self.git('show',a['submission']+folder+'results.csv'),'value\n'+str(i))

    @case('2.17x','ARC-REVIEW-027 SYS-CYCLE-045')
    def test_review_shows_attempt_from_another_experiment(self):
        self.seed(2)
        self.worker(STUDY+r"""
first=task['id']=='T-1'
exp='EXP-1-1' if first else 'EXP-2-1'
if author:
    if first:
        a=call('agent','start',exp,'--gap','표본 독립성','--compare','반복','--control','기본',
               '--criterion','증가','--code',task['base'],'--input','고정 입력')
        call('agent','finish',a['id'],'--outcome','관측','--log','관측 기록','--result','반복 시 1')
    results='A-1' if first else 'R1, A-1'
    folder=Path('research/experiments')/exp
    folder.mkdir()
    with (folder.parent/'index.md').open('a') as index:
        index.write(f'- [{exp}]({exp}/experiment.md)\n')
    (folder/'experiment.md').write_text(f'---\ntype: Experiment\nx-rf-id: {exp}\nx-rf-rev: 1\ntitle: 비교\ndescription: 입력 고정\nx-rf-results: [{results}]\n---\nEXP-1-1의 A-1을 비교 기준으로 사용했다.\n')
    offer(draft())
else:
    if first:
        assert 'other_attempts' not in ctx
    else:
        assert ctx['other_attempts']==[dict(id='A-1',experiment='EXP-1-1',task='T-1',listed_in='EXP-2-1')]
    call('agent','observe','--source',exp,'--alternative','두 번 측정했을 수 있다','--test','출처와 원자료 대조','--text','기준값은 한 번 측정했다')
    approve()
""")
        self.study()
        self.run_agent('record','assigned')
        self.run_agent('review','done')
        self.assertEqual(self.pulse('second')['task'],'T-2')
        self.run_agent('compare','assigned','T-2')
        self.run_agent('review-comparison','done','T-2')
        # 비교 문서에만 남은 ID를 현재 원 실험의 결과로 표시하지 않는다.
        self.doc('EXP-1-1','x-rf-results: [R2]\n','비교 기준을 정정했다',2)
        self.commit()
        row=self.cli('list','attempts','--related','EXP-1-1')['items'][0]
        self.assertTrue(row['task_merge'])
        self.assertFalse(row['listed_in_main'])
        self.doc('EXP-1-1','x-rf-results: 123\n','읽을 수 없는 결과 목록',3)
        invalid=self.commit()
        view=self.cli('list','attempts','--related','T-1')
        self.assertEqual(view['main'],invalid)
        self.assertIsNone(view['items'][0]['listed_in_main'])
        self.assertEqual(view['items'][0]['task_merge'],row['task_merge'])

    @case('2.17e','ARC-EXP-007 ARC-EXP-003 SYS-EXP-001 SYS-EXP-012')
    def test_reanalysis_and_two_attempts_before_submission(self):
        self.seed()
        self.worker(STUDY+r"""
if author:
    d=Path('research/experiments/EXP-1-1')
    table=d/'code/values.csv'
    p=d/'experiment.md'
    if not task['submitted']:
        table.parent.mkdir(parents=True)
        with (d.parent/'index.md').open('a') as f:
            f.write('- [실험](EXP-1-1/experiment.md)\n')
        p.write_text('---\ntype: Experiment\nx-rf-id: EXP-1-1\nx-rf-rev: 1\ntitle: 관측\ndescription: 비교\nx-rf-results: [R1]\n---\n[기존 데이터](code/values.csv)\n')
        table.write_text('v\n0\n')
        offer(draft())
    else:
        table.write_text('v\n9\n')
        assert 'agent start' in offer(draft(),fail=True)
        for n in (1,2,3):
            a=call('agent','start','EXP-1-1','--gap','차이','--compare','반복','--control','기본',
                   '--criterion','증가','--code',task['base'],'--input',str(n))
            if n==1:
                call('agent','finish',a['id'],'--outcome','실행 실패','--log','log1','--result','실패')
                assert 'agent start' in offer(draft(),fail=True)
                continue
            table.write_text('v\n%d\n'%n)
            end=['agent','finish',a['id'],'--outcome','관측','--log',str(table),'--result',str(n)]
            assert 'commit' in call(*end,fail=True)
            if n==2:
                (d/'first.csv').write_text('a,b,c,d\n1,1,u,u\n2,2,v,v\n')
                git('add',str(d/'first.csv'))
            git('add',str(table))
            git('commit','-qm','측정값')
            result=call(*end)
            if n==2:
                assert [x['columns'] for x in result['equal_columns']]==[['a','b'],['c','d']]
            else:
                assert 'equal_columns' not in result
        p.write_text(p.read_text().replace('[R1]','[A-3]'))
        offer(draft())
else:
    revise()
""")
        self.study()
        for sig in ('orig','revise','retry'):
            self.run_agent(sig,'assigned')
        rows=self.cli('list','attempts')['items']
        self.assertEqual(len(rows),3)
        for i,a in enumerate(rows[1:],2):
            self.assertEqual(self.git('show',a['result_commit']+':research/experiments/EXP-1-1/code/values.csv'),'v\n'+str(i))

    @case('2.17f','ARC-EXP-007 ARC-REVIEW-024')
    def test_revision_excludes_upstream_csv(self):
        self.seed()
        p=self.doc('EXP-001','x-rf-results: [R1]\n','[자료](results.csv)')
        table=p.parent/'results.csv'
        table.write_text('x\n1\n')
        self.commit()
        self.worker(STUDY + r"""
if author:
    if task['submitted']:
        git('merge','--no-edit','refs/orf/base')
    with Path('research/index.md').open('a') as index:
        index.write('추가 검토\n')
    offer(draft())
else:
    revise()
""")
        self.study()
        self.run_agent('submit','assigned')
        self.run_agent('review','assigned')
        p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2'))
        table.write_text('x\n2\n')
        self.commit()
        t=self.run_agent('amend','assigned')
        self.assertEqual(t['role'],'research-reviewer')
        self.assertEqual(self.git('show',t['submitted']+':'+str(table.relative_to(self.root))),'x\n2')

    @case('2.17b','ARC-EXP-006 ARC-REVIEW-020 SYS-EVID-005 ARC-EVID-006')
    def test_csv_revision(self):
        self.seed()
        doc = self.doc('EXP-001','x-rf-results: [R1]\n','[관측](results.csv)')
        table = doc.parent/'results.csv'
        table.write_text('x,y\n1,2\n')
        base = self.commit()
        self.worker(STUDY + r"""
if author:
    d=Path('research/experiments/EXP-001')
    (d/'results.csv').write_text('x,y\n1,999\n')
    assert 'experiment.md' in offer(draft(),fail=True)
    p=d/'experiment.md'
    p.write_text(p.read_text()+'표본 단위 정정\n')
    assert 'x-rf-rev' in offer(draft(),fail=True)
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2'))
    table=d/'results.csv'
    valid=table.read_bytes()
    for data in (b'x,y\n1,\x00\n',b'x,y\n1,\xff\n'):
        table.write_bytes(data)
        error=offer(draft(),fail=True)
        assert str(table) in error and 'UTF-8 CSV' in error, error
    table.write_bytes(valid)
    offer(draft())
else:
    assert '표본 단위 정정' in ctx['diff'] and '+1,999' in ctx['diff']
    call('agent','observe','--source','EXP-001','--alternative','결측치 표시를 실측값으로 해석할 가능성','--test','변경 전후 열과 행 번호 비교','--text','행 1에 999가 기록됐다')
    approve()
""")
        self.study()
        self.run_agent('replace','assigned')
        self.run_agent('review','done')
        self.assertEqual(self.cli('show','EXP-001')['version'],2)
        self.assertEqual(self.git('show',base+':'+str(table.relative_to(self.root))),'x,y\n1,2')
        self.assertEqual(table.read_text(),'x,y\n1,999\n')

    @case('2.20','ARC-STORE-016 ARC-REVIEW-018 ARC-REVIEW-021 ARC-REVIEW-013 ARC-REVIEW-014 SYS-REVIEW-007 ARC-FRAME-016 ARC-CYCLE-006 ARC-MERGE-002')
    def test_review_session(self):
        self.seed()
        self.worker(STUDY + r"""
s=call('status')
assert s['account']==task['role'] and 'agent' in s['allowed'] and 'set' not in s['allowed']
if author:
    call('agent','approve','--current','--checked','--text','거절',fail=True)
    assert git('rev-parse','refs/orf/base')==task['base']
    git('merge','--no-edit','refs/orf/base')
    path=Path('research/index.md')
    path.write_text(path.read_text()+'\n검토용 변경\n')
    git('add',str(path))
    git('commit','-qm','연구 기록')
    sha=git('rev-parse','HEAD')
    args=['--text','관측','--study',json.dumps(draft())]
    assert 'HEAD' in call('agent','submit',sha[:-1]+('0' if sha[-1]!='0' else '1'),*args,fail=True)
    call('agent','submit','HEAD',*args)
else:
    assert '검토용 변경' in ctx['diff']
    assert '--current' in call('agent','approve',pair[0]+'6',pair[1],'--checked','--text','잘못된 판본',fail=True)
    call('agent','approve','--current','--text','검사 빠짐',fail=True)
    if sum(e['event']=='registered' for e in task['history'])==1:
        call('agent','revise','--current','--reason','독립 비교 필요','--text','비교 보완')
    else:
        call('agent','approve','--current','--checked','--text','보완 확인')
    call('agent','approve','--current','--checked','--text','종료한 실행',fail=True)
    print("종료 후 판정 차단 "+task['submitted'],file=__import__('sys').stderr,flush=True)
""")
        self.study()
        first=self.run_agent('prepare','assigned')['submitted']
        t=self.run_agent('revise','assigned')
        self.assertEqual(t['role'],'researcher')
        # 실제 판정 뒤에 보낸 명령까지 거부됐는지 확인하고 다음 실행을 요청한다.
        self.wait_log('종료 후 판정 차단 '+first)
        self.doc('Q-002')
        base=self.commit()
        # 이전 실행이 사본을 반환한 뒤 서버가 인계를 유지하는지 확인한다.
        import fcntl
        with (self.base/'state/demo-T-1.lock').open('r+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
        after=self.task()
        self.assertEqual((after['stage'],after['role'],after['run']),('assigned','researcher',None))
        final=self.run_agent('correct','assigned')['submitted']
        self.assertNotEqual(first,final)
        t=self.run_agent('review','done')
        self.wait_log('종료 후 판정 차단 '+final)
        verdicts=[x['detail'] for x in t['history'] if 'decision' in x['detail']]
        self.assertEqual([(d['decision'],d['submitted']) for d in verdicts],[('revise',first),('approve',final)])
        self.assertEqual(verdicts[-1]['base'],base)
        self.assertEqual(self.git('show','-s','--format=%P','main'),f'{base} {final}')

    @case('2.21','ARC-REVIEW-020 SYS-STORE-013 ARC-EXP-006 ARC-EVID-006')
    def test_invalid_artifact_owner(self):
        self.seed()
        self.worker(STUDY + r"""
if author:
    d=Path('research/experiments/EXP-1-1')
    (d/'code').mkdir(parents=True)
    (d/'code/run.py').write_text('print(1)')
    (d/'results.csv').write_text('x\n1\n')
    with (d.parent/'index.md').open('a') as f:
        f.write('\n- [실험](EXP-1-1/experiment.md)\n')
    p=d/'experiment.md'
    text='---\ntype: Experiment\ntitle: 비교\ndescription: 실험\nx-rf-id: EXP-1-1\nx-rf-rev: 1\nx-rf-results: [R1]\n---\n[표](results.csv)\n'
    for body,expected in [
        (text+'[다른 실험](EXP-001/experiment.md)\n','EXP-001/experiment.md'),
        (text.replace('rev: 1','rev: 2\nx-rf-changes: [{ref: "EXP-1-1@1#R1", kind: 정정}]'),'x-rf-changes'),
        (text.replace('rev: 1','rev: 1\nx-rf-uses: [{ref: "Q-001@1", role: 전제, argument: 1}]'),'상대 링크')]:
        p.write_text(body)
        why=offer(draft(),fail=True)
        assert str(p) in why and expected in why,why
    p.write_text(text)
    offer(draft())
else:
    call('agent','observe','--source','EXP-1-1','--alternative','실행과 무관한 결과표가 남았을 수 있음','--test','계산 코드와 저장한 표를 대조','--text','코드와 결과 모두 1')
    approve()
""")
        self.study()
        self.run_agent('correct','assigned')
        self.run_agent('review','done')
        self.assertEqual(self.cli('show','EXP-1-1')['version'],1)

    @case('2.22','ARC-REVIEW-022 ARC-REVIEW-014 SYS-REVIEW-007')
    def test_review_needs_current_observations(self):
        self.seed()
        self.worker(STUDY + r"""
if author:
    for n in (1,2):
        uid=f'EXP-1-{n}'
        d=Path('research/experiments')/uid
        d.mkdir(exist_ok=True)
        p=d/'experiment.md'
        if not p.exists():
            with (d.parent/'index.md').open('a') as f:
                f.write(f'- [{uid}]({uid}/experiment.md)\n')
        p.write_text(f'---\ntype: Experiment\nx-rf-id: {uid}\nx-rf-rev: 1\ntitle: 비교\ndescription: 조건 변경\n---\n변경 후 1\n')
        if task['submitted']:
            p.write_text(p.read_text()+'두 번째부터 1\n')
        call('agent','observe','--source',uid,'--alternative','자기 확인','--test','연구자 확인','--text','자기 승인 불가',fail=True)
    offer(draft())
else:
    assert ctx['review_checks']==['EXP-1-1','EXP-1-2']
    observe('표에 1이 있다','EXP-1-1')
    call('agent','observe','--source','EXP-1-1','--alternative','대안만','--text','설명',fail=True)
    call('agent','observe','--source','EXP-1-1','--alternative',' ','--test','입력','--text','설명',fail=True)
    assert 'EXP-1-1' in approve(fail=True)
    assert '--alternative' in call('agent','observe','--source','EXP-1-1',
                                   '--test','CSV 행 수','--text','두 행이 존재',fail=True)
    assert 'EXP-1-1' in approve(fail=True)
    call('agent','observe','--source','EXP-1-1','--alternative','첫 시점의 값이 바뀌었을 수 있음','--test','두 번째 값 대조','--text','두 번째 값 1')
    assert 'EXP-1-2' in approve(fail=True)
    if not any(x['event']=='report' and x['role']=='research-reviewer' for x in task['history']):
        revise()
    else:
        call('agent','observe','--source','EXP-1-2','--test',' ','--text','두 번째 값 1',fail=True)
        call('agent','observe','--source','EXP-1-2','--alternative','처음부터 1일 수 있음','--test','첫 값과 두 번째 값 대조','--text','두 번째부터 1')
        approve()
""")
        self.study()
        for sig in ('draft','revise','amend'):
            self.run_agent(sig,'assigned')
        t=self.run_agent('verify','done')
        proof=[e for e in t['history'] if e['detail'].get('test')]
        self.assertEqual(len(proof),3)
        self.assertEqual(proof[-1]['detail']['alternative'],'처음부터 1일 수 있음')
        original=proof[0]['detail']['source_commit']
        self.assertNotEqual(original,t['candidate'])
        self.assertNotIn('두 번째부터',self.cli('show','EXP-1-1','--at',original)['text'])
        self.assertIn('두 번째부터',self.cli('show','EXP-1-1')['text'])
        self.assertEqual(proof[-1]['detail']['source_commit'],t['candidate'])

    @case('2.23','ARC-FRAME-015 ARC-FRAME-023 ARC-REVIEW-014')
    def test_preview_and_correct(self):
        self.seed()
        self.worker(r"""
def check(*args):
    before=call('show',task['id'],'--history')
    v=call('agent',*args,'--preview')
    assert v==dict(preview=True,task=task['id'],action=args[0])
    assert call('show',task['id'],'--history')==before
check('request','--text','조건 확인','--reason','테스트','--resume','재개 조건')
if author:
    path=Path('research/index.md')
    path.write_text(path.read_text()+'\n새 관측\n')
    git('add',path)
    git('commit','-qm','관측')
    submit_args=['submit','HEAD','--text','재계산','--study']
    bad=[*submit_args,'{}']
    assert call('agent',*bad,'--preview',fail=True)==call('agent',*bad,fail=True)
    good=[*submit_args,json.dumps(synthetic_study('재계산'))]
    check(*good)
    call('agent','approve','--current','--preview','--checked','--text','불가',fail=True)
    call('agent',*good)
else:
    check('revise','--current','--reason','보완 근거','--text','확인')
    approval=['approve','--current','--text','직접 대조']
    call('agent',*approval,'--preview',fail=True)
    check(*approval,'--checked')
    call('agent',*approval,'--checked')
""")
        self.study()
        self.run_agent('draft','assigned')
        t=self.run_agent('verify','done')
        self.assertFalse(any(e['event']=='request' for e in t['history']))
        self.assertEqual([e['event'] for e in t['history']].count('report'),2)
        self.assertEqual(self.cli('status')['waiting'],0)

    @case('2.24','ARC-FRAME-029 ARC-STORE-011 ARC-STORE-026 ARC-STORE-030 ARC-CYCLE-037 SYS-HAI-023')
    def test_diff_only_on_request(self):
        import json, sqlite3
        from lab import READ
        self.seed()
        self.worker(r"""
if author:
    assert all('diff' not in e for e in task['history'])
    if task['submitted']:
        seq=next(e['seq'] for e in task['history'] if e.get('has_diff'))
        assert '수정 전' in call('show',task['id'],'--diff',seq)['diff']
    submit('수정 후' if task['submitted'] else '수정 전')
else:
    if '수정 후' in ctx['diff']:
        call('agent','approve',*pair,'--checked','--text','검토 대조')
    else:
        revise()
""")
        self.study()
        self.run_agent('draft','assigned')
        t=self.run_agent('revise','assigned')
        seq=t['history'][-2]['seq']
        self.assertNotIn('diff',t['history'][-2])
        self.assertTrue(t['history'][-2]['has_diff'])
        old=self.cli('show','T-1','--diff',seq)['diff']
        self.assertIn('+수정 전',old)
        # 기존 서버에서 작성한 DB를 같은 내용으로 구성한 뒤 두 차례 재시작한다.
        self.stop()
        con=sqlite3.connect(self.base/'state/lab.db')
        data=json.loads(con.execute("SELECT data FROM lab WHERE name='demo'").fetchone()[0])
        event=data['tasks'][0]['history'][seq-1]
        event.pop('has_diff')
        more = 'diff --git a/두번째 b/두번째\n+한글 <button>🧪&\n'
        old+='\n'+more+'Z'*11_000_000+'\ndiff --git a/세번째 b/세번째\n+마지막 끝'
        # 파일 목록 자체가 소켓 버퍼보다 커도 다른 연결의 응답을 막지 않는다.
        paths=['ablation b/fit.py','control b/fit.py']+[f'{i}/'+'z'*120 for i in range(15000)]
        old+=''.join(f'\ndiff --git a/{path} b/{path}\n+본문' for path in paths)
        event['diff']=old
        con.execute("UPDATE lab SET data=? WHERE name='demo'",(json.dumps(data),))
        con.execute("DROP TABLE review_diff")
        con.commit()
        con.close()
        self.start()
        self.start(ORF_WORKER=str(self.base/'actor'))
        self.run_agent('amend','assigned')
        current=self.run_agent('check','done')
        self.assertEqual(old,self.cli('show','T-1','--diff',seq,token=READ)['diff'])
        self.assertNotIn('수정 후',old)
        # 한 사람이 읽기를 멈춰도 다른 연결로 연구 요청이 처리된다.
        import re
        from urllib.request import Request, urlopen
        download=Request(self.url+'/api',json.dumps(dict(lab='demo',args=['show','T-1','--diff',str(seq)])).encode(),
                         headers={'Authorization':'Bearer '+READ,'Content-Type':'application/json'})
        path=f'T-1&diff={seq}'
        screen=Request(f'{self.url}/?lab=demo&id={path}',headers={'Authorization':'Bearer '+READ})
        check=Request(self.url+'/api',json.dumps(dict(lab='demo',args=['status'])).encode(),
                      headers={'Authorization':'Bearer '+READ,'Content-Type':'application/json'})
        for request in (download,screen):
            with urlopen(request,timeout=6) as transfer:
                prefix=transfer.read(8192)
                with urlopen(check,timeout=3) as response:
                    self.assertEqual(json.load(response)['data']['lab'],'demo')
                if request is download:
                    self.assertEqual(json.loads(prefix+transfer.read())['data']['diff'],old)
        # URL을 따라 파일로 건너뛸 수 있다. 다른 판정의 내용은 섞지 않는다.
        overview=self.overview(page=path)
        self.assertLess(len(overview),len(old)//5)
        self.assertIn('+수정 전',overview)
        self.assertIn('ablation b/fit.py',overview)
        self.assertIn('control b/fit.py',overview)
        self.assertNotIn(paths[-1],overview)
        self.assertNotIn('+마지막 끝',overview)
        pages=re.findall(r'&amp;cursor=(\d+)"[^>]*>[^<]*번째',overview)
        self.assertEqual(len(pages),2)
        def chunk(n):
            return self.overview(page=f'{path}&cursor={n}')
        next_group=chunk(re.search(r'cursor=(\d+)">다음 파일 목록',overview)[1])
        self.assertIn('이전 파일 목록',next_group)
        self.assertNotIn('ablation b/fit.py',next_group)
        middle=chunk(pages[0])
        self.assertIn('+한글 &lt;button&gt;🧪&amp;',middle)
        self.assertIn('이전',middle)
        self.assertIn('다음',middle)
        last=chunk(pages[1])
        self.assertIn('+마지막 끝',last)
        self.assertNotIn('수정 후',last)
        self.assertNotIn('+마지막 끝',chunk('99999999999999999999'))
        self.assertNotIn('+수정 전',self.overview(page='T-1&diff=0'))
        latest=next(e['seq'] for e in current['history'] if e['detail'].get('decision')=='approve')
        self.assertIn('+수정 후',self.cli('show','T-1','--diff',latest)['diff'])
        self.assertNotIn('diff',self.task()['history'][seq-1])
        for bad in ('0','1','-1','abc','9999'):
            self.cli('show','T-1','--diff',bad,fail=True)
        self.cli('show','T-1','--diff',seq,token='invalid',fail=True)
        con=sqlite3.connect(self.base/'state/lab.db')
        self.assertNotIn('+수정 전',con.execute("SELECT data FROM lab").fetchone()[0])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM review_diff").fetchone()[0],2)
        # 같은 판정 이력에서 이전 TEXT와 새 압축 원문을 재시작 후에도 함께 읽는다.
        packed=con.execute("SELECT body FROM review_diff WHERE seq=?",(seq,)).fetchone()[0]
        self.assertTrue(isinstance(packed,bytes) and len(packed)<len(old.encode()))
        recent=self.cli('show','T-1','--diff',latest)['diff']
        self.stop()
        con.execute("UPDATE review_diff SET body=? WHERE seq=?",(recent,latest))
        con.commit()
        con.close()
        self.start()
        self.assertEqual(self.cli('show','T-1','--diff',latest)['diff'],recent)
        self.assertEqual(self.cli('show','T-1','--diff',seq,token=READ)['diff'],old)
        # 복원이 안 되면 다른 판본이나 일부 내용으로 대체하지 않는다.
        con=sqlite3.connect(self.base/'state/lab.db')
        for broken in (packed[:-1], packed[:-1]+bytes([packed[-1]^1]), b''):
            con.execute("UPDATE review_diff SET body=? WHERE seq=?",(broken,seq))
            con.commit()
            self.assertIn('복원',self.cli('show','T-1','--diff',seq,fail=True))
        con.execute("UPDATE review_diff SET body=CAST(x'ff' AS TEXT) WHERE seq=?",(seq,))
        con.commit()
        self.assertIn('복원',self.cli('show','T-1','--diff',seq,fail=True))
        self.assertEqual(self.cli('show','T-1','--diff',latest)['diff'],recent)
        self.assertTrue(self.task()['history'][seq-1]['has_diff'])
        con.close()

        # 압축하면 더 커지는 짧은 원문은 본문 그대로 남긴다.
        self.stop()
        con=sqlite3.connect(self.base/'state/lab.db')
        data=json.loads(con.execute("SELECT data FROM lab WHERE name='demo'").fetchone()[0])
        event=data['tasks'][0]['history'][seq-1]
        event.pop('has_diff')
        event['diff']='-a\n+b'
        con.execute("DELETE FROM review_diff WHERE seq=?",(seq,))
        con.execute("UPDATE lab SET data=? WHERE name='demo'",(json.dumps(data),))
        con.commit()
        self.start()
        self.assertEqual(self.cli('show','T-1','--diff',seq)['diff'],event['diff'])
        self.assertEqual(con.execute("SELECT body FROM review_diff WHERE seq=?",(seq,)).fetchone()[0],event['diff'])
        con.close()

    @case('2.25','ARC-FRAME-015 ARC-STORE-020 ARC-REVIEW-013 ARC-REVIEW-022')
    def test_review_without_dirty_files(self):
        self.seed()
        self.worker(STUDY+r"""
if author:
    d=Path('research/experiments/EXP-1-1')
    d.mkdir()
    with (d.parent/'index.md').open('a') as f:
        f.write('- [EXP-1-1](EXP-1-1/experiment.md)\n')
    (d/'experiment.md').write_text('---\ntype: Experiment\nx-rf-id: EXP-1-1\nx-rf-rev: 1\ntitle: 입력 확인\ndescription: 조건 변경\n---\n실제 비교\n')
    git('add','research')
    git('commit','-qm','시험 커밋')
    sha=git('rev-parse','HEAD')
    Path('research/experiments/EXP-1-1/experiment.md').write_text('수정 중인 내용')
    call('agent','submit',sha,'--study',json.dumps(draft()),'--text','실제 비교')
else:
    info=call('agent','context','--summary')
    assert 'diff' not in info and info['pending_checks']==['EXP-1-1']
    assert 'research/experiments/EXP-1-1/experiment.md' in info['files']
    assert len(info['task']['history'])==1 and info['task']['history_count']>1
    assert git('rev-parse','refs/orf/base')==task['base']
    assert git('rev-parse','refs/orf/candidate')==task['candidate']
    path='research/experiments/EXP-1-1/experiment.md'
    assert '수정 중인 내용' in Path(path).read_text()
    assert '실제 비교' in git('show','refs/orf/candidate:'+path)
    assert '수정 중인 내용' not in git('diff','refs/orf/base','refs/orf/candidate')
    assert '동시 변경' in git('show','refs/orf/candidate:research/index.md')
    call('agent','observe','--alternative','동시 변경에서 출처가 바뀔 가능성','--test','실제 커밋 대조','--text','동시 변경과 원본 일치','--source','EXP-1-1')
    info=call('agent','context','--summary')
    assert not info['pending_checks'] and info['task']['history'][-1]['event']=='observation'
    approve()
""")
        self.study()
        self.run_agent('draft','assigned')
        with (self.root/'research/index.md').open('a') as f:
            f.write('\n동시 변경\n')
        self.commit()
        self.run_agent('check','done')

    @case('2.26','SYS-CYCLE-019 ARC-CYCLE-020 ARC-CYCLE-032 ARC-RUN-002')
    def test_broken_workspace(self):
        self.seed(2)
        self.study()
        self.assertEqual(self.pulse('second')['task'],'T-2')
        self.worker("submit() if author else revise()")
        obstacle=self.base/'state/copies/demo/T-1'
        obstacle.parent.mkdir(parents=True,exist_ok=True)
        obstacle.write_text('보존할 자료')
        self.run_agent('other','assigned','T-2')
        self.assertIn('작업 사본',self.task()['problem'])
        self.assertEqual(obstacle.read_text(),'보존할 자료')
        self.assertIsNone(self.task()['run'])
        obstacle.rename(obstacle.with_suffix('.saved'))
        t=self.run_agent('resume','assigned')
        self.assertIsNone(t['problem'])
        for action in ('blocked','resumed','started'):
            self.assertEqual(sum(e['event']==action for e in t['history']),1)

    @case('2.27','SYS-CYCLE-019 ARC-CYCLE-020 ARC-RUN-002 ARC-CYCLE-034')
    def test_review_can_wait_for_git_writes(self):
        self.seed(2)
        self.study()
        self.assertEqual(self.pulse('second')['task'],'T-2')
        self.worker("""if author:
    submit(path='research/index.md' if task['id']=='T-1' else 'research/questions/index.md')
else:
    call('agent','approve','--current','--text','대조','--checked')
""")
        self.run_agent('prepare','assigned')
        copy=self.base/'state/copies/demo/T-1'
        lock=copy/'.git/refs/orf/candidate.lock'
        lock.write_text('다른 작업')
        self.run_agent('second-author','assigned','T-2')
        self.assertEqual(lock.read_text(),'다른 작업')
        self.assertIn('작업 사본',self.task()['problem'])
        self.run_agent('second-review','done','T-2')
        lock.unlink()
        self.run_agent('first-review','done')
        self.start()
        self.assertFalse(copy.exists())

    @case('2.27b','ARC-CYCLE-034')
    def test_python_import_does_not_retain_finished_copy(self):
        self.seed()
        self.worker("""
if author:
    sp.run(['python3','-c','import csv,json,sys; assert sys.dont_write_bytecode'],check=True)
    submit()
else:
    call('agent','approve',*pair,'--checked','--text','검토 완료')
""")
        self.study()
        self.run_agent('write','assigned')
        self.run_agent('review','done')
        self.start()
        self.assertFalse((self.base/'state/copies/demo/T-1').exists())

    @case('2.28','ARC-CYCLE-020 ARC-CYCLE-032 SYS-CYCLE-019')
    def test_fetch_interruption(self):
        self.seed()
        self.study()
        wrapper=self.base/'git'
        wrapper.write_text("""#!/bin/sh
case " $* " in
  *" fetch "*) if test -e "$INTERRUPT"; then exit 1; fi ;;
esac
exec /usr/bin/git "$@"
""")
        wrapper.chmod(0o700)
        flag=self.base/'interrupt'
        flag.touch()
        self.worker("submit()",PATH=str(self.base)+':'+self.env['PATH'],INTERRUPT=str(flag))
        self.assertIsNone(self.pulse('break',resume_only=True)['task'])
        self.assertIn('작업 사본',self.task()['problem'])
        flag.unlink()
        self.run_agent('restore','assigned')
