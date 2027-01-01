"""합성 주제와 자료 범위만 고정한다. 분석·연구 제안·독립 판정은 실제 구독 모델이 작성한다."""
def ask(prompt,keys):
    prompt+='\n아래 키만 포함한 JSON 객체 한 개로 답한다. 모든 값은 비어 있지 않은 한국어 문자열이다. 띄어쓰기를 지키고 줄바꿈은 하지 않는다. 마크다운, 코드 블록, 긴 인용은 제외한다.\n'+keys
    result=call('agent','infer','--text',prompt)
    assert result['provider']=='codex'
    text=result['answer']
    data=json.loads(text[text.index('{'):text.rindex('}')+1])
    assert all(isinstance(data[k],str) and data[k].strip() for k in keys.split()),list(data)
    return data

def cite(j):
    return f'LIT-1-{j}@1#R1'

def previous():
    known=[]
    for uid in ('Q-1-1','H-2-1','LIT-1-1','LIT-1-2'):
        if uid=='H-2-1' and n<3 or n==1:continue
        ref=uid+'@1'
        row=call('show',ref,'--at',ctx['commit'])
        assert row['id']==uid
        known.append(ref+' '+row['text'].partition('\n---\n')[2][:800])
        if author:observe('앞선 검토 판본 확인',ref)
    return '\n'.join(known) or '기존 기록 없음'

def collect():
    assert '독립성' in ctx['intent']
    assert '공개된 논문의 결과' in ctx['instructions']['extra']
    known=previous()
    if n==1 and not reports:
        assert len(ctx['proposals'])==1 and ctx['proposals'][0]['source']==sources[0]['url']
        call('agent','proposal',ctx['proposals'][0]['id'],'--use','yes','--reason','학습 자료와 평가 자료 간 중복 검토')
    if n in (2,3):assert task['target']=='Q-1-1'
    assert not task['focus']
    goal={1:'서로 다른 접근을 대조하고 두 방법을 바꿔도 중요한 독립적인 연구 질문을 한 개 제시하라. problem은 의문문이며 gap은 왜 기존 결과만으로 답할 수 없는지, decision은 답에 따라 어떤 판단이 바뀌는지, scope는 적용 범위다.',
          2:'기존 Q-1-1에 답하기 위한 창의적이지만 측정 가능한 예측을 한 개 제안하라. condition은 조건, control은 대조군, prediction은 관찰 지표와 방향, against는 구체적 반증 관측, alternative는 대체 설명이다.',
          3:'Q-1-1과 H-2-1이 이미 있다. 원문과 기존 예측을 대조해 추가로 독립적인 예측을 제안할 가치가 있는지, 아니면 기존 예측의 후속 연구인지 next에 근거와 함께 답하라. 가능성 검토만 하고 새 가설은 등록하지 않는다.',
          4:'이전 질문과 가설에 쓰인 근거를 다시 확인하고 새 접근에서 별도 추적할 만한 연구 질문이 더 있는지 판단을 next에 적어라. 이번에는 추가 등록 없이 검토 결과만 남긴다.'}[n]
    old='첫 제출'
    if reports:
        old=json.dumps(dict(draft=next(r['study'] for r in reversed(reports) if 'study' in r),
                            feedback=[r['text'] for r in reports if r.get('decision')=='revise']),
                       ensure_ascii=False)
    if n in (1,2):
        goal+=' HAI에서 처음 읽는 사람에게 보여 줄 title과 description을 서로 다르게 쓴다. 제목으로 질문이나 예측을 바로 알 수 있게 하고, 설명에 배경과 비교 대상을 밝힌다. 설명만 보고도 실제 관측과 앞으로 검증할 제안을 구분할 수 있게 한다.'
    prompt=f"""공개 원문을 직접 확인한 일부 구간과 검토된 연구실 기록을 비교한다. 합성 연구실에서 반복 관측의 독립성을 조사한다.
{goal}
a와 b에 각각 Lee와 Barz 논문에서 실제 관측한 결과를 요약하고, aLimit와 bLimit에 각각의 해석상 한계를 적는다. 논문별 한 문장, 수치 추측 금지. comparison에는 기존 기록의 유무와 두 결과가 서로 보완하는 점, next에는 연구 목적에 비춰 질문의 전제를 유지하거나 바꿀 이유와 새 질문이나 가설을 제안할 가치가 있는지 쓴다. 과장된 인과 추론은 하지 않는다.
각 논문의 평가 지표와 관측 범위를 구분한다. 중복 제거가 표본의 독립성을 보장한다고 가정하지 않는다. 두 연구가 직접 검증하지 않은 설명은 앞으로 검증할 예측으로 한정하고 무엇을 비교해야 판별할 수 있는지 명시한다.
직전 제출과 검토 의견 {old}
보완할 때는 지적받은 문제를 해결하고, 이미 고친 점은 유지한다.
기록
{known}
발췌
{excerpts}"""
    keys='a aLimit b bLimit comparison next'
    if n in (1,2):keys+=' title description'
    if n==1:keys+=' problem scope decision gap'
    if n==2:keys+=' condition control prediction against alternative'
    d=ask(prompt,keys)
    literature={}
    for j,k in enumerate(['a','b'],1):
        s=sources[j-1]
        observe(d[k],s['url'])
        if n==1:
            uid=f'LIT-1-{j}'
            item=dict(ref='R1',edition=s['version'],position=s['pages'],scope='원문 일부',claim=d[k],limits=d[k+'Limit'])
            literature[uid]=[item]
            # 첫 검토에서 독립적인 오류 발견을 확인하기 위한 유일한 고의 누락.
            url=s['url'] if reports or j==1 else '원문 주소 미기재'
            add_doc(uid,s['label'],'x-rf-results: [R1]\n',url+'\n'+s['version']+' '+s['pages']+'\nR1 '+d[k]+'\n한계 '+d[k+'Limit'])
    details=dict(method='공개 원문과 누적 기록 대조',reason='관측의 독립성 확인',cost='논문 두 편의 원문 일부',
        discovery=dict(scope='Lee와 Barz의 공개 논문 · 지정한 구간',prior=d['comparison'],
            sources=[dict(url=s['url'],limit=d[k]) for s,k in zip(sources,['aLimit','bLimit'])]),
        evidence=d['a']+' '+d['b'],counter=d['bLimit'],observation=d['comparison'],limit=d['aLimit']+' '+d['bLimit'],next=d['next'],literature=literature)
    refs='x-rf-uses: [{ref: "LIT-1-1@1#R1", role: 전제, argument: 1}, {ref: "LIT-1-2@1#R1", role: 전제, argument: 1}]\n'
    links='\n'.join(f'[{cite(j)}](../literature/LIT-1-{j}.md)' for j in (1,2))
    if n==1:
        q={k:d[k] for k in ('problem','scope','decision','gap')}
        add_doc('Q-1-1',d['title'],refs,'\n'.join(q.values())+'\n'+links,description=d['description'])
        details['questions']={'Q-1-1':dict(q,independent=True)}
    if n==2:
        h={k:d[k] for k in ('condition','control','prediction','against','alternative')}
        h['origin']='Q-1-1@1'
        add_doc('H-2-1',d['title'],refs+'x-rf-assessment: '+json.dumps(d['comparison']+' '+details['limit'],ensure_ascii=False)+'\nx-rf-questions: [Q-1-1]\nx-rf-evidence: 미판별\nx-rf-hold: false\n',
            '[Q-1-1@1](../questions/Q-1-1.md)\n'+'\n'.join(h.values())+'\n'+links,description=d['description'])
        ranking(['H-2-1'],['H-2-1'])
        details['hypotheses']={'H-2-1':h}
        details['pairs']={'H-2-1':{'importance':'비교 상대 없음','novelty':'비교 상대 없음'}}
    if n>2:
        uid=f'LIT-{n}-1'
        item=dict(ref='comparison',edition='공개 원문 2편',position='각 원문의 아래 위치',scope='원문 일부',limits=details['limit'],claim=d['comparison'])
        add_doc(uid,'누적 기록과 대조 '+str(n),refs+'x-rf-results: [comparison]\n',links.replace('../literature/','')+'\n'+
              '\n'.join(s['url']+' '+s['pages'] for s in sources)+'\n[질문](../questions/Q-1-1.md) [가설](../hypotheses/H-2-1.md)\n'+
              d['comparison']+'\n'+details['limit']+'\n'+d['next'])
        details['literature']={uid:[item]}
    offer(details)

