"""합성 역할 프로세스. ORF CLI와 과제의 로컬 파일만 사용한다."""
import json
import os
from pathlib import Path
import subprocess as sp
import time


def call(*args,fail=False):
    p=sp.run([os.environ['ORF_BIN'],*map(str,args),'--json'],text=True,capture_output=True)
    data=json.loads(p.stdout)
    assert (p.returncode!=0)==fail and data['ok']!=fail, (args,data.get('error'))
    return data['error'] if fail else data.get('data')


def git(*args):
    return sp.check_output(['git',*args],text=True).strip()


def synthetic_study(message):
    report=dict(method='합성 표본 재분석',reason='중복 집계 확인',cost='예시 표본 대조',
                evidence='과제의 합성 입력',counter='표본 독립성 미확정',observation=message,
                limit='합성 표본에 한정',next='추가 제안 없음')
    # 기본 합성 자료의 두 가설을 비교한다. 과학적 판단을 바꾸는 시험은 직접 비교를 제출한다.
    h=task['focus']
    other={'H-001':'H-002','H-002':'H-001'}.get(h)
    if other and Path('research/hypotheses/'+other+'.md').exists():
        rows=Path('research/ranking.md').read_text().splitlines()
        report['pairs']={h:{}}
        for axis,why in [('importance','적용할 수 있는 범위 유지'),('novelty','기존 결과와의 차이 유지')]:
            row=next(r for r in rows if r.startswith('x-rf-'+axis+':'))
            a,b=sorted([h,other],key=row.index)
            report['pairs'][h][axis]=f'{a} > {b} | {why}'
    if task['action'].startswith('discover-'):
        report['discovery']=dict(scope='합성 자료 목록',prior='과제 기록과 비교',
                sources=[dict(url='https://example.invalid/sample',limit='합성 자료')])
    return report


def submit(message='분석 결과',path='research/index.md'):
    with open(path,'a') as f:
        f.write('\n'+message+'\n')
    git('add',path)
    git('commit','-qm',message)
    call('agent','submit',git('rev-parse','HEAD'),'--text',message,'--study',json.dumps(synthetic_study(message)))


def wait_for_input(msg):
    call('agent','request','--text','합성 자료 요청','--reason','독립 표본 필요','--resume','수신')
    call('agent','report','--text',msg)


def observe(msg,source='sample@1'):
    call('agent','observe','--source',source,'--text',msg)


def revise():
    call('agent','revise',task['base'],task['submitted'],'--text','독립 대조군을 추가하세요','--reason','동일 표본 중복')


ctx=call('agent','context')
task=ctx['task']
author=task['role']=='researcher'
pair=[task['base'],task['submitted']]
