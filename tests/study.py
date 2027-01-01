"""합성 연구실의 역할이 계획과 근거를 제출하는 공통 동작."""
import re

def draft(**kw):
    return dict(method='재분석', cost='기존 2건 대조',reason='독립 표본으로 반복 여부를 구별',evidence='기존 보고와 대조',
                counter='대체 설명은 표본 편향',observation='추가 효과 미판별',limit='독립 표본 부족',
                next='현 조건의 새 가설 없음') | ({'discovery':synthetic_study('')['discovery']} if task['action'].startswith('discover-') else {}) | kw

def offer(study,fail=False):
    git('add','research')
    if git('status','--porcelain'):
        git('commit','-qm','기록과 근거 정리')
    return call('agent','submit',git('rev-parse','HEAD'),'--text',study['observation'],
                '--study',json.dumps(study,ensure_ascii=False),fail=fail)

def approve(message='원본과 반례, 한계와 기록 규칙을 대조했다',*extra,fail=False):
    return call('agent','approve',*pair,'--checked','--text',message,*extra,fail=fail)

def add_doc(uid,title,meta,body,*,description=None):
    folder,kind={'Q':('questions','Question'),'H':('hypotheses','Hypothesis'),'LIT':('literature','Literature')}[uid.split('-')[0]]
    d=Path('research')/folder
    p=d/(uid+'.md')
    index=d/'index.md'
    prefix=f'- [{uid}]({uid}.md) — '
    if not p.exists():
        with index.open('a') as f:
            f.write(prefix+title+'\n')
    elif description is not None:
        # 보완으로 제목이 바뀌면 색인의 같은 항목도 함께 바꾼다.
        index.write_text(''.join(prefix+title+'\n' if line.startswith(prefix) else line
                                 for line in index.read_text().splitlines(True)))
    if description is None:
        description=title
    else:
        title=json.dumps(title,ensure_ascii=False)
        description=json.dumps(description,ensure_ascii=False)
    p.write_text(f'---\ntype: {kind}\nx-rf-id: {uid}\nx-rf-rev: 1\ntitle: {title}\ndescription: {description}\n{meta}---\n{body}\n')

def create_hyp(uid,ref='Q-001',direction='평균 증가',parent=None):
    h=dict(condition='같은 예산',control='무작위',prediction=direction,against='평균 감소',alternative='표본 수 차이',origin=parent or task['id'])
    meta=f'x-rf-assessment: 표본을 바꿔도 효과가 남는지 확인해야 한다.\nx-rf-questions: [{ref}]\nx-rf-hold: false\nx-rf-evidence: 미판별\n'
    add_doc(uid,'중복 제거와 '+direction,meta,'[질문](../questions/'+ref+'.md)\n'+'\n'.join(h.values())+
          (f'\n[출발 가설]({parent}.md)' if parent else ''))
    return h

def ranking(importance,novelty):
    p=Path('research/ranking.md')
    s=p.read_text()
    for axis,ids in [('importance',importance),('novelty',novelty)]:
        s=re.sub('x-rf-'+axis+': .*','x-rf-'+axis+': '+json.dumps(ids),s)
    p.write_text(s)