def evaluate():
    assert task['submitted'] and ctx['diff'] and reports
    assert task['base']==ctx['commit']
    summary=reports[-1]['study']
    prompt=f"""제공된 구간과 실제 변경을 대조해 검토한다. next에서 질문을 유지하거나 바꾸는 이유가 관측과 한계에 맞는지 살핀다. 새 제안은 필수가 아니다. 전제와 주장이 모순되거나 첫 등록 문헌의 원문 주소가 빠진 경우 revise를 선택한다. 그 밖에 중요한 오류가 없는 한 approve를 선택하고 사소한 의견은 권고로 둔다. status에는 approve 또는 revise 한 단어, reason에는 근거를 짧게 남긴다.
질문과 가설은 제목과 설명이 본문과 맞는지도 확인한다. 문헌의 직접 관측과 미검증 예측을 구분한다. 발굴을 위한 제안의 검토이며 예측이 참이라는 승인이 아니다. 가설이 하나뿐이면 비교 상대 없음이 옳다.
기존 기록 {previous()}
공개 논문 자료 {excerpts}
보고 {json.dumps(summary,ensure_ascii=False)}
검토할 두 커밋 {pair}
변경 {ctx['diff']}"""
    verdict=ask(prompt,'status reason')
    decision=verdict['status'].strip().lower()
    assert decision in ['revise','approve']
    if decision=='revise':
        call('agent','revise',*pair,'--text',verdict['reason'],'--reason',verdict['reason'])
    else:
        if n==1:assert all(s['url'] in ctx['diff'] for s in sources),'원문 누락을 검토자가 인식하지 못함'
        if n==2:assert summary['pairs']['H-2-1']=={'importance':'비교 상대 없음','novelty':'비교 상대 없음'}
        approve(verdict['reason'],*(['--rank-checked'] if n==2 else []))

n=int(task['id'][2:])
reports=[e['detail'] for e in task['history'] if e['event']=='report']
excerpts=json.dumps(sources,ensure_ascii=False)
if author:collect()
else:evaluate()
