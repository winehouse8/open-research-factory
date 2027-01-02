import json
import subprocess
from lab import Lab, case, ROOT, PI, READ


def browser(lab, scenario, **expect):
    # 격리된 새 프로필만 사용한다. 시험 전용 인증값은 표준 입력으로 보낸다.
    data=dict(url=lab.url, pi=PI, read=READ, scenario=scenario, root=str(lab.root), **expect)
    p=subprocess.run(['node',ROOT/'tests/browser.cjs'],input=json.dumps(data),text=True,
                     capture_output=True,timeout=65)
    lab.assertEqual(p.returncode,0,p.stderr[-1000:])


class Web(Lab):
    stage='웹'

    @case("6.01", "SYS-CLI-039 SYS-CLI-038 SYS-HAI-044 SYS-HAI-001 SYS-HAI-051 SYS-HAI-003 SYS-HAI-004 SYS-HAI-014 SYS-PICK-004 SYS-PICK-044 SYS-STORE-024")
    def test_dashboard(self):
        self.seed(2,questions=2,multi=True,hold=(1,),evidence={1:'근거 상충',2:'조건부 지지'})
        self.worker("""
diagram=call('show','graph','Q-002','^질문','--at',task['base'] if author else task['submitted'])
assert 'H-001@1' in diagram and '질문→Q-002' in diagram
assert '보류' in diagram and '근거 상충' in diagram
if author:submit()
else:call('agent','approve',*pair,'--checked','--text','판정 유지')
""")
        self.study()
        self.run_agent('write','assigned')
        self.run_agent('review','done')
        self.cli('set','active','H-002','false')
        self.assertIn('사용 제한',self.cli('show','graph','H-002'))
        q=self.cli('show','Q-002')
        self.assertEqual([(h['id'], h['cycles'],h['evidence']) for h in q['hypotheses']],
                         [('H-001',0,'근거 상충'), ('H-002',1,'조건부 지지')])
        browser(self,'dashboard',strategy=self.task()['choice']['strategy'],
                cause=self.cli('show','H-002')['restricted_by'])

    @case("6.01b", "SYS-HAI-044 SYS-HAI-001 SYS-HAI-035 SYS-HAI-036 SYS-HAI-038 SYS-HAI-039 SYS-HAI-026 SYS-HAI-027 SYS-HAI-030 SYS-HAI-014 ARC-HYP-008")
    def test_question_map(self):
        self.descriptions={
            'Q-001':('표현은 언제 전이될까?', '관측이 바뀌는 조건을 살핀다.'),
            'Q-002':('계획 비용을 예측할 수 있을까?', '행동 비용과 비교한다.'),
            'Q-003':('학습 속도를 높일 수 있을까?', '발상만 인용한 질문이다.'),
            'H-001':('행동 비용이 거리 순서를 결정한다', '조건과 비교 대상이 같다.'),
            'H-002':('반복이 오차를 낮춘다', '긴 용어 '+('LongTermMemory'*7)),
        }
        first=self.seed(2,questions=3,multi=True)
        self.doc('H-002','x-rf-assessment: 표본을 바꿔도 효과가 남는지 확인해야 한다.\nx-rf-questions: [Q-002]\nx-rf-evidence: 미판별\nx-rf-hold: false\n',
                 '[질문](../questions/Q-002.md)')
        self.doc('Q-003','x-rf-uses: [{ref: "H-001@1", role: 발상}]\n',
                 '[인용](../hypotheses/H-001.md)')
        before=self.commit()
        self.assertIn('Q-003',self.cli('show','H-001')['related'])
        self.descriptions['Q-002']=('새 제목으로 바뀐 질문', '판본이 달라졌다.')
        self.doc('Q-002',rev=2)
        self.commit()
        browser(self,'question-map',before=before)
        # 두 쪽을 모두 고친 뒤 구판에 보이는 소속과 그 링크의 판본을 대조한다.
        from urllib.request import Request, urlopen
        self.descriptions['H-002']=('새 예측','두 번째 조건')
        self.doc('H-002','x-rf-assessment: 반례 발견\nx-rf-questions: [Q-002]\nx-rf-evidence: 반증\nx-rf-hold: false\n',
                 '[질문](../questions/Q-002.md)',rev=2)
        current=self.commit()
        for ref,peer,title,rev in [('Q-002@1','H-002','반복이 오차를 낮춘다',first),
                                   ('H-002@1','Q-002','계획 비용을 예측할 수 있을까?',before)]:
            req=Request(f'{self.url}/?lab=demo&id={ref}&at={current}',headers={'Authorization':'Bearer '+READ})
            with urlopen(req,timeout=5) as response:
                html=response.read().decode()
            self.assertIn(f'id={peer}&amp;at={rev}">{title}</a>',html)
            self.assertEqual(self.cli('show',ref,'--links','--at',current)['related_commit'],rev)

    @case("6.01c", "SYS-HAI-028 ARC-FRAME-013")
    def test_reader_guidance(self):
        for role in ('researcher','research-reviewer'):
            guidance=self.cli('show','instructions',role)['common']
            for term in ('title','description','배경','비유','영어','예측','world model'):
                self.assertIn(term,guidance)
            self.assertIn('비교',guidance)
            for item in ('질문 제목', '질문 설명', '가설 제목', '가설 설명'):
                self.assertIn(item, guidance)

    @case("6.01d", "SYS-HAI-029 SYS-HAI-014 SYS-HAI-005 SYS-EVID-001")
    def test_reading(self):
        title='비가 오는지 알면 배달 시간을 더 잘 맞힌다'
        lead='같은 지역에서 날씨를 알려 줄 때 도착 시각을 얼마나 덜 틀리는지 본다.'
        self.descriptions={'H-001':(title,lead)}
        self.seed()
        self.doc('H-001','x-rf-assessment: 표본을 바꿔도 효과가 남는지 확인해야 한다.\nx-rf-questions: [Q-001]\nx-rf-evidence: 미판별\nx-rf-hold: false\n',
                 f'# {title}\n\n## 비교 방법\n\n같은 **경로**를 비교한다. [질문](../questions/Q-001.md)\n\n'
                 '<img src="/unsafe" onerror="window.leak=true">\n\n[이동](javascript:alert) ![그림](/unsafe)')
        before=self.commit()
        self.doc('H-001','x-rf-assessment: 표본을 바꿔도 효과가 남는지 확인해야 한다.\nx-rf-questions: [Q-001]\nx-rf-evidence: 조건부 지지\nx-rf-hold: false\n',
                 '## 관측\n\n- 비가 올 때만 차이가 났다. [질문](../questions/Q-001.md)',rev=2)
        self.commit()
        browser(self,'reading',title=title,lead=lead,before=before)

    @case("6.01e","SYS-CLI-041 SYS-HAI-062 SYS-HAI-033 SYS-HAI-034 SYS-HAI-014 SYS-CYCLE-041 SYS-CYCLE-012 ARC-HYP-008")
    def test_idea_origins(self):
        """초기 문서·기존 문서 수정·재시작·복수 소속·검토 전 초안을 구분한다."""
        self.seed()
        # 과제 ID와 모양이 같아도 과제 시작 전에 있던 문서다.
        self.doc('Q-2-9')
        self.commit()
        self.worker((ROOT/'tests/study.py').read_text()+r"""
if author:
    q=call('agent','record-id','Q',1)['id']
    add_doc(q,'어떤 조건에서 차이가 날까?', '', '[출발점](Q-001.md)')
    if task['action']=='exploit':
        add_doc('Q-2-9','기존 질문','', '설명 정정')
        f=Path('research/questions/Q-2-9.md')
        f.write_text(f.read_text().replace('rev: 1','rev: 2'))
        h=call('agent','record-id','H',1)['id']
        add_doc(h,'노출 순서를 바꾸면 잊는 양이 달라진다',
                'x-rf-assessment: 표본을 바꿔도 효과가 남는지 확인해야 한다.\nx-rf-questions: [Q-001, Q-2-1]\nx-rf-hold: false\nx-rf-evidence: 미판별\n',
                '[기존 질문](../questions/Q-001.md) [새 질문](../questions/Q-2-1.md) [기존 가설](H-001.md)')
        offer(draft(discovery=prior_work(),observation='노출 수가 같아도 결과가 달랐다',next=f'{q}와 {h}에서 노출 순서의 영향을 구별한다'))
    elif task['action']=='revisit':
        # 다른 과제에서 문서를 수정해도 첫 등록 과제는 바뀌지 않는다.
        f=Path('research/questions/Q-1-1.md')
        f.write_text(f.read_text().replace('rev: 1','rev: 2')+'추가 관측')
        offer(draft(discovery=prior_work(),next=q+'를 별도로 조사한다'))
    else:
        offer(draft(discovery=prior_work(),next=q+'를 별도로 조사한다'))
else:
    approve('질문과 예측을 확인했다')
""")
        for i,w in enumerate(('discover-question','exploit','revisit'),1):
            self.prefer=w
            self.cli('set','mode','running')
            tid=f'T-{i}'
            self.assertEqual(self.pulse(f'start-{i}')['task'],tid)
            self.run_agent(f'write-{i}','assigned',tid)
            if i==2:
                self.assertEqual(self.cli('list','hypotheses')['total'],1)
                browser(self,'origins',pending=True)
            self.run_agent(f'review-{i}','done',tid)
        self.start()
        self.assertIsNone(self.cli('show','Q-2-9')['origin'])
        self.assertEqual(self.cli('show','Q-1-1')['version'],2)
        self.assertEqual(self.cli('show','Q-3-1')['origin'],dict(action='revisit',task='T-3',target='H-001'))
        self.assertEqual(self.cli('show','Q-1-1')['origin'],dict(action='discover-question',task='T-1',target=None))
        self.assertEqual(self.cli('show','Q-1-1','--review')['review']['task'],'T-3')
        self.assertEqual(self.cli('show','Q-1-1@1','--review')['review']['task'],'T-1')
        self.assertEqual(self.cli('show','H-2-1','--review')['review']['task'],'T-2')
        self.assertIsNone(self.cli('show','Q-001','--review')['review'])
        browser(self,'origins',pending=False)

    @case("6.01f", "SYS-HAI-001 SYS-HAI-014 SYS-HAI-035 SYS-HAI-050 SYS-HAI-051 SYS-HAI-052 SYS-PICK-073")
    def test_filtered_tabs(self):
        self.seed(25,evidence={1:'반증',2:'조건부 지지',3:'조건부 지지',4:'근거 상충'},hold=[2])
        import time
        self.worker('',automatic=True,director=r"""
call('agent','strategy','--text','질문을 구분할 예측을 먼저 찾는다.\n\n'+'집단별 차이를 비교한다. '*40)
call('agent','defer','--reason','자료 요청','--resume','표본 도착')
""")
        self.cli('set','mode','running')
        deadline=time.monotonic()+10
        while not self.cli('show','strategy')['text']:
            self.assertLess(time.monotonic(),deadline)
            time.sleep(.08)
        before=self.cli('show','settings')['exploration']
        browser(self,'filtered')
        self.assertEqual(before,self.cli('show','settings')['exploration'])

    @case("6.01g","SYS-HAI-050 SYS-HAI-052 SYS-PICK-073")
    def test_fewer_available_on_return(self):
        from urllib.request import Request,urlopen
        self.seed(21)
        self.cli('set','limits','--researchers',2)
        self.cli('set','mode','running')
        def listing():
            query='/?lab=demo&availability=ready&cursor=20'
            with urlopen(Request(self.url+query,headers={'Authorization':'Bearer '+READ})) as r:
                return r.read().decode()
        self.assertIn('21–21 / 21',listing())
        for n in (20,19):
            self.pulse(f'start-{n}')
            html=listing()
            self.assertIn(f'조건에 맞는 가설 {n}개',html)
            self.assertEqual(html.count('data-hypothesis='),n)
            self.assertIn('value="ready" selected',html)
            self.assertNotIn('21–',html)
        self.cli('list','hypotheses','--availability','ready','--cursor',20,fail=True)

    @case("6.01h","SYS-HAI-060 SYS-HAI-034 SYS-HAI-035 SYS-HAI-050 SYS-HAI-014 SYS-CLI-003 SYS-HAI-029")
    def test_literature(self):
        self.seed()
        self.descriptions={'LIT-1-2':('>-\n  Folded\n  Title', '>-\n  Folded\n  Description')}
        for i in range(21):
            self.doc(f'LIT-1-{i+2}','x-rf-results: [R1]\n','R1 이전 논문 A+B & C')
        self.commit()
        self.worker((ROOT/'tests/study.py').read_text()+r"""
if author:
    add_doc('LIT-1-1','두 조건에서 예시를 비교했다','x-rf-results: [R1, R2]\n',
            'R1 Kim [Sample Study](https://example.org/paper?a=1&b=2)\n\nR2 다른 실험',description='자료를 바꾸면 효과가 사라졌다.')
    offer(draft())
else:
    approve()
""")
        self.study()
        self.run_agent('write','assigned')
        self.assertEqual(self.cli('list','literature','--query','Sample Study')['total'],0)
        self.run_agent('review','done')
        self.cli('propose','literature','--source','SeedOnly')
        self.assertIsNone(self.cli('show','LIT-1-2')['origin'])
        for q in ('Folded Title','folded Description'):
            rows=self.cli('list','literature','--query',q)
            self.assertEqual([r['id'] for r in rows['items']],['LIT-1-2'])
        for q in ['LIT-1-1','두 조건','효과가 사라졌다','Kim','sample study','paper?a=1&b=2']:
            rows=self.cli('list','literature','--query',q)
            self.assertEqual(rows['items'][0]['origin']['task'],'T-1')
        browser(self,'literature')
        self.doc('LIT-1-2','x-rf-results: [R1]\n','새 설명',rev=2)
        self.doc('LIT-1-1','x-rf-results: [R1, R2]\n','정정',rev=2)
        self.commit()
        self.assertEqual(self.cli('show','LIT-1-1')['origin']['task'],'T-1')
        self.assertIsNone(self.cli('show','LIT-1-2')['origin'])
        self.assertEqual(self.cli('list','literature')['items'][0]['id'],'LIT-1-1')

    @case("6.01i","SYS-STORE-024 SYS-CLI-039 SYS-CLI-038 SYS-HAI-042 SYS-EVID-019 ARC-EVID-024 SYS-CLI-037 SYS-EVID-005 ARC-EVID-018 ARC-STORE-007 ARC-STORE-012 SYS-STORE-006 SYS-STORE-013 ARC-STORE-017")
    def test_connections(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1, R2]\nx-rf-causal: [{cause: 예시 추가, effect: 새 문제의 오답 감소, result: R1}]\n','첫 자료')
        initial=self.commit()
        self.doc('LIT-002','x-rf-results: [R1]\nx-rf-uses: [{ref: "LIT-001@1#R2", role: 발상}]\n',
                 '[참고](LIT-001.md)')
        self.doc('Q-001','x-rf-uses: [{ref: "LIT-001@1#R1", role: 반례}]\nx-rf-causal: [{cause: 예시 수, effect: 성적 변화}]\n',
                 '[근거](../literature/LIT-001.md)',2)
        self.doc('Q-002','','[읽을거리](../literature/LIT-001.md)')
        parent='x-rf-questions: [Q-001]\nx-rf-assessment: 미확인\nx-rf-evidence: 미판별\nx-rf-hold: false\n'
        self.doc('H-001',parent+'x-rf-uses: [{ref: "LIT-001@1#R1", role: 전제, argument: 1}, {ref: "LIT-001@1#R2", role: 발상}]\n'
                 'x-rf-causal: [{cause: 반복 제시, effect: 오답 감소}]\n','[전제](../literature/LIT-001.md) [질문](../questions/Q-001.md)',2)
        self.doc('EXP-001','x-rf-uses: [{ref: "LIT-001@1#R2", role: 원자료}]\n','[입력](../../literature/LIT-001.md)')
        head=self.commit()
        def links(key,rev=head):
            d=self.cli('show',key,'--links','--at',rev,token=READ)
            self.assertNotIn('text',d)
            self.assertNotIn('observations',d)
            self.assertEqual(d['commit'],rev)
            self.assertTrue(d['description'])
            return d
        self.assertFalse(links('LIT-001',initial)['used_by'])
        rows=links('LIT-001')['used_by']
        self.assertCountEqual([(x['id'],x['role'],x.get('argument')) for x in rows],
            [('H-001','전제',1),('H-001','발상',None),('Q-001','반례',None),('EXP-001','원자료',None),('LIT-002','발상',None)])
        for x in rows:
            self.assertIn(x['ref'],[a['ref'] for a in links(x['id'])['uses']])
        self.assertEqual(links('H-001')['questions'][0]['id'],'Q-001')
        self.assertEqual(links('Q-001')['hypotheses'][0]['id'],'H-001')
        self.assertEqual(links('LIT-001')['causal'][0]['result'],'R1')
        self.assertFalse(links('LIT-002')['causal'])
        index=self.git('show',head+':research/literature/index.md')
        self.assertIn('[LIT-001](LIT-001.md) — '+links('LIT-001')['description'],index)
        # 각 역할이 읽는 관계도는 본문이나 일반 Markdown 링크를 인용으로 섞지 않는다.
        def graph(*args,at=head):
            return self.cli('show','graph',*args,'--at',at,token=READ)
        all_rows=graph()
        self.assertIn(head,all_rows)
        self.assertIn('Q-002@1',all_rows)
        self.assertNotIn('첫 자료',all_rows)
        self.assertNotIn('읽을거리',all_rows)
        self.assertNotIn('LIT-002',graph(at=initial))
        for focus in ['H-001','Q-001','LIT-001']:
            view=graph(focus)
            self.assertNotIn('Q-002',view)
            self.assertEqual(view.count('\nH-001@2 '),1)
            self.assertEqual(view.count('\nLIT-001@1 '),1)
            h=next(line for line in view.splitlines() if line.startswith('H-001@2 '))
            for edge in ['질문→Q-001','전제[1]→LIT-001@1#R1','발상→LIT-001@1#R2','반복 제시 ?→ 오답 감소']:
                self.assertIn(edge,h)
            self.assertIn('반례→LIT-001@1#R1',view)
        self.assertIn('원자료→LIT-001@1#R2',graph('LIT-001'))
        self.assertIn('R1 예시 추가 ?→ 새 문제의 오답 감소',all_rows)
        # 같은 질문과 같은 문헌에 연결된 발상·반례가 전제 경로에 끼어들지 않는다.
        self.cli('show','graph','Q-404',fail=True)
        path=graph('Q-001','^질문/전제')
        for edge in ['질문→Q-001','전제[1]→LIT-001@1#R1']:
            self.assertIn(edge,path)
        for other in ['반례→','발상→','LIT-002','EXP-001','#R2']:
            self.assertNotIn(other,path)
        self.assertEqual(path.splitlines()[1:],graph('LIT-001','^전제/질문').splitlines()[1:])
        self.assertNotIn('EXP-001',graph('LIT-001','^인용/질문'))
        self.assertIn('발상→LIT-001@1#R2',graph('LIT-001','^인용/질문'))
        self.assertIn('반례→',graph('H-001','전제/^반례'))
        self.assertNotIn('R1 예시 추가',graph('H-001','발상'))
        self.assertIn('경로 없음',graph('H-001','발상/^반례'))
        self.cli('set','active','LIT-001','false')
        limited=graph('Q-001','^질문')
        self.assertNotIn('\nLIT-001@',limited)
        self.assertIn('사용 제한 · 비활성 · LIT-001',limited)
        self.cli('set','active','LIT-001','true')
        self.assertNotIn('사용 제한',graph('Q-001','^질문'))
        self.assertIn('경로 없음',graph('Q-001','질문'))
        for bad in ('전제/','^^반례','인용*','유사','^질문//발상'):
            self.cli('show','graph','Q-001',bad,fail=True)
        old='LIT-001@1#R1'
        self.doc('LIT-001','x-rf-results: [R1, R2]\n','새 자료',2)
        self.doc('Q-002','x-rf-uses: [{ref: "LIT-001@2#R1", role: 전제}]\n','[새 자료](../literature/LIT-001.md)',2)
        updated=self.commit()
        for base in [head,updated]:
            refs=self.cli('show',old,'--links','--at',base)
            self.assertEqual(refs['commit'],initial)
            self.assertEqual(refs['links_commit'],base)
            self.assertCountEqual([r['id'] for r in refs['used_by']],['Q-001','H-001'])
            self.assertEqual({r['ref'] for r in refs['used_by']},{old})
        self.assertEqual(len(self.cli('show','LIT-001@1','--links','--at',updated)['used_by']),5)
        self.assertEqual(len(links('LIT-001',updated)['used_by']),6)
        self.assertIn('전제[1]→LIT-001@1#R1',graph(at=updated))
        self.assertIn('전제→LIT-001@2#R1',graph(at=updated))
        self.assertNotIn('전제→LIT-001@2#R1',graph())
        self.assertNotIn('Q-002',graph('H-001','전제/^전제',at=updated))
        self.assertIn('Q-002@2',graph('LIT-001','^전제',at=updated))
        self.assertIn('경로 없음',graph('Q-002','전제/^반례',at=updated))
        browser(self,'connections',updated=updated)
        for bad in ('{cause: 예시}', '{cause: 예시, effect: 성적, result: R9}'):
            self.doc('LIT-002','x-rf-results: [R1]\nx-rf-causal: ['+bad+']\n',rev=2)
            self.commit()
            self.cli('show','LIT-002','--links',fail=True)

    @case("6.02", "SYS-HAI-021 SYS-HAI-024 SYS-HAI-025 SYS-HAI-035 SYS-HAI-005 SYS-HAI-023 SYS-CLI-005 SYS-STORE-008 SYS-HAI-041 SYS-HAI-042")
    def test_sources(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n','문헌 원본 판본')
        self.doc('EXP-001','','실험 원본 판본')
        self.doc('H-001','x-rf-assessment: 표본을 바꿔도 효과가 남는지 확인해야 한다.\nx-rf-questions: [Q-001]\nx-rf-evidence: 미판별\nx-rf-hold: false\n'
                 'x-rf-uses: [{ref: "LIT-001@1#R1", role: 전제, argument: 1}, {ref: "EXP-001@1", role: 반례, argument: 1}]\n',
                 '[문헌](../literature/LIT-001.md) [실험](../experiments/EXP-001/experiment.md) [질문](../questions/Q-001.md)')
        self.commit()
        self.worker(r"""
if author:
    path='research/literature/index.md'
    with open(path,'a') as f:
        f.write('\n목록 시작\n'+'한글🧪<&>'*3500+'\n목록 끝\n')
    git('add',path)
    submit('연구자 변경 부분')
else:call('agent','approve',*pair,'--checked','--text','판정 사유')
""")
        self.study()
        self.run_agent('write','assigned')
        t=self.run_agent('review','done')
        self.doc('EXP-001','','바뀐 실험',rev=2)
        self.commit()
        browser(self,'sources',base=t['base'],submitted=t['submitted'])

    @case('6.02d','SYS-EVID-020 ARC-STORE-017 SYS-CLI-037 SYS-HAI-042 SYS-HAI-045 SYS-QUESTION-008 SYS-EVID-010 SYS-STORE-024 SYS-PICK-004')
    def test_source_change_and_premise(self):
        from test_lineage import Lineage
        self.seed(3,questions=2,evidence={2:'조건부 지지'})
        self.doc('EXP-001','','장비의 첫 측정')
        Lineage.record(self,'H-001',[('H-002@1','전제'),('H-003@1','전제'),('EXP-001@1','원자료')],state='조건부 지지')
        self.doc('Q-001','x-rf-answer: 같은 장비에서만 차이가 났다.\nx-rf-open: 다른 장비에서는 어떤가?\n'
            'x-rf-uses: [{ref: "EXP-001@1", role: 원자료}]\n','[측정](../experiments/EXP-001/experiment.md)')
        self.doc('Q-002','','[이전 질문](Q-001.md)에서 장비 차이를 확인한다.')
        original=self.commit()
        self.doc('EXP-001','x-rf-changes: [{ref: "EXP-001@1", kind: 무효}]\n','장비 고장',2)
        Lineage.record(self,'H-002',[],state='반증',rev=2)
        self.commit()
        self.cli('set','active','H-003','false')
        q=self.cli('show','Q-001')
        self.assertEqual((q['answer'],q['open']),('같은 장비에서만 차이가 났다.','다른 장비에서는 어떤가?'))
        self.assertEqual([(h['id'],h['evidence'],h['cycles']) for h in q['hypotheses']],
            [('H-001','조건부 지지',0), ('H-002','반증',0), ('H-003','미판별',0)])
        self.assertEqual(q['recheck'],['EXP-001@2'])
        def verify_at(sha):
            v=self.cli('show','H-001@1','--at',sha)
            self.assertEqual((v['commit'],v['links_commit']),(original,sha))
            self.assertEqual(v['recheck'],['EXP-001@2'])
            ref=v['arguments']['1'][0]
            self.assertEqual((ref['cited_evidence'],ref['current_evidence'],ref['current_version'],ref['refuted']),
                             ('조건부 지지','반증',2,True))
            light=self.cli('show','H-001@1','--links','--at',sha)
            self.assertEqual(light['recheck'],v['recheck'])
            self.assertTrue(light['uses'][0]['refuted'])
        verify_at(q['commit'])
        browser(self,'correction')
        # 같은 문서의 새 판이 반영돼도 1판의 근거와 조회 시점의 경고를 구분한다.
        Lineage.record(self,'H-001',[],rev=2,state='미판별')
        head=self.commit()
        self.assertFalse(self.cli('show','H-001')['recheck'])
        verify_at(head)
        self.assertFalse(self.cli('show','H-001@1','--at',original)['recheck'])

    @case("6.03", "SYS-HAI-043 SYS-GOAL-024 ARC-FRAME-009 SYS-HAI-014 ARC-HAI-020 ARC-GOAL-018 ARC-CLI-001 SYS-CLI-022 SYS-HAI-048 SYS-HAI-049")
    def test_ui_settings(self):
        self.cli('set','scope','--text','기존 범위')
        previous=self.cli('show','settings')
        browser(self,'settings',version=previous['version'])
        s=self.cli('show','settings')
        self.assertEqual(s['scope'],'새 범위')
        self.assertEqual(s['version'],previous['version']+3)
        self.assertEqual(s['direction'],'')
        proposal=self.cli('show','P-1')
        self.assertEqual((proposal['text'],proposal['version'],proposal['cancelled']),('보완한 질문?',3,True))
        self.cli('set','scope','--text','변경',token=READ,fail=True)

    @case("6.03d", "SYS-HAI-014 ARC-FRAME-009")
    def test_authenticated_entry(self):
        # 앞단이 인증하면 브라우저가 접속 키를 직접 입력하지 않아도 된다.
        self.seed()
        browser(self,'authenticated')
        self.assertEqual(self.cli('show','settings')['scope'],'웹에서 갱신')

    @case("6.04", "SYS-CLI-002 SYS-HAI-046 SYS-HAI-007 SYS-HAI-015 SYS-HAI-016 SYS-HAI-017 SYS-HAI-018 ARC-FRAME-010 ARC-CYCLE-029")
    def test_inbox(self):
        self.seed()
        self.worker("""
for what in ['접근 필요','발행 여부']:
    call('agent','request','--text',what,'--reason','자료 부족','--resume','원문 확인 후 재개')
status=call('status')
assert status['waiting']==0 and len(status['inbox'])==2
call('agent','report','--text','대기')
""")
        self.study()
        self.run_agent('ask','assigned')
        self.assertEqual(self.cli('status')['waiting'],1)  # 요청 2개가 같은 과제에 있다.
        browser(self,'inbox')
        self.assertEqual(self.cli('status')['waiting'],0)
        self.cli('reply','R-1','--text','반복',fail=True)
        self.assertEqual(self.cli('show','R-1')['answer'],'동의')
        self.assertEqual(self.cli('show','R-2')['answer'],'거절')
        self.assertIsNone(self.task()['problem'])
        self.assertEqual(len([e for e in self.task()['history'] if e['event']=='reply']),2)

    @case("6.02e","SYS-CLI-002 SYS-HAI-046 SYS-HAI-006 SYS-CYCLE-003 SYS-HAI-014")
    def test_role_and_handoff(self):
        from urllib.request import Request,urlopen
        def check(state):
            for route in ('tasks','T-1'):
                req=Request(self.url+'/?lab=demo&id='+route,headers={'Authorization':'Bearer '+READ})
                with urlopen(req,timeout=4) as res:
                    page=res.read().decode()
                self.assertIn('class="pill task-state"',page)
                self.assertIn('>'+state+'</span>',page)
                self.assertNotIn('연구자 · 진행 중',page)
                self.assertNotIn('검토자 · 배정',page)
                if route=='tasks':
                    self.assertIn('· 확인 필요 0 ·',page)
                    self.assertNotIn('· 대기 0 ·',page)

        self.seed()
        self.worker(f"""
gate=Path({str(self.base)!r})/('write' if author else 'review')
deadline=time.monotonic()+25
while not gate.exists() and time.monotonic()<deadline:
    time.sleep(.05)
if author:submit()
else:call('agent','approve',*pair,'--checked','--text','검토 완료')
""")
        self.study()
        check('연구자 대기')
        self.pulse('write')
        check('연구자')
        self.cli('set','mode','paused')
        (self.base/'write').touch()
        self.await_task(lambda t:t['stage']=='review')
        check('인계 중')
        self.cli('set','mode','running')
        self.await_task(lambda t:t['stage']=='assigned')
        check('검토자 대기')
        self.pulse('review')
        check('검토자')
        browser(self,'task-state')
        (self.base/'review').touch()
        self.await_task(lambda t:t['stage']=='done')
        check('완료')

    @case("6.02b","SYS-HAI-007 SYS-CYCLE-007 SYS-CYCLE-014")
    def test_full_report(self):
        from urllib.request import Request,urlopen
        self.seed(2)
        self.worker((ROOT/'tests/study.py').read_text()+"""
with open('research/index.md','a') as f:f.write('보고')
offer(draft(method='표본 대조',limit='단일 연도',next='새 측정 필요',counter='적용 범위 <동일>'))
""")
        self.study()
        self.run_agent('report','assigned')
        req=Request(self.url+'/?lab=demo&id=T-1',headers={'Authorization':'Bearer '+READ})
        html=urlopen(req).read().decode()
        for phrase in ['표본 대조','단일 연도','새 측정 필요','적용 범위 &lt;동일&gt;']:
            self.assertIn(phrase,html)

    @case("6.03b","SYS-CLI-009 ARC-FRAME-009 SYS-HAI-013")
    def test_connection_race(self):
        from http.server import BaseHTTPRequestHandler,HTTPServer
        from threading import Thread,Event
        from urllib.request import Request,urlopen
        from concurrent.futures import ThreadPoolExecutor
        seen,release=Event(),Event()
        class LocalModel(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                seen.set()
                release.wait(5)
                self.wfile.write(b'{"data":[{"id":"orf"}]}')
        model=HTTPServer(('127.0.0.1',0),LocalModel)
        Thread(target=model.serve_forever,daemon=True).start()
        self.addCleanup(model.server_close)
        self.addCleanup(model.shutdown)
        self.start(ORF_MODEL_API=f'http://127.0.0.1:{model.server_port}')
        def post(token,provider,version):
            data=json.dumps(dict(lab='demo',args=['connect',provider,'--if-version',str(version)])).encode()
            return json.load(urlopen(Request(self.url+'/api',data,headers={'Authorization':'Bearer '+token}),timeout=8))
        v=self.cli('show','settings')['version']
        self.assertFalse(post(READ,'local',v)['ok'])
        self.assertFalse(seen.is_set())
        with ThreadPoolExecutor(max_workers=2) as pool:
            trial=pool.submit(post,PI,'local',v)
            try:
                self.assertTrue(seen.wait(2))
                concurrent=pool.submit(self.cli,'set','scope','--text','동시 변경')
                self.assertEqual(concurrent.result(timeout=2)['after']['scope'],'동시 변경')
            finally:
                release.set()
            self.assertFalse(trial.result()['ok'])
        self.assertFalse(post(PI,'off',v)['ok'])
        self.assertFalse(self.cli('show','settings')['provider'])

    @case("6.02c","ARC-GOAL-020 SYS-HAI-019 SYS-HAI-021 SYS-HAI-024")
    def test_no_research_goal(self):
        from urllib.request import Request,urlopen
        def get(page):
            return urlopen(Request(self.url+'/?lab=demo'+page,headers={'Authorization':'Bearer '+READ})).read().decode()
        p=self.root/'research_goal.md'
        content=p.read_text()
        self.cli('set','mode','running')
        for value in [None,content.split('demo')[0]+' \n']:
            if value is None:p.unlink()
            else:p.write_text(value)
            self.commit()
            notices=str(self.cli('list','inbox')['items'])
            self.assertIn('research_goal.md',notices)
            self.assertIn('복원',notices)
            html=get('')
            for s in ['id=inbox','id=settings','id=research-goal',str(self.root),'main','research_goal.md']:
                self.assertIn(s,html)
            self.assertIn('복원',get('&id=inbox'))
            self.assertIn('research_goal.md',get('&id=research-goal'))
            self.assertIn('설정',get('&id=settings'))
        p.write_text(content)
        self.commit()
        self.assertNotIn('research_goal.md',str(self.cli('list','inbox')['items']))

    @case("6.03c","SYS-HAI-012 SYS-CLI-009")
    def test_login_dispatch(self):
        # 실제 구독 시험에서는 기존 로그인만 쓴다. 로그아웃 분기는 가짜 CLI로 호출 형태만 확인한다.
        from urllib.request import Request,urlopen
        import time
        stub=self.base/'fake'
        stub.write_text("""#!/bin/sh
if [ "$*" = "login status" ]; then
  test -f "$HOME/ready" || exit 1
  echo 'Logged in using ChatGPT' >&2
elif [ "$*" = "login" ]; then
  touch "$HOME/ready"
else exit 2
fi
""")
        stub.chmod(0o700)
        self.start(ORF_CODEX=str(stub),ORF_INTERACTIVE_LOGIN='1')
        def connect(provider,version,token=PI):
            data=json.dumps(dict(lab='demo',args=['connect',provider,'--if-version',str(version)])).encode()
            return json.load(urlopen(Request(self.url+'/api',data,headers={'Authorization':'Bearer '+token}),timeout=7))
        self.assertFalse(connect('codex',1,READ)['ok'])
        self.assertFalse((self.base/'ready').exists())
        self.assertFalse(connect('codex',1)['ok'])
        until=time.monotonic()+3
        while not (self.base/'ready').exists() and time.monotonic()<until:time.sleep(.05)
        self.assertTrue(connect('codex',1)['ok'])
        self.assertEqual(self.cli('show','settings')['provider'],'codex')
        self.assertTrue(connect('off',2)['ok'])
        self.assertEqual(self.cli('show','settings')['provider'],'off')

    @case("6.08", "ARC-HAI-031 ARC-STORE-017 SYS-HAI-001")
    def test_navigation_reads_one_revision(self):
        from urllib.request import urlopen, Request
        # 경과 시간 대신 실제 Git 호출을 센다. 느린 빌드 머신에서도 같은 조건이다.
        self.descriptions = {'Q-001': ('원래 질문', '처음 읽은 설명')}
        self.seed()
        for i in range(8):
            self.doc(f'LIT-{i}', 'x-rf-results: [R1]\n')
        self.commit()
        for i in range(8):
            self.doc(f'LIT-{i}', 'x-rf-results: [R2]\n', rev=2)
        original = self.commit()
        counts = self.base/'reads'
        counts.touch()
        wrapper = self.base/'git'
        wrapper.write_text("""#!/bin/sh
case " $* " in
    *" ls-tree "*) echo tree >> "$READS" ;;
    *" log "*) echo log >> "$READS" ;;
esac
exec /usr/bin/git "$@"
""")
        wrapper.chmod(0o700)
        self.start(PATH=str(self.base)+':'+self.env['PATH'], READS=str(counts))

        def open_page(route='', token=READ):
            req = Request(self.url+'/?lab=demo'+route, headers={'Authorization':'Bearer '+token})
            with urlopen(req, timeout=5) as response:
                return response.read().decode()

        self.assertIn('원래 질문', open_page())
        self.assertLessEqual(counts.read_text().splitlines().count('log'), 1)
        counts.write_text('')
        self.assertIn('원래 질문', open_page('&id=H-001'))
        self.assertIn('원래 질문', open_page())
        self.assertIn('원래 질문', open_page('&id=Q-001&at='+original))
        self.assertIn('접속 키', open_page('&id=Q-001', 'none'))
        self.assertEqual(counts.read_text(), '')
        self.cli('set','scope','--text','변경된 범위')
        self.assertIn('변경된 범위', open_page('&id=settings', PI))
        self.assertNotIn('data-cmd="set scope"', open_page('&id=settings'))
        self.assertIn('data-cmd="set scope"', open_page('&id=settings', PI))
        self.descriptions['Q-001'] = ('수정된 질문', '새 설명')
        self.doc('Q-001', rev=2)
        self.commit()
        self.assertIn('수정된 질문', open_page('&id=H-001'))
        self.assertIn('원래 질문', open_page('&id=H-001&at='+original))
        self.assertTrue(counts.read_text())

    @case("6.09", "SYS-HAI-032 SYS-HAI-014")
    def test_quick_navigation(self):
        browser(self, 'navigation')

    @case("6.08b", "ARC-CYCLE-034 ARC-HAI-031")
    def test_preserved_copy_does_not_slow_navigation(self):
        from urllib.request import urlopen, Request
        self.seed()
        self.worker("""
if author:
    Path('scratch.pyc').write_text('미등록 메모')
    submit()
else:
    call('agent','approve',*pair,'--checked','--text','검토 완료')
""")
        self.study()
        self.run_agent('write','assigned')
        self.run_agent('review','done')
        copy=self.base/'state/copies/demo/T-1'
        note=copy/'scratch.pyc'
        self.assertEqual(note.read_text(),'미등록 메모')

        # 완료된 작업 사본에 대해 서버가 Git을 부르는 횟수만 센다.
        log=self.base/'checks'
        log.touch()
        wrapper=self.base/'git'
        wrapper.write_text("""#!/bin/sh
if [ "$PWD" = "$COPY" ]; then echo checked >> "$CHECKS"; fi
exec /usr/bin/git "$@"
""")
        wrapper.chmod(0o700)
        self.start(PATH=str(self.base)+':'+self.env['PATH'],COPY=str(copy),CHECKS=str(log))
        first=log.read_text()
        self.assertTrue(first)
        for route in ['','&id=Q-001','&id=H-001']:
            req=Request(self.url+'/?lab=demo'+route,headers={'Authorization':'Bearer '+READ})
            with urlopen(req,timeout=5) as response:
                self.assertIn(b'H-001',response.read())
        self.assertEqual(note.read_text(),'미등록 메모')
        self.assertEqual(log.read_text(),first)
        # 다음 기동 때에는 새로 판단한다. 미등록 작업이 사라졌으면 정리할 수 있다.
        self.stop()
        note.unlink()
        self.start()
        self.assertFalse(copy.exists())

    @case('6.06c','SYS-HAI-053 SYS-HAI-054 SYS-HAI-049 SYS-FRAME-011 SYS-FRAME-012 SYS-FRAME-027 ARC-FRAME-009')
    def test_full_prompts(self):
        self.start()
        self.cli('set','instructions','researcher','--text','별도의 연구실 안내')
        parts={r:self.cli('show','instructions',r) for r in ('director','researcher','research-reviewer')}
        browser(self,'prompts',prompts=parts)
        self.assertEqual(self.cli('show','instructions','researcher')['extra'],'별도의 연구실 안내')
        self.assertEqual(self.cli('show','instructions','researcher')['common'],parts['researcher']['common'])
