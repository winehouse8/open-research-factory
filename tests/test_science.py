from lab import Lab,case,ROOT
STUDY=(ROOT/'tests/study.py').read_text()


class Science(Lab):
    stage='연구'

    def one(self,script,action='exploit',expected='done'):
        self.worker(STUDY+script)
        self.prefer=action
        self.cli('set','mode','running')
        self.pulse('reserve')
        a=self.run_agent('collect','assigned')
        b=self.run_agent('decide',expected)
        self.assertEqual(a['submitted'],b['submitted'])
        return b

    @case("3.13", "SYS-CLI-038 SYS-CLI-039 ARC-PICK-005 SYS-PICK-006 SYS-PICK-025 SYS-METHOD-001 ARC-METHOD-002 ARC-METHOD-005 ARC-METHOD-006")
    def test_design(self):
        self.seed()
        self.doc('EXP-001','x-rf-uses: [{ref: "H-001@1", role: 발상}]\n',
                 '[가설](../../hypotheses/H-001.md) 대조군에서 효과 없음')
        self.commit()
        t=self.one("""
if author:
    guide=ctx['instructions']['common']
    for term in ('기존 문헌·실험·반례','이전 과제','미해결 질문','제안한 실험','판단을 바꿀','예상 비용','정보 가치'):
        assert term in guide,term
    view=call('show','graph','H-001','^발상','--at',task['base'])
    assert '효과 없음' not in view
    source,=[line.split('@')[0] for line in view.splitlines() if '발상→H-001@1' in line]
    assert source=='EXP-001' and '효과 없음' in call('show',source,'--at',task['base'])['text']
    d=draft(method='문헌 조사 후 재분석',reason='기존 대조군으로 방향을 구분할 수 있어 실험 생략')
    with open('research/index.md','a') as f:f.write(d['reason']+' [이전 실험](experiments/EXP-001/experiment.md)')
    for key in ['method','reason','observation','limit','next']:
        offer(d|{key:''},fail=True)
    offer(d)
else:
    assert '실험 생략' in ctx['diff']
    approve()
""")
        report=next(e['detail']['study'] for e in t['history'] if e['event']=='report')
        self.assertIn('재분석',report['method'])
        self.assertTrue(all(report[k] for k in ('cost','reason','counter','evidence')))
        self.assertEqual(self.cli('list','attempts')['total'],0)

    @case("3.13b", "ARC-METHOD-006 SYS-METHOD-007 SYS-LIT-002 SYS-LIT-003")
    def test_researcher_selects_sources_and_pages(self):
        self.seed(0)
        t=self.one(r"""
if author:
    assert '읽을 논문 수와 범위를 직접 정한다' in ctx['instructions']['common']
    rows={}
    sources=[]
    for n,page in enumerate([1,7,39],1):
        uid=call('agent','record-id','LIT',n)['id']
        url=f'https://example.org/{n}'
        pos=f'PDF {page}쪽'
        rows[uid]=[dict(ref='R1',edition='v1',position=pos,scope='선택한 쪽',claim='실험 조건',limits='도표 제외')]
        sources.append(dict(url=url,limit='도표 제외'))
        add_doc(uid,'자료 '+str(n),'x-rf-results: [R1]\n',url+' · '+pos)
    offer(draft(literature=rows,discovery=dict(scope='선택한 접근 비교',prior='기존 질문 대조',implementation='본문에 기재된 표본 수만 비교한다',sources=sources)))
else:
    assert 'PDF 39쪽' in ctx['diff']
    approve()
""","discover-hypothesis")
        report=next(e['detail']['study'] for e in t['history'] if e['event']=='report')
        self.assertEqual(len(report['discovery']['sources']),3)
        self.assertIn('PDF 39쪽',self.cli('show','LIT-1-3')['text'])

    @case("3.14", "ARC-FRAME-021 SYS-LIT-002 SYS-LIT-003 ARC-LIT-004 SYS-LIT-005 SYS-METHOD-004")
    def test_source_limits(self):
        self.seed()
        self.worker(STUDY+r"""
if author:
    uid='LIT-1-1'
    first=dict(ref='R1',edition='v1',position='p.4',scope='전문',limits='원자료 없음',claim='표본 2개')
    abstract=dict(ref='R2',edition='v2',position='초록',scope='초록',limits='세부 미확인',claim='요약 범위 내 효과')
    add_doc(uid,'원문 확인 범위','x-rf-results: [R1, R2]\n',json.dumps([first,abstract],ensure_ascii=False))
    add_doc('LIT-1-2','검색 한계','x-rf-results: []\n','2026-12-01 · 공개 색인 A · 범위 안에 없음')
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('x-rf-rev: 1','x-rf-rev: 2\nx-rf-uses: [{ref: "LIT-1-1@1#R1", role: 전제, argument: 1}]')+'\n[결과](../literature/LIT-1-1.md)')
    if not task['submitted']:
        path=Path('research/literature/LIT-1-1.md')
        path.write_text(path.read_text()+'초록만으로 세부 수치 확정')
    else:
        assert '과장' in str(task['history'])
    offer(draft())
else:
    if '세부 수치 확정' in ctx['diff']:
        call('agent','revise',*pair,'--reason','과장','--text','원문에서 대조한 범위로 한정')
    else:
        assert '세부 미확인' in ctx['diff'] and 'p.4' in ctx['diff']
        approve('원문과 요약의 범위 분리')
""")
        self.study()
        for n in range(4):
            self.run_agent(str(n),'done' if n==3 else 'assigned')
            if n<3:self.assertEqual(self.cli('list','literature')['total'],0)
        ref=self.cli('show','H-001')['uses'][0]['ref']
        a=self.cli('show',ref)
        self.assertIn('p.4',a['text'])
        self.assertIn('세부 미확인',a['text'])
        self.assertIn('2026-12-01',self.cli('show','LIT-1-2')['text'])

    @case("3.15a", "SYS-METHOD-007 ARC-METHOD-006 ARC-REVIEW-023 SYS-LIT-003 SYS-STORE-008 SYS-METHOD-003")
    def test_prior_work_for_new_idea_during_research(self):
        for action in ('exploit','revisit'):
            with self.subTest(action=action):
                if action=='revisit':
                    self.prefer_target='Q-001'
                else:
                    self.seed()
                self.worker(STUDY+r"""
if author:
    if task['action']=='exploit':
        create_hyp('H-1-1')
    else:
        add_doc('Q-2-1','재표집이 오류를 줄이는가?', '', '독립 표본과 비교한다.')
    assert 'discovery' in offer(draft(),fail=True)
    partial=dict(scope='표본 추출 논문과 저자 구현',prior='Q-001과 같은 표본이지만 추출 방법이 다르다',
                 sources=[dict(url='https://example.invalid/model/tree/revision/sample.py')])
    assert 'limit' in offer(draft(discovery=partial),fail=True)
    partial['sources'][0]['limit']='sample.py 12행 · 중복 추출, 수정본은 미확인'
    assert 'implementation' in offer(draft(discovery=partial),fail=True)
    partial['sources'].append(dict(url='https://example.invalid/model/config',limit='설정과 원본만 확인. '*36))
    partial['implementation']='저자 코드에서 같은 표본이 두 번 뽑힐 수 있음을 확인했다.'
    offer(draft(discovery=partial))
else:
    summary=call('agent','context','--summary')['task']['discovery']
    assert summary['scope']=='표본 추출 논문과 저자 구현'
    assert '추출 방법' in summary['prior']
    assert '두 번' in summary['implementation']
    assert '수정본은 미확인' in summary['limits'] and summary['limits'].endswith('…')
    report=next(e['detail'] for e in task['history'] if e['event']=='report' and e['detail'].get('commit')==task['submitted'])
    assert '12행' in report['study']['discovery']['sources'][0]['limit']
    approve('기존 구현이 같은 표본을 중복 추출하는 점을 확인했다')
""")
                self.prefer=action
                self.cli('set','mode','running')
                tid=self.pulse(action)['task']
                self.run_agent('author-'+action,'assigned',tid)
                self.run_agent('review-'+action,'done',tid)
        self.assertEqual(self.cli('show','H-1-1')['origin']['task'],'T-1')
        self.assertEqual(self.cli('show','Q-2-1')['origin']['task'],'T-2')

        # 이전 과제의 조사 한계가 후속 실험에서 새로 검토할 부분일 수 있다.
        self.assertNotIn('origin_discovery',self.cli('show','H-001'))
        for target,origin in (('H-1-1','T-1'),('Q-2-1','T-2')):
            row=self.cli('show',target)['origin_discovery']
            self.assertEqual(row['task'],origin)
            self.assertIn('두 번',row['implementation'])
            self.assertNotIn('sources',row)
            self.assertEqual(row['source_count'],2)
            self.assertIn('수정본은 미확인',row['limits'])
            self.assertIn('설정과 원본만 확인',row['limits'])
            self.assertTrue(row['limits'].endswith('…'))
        self.worker(STUDY+r"""
summary=call('agent','context','--summary')
before=summary['origin_discovery']
assert before==call('show',task['target'],'--at',ctx['commit'])['origin_discovery']
assert before['task']=='T-1' and '두 번' in before['implementation']
assert '수정본은 미확인' in before['limits'] and before['limits'].endswith('…')
assert 'discovery' not in summary['task']
if author: submit('추출 방법이 달라 같은 표본을 한 번만 센다.')
else: approve()
""")
        self.prefer,self.prefer_target='exploit','H-1-1'
        tid=self.pulse('followup')['task']
        self.run_agent('continue','assigned',tid)
        self.run_agent('continue-review','done',tid)

    @case("3.15b", "SYS-STORE-008 SYS-LIT-003 ARC-LIT-004")
    def test_citations_survive_a_shorter_revision_report(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n','출판본 4쪽의 실험 조건 · https://example.invalid/paper')
        self.doc('LIT-002','x-rf-results: [R1]\n','철회된 초록. 발상만 참고했다. https://example.invalid/sample')
        self.commit()
        self.worker(STUDY+r"""
assert '철회 사유' in ctx['instructions']['common'] and '출판' in ctx['instructions']['common']
if task['id']=='T-1':
    if author:
        uses='x-rf-uses: [{ref: "LIT-001@1#R1", role: 전제, argument: 1}, {ref: "LIT-002@1#R1", role: 발상}]\n'
        body='[실험](../literature/LIT-001.md)과 [아이디어](../literature/LIT-002.md)'
        add_doc('Q-1-1','차이가 남는 조건은?',uses,body)
        create_hyp('H-1-1',ref='Q-1-1')
        p=Path('research/hypotheses/H-1-1.md')
        p.write_text(p.read_text().replace('x-rf-hold:',uses+'x-rf-hold:')+'\n'+body)
        d=prior_work()
        if not task['submitted']:
            d['sources'].append(dict(url='https://example.invalid/paper',limit='출판본 4쪽만 확인'))
            d['sources'].append(dict(url='https://example.invalid/draft',limit='잘못된 초안'))
        else:
            d['sources'][0]['limit']='초록 철회 사유만 재확인'
            p.write_text(p.read_text()+'\n초록은 발상만 참고했다.')
        offer(draft(discovery=d))
    elif '잘못된 초안' in call('agent','context','--summary')['task']['discovery']['limits']:
        revise()
    else:
        approve('철회된 초록과 출판본에서 확인한 조건을 구분했다.')
else:
    summary=call('agent','context','--summary')
    row=call('show',task['target'],'--at',ctx['commit'])
    assert row['origin_discovery']==summary['origin_discovery']
    assert summary['origin_discovery']['limits']=='초록 철회 사유만 재확인'
    assert summary['origin_discovery']['source_count']==1
    assert '잘못된 초안' not in str(summary)
    refs=[(u['ref'],u['role']) for u in summary['target_uses']]
    assert refs==[(u['ref'],u['role']) for u in row['uses']]==[('LIT-001@1#R1','전제'),('LIT-002@1#R1','발상')]
    assert '출판본 4쪽' not in str(summary)
    assert '출판본 4쪽' in call('show',refs[0][0],'--at',ctx['commit'])['text']
    if author: submit('발상과 근거를 구분해 '+task['target']+' 검토')
    else: approve()
""")
        self.study()
        for i in range(4):
            self.run_agent(str(i),'done' if i==3 else 'assigned')
        for action,target in [('exploit','H-1-1'),('revisit','Q-1-1')]:
            self.prefer,self.prefer_target=action,target
            tid=self.pulse(target)['task']
            self.assertEqual(self.cli('show',tid)['target'],target)
            self.run_agent('author-'+target,'assigned',tid)
            self.run_agent('review-'+target,'done',tid)

    @case("3.15", "SYS-QUESTION-001 ARC-QUESTION-004 ARC-QUESTION-005")
    def test_question(self):
        self.seed(0)
        t=self.one("""
if author:
    q=dict(problem='중복이 판단에 미치는 영향',scope='재표집',decision='자료 분할',gap='분할 도구 교체 뒤에도 남는 문제',independent=True)
    add_doc('Q-1-1',q['problem'],'',str(q))
    observe('표본 수 한 조건은 Q-001에서 비교한다','Q-001')
    offer(draft())
else:
    assert '자료 분할' in ctx['diff'] and '분할 도구 교체 뒤에도 남는 문제' in ctx['diff']
    approve('분할 방법이 바뀌어도 남는 독립 질문')
""","discover-hypothesis")
        self.assertEqual(t['target'],'Q-001')
        self.assertEqual(self.cli('list','questions')['total'],2)
        self.assertIn('자료 분할',self.cli('show','Q-1-1')['text'])
        self.assertEqual(self.cli('list','hypotheses')['total'],0)

    @case("3.17", "SYS-EVID-017 ARC-EVID-004 SYS-PICK-061")
    def test_hypotheses_without_order(self):
        self.seed(0)
        self.one("""
if author:
    uid='H-1-1'
    h=create_hyp(uid)
    offer(draft(hypotheses={uid:h},discovery=prior_work()))
else:
    assert 'rank_check_required' not in ctx
    approve('근거가 없는 부분을 확인했다')
""","discover-hypothesis")
        self.worker(STUDY+"""
if author:
    uid='H-2-1'
    h=create_hyp(uid,direction='분산 증가',parent='H-1-1')
    offer(draft(hypotheses={uid:h},discovery=prior_work()))
else:
    assert 'rank_changed' not in ctx
    approve('후속 가설의 대조 조건 확인')
""")
        self.pulse('second')
        self.run_agent('new','assigned','T-2')
        self.run_agent('checked','done','T-2')
        h=self.cli('show','H-2-1')
        self.assertNotIn('importance',h)
        self.assertNotIn('novelty',h)
        self.assertIn('효과',h['assessment'])
        self.assertFalse((self.root/'research/ranking.md').exists())

    @case("3.16", "ARC-FRAME-021 SYS-HYP-001 ARC-HYP-008 ARC-HYP-009 ARC-HYP-002 ARC-HYP-003 ARC-HYP-004 SYS-HYP-005")
    def test_immutable_claim(self):
        self.seed(0)
        self.one("""
if author:
    h=create_hyp('H-1-1')
    offer(draft(hypotheses={'H-1-1':h},discovery=prior_work()))
else:approve('예측 확인')
""","discover-hypothesis")
        self.worker(STUDY+r"""
uid='H-2-1'
if author:
    p=Path('research/hypotheses/H-1-1.md')
    orig=git('show',task['base']+':'+str(p)).replace('x-rf-rev: 1','x-rf-rev: 2')
    if not task['submitted']:
        p.write_text(orig.replace('평균 증가','평균 하락')+'\n과거 표현은 평균 증가\n')
        create_hyp(uid,parent='H-1-1')
    else:
        assert '중복' in str(task['history'])
        p.write_text(orig.replace('평균 증가','평균이 증가한다'))
        create_hyp(uid,direction='상위 집단의 평균 감소',parent='H-1-1')
    offer(draft(discovery=prior_work()))
else:
    before=call('show','H-1-1','--at',task['base'])['text']
    assert '평균 증가' in before
    if '평균 하락' in ctx['diff']:
        call('agent','revise',*pair,'--text','원래 예측을 유지하고 후속 가설만 분리',
             '--reason','과거 문구를 인용해도 예측이 뒤집혔고 신규 명제는 중복')
    else:
        assert '평균이 증가한다' in ctx['diff'] and '상위 집단의 평균 감소' in ctx['diff']
        approve('원 명제의 표현만 변경, 후속 가설 독립 반증 가능')
""")
        self.pulse('two')
        for i in range(4):
            self.run_agent(str(i),'done' if i==3 else 'assigned','T-2')
            if i<3:self.assertEqual(self.cli('list','hypotheses')['total'],1)
        a,b=[self.cli('show',i) for i in ('H-1-1','H-2-1')]
        self.assertIn('평균이 증가한다',a['text'])
        self.assertIn('상위 집단',b['text'])
        self.assertIn('H-1-1.md',b['text'])
        self.assertIn('Q-001',b['related'])
        self.assertIn('T-1',a['text'])

    @case("3.08", "ARC-GOAL-004 ARC-RUN-016 SYS-PICK-043 ARC-PICK-023 SYS-HAI-019 SYS-CYCLE-014 ARC-CYCLE-010")
    def test_no_new_claim(self):
        import time
        self.seed(2,hold=(2,),evidence={1:'반증'})
        # 이 시나리오는 한 자리에서 두 번 연속 발굴한다. 두 자리의 부분 배정은 7.02에서 확인한다.
        self.cli('set','limits','--researchers',1)
        self.prefer='exploit'
        self.worker(STUDY+r"""
if author and task['id']=='T-1':
    assert task['action']=='discover-question'
    with open('research/index.md','a') as f:f.write('\n표본 부족으로 새 질문 없음\n')
    offer(draft(limit='공개 표본 부족',next='새 질문 없음'))
elif author:
    assert '새 질문 없음' in Path('research/index.md').read_text()
    observe('다음 발굴', 'research/index.md')
    while call('show','settings')['scope']!='정리':time.sleep(.05)
    submit('범위를 확장했지만 제안 없음')
else:
    # 검토 중 Director의 보류가 확정된 뒤 병합한다. 두 판본이 교차하는 거절은 7.02b에서 확인한다.
    deadline=time.monotonic()+8
    while not any(r['id']=='R-0' for r in call('list','inbox')['items']):
        assert time.monotonic()<deadline
        time.sleep(.05)
    approve()
""",automatic=True,director="""
if ctx['ongoing']['total'] or ctx['recent']['total']>=2:
    defer_during_work('겹치는 표본','새 표본 제공')
else:
    call('agent','strategy','--text','기존 설명이 틀렸으므로 다른 질문부터 찾는다')
    call('agent','assign','discover-question','--question','무엇을 더 알아낼 수 있을까?',
         '--reason','기존 가설의 반증','--observation','기존 설명과 다른 표본')
""")
        self.cli('set','mode','running')
        until=time.monotonic()+14
        while self.cli('status')['tasks']<2 and time.monotonic()<until:time.sleep(.05)
        self.assertEqual(self.task()['stage'],'done')
        t=self.await_task(lambda t:t['history'][-1]['event']=='observation','T-2')
        self.assertEqual(t['action'],'discover-question')
        self.prefer='exploit'
        self.cli('set','scope','--text','정리')
        self.await_task(lambda t:t['stage']=='done','T-2')
        self.assertFalse([t for _,t in self.choices() if t and t.startswith("H-")])
        self.assertEqual(self.cli('status')['tasks'],2)
        until=time.monotonic()+4
        while time.monotonic()<until:
            items=self.cli('list','inbox')['items']
            if any(m['id']=='R-0' for m in items):break
            time.sleep(.05)
        self.assertTrue(any(m['id']=='R-0' and m['reason']=='겹치는 표본' and m['resume']=='새 표본 제공' for m in items),items)
        self.assertEqual(self.cli('list','rejected')['total'],0)
        self.assertIn('공개 표본 부족',str(self.task()['history']))

    @case("3.18", "SYS-CLI-041 SYS-HAI-062 ARC-EVID-003 ARC-EVID-004 SYS-REVIEW-008 SYS-CYCLE-007")
    def test_independent_review(self):
        self.seed(2)
        self.doc('EXP-001','','후속 관측에서 효과 소실')
        self.commit()
        self.worker(STUDY+r"""
reports=[e['detail'] for e in task['history'] if e['event']=='report']
if author:
    p=Path('research/hypotheses/H-001.md')
    why='관측 소실로 적용 범위가 줄어 판단 수정'
    if not reports:
        p.write_text(p.read_text().replace('rev: 1','rev: 2')+'\n긍정 근거만 제출')
        offer(draft(counter='알려진 반례 없음'))
    else:
        assert reports[-1]['decision']=='revise' and 'EXP-001' in reports[-1]['reason']
        p.write_text(p.read_text().replace('미판별','근거 상충').replace('긍정 근거만 제출',why+' [반례](../experiments/EXP-001/experiment.md)'))
        offer(draft(counter='EXP-001에서 효과 소실'))
else:
    assert '효과 소실' in call('show','EXP-001')['text']
    if '근거 상충' not in ctx['diff']:
        call('agent','revise',*pair,'--text','반례 누락','--reason','EXP-001 누락','--advice','이전 권고')
    else:
        assert '판단 수정' in ctx['diff'] and '소실' in reports[-1]['study']['counter']
        approve('독립 관측과 일치 · 적용 범위 축소','--advice','표현 정리 권고')
""")
        self.study()
        for k in range(4):
            t=self.run_agent(str(k),'done' if k==3 else 'assigned')
        self.assertEqual([e['detail']['decision'] for e in t['history'] if e['event']=='report' and e['role']!='researcher'],['revise','approve'])
        self.assertEqual([e['detail']['text'] for e in t['history'] if e['event']=='advice'],['이전 권고','표현 정리 권고'])
        review=self.cli('show','H-001','--review')['review']
        self.assertEqual(review['advice'],'표현 정리 권고')
        self.assertEqual(review['text'],'독립 관측과 일치 · 적용 범위 축소')
        self.assertNotIn('이전 권고',str(review))
        self.assertEqual(self.cli('show','T-1','--review')['review'],review)
        self.assertIn('표현 정리 권고',self.overview(page='H-001'))
        self.assertNotIn('이전 권고',self.overview(page='H-001'))
        self.assertIn('data-event="advice" data-part="approval"',self.overview(page='T-1'))
        h=self.cli('show','H-001')
        self.assertEqual((h['evidence'],h['cycles']),('근거 상충',1))

    @case("4.02", "ARC-EVID-011 ARC-EVID-012 SYS-CYCLE-031 ARC-PICK-020")
    def test_hold(self):
        self.seed()
        self.worker(STUDY+r"""
if author:
    hold=task['id']=='T-1'
    p=Path('research/hypotheses/H-001.md')
    decision='모든 독립 표본 재분석 완료' if hold else '새 독립 표본 수신'
    p.write_text(p.read_text().replace('rev: 1','rev: 2').replace('hold: false','hold: true')+'\n'+decision if hold
                 else p.read_text().replace('rev: 2','rev: 3').replace('hold: true','hold: false')+'\n'+decision)
    d=draft(hold_reason=decision)
    offer(d|dict(hold_reason=''),fail=True)
    if hold:
        offer(d,fail=True)
        d['resume']='새 독립 표본'
    offer(d)
else:
    assert '독립 표본' in ctx['diff']
    approve()
""")
        self.study()
        for i in [1,2]:
            key=f'T-{i}'
            if i==2:
                self.prefer='discover-hypothesis'
                self.pulse('resume')
            self.run_agent(f'write{i}','assigned',key)
            self.assertEqual(self.cli('show','H-001')['hold'],i==2)
            self.run_agent(f'review{i}','done',key)
            self.assertEqual(self.cli('show','H-001')['hold'],i==1)
            self.prefer='exploit'
            self.assertEqual(len([t for _,t in self.choices() if t and t.startswith("H-")]),0 if i==1 else 2)

    @case("4.03", "SYS-QUESTION-003 SYS-QUESTION-006 ARC-QUESTION-007 SYS-CYCLE-012 SYS-HYP-006")
    def test_question_history(self):
        self.seed(0)
        for n in [1,2]:
            self.doc(f'LIT-00{n}','x-rf-results: [R1]\n',f'근거 {n}')
        self.commit()
        self.worker(STUDY+r"""
if author:
    n=int(task['id'][-1])
    uid=f'LIT-00{n}'
    assert '근거' in call('show',uid)['text']
    p=Path('research/questions/Q-001.md')
    answer=f'답 {n} · 적용 범위는 표본 {n} · 남은 설명은 편향 [{uid}](../literature/{uid}.md)'
    raw=re.sub('x-rf-(?:answer|open|uses): .*\n','',p.read_text())
    p.write_text(raw.replace(f'rev: {n}',f'rev: {n+1}\nx-rf-answer: 답 {n}\nx-rf-open: 표본 {n}의 편향 여부\nx-rf-uses: [{{ref: "{uid}@1#R1", role: 전제, argument: 1}}]')+'\n'+answer)
    offer(draft(observation=answer,next='별도 가설 불필요'))
else:
    assert '남은 설명' in ctx['diff']
    approve()
""")
        self.prefer='discover-hypothesis'
        self.cli('set','mode','running')
        for i in (1,2):
            self.pulse('pick'+str(i))
            self.run_agent('write'+str(i),'assigned',f'T-{i}')
            t=self.run_agent('read'+str(i),'done',f'T-{i}')
            self.assertIsNone(t['focus'])
        prior=self.cli('show','Q-001@2')
        self.assertNotIn('답 2',prior['text'])
        self.assertEqual((prior['answer'],prior['open']),('답 1','표본 1의 편향 여부'))
        new=self.cli('show','Q-001')
        self.assertEqual((new['answer'],new['open']),('답 2','표본 2의 편향 여부'))
        body=new['text'].split('\n---\n',1)[1]
        self.assertLess(body.index('답 1'),body.index('답 2'))
        self.assertEqual(new['uses'][0]['ref'],'LIT-002@1#R1')
        self.assertEqual(self.cli('list','hypotheses')['total'],0)

    @case("3.16b","SYS-LIT-003 ARC-LIT-004 SYS-STORE-013")
    def test_result_update(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n','R1 · 원문 v1, p.2, 표본 하나, 부록 미확인')
        self.commit()
        self.worker(STUDY+r"""
if author:
    p=Path('research/literature/LIT-001.md')
    old=git('show',task['base']+':'+str(p))
    p.write_text(old.replace('rev: 1','rev: 2').replace('[R1]','[R1, R2]')+
                 ('\nR2 · v1, p.3 직접 확인, 후속 표본, 부록 미확인' if task['submitted'] else ''))
    offer(draft())
else:
    if '후속 표본' not in ctx['diff']:
        call('agent','revise',*pair,'--text','R2의 위치와 관측 필요','--reason','새 결과 근거 누락')
    else:
        assert 'p.3' in ctx['diff'] and '표본 하나' in call('show','LIT-001')['text']
        approve('기존 판본과 후속 표본 대조')
""")
        self.study()
        for i in range(4):
            self.run_agent(str(i),'done' if i==3 else 'assigned')
        self.assertIn('후속 표본',self.cli('show','LIT-001')['text'])

    @case("3.08b","SYS-CYCLE-007 SYS-CYCLE-014 SYS-METHOD-007 SYS-METHOD-009")
    def test_missing_discovery(self):
        self.worker(STUDY+"""
with open('research/index.md','a') as f:f.write('미조사')
git('commit','-qam','보고 누락')
call('agent','submit',git('rev-parse','HEAD'),'--text','미조사',fail=True)
offer(draft(discovery={}),fail=True)
offer(draft(discovery={'scope':'자료 조사','prior':'내부 기록 없음','sources':[]}),fail=True)
offer(draft(discovery={'scope':'합성 색인 전체','date':'2026-12-01','prior':'내부 기록 없음','no_hits':'조건과 일치하는 원문 없음'}))
""")
        self.prefer='discover-question'
        self.cli('set','mode','running')
        self.pulse('init')
        t=self.run_agent('write','assigned')
        self.assertEqual(t['role'],'research-reviewer')
        study=next(e['detail']['study'] for e in t['history'] if e['event']=='report')
        self.assertIn('원문 없음',study['discovery']['no_hits'])

    @case("3.19", "ARC-CYCLE-040 ARC-CYCLE-020 SYS-CYCLE-014 ARC-CYCLE-010")
    def test_report_is_not_an_implicit_retry(self):
        self.seed()
        t=self.one("""
call('agent','report','--text','판정 없는 종료',fail=True)
if author:
    offer(draft(),fail=True)
    observe('재분석에 쓸 독립 표본 없음')
    submit('음성 관측 · 독립 표본 미확보')
else:
    approve()
""")
        self.assertEqual([e['role'] for e in t['history'] if e['event']=='report'],
                         ['researcher','research-reviewer'])
        self.assertEqual(self.cli('show','H-001')['cycles'],1)

    @case("3.20", "SYS-CLI-020 SYS-METHOD-007 SYS-LIT-003")
    def test_clue_and_partial_read(self):
        self.seed(0)
        for source in ['논문 제목','paper.pdf','arXiv:2401.12345','10.1234/abc']:
            self.assertTrue(self.cli('propose','literature','--source',source)['id'])
        t=self.one(r"""
if author:
    add_doc('LIT-1-1','공개 표 대조','x-rf-results: [R1]\n',
            'R1 · 10.1234/abc, v1, 39쪽 표 3 직접 확인 · 차이 없음 · 부록 미확인')
    item=dict(ref='R1',edition='v1',position='p.39 표 3',scope='표 직접 확인',detail=True,
              limits='부록 미확인',claim='차이 없음')
    d=draft(literature={'LIT-1-1':[item]},hypotheses={})
    s=d['discovery']['sources'][0]
    s['url']='미확인 제목'
    offer(d,fail=True)
    s['url']='10.1234/abc'
    offer(d)
else:
    assert '부록 미확인' in ctx['diff']
    approve('주장은 관측한 표에 한정됨')
""","discover-hypothesis")
        study=next(e['detail']['study'] for e in t['history'] if e['event']=='report')
        self.assertEqual(study['discovery']['sources'][0]['url'],'https://doi.org/10.1234/abc')

    @case("3.22", "SYS-STORE-013 ARC-REVIEW-020")
    def test_unrelated_old_error(self):
        self.seed()
        self.doc('LIT-001','','결과 목록이 빠진 이전 문헌')
        self.commit()
        self.one("""
if author:
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('rev: 1','rev: 2')+'독립 재분석의 한계')
    offer(draft())
else:approve()
""")
        self.assertIn('독립 재분석',self.cli('show','H-001')['text'])
        self.worker(STUDY+"""
if author:
    p=Path('research/hypotheses/H-001.md')
    p.write_text(p.read_text().replace('rev: 2','rev: 3')+'[근거](../literature/LIT-001.md)')
    offer(draft(),fail=True)
    wait_for_input('유효한 판본 요청')
""")
        self.pulse('second')
        t=self.run_agent('introduced','assigned','T-2')
        self.assertIn('유효한 판본 요청',str(t['history'][-1]))
        self.assertIsNone(t['submitted'])
        self.assertNotIn('LIT-001',self.cli('show','H-001')['text'])

    @case("4.02b","ARC-EVID-011 ARC-EVID-012")
    def test_new_hold(self):
        self.seed(0)
        self.worker(STUDY+"""
if author:
    uid='H-1-1'
    create_hyp(uid)
    p=Path('research/hypotheses/H-1-1.md')
    p.write_text(p.read_text().replace('hold: false','hold: true'))
    offer(draft(),fail=True)
    offer(draft(hold_reason='자료 소진'),fail=True)
    if task['submitted']:
        assert '일시적 장애' in str(task['history'])
        offer(draft(hold_reason='독립 관측 자료 소진',resume='새 코호트 공개'))
    else:
        offer(draft(hold_reason='일시적 장비 장애',resume='장비 복구'))
else:
    report=[e for e in task['history'] if e['event']=='report'][-1]['detail']['study']
    if '장비' in report['hold_reason']:
        call('agent','revise',*pair,'--text','연구 가치와 장애 구분','--reason','일시적 장애')
    else:
        assert '새 코호트 공개' in report['resume']
        approve('판정 가능한 새 자료 없음')
""")
        self.prefer='discover-hypothesis'
        self.cli('set','mode','running')
        self.pulse('reserve')
        for i in range(4):
            self.run_agent(str(i),'done' if i==3 else 'assigned')
            if i<3:self.assertEqual(self.cli('list','hypotheses')['total'],0)
        self.assertTrue(self.cli('show','H-1-1')['hold'])

    @case("3.21c","SYS-STORE-013")
    def test_crlf_hypothesis(self):
        self.seed()
        path=self.root/'research/hypotheses/H-001.md'
        path.write_bytes(path.read_text().replace('\n','\r\n').encode())
        self.commit()
        self.assertIn(b'\r\n',path.read_bytes())
        self.one("""
if author:submit('별도 연구 대조')
else:
    approve('가설의 판본 확인')
""")
        self.assertIn('별도 연구 대조',self.git('show','main:research/index.md'))

    @case("3.22b","SYS-STORE-013 ARC-REVIEW-020")
    def test_cannot_delete_invalid_record(self):
        self.seed()
        self.doc('LIT-001','','결과 목록이 빠진 문헌')
        old=self.commit()
        self.worker(STUDY+r"""
if author:
    git('rm','research/literature/LIT-001.md')
    path=Path('research/literature/index.md')
    path.write_text(''.join(l for l in path.read_text().splitlines(True) if 'LIT-001' not in l))
    offer(draft(),fail=True)
    wait_for_input('삭제 거절 확인')
""")
        self.study()
        t=self.run_agent('remove','assigned')
        self.assertIsNone(t['submitted'])
        self.assertEqual(self.git('rev-parse','main'),old)
        self.assertIn('삭제',str(t['history'][-1]))

    @case("3.23","ARC-REVIEW-020 ARC-REVIEW-018 SYS-STORE-013 ARC-MERGE-009")
    def test_reference_is_fixed_in_the_same_run(self):
        self.seed(0)
        t=self.one(r"""
if author:
    add_doc('LIT-1-1','표본 대조','x-rf-results: [R1]\n','R1 · v1 표 2, 중복 3건, 부록 미확인')
    uses='x-rf-uses: [{ref: "LIT-1-1@1#R1", role: 전제, argument: 1}]\n'
    add_doc('Q-1-1','중복의 영향',uses,'자료 분할에 따라 중복이 달라지는가?')
    error=offer(draft(),fail=True)
    assert 'Q-1-1' in error and '상대 링크' in error, error
    observe('같은 실행에서 링크 수정','LIT-1-1@1#R1')
    add_doc('Q-1-1','중복의 영향',uses,'자료 분할에 따라 중복이 달라지는가? [표본](../literature/LIT-1-1.md)')
    offer(draft())
else:
    assert '[표본](../literature/LIT-1-1.md)' in ctx['diff']
    approve('근거 연결 확인')
""","discover-hypothesis")
        self.assertIn('같은 실행에서 링크 수정',str(t['history']))
        self.assertEqual([e['event'] for e in t['history']].count('started'),2)
        self.assertEqual([e['event'] for e in t['history']].count('registered'),1)

    @case("3.22d", "ARC-REVIEW-020 SYS-STORE-013 ARC-STORE-001 SYS-EVID-005")
    def test_revision_is_relative_to_main(self):
        self.seed()
        t=self.one(r"""
if author:
    add_doc('LIT-1-1','관측','x-rf-results: [R1]\n','첫 초안')
    p=Path('research/literature/LIT-1-1.md')
    h=Path('research/hypotheses/H-001.md')
    initial=p.read_text()
    claim=h.read_text().replace('x-rf-hold:', 'x-rf-uses: [{ref: "LIT-1-1@1#R1", role: 전제, argument: 1}]\nx-rf-hold:')
    claim+='[관측](../literature/LIT-1-1.md)\n'
    git('add','research')
    git('commit','-qm','미검토 초안')
    p.write_text(initial.replace('rev: 1','rev: 2')+'수정한 관측\n')
    # 사본의 Git 이력만 보면 첫 초안도 인용할 수 있는 것처럼 보인다.
    h.write_text(claim.replace('rev: 1','rev: 2'))
    error=offer(draft(),fail=True)
    assert 'LIT-1-1' in error and 'x-rf-rev' in error and '1' in error, error
    p.write_text(initial+'수정한 관측\n')
    h.write_text(claim)
    error=offer(draft(),fail=True)
    assert 'H-001' in error and 'x-rf-rev' in error, error
    h.write_text(claim.replace('rev: 1','rev: 2'))
    offer(draft())
else:approve()
""")
        events=[e['event'] for e in t['history']]
        self.assertEqual((events.count('started'),events.count('registered')),(2,1))
        self.assertIn('수정한 관측',self.cli('show','LIT-1-1@1#R1')['text'])

    @case("3.22e", "ARC-REVIEW-020 SYS-STORE-013 ARC-STORE-001 SYS-EVID-005")
    def test_unpublished_draft_is_not_history(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1, R2]\n','검토된 관측')
        self.commit()
        t=self.one(r"""
if author:
    p=Path('research/literature/LIT-001.md')
    h=Path('research/hypotheses/H-001.md')
    old=p.read_text()
    p.write_text(old.replace('rev: 1','rev: 2')+'미검토 초안\n')
    git('add','research')
    git('commit','-qm','미반영 초안')
    claim=h.read_text().replace('rev: 1','rev: 2')+'[관측](../literature/LIT-001.md)\n'
    for key in ['x-rf-uses','x-rf-changes',None]:
        uses='x-rf-uses: [{ref: "LIT-001@1#R1", role: 전제, argument: 1}, {ref: "LIT-001@3#R1", role: 원자료, argument: 1}]'
        changes='x-rf-changes: [{ref: "LIT-001@1#R2", kind: 정정}]'
        if key=='x-rf-uses': uses=uses.replace('@1','@2')
        if key=='x-rf-changes': changes=changes.replace('@1','@2')
        h.write_text(claim.replace('x-rf-hold:',uses+'\nx-rf-hold:'))
        p.write_text(old.replace('rev: 1','rev: 3\n'+changes)+'최종 관측\n')
        if key:
            error=offer(draft(),fail=True)
            assert 'LIT-001@2' in error and key in error, error
        else: offer(draft())
else:approve()
""")
        self.assertEqual([e['event'] for e in t['history']].count('registered'),1)
        self.assertIn('최종 관측',self.cli('show','LIT-001@3#R1')['text'])
        self.cli('show','LIT-001@2#R1',fail=True)

    @case("3.13q", "SYS-CYCLE-014 ARC-REVIEW-023 SYS-REVIEW-006 ARC-CYCLE-006 SYS-CYCLE-041")
    def test_question_reflection(self):
        """일반 연구에서 다음 실험만 적은 보고를 보완하고 질문을 유지하거나 새로 제안한다."""
        self.seed()
        self.worker(STUDY+"""
guide=ctx['instructions']['common']
first=task['id']=='T-1'
result='같은 조건에서 결과가 반복됐다.' if first else '이전 규칙이 돌아오자 잊었던 답이 다시 정답이 됐다.'
if author:
    for cue in ('질문의 전제','실험이나 판단','새 질문이나 가설','next','예상','다른 설명','독립적으로 반증','같은 과제'):
        assert cue in guide,cue
    if not task['submitted']:
        with open('research/index.md','a') as f:f.write('\\n'+result+'\\n')
        offer(draft(observation=result,next='다음 실험을 반복한다.'))
    else:
        assert '질문의 전제 확인 필요' in str(task['history'])
        if first:
            decision='같은 조건에서 결과가 반복돼 비교 기준이 그대로다. 질문 유지, 추가 가설 없음.'
        else:
            decision='규칙이 돌아오면 예전 답의 가치가 달라진다. Q-2-1에서 복귀 여부를 비교한다. 새 가설은 보류한다.'
            add_doc('Q-2-1','예전 규칙이 돌아오면 무엇을 기억해야 할까?','',
                    '[기존 질문](Q-001.md)에서 출발했다. 규칙이 영구히 바뀐 경우와 비교한다.')
        with open('research/index.md','a') as f:f.write('\\n'+decision+'\\n')
        offer(draft(observation=result,next=decision,**({} if first else dict(discovery=prior_work()))))
else:
    for cue in ('질문의 전제','next','새 제안','다른 설명','같은 과제'):
        assert cue in guide,cue
    latest=next(e['detail']['study']['next'] for e in reversed(task['history']) if 'study' in e['detail'])
    if latest=='다음 실험을 반복한다.':
        call('agent','revise',*pair,'--text','질문의 전제 확인 필요','--reason','비교 기준에 미치는 영향 누락')
    else:
        assert ('질문 유지' if first else 'Q-2-1') in latest
        assert ('Q-2-1.md' in ctx['diff']) == (not first)
        approve('관측과 질문을 대조했다. '+latest)
""")
        self.prefer='exploit'
        self.cli('set','mode','running')
        for i in (1,2):
            self.pulse(f'choose{i}')
            for j in range(4):
                task=self.run_agent(f'round{i}-{j}','done' if j==3 else 'assigned',f'T-{i}')
            self.assertEqual(task['action'],'exploit')
            reviews=[e['detail']['decision'] for e in task['history']
                     if e['event']=='report' and e['role']=='research-reviewer']
            self.assertEqual(reviews,['revise','approve'])
            self.assertEqual(self.cli('list','questions')['total'],i)
            self.assertEqual(self.cli('list','hypotheses')['total'],1)

    @case("3.21e","ARC-EVID-023 SYS-PICK-061 SYS-EVID-017 SYS-HAI-051 ARC-EVID-004")
    def test_last_reviewed_assessment(self):
        base=self.seed(2)
        old=self.cli('show','H-001')['assessment']
        self.worker(STUDY+r"""
reports=[e['detail'] for e in task['history'] if e['event']=='report']
if author:
    if not reports:
        add_doc('LIT-1-1','편향 대조','x-rf-results: [R1]\n','한 표본의 결과')
        offer(draft(observation='모든 조건에 적용된다'))
    else:
        with open('research/literature/LIT-1-1.md','a') as f:f.write('\n다른 조건은 미검증')
        offer(draft(observation='한 표본에서만 확인했다. 다른 조건은 아직 모른다.'))
elif len(reports)==1:
    revise()
else:
    approve('표본과 한계를 확인했다')
""")
        self.study()
        for i in range(4):
            self.assertEqual(self.cli('show','H-001')['assessment'],old)
            t=self.run_agent(str(i),'assigned' if i<3 else 'done')
        new=t['candidate']
        a=self.cli('show','H-001')
        self.assertEqual(a['assessment'],'한 표본에서만 확인했다. 다른 조건은 아직 모른다.')
        self.assertEqual(a['assessment_task'],'T-1')
        self.assertEqual(self.cli('list','hypotheses')['items'][0]['assessment'],a['assessment'])
        self.assertEqual(self.cli('show','H-002')['assessment'],old)
        self.assertEqual(self.cli('show','H-001','--at',base)['assessment'],old)
        self.assertEqual(self.cli('show','H-001@1')['assessment'],old)
        p=self.root/'research/hypotheses/H-001.md'
        p.write_text(p.read_text().replace('rev: 1','rev: 2').replace(old,'여러 표본으로 검증했다.'))
        self.commit()
        self.assertEqual(self.cli('show','H-001')['assessment'],'여러 표본으로 검증했다.')
        self.assertEqual(self.cli('show','H-001','--at',new)['assessment'],a['assessment'])

    @case("3.21f","ARC-EVID-023 SYS-PICK-061 SYS-EVID-017")
    def test_hypothesis_assessment_wins_with_same_commit(self):
        self.seed()
        self.one("""
if author:
    path=Path('research/hypotheses/H-001.md')
    path.write_text(path.read_text().replace('rev: 1','rev: 2').replace('표본을 바꿔도','집단을 바꿔도'))
    offer(draft(observation='전체 과제 요약'))
else: approve()
""")
        doc=self.cli('show','H-001')
        self.assertIn('집단을 바꿔도',doc['assessment'])
        self.assertNotIn('assessment_task',doc)
    @case("3.13c","SYS-EXP-008 SYS-EXP-009 ARC-PICK-005 SYS-PICK-006 ARC-EXP-003 SYS-EXP-005 ARC-REVIEW-022")
    def test_probe_before_measurement(self):
        """같은 조건을 두 번 실행한 오류를 먼저 찾는다. 수정 뒤 결과가 같아도 측정은 유효하다."""
        self.seed()
        self.doc('EXP-001','','두 조건의 입력을 모두 1로 잘라서 입력 크기 효과를 구분하지 못했다.')
        self.commit()
        t=self.one(r"""
guide=call('agent','context','--summary')['instructions']['common']
assert '모두 1로' in call('show','EXP-001')['text']
folder=Path('research/experiments/EXP-1-1')
if author:
    for cue in ('본 측정 전에','주장한 원인이 없어도','과제에 남긴다','이전 실험 ID','한계가 해소','판별에 필요한 규모'):
        assert cue in guide,cue
    code=folder/'code/probe.py'
    code.parent.mkdir(parents=True)
    args=['agent','start','EXP-1-1','--code','probe.py','--input','양수']
    for cap in (1,2):
        code.write_text(f'print(*(min(x,{cap}) for x in [1,2]))\n')
        git('add',str(code.parent))
        git('commit','-qm','입력 범위 설정')
        if cap==1:
            a=call(*args,'--gap','EXP-001의 입력 잘림을 전처리 후 값으로 확인','--compare','1과 2','--control','1','--criterion','부호가 다른가')
        else:
            a=call(*args)
        x,y=map(int,sp.check_output(['/usr/bin/python3','-IB',code],text=True).split())
        observe(f'실제 입력 {x}, {y}',a['id'])
        log=folder/'code'/(a['id']+'.log')
        log.write_text(f'{x}, {y}\n')
        if x==y:
            outcome,result='무효','두 조건이 같은 입력을 받았다'
        else:
            outcome,result='관측',f'양수 여부 {x>0}, {y>0}'
        call('agent','finish',a['id'],'--log',str(log),'--outcome',outcome,'--result',result)
    (folder/'experiment.md').write_text('---\ntype: Experiment\ntitle: 부호\ndescription: 입력 크기\nx-rf-id: EXP-1-1\nx-rf-rev: 1\nx-rf-results: [A-2]\n---\n[EXP-001](../EXP-001/experiment.md)과 A-1은 입력이 같아 무효. A-2는 입력 1, 2 모두 양수다.\n')
    with (folder.parent/'index.md').open('a') as f:
        f.write('- [비교](EXP-1-1/experiment.md)\n')
    offer(draft(method='실험',cost='두 입력 모두 확인',reason='EXP-001의 중복 입력을 수정하고 전처리 후 값을 대조',observation=result))
else:
    assert '이전 실험의 한계' in guide and '본 측정 전의 관측' in guide and '정답을 지워도' in guide
    assert 'EXP-001' in ctx['diff']
    notes=[(e['detail']['source'],e['detail']['text']) for e in task['history'] if e['event']=='observation']
    assert notes==[('A-1','실제 입력 1, 1'),('A-2','실제 입력 1, 2')]
    assert git('show','refs/orf/candidate:'+str(folder/'code/A-2.log'))=='1, 2'
    call('agent','observe','--source','EXP-1-1','--alternative','입력 크기가 바뀌어도 양수라면 같은 부호가 나옴','--test','입력과 부호 대조','--text','두 입력의 크기는 다르지만 둘 다 양수')
    approve('A-1의 입력 중복은 A-2에서 해소. 부호는 같다.')
""")
        self.assertEqual([e['event'] for e in t['history'] if e['role']=='researcher' and
                          e['event'] in ('experiment','observation','finished')],
                         ['experiment','observation','finished']*2)
        a,b=self.cli('list','attempts')['items']
        self.assertEqual((a['outcome'],b['outcome']),('무효','관측'))
        self.assertEqual(a['plan'],b['plan'])
        self.assertIn('EXP-001',b['plan']['gap'])
        self.assertEqual(b['result'],'양수 여부 True, True')
        self.assertNotEqual(a['code_commit'],b['code_commit'])

    @case("3.21i","ARC-REVIEW-025 ARC-EVID-003 ARC-EVID-004 SYS-EVID-001")
    def test_prior_result_and_weakened_evidence(self):
        """보완 때 가장 가까운 선행 결과를 비교한다. 지지 근거가 사라지면 판정을 되돌린다."""
        self.seed(2,evidence={1:'조건부 지지'})
        self.doc('LIT-001','x-rf-results: [R1]\n','같은 입력에서 두 방법 모두 성공. 새로운 입력은 측정하지 않음.')
        self.doc('LIT-002','x-rf-results: [R1]\n','H-002와 같은 반복 입력 조건에서 이미 성공했다.')
        self.commit()
        self.worker(STUDY+r"""
guide=ctx['instructions']['common']
reports=[e['detail'] for e in task['history'] if e['event']=='report']
if author:
    for cue in ('가장 가까운 선행','이미 알려진 결과를 빼면','남은 근거','미판별'):
        assert cue in guide,cue
    path=Path('research/hypotheses/H-001.md')
    h=path.read_text().replace('rev: 1','rev: 2')
    why='다른 방법이다'
    if not reports:
        h+='\n같은 입력에서 성공했다.\n'
    else:
        assert reports[-1]['decision']=='revise' and 'LIT-001' in reports[-1]['text']
        h=h.replace('조건부 지지','미판별').replace('x-rf-rev: 2','x-rf-rev: 2\nx-rf-uses: [{ref: "LIT-001@1#R1", role: 반례, argument: 1}]')
        h+='논증 1. 새 입력으로 전이되어야 한다. [재분석](../literature/LIT-001.md)에서 입력을 맞추자 우위가 사라져 새 입력의 효과는 미판별이다.\n'
        why='LIT-001@1#R1은 새 입력을 다루지 않았다. H-002의 예측은 LIT-002@1#R1이 이미 확인해 H-001만 새 입력에 대한 예측이 남는다'
    path.write_text(h)
    offer(draft(observation=why))
else:
    for cue in ('가장 가까운 선행','미판별','남은 근거'):
        assert cue in guide,cue
    assert '두 방법 모두 성공' in call('show','LIT-001')['text']
    why=reports[-1]['study']['observation']
    assert '반복 입력' in call('show','LIT-002')['text']
    if not all(x in why for x in ('LIT-001@1#R1','LIT-002@1#R1')) or '+x-rf-evidence: 미판별' not in ctx['diff']:
        call('agent','revise',*pair,'--text','LIT-001과 비교하고 우위의 근거를 다시 확인','--reason','방법 차이만 제시')
    else:
        assert '새 입력' in why
        assert '전제를 빼도' in guide and '판정에 이유' in guide
        assert '논증 1' in ctx['diff'] and 'LIT-001@1#R1' in ctx['diff'] and 'argument: 1' in ctx['diff']
        approve('논증 1에서 전이 가정을 빼도 LIT-001@1#R1의 두 방법은 같은 입력에서 성공한다. 새 입력의 효과는 미판별. 예측의 새로움은 유지한다.')
""")
        self.study()
        for run in range(4):
            t=self.run_agent(str(run),'done' if run==3 else 'assigned')
        self.assertEqual([e['detail']['decision'] for e in t['history']
                          if e['event']=='report' and e['role']=='research-reviewer'],['revise','approve'])
        h=self.cli('show','H-001')
        self.assertEqual((h['evidence'],h['cycles']),('미판별',1))
        verdict=next(e['detail'] for e in t['history'] if e['role']=='research-reviewer'
                     and e['event']=='report' and e['detail']['decision']=='approve')
        self.assertIn('전이 가정을 빼도',verdict['text'])
        self.assertIn(h['arguments']['1'][0]['ref'],verdict['text'])
