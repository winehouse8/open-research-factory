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
