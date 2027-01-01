"""서로 다른 기준 판본에서 같은 색인에 기록을 추가하는 실제 Git 경로."""
from lab import Lab, ROOT, case

STUDY = (ROOT/'tests/study.py').read_text()


class Integration(Lab):
    stage = 'B'

    @case('2.15', 'ARC-REVIEW-013 ARC-MERGE-007 ARC-MERGE-009 ARC-MERGE-014 SYS-STORE-013')
    def test_distinct_entries(self):
        self.seed()
        self.worker(STUDY + r"""
if author:
    add_doc('LIT-1-1', '조건 비교', 'x-rf-results: [R1]\n', '첫 문헌')
    add_doc('LIT-1-2', '독립 대조', 'x-rf-results: [R1]\n', '둘째 문헌')
    add_doc('Q-1-1', '후속 질문', '', '어떤 조건에서 달라지는가?')
    offer(draft())
else:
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

    @case('2.17', 'SYS-EXP-001 ARC-EXP-006 ARC-REVIEW-013 ARC-MERGE-009')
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
    call('agent','finish',a['id'],'--outcome','관측','--log',str(csv),'--result','0.75')
    with (d.parent/'index.md').open('a') as index:
        index.write('- [EXP-1-1](EXP-1-1/experiment.md) — 반복 관측\n')
    (d/'experiment.md').write_text('---\ntype: Experiment\nx-rf-id: EXP-1-1\nx-rf-rev: 1\ntitle: 관측\ndescription: 단일 관측\nx-rf-results: [A-1]\n---\n[원자료](results.csv)\n')
    offer(draft())
else:
    assert 'results.csv' in ctx['diff'] and '+1,0.75' in ctx['diff']
    call('agent','observe','--source','EXP-1-1','--test','원자료 행과 분모를 대조','--text','반복 표본은 하나뿐이다')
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

    @case('2.19','ARC-MERGE-008 ARC-REVIEW-010 ARC-MERGE-002')
    def test_conflicting_ranks_return_to_researcher(self):
        self.seed(3)
        self.worker(STUDY + r"""
assert author
add_doc('LIT-1-1','뒤늦은 결과','x-rf-results: [R1]\n','새 결과')
ranking(['H-003','H-001','H-002'],['H-001','H-002','H-003'])
offer(draft(rank_reason='H-003의 새 적용 범위 확인'))
""")
        self.study()
        self.run_agent('write','assigned')
        self.doc('LIT-002','x-rf-results: [R1]\n')
        first = self.seed(3,order=[2,1,3])
        self.pulse('conflicting-ranks')
        t = self.await_task(lambda t:t['role']=='researcher')
        self.assertIn('research/ranking.md',t['history'][-1]['detail']['reason'])
        self.assertIsNone(t['candidate'])
        self.assertEqual(first,self.git('rev-parse','main'))
        self.assertFalse((self.root/'research/literature/LIT-1-1.md').exists())

    def concurrent_links(self, different):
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
        rows.insert(1,link.replace('제출 설명','선행 설명') if different else link)
        p.write_text('\n'.join(rows)+'\n')
        base = self.commit()
        # Git은 두 줄이 떨어져 있어 충돌 없이 같은 문서를 두 번 넣는다.
        tree = self.git('merge-tree','--write-tree',base,sub)
        self.assertEqual(self.git('show',tree+':'+index).count('(LIT-1-1.md)'),2)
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
    call('agent','observe','--source','EXP-001','--test','변경 전후 열과 행 번호 비교','--text','행 1에 999가 기록됐다')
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
""")
        self.study()
        first=self.run_agent('prepare','assigned')['submitted']
        t=self.run_agent('revise','assigned')
        self.assertEqual(t['role'],'researcher')
        self.doc('Q-002')
        base=self.commit()
        final=self.run_agent('correct','assigned')['submitted']
        self.assertNotEqual(first,final)
        t=self.run_agent('review','done')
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
        (text.replace('rev: 1','rev: 1\nx-rf-uses: [{ref: "Q-001@1", role: 전제}]'),'상대 링크')]:
        p.write_text(body)
        why=offer(draft(),fail=True)
        assert str(p) in why and expected in why,why
    p.write_text(text)
    offer(draft())
else:
    call('agent','observe','--source','EXP-1-1','--test','계산 코드와 저장한 표를 대조','--text','코드와 결과 모두 1')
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
        call('agent','observe','--source',uid,'--test','연구자 확인','--text','자기 승인 불가',fail=True)
    offer(draft())
else:
    assert ctx['review_checks']==['EXP-1-1','EXP-1-2']
    observe('표에 1이 있다','EXP-1-1')
    assert 'EXP-1-1' in approve(fail=True)
    call('agent','observe','--source','EXP-1-1','--test','두 번째 값 대조','--text','두 번째 값 1')
    assert 'EXP-1-2' in approve(fail=True)
    if not any(x['event']=='report' and x['role']=='research-reviewer' for x in task['history']):
        revise()
    else:
        call('agent','observe','--source','EXP-1-2','--test',' ','--text','두 번째 값 1',fail=True)
        call('agent','observe','--source','EXP-1-2','--test','첫 값과 두 번째 값 대조','--text','두 번째부터 1')
        approve()
""")
        self.study()
        for sig in ('draft','revise','amend'):
            self.run_agent(sig,'assigned')
        t=self.run_agent('verify','done')
        proof=[e for e in t['history'] if e['detail'].get('test')]
        self.assertEqual(len(proof),3)
        original=proof[0]['detail']['source_commit']
        self.assertNotEqual(original,t['candidate'])
        self.assertNotIn('두 번째부터',self.cli('show','EXP-1-1','--at',original)['text'])
        self.assertIn('두 번째부터',self.cli('show','EXP-1-1')['text'])
        self.assertEqual(proof[-1]['detail']['source_commit'],t['candidate'])
