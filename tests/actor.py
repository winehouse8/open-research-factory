"""합성 역할 프로세스. ORF CLI와 과제의 로컬 파일만 사용한다."""
import json
import os
from pathlib import Path
import subprocess as sp
import time


def request(*args):
    p=sp.run([os.environ['ORF_BIN'],*map(str,args),'--json'],text=True,capture_output=True)
    data=json.loads(p.stdout)
    assert (p.returncode==0)==data['ok'], args
    # 서버를 강제 종료하는 복구 시험에서는 이미 부모를 잃은 실행이 응답을 받을 수 없다.
    if data.get('error')=='로컬 API 연결 실패' and os.getppid()==1:
        raise SystemExit('시험 서버 종료')
    return data


def call(*args,fail=False):
    data=request(*args)
    assert data['ok']!=fail, (args,data.get('error'))
    return data['error'] if fail else data.get('data')


def defer_during_work(reason,resume):
    # 다른 역할의 보고가 먼저 도착하면 보류가 거절되고 새 판단이 시작된다.
    data=request('agent','defer','--reason',reason,'--resume',resume)
    if data['ok']:
        assert data['data']['deferred']
        return
    row=call('list','rejected')['items'][0]
    assert row['round']==call('status')['director_runs'] and row['action']=='defer'
    assert row['reason']==data['error'] and '변경' in row['reason'], data['error']


def git(*args):
    return sp.check_output(['git',*args],text=True).strip()


def prior_work():
    return dict(scope='합성 자료 목록',prior='과제 기록과 비교',implementation='합성 입력만 비교한다',
                sources=[dict(url='https://example.invalid/sample',limit='합성 자료')])

def synthetic_study(message):
    report=dict(method='합성 표본 재분석',reason='중복 집계 확인',cost='예시 표본 대조',
                evidence='과제의 합성 입력',counter='표본 독립성 미확정',observation=message,
                limit='합성 표본에 한정',next='추가 제안 없음')
    if task['action'].startswith('discover-'):
        report['discovery']=prior_work()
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
