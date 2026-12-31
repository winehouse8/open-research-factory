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
    return data.get('data')


def git(*args):
    return sp.check_output(['git',*args],text=True).strip()


def submit(message='분석 결과',path='research/index.md'):
    with open(path,'a') as f:
        f.write('\n'+message+'\n')
    git('add',path)
    git('commit','-qm',message)
    call('agent','submit',git('rev-parse','HEAD'),'--text',message)


def observe(msg,source='sample@1'):
    call('agent','observe','--source',source,'--text',msg)


def revise():
    call('agent','revise',task['base'],task['submitted'],'--text','독립 대조군을 추가하세요','--reason','동일 표본 중복')


ctx=call('agent','context')
task=ctx['task']
author=task['role']=='researcher'
pair=[task['base'],task['submitted']]
