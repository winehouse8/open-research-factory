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

    @case("6.01", "SYS-HAI-001 SYS-HAI-002 SYS-HAI-003 SYS-HAI-004 SYS-HAI-014 SYS-PICK-004 SYS-PICK-044 SYS-STORE-024")
    def test_dashboard(self):
        self.seed(2,questions=2,multi=True,order=[2,1],hold=(1,),evidence={1:'근거 상충',2:'조건부 지지'})
        self.worker("""
if author:submit()
else:call('agent','approve',*pair,'--checked','--text','판정 유지')
""")
        self.study()
        self.run_agent('write','assigned')
        self.run_agent('review','done')
        self.cli('set','active','H-002','false')
        browser(self,'dashboard',cause=self.cli('show','H-002')['restricted_by'])

    @case("6.02", "SYS-HAI-021 SYS-HAI-024 SYS-HAI-025 SYS-HAI-005 SYS-HAI-023 SYS-CLI-005 SYS-STORE-008")
    def test_sources(self):
        self.seed()
        self.doc('LIT-001','x-rf-results: [R1]\n','문헌 원본 판본')
        self.doc('EXP-001','','실험 원본 판본')
        self.doc('H-001','x-rf-questions: [Q-001]\nx-rf-evidence: 미판별\nx-rf-hold: false\n'
                 'x-rf-uses: [{ref: "LIT-001@1#R1", role: 전제}, {ref: "EXP-001@1", role: 반례}]\n',
                 '[문헌](../literature/LIT-001.md) [실험](../experiments/EXP-001/experiment.md) [질문](../questions/Q-001.md)')
        self.commit()
        self.worker("""
if author:submit('연구자 변경 부분')
else:call('agent','approve',*pair,'--checked','--text','판정 사유')
""")
        self.study()
        self.run_agent('write','assigned')
        t=self.run_agent('review','done')
        self.doc('EXP-001','','바뀐 실험',rev=2)
        self.commit()
        browser(self,'sources',base=t['base'],submitted=t['submitted'])

    @case("6.03", "ARC-FRAME-009 SYS-HAI-014 ARC-HAI-020 ARC-GOAL-018 ARC-CLI-001 SYS-CLI-022")
    def test_ui_settings(self):
        self.cli('set','scope','--text','기존 범위')
        previous=self.cli('show','settings')
        browser(self,'settings',version=previous['version'])
        s=self.cli('show','settings')
        self.assertEqual(s['scope'],'새 범위')
        self.assertEqual(s['version'],previous['version']+1)
        proposal=self.cli('show','P-1')
        self.assertEqual((proposal['text'],proposal['version'],proposal['cancelled']),('보완한 질문?',3,True))
        self.cli('set','scope','--text','변경',token=READ,fail=True)

    @case("6.04", "SYS-HAI-015 SYS-HAI-016 SYS-HAI-017 SYS-HAI-018 ARC-FRAME-010 ARC-CYCLE-029")
    def test_inbox(self):
        self.seed()
        self.worker("""
for what in ['접근 필요','발행 여부']:
    call('agent','request','--text',what,'--reason','자료 부족','--resume','원문 확인 후 재개')
call('agent','report','--text','대기')
""")
        self.study()
        self.run_agent('ask','assigned')
        browser(self,'inbox')
        self.cli('reply','R-1','--text','반복',fail=True)
        self.assertEqual(self.cli('show','R-1')['answer'],'동의')
        self.assertEqual(self.cli('show','R-2')['answer'],'거절')
        self.assertIsNone(self.task()['problem'])
        self.assertEqual(len([e for e in self.task()['history'] if e['event']=='reply']),2)
