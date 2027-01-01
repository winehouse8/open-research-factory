# tests/actor.py와 함께 별도 프로세스에서 실행하는 결정론적 연구 판단.
# 원자료, 검토할 제출본과 앞선 연구 결과는 매번 현재 실행의 CLI에서 읽는다.
import re


def document(uid, revision):
    return call('show',uid,'--at',revision)


def value(doc):
    return float(re.search(r'^평균 (.+)$',doc['text'],re.M).group(1))


def raw():
    original=call('show','EXP-001@1#raw')
    return json.loads(original['text'].split('표본 ')[1].splitlines()[0])


def link_result(uid,revision,result,note):
    h=Path('research/hypotheses/H-001.md')
    text=h.read_text()
    prefix,_,body=text[4:].partition('\n---\n')
    prefix=re.sub(r'x-rf-rev: \d+', f"x-rf-rev: {revision+1}",prefix)
    prefix=re.sub(r'\nx-rf-uses: .*','',prefix)
    citation=f'{uid}@{result}'
    prefix+=f'\nx-rf-uses: [{{ref: "{citation}", role: 전제, argument: 1}}]'
    h.write_text(f"---\n{prefix}\n---\n{body}\n{note} [{citation}](../experiments/{uid}/experiment.md)\n")


def deliver(message):
    git('add','research')
    git('commit','-qm',message)
    study=synthetic_study(message)
    study.update(evidence='EXP-001@1#raw 표본별 관측',reason='표본별 평균과 경계값을 대조')
    call('agent','submit',git('rev-parse','HEAD'),'--text',message,'--study',json.dumps(study))


def comparison(mean):
    return '대조군 확대' if mean>=4 else '경계값 재측정'


def analyze():
    samples=raw()
    fixed=any(e['detail'].get('decision')=='revise' for e in task['history'])
    x=list(dict(samples).values()) if fixed else [n for k,n in samples]
    mean=sum(x)/len(x)
    observe(f'관측 {len(x)}개, 평균 {mean:g}','EXP-001@1#raw')
    old=call('show','EXP-001@1#raw')['text']
    text=old.replace('x-rf-rev: 1','x-rf-rev: 2')
    text=re.sub(r'^평균 .+$',f'평균 {mean:g}',text,flags=re.M)
    p=Path('research/experiments/EXP-001/experiment.md')
    p.write_text(text+f'\n독립 표본 수 {len(x)}. 입력은 [EXP-001@1#raw](experiment.md). 합성 자료로만 비교했다.\n')
    if not fixed:
        link_result('EXP-001',1,'2#mean','독립 관측으로 재분석')
    deliver(('표본 ID별 중복 제거' if fixed else '모든 행을 별도로 집계')+f' · 평균 {mean:g}')


def follow():
    assert not any(x['event']=='report' for x in task['history'])
    commit=ctx['commit']
    question=document('Q-001',commit)
    hypothesis=document(task['focus'],commit)
    assert hypothesis['id'] in question['related']
    ref=hypothesis['uses'][0]['ref']
    evidence=document(ref,commit)
    assert ref=='EXP-001@2#mean' and evidence['version']==2
    mean=value(evidence)
    choice=comparison(mean)
    observe(f'평균 {mean:g}에 따른 후속 비교 · {choice}',ref)
    uid=call('agent','record-id','EXP',1)['id']
    folder=Path('research/experiments')/uid
    folder.mkdir()
    (folder/'experiment.md').write_text(f"""---
type: Experiment
title: 관측값에 따른 후속 비교
description: 재분석 평균과 고정 기준 4를 대조한다.
x-rf-id: {uid}
x-rf-rev: 1
x-rf-results: [next]
x-rf-uses: [{{ref: "{ref}", role: 전제, argument: 1}}]
---
# 후속 비교

[{ref}](../EXP-001/experiment.md)에서 확인한 평균은 {mean:g}이다.
4 이상이면 대조군을 늘리고 그보다 작으면 경계값을 다시 측정한다.
실제 비교 결과는 **{choice}**다. 이 선택 자체가 실험 효능을 입증하지는 않는다.
""")
    with open(folder.parent/'index.md','a') as f:
        f.write(f'- [{uid}]({uid}/experiment.md) — 후속 비교\n')
    link_result(uid,2,'1#next','이전 관측을 이용한 후속 비교')
    deliver(choice)


def review():
    assert 'research/hypotheses/H-001.md' in ctx['diff']
    proposed=document('H-001',task['submitted'])
    source=proposed['uses'][0]['ref']
    doc=document(source,task['submitted'])
    observed=list(dict(raw()).values())
    expected=sum(observed)/len(observed)
    if source=='EXP-001@2#mean':
        if value(doc)!=expected:
            call('agent','revise',*pair,'--reason','같은 표본을 중복 집계함',
                 '--text','표본 ID마다 한 번만 집계하고 평균을 다시 계산하세요')
            return
        assert '독립 표본 수 2' in doc['text']
    else:
        assert doc['uses'][0]['ref']=='EXP-001@2#mean'
        assert comparison(expected) in doc['text']
    call('agent','observe','--source',source.split('@')[0],'--alternative','중복 관측으로 평균에 편향이 생김','--test','중복된 표본을 한 번씩만 세어 기준값을 계산',
         '--text',f'표본 {len(observed)}개 평균 {expected:g}과 본문 대조')
    call('agent','approve',*pair,'--checked','--text','원자료와 결과, 인용 판본과 저장소 구조를 확인함')


if not author:
    review()
elif document(task['focus'],ctx['commit'])['version']==1:
    analyze()
else:
    follow()
