import json
import time
from urllib.request import Request, urlopen
from lab import Lab,case,ROOT,READ


class EndToEnd(Lab):
    stage='B'

    descriptions = {
        'Q-001': ('Q-001 · 반복 관측은 평균을 어떻게 바꾸나?', '같은 표본을 여러 번 센 결과와 한 번만 센 결과를 비교한다.'),
        'H-001': ('H-001 · 중복을 제거해도 평균이 4 이상이다', '고유 표본의 평균을 기준으로 다음 실험을 고른다.'),
        'EXP-001': ('표본별 관측값과 평균', '실험에서 같은 표본이 두 번 수집됐다.'),
    }

    def launch_two(self,other=8):
        self.seed()
        self.doc('EXP-001','x-rf-results: [raw, mean]\n',
                 '표본 '+json.dumps([['A',2],['A',2],['B',other]])+f'\n평균 {7 if other==4 else 1}\n')
        self.commit()
        self.worker((ROOT/'tests/research.py').read_text(),automatic=True,ORF_FAULT='after_merge',director="""
if ctx['ongoing']['total'] or ctx['recent']['total']>=2:
    call('agent','defer','--reason','같은 표본의 독립성 확인 중','--resume','다음 표본')
else:
    call('agent','strategy','--text','먼저 중복을 제거하고 독립 표본을 대조한다')
    why='표본이 독립적인지 확인'
    if ctx['recent']['total']:
        assert ctx['recent']['items'][0]['stage']=='done'
        assert any(x['reviewed'] and x['task']=='T-1' for x in ctx['updates']['items'])
        old=call('show','T-1','--history')
        assert any(e['detail'].get('decision')=='revise' for e in old['history'])
        mean=call('show','EXP-001')['text'].split('평균 ')[-1].splitlines()[0]
        why='평균 '+mean+'에 따른 후속 대조'
    call('agent','assign','exploit','--target','H-001','--question','독립 표본의 평균은 4 이상인가?',
         '--reason',why,'--observation','독립 표본의 평균이 4 미만')
""")
        self.cli('set','mode','running')
        try:
            self.assertEqual(self.server.wait(timeout=14),86)
        except Exception:
            self.fail((self.base/'server.log').read_text()[-800:]+' '+str(self.task())[-350:])
        first=self.git('rev-parse','main')
        self.start(automatic=True,ORF_WORKER=str(self.base/'actor'))
        self.assertEqual(self.task()['candidate'],first)
        self.assertEqual(self.cli('show','H-001')['cycles'],1)
        deadline=time.monotonic()+5
        while self.cli('status')['tasks']<2:
            self.assertLess(time.monotonic(),deadline)
            time.sleep(.05)
        t=self.await_task(lambda t:t['stage']=='done','T-2',timeout=10)
        self.cli('set','mode','paused')
        self.assertEqual(t['choice']['commit'],first)
        self.assertIn('평균 '+('5' if other==8 else '3'),t['choice']['reason'])
        self.assertEqual(self.cli('show','H-001')['cycles'],2)
        self.assertEqual(self.cli('status')['tasks'],2)
        self.assertEqual(self.cli('status')['runs'],6)
        self.assertEqual(self.git('rev-list','--count','--merges','main'),'2')
        return first

    @case("2.13", "SYS-PICK-059 ARC-PICK-060 ARC-FRAME-019 SYS-CYCLE-009 SYS-CYCLE-021 ARC-CYCLE-034 ARC-CYCLE-037 ARC-STORE-007 SYS-STORE-008 ARC-STORE-011 ARC-STORE-001 ARC-REVIEW-019")
    def test_second_depends_on_first(self):
        first=self.launch_two()
        t=self.task()
        self.assertEqual([e['role'] for e in t['history'] if e['event']=='started'],
                         ['researcher','research-reviewer']*2)
        versions=[e['detail']['commit'] for e in t['history'] if e['event']=='registered']
        self.assertEqual(len(set(versions)),2)
        self.assertFalse((self.base/'state/copies/demo/T-1').exists())
        self.assertIn('평균 4',self.cli('show','EXP-001','--at',versions[0])['text'])
        self.assertIn('평균 5',self.cli('show','EXP-001','--at',versions[1])['text'])
        self.assertIn('평균 1',self.cli('show','EXP-001@1#mean')['text'])
        self.assertIn('평균 5',self.cli('show','EXP-001@2#mean','--at',first)['text'])
        self.assertNotIn('cyclememory',self.git('ls-tree','-r','--name-only','main'))
        self.assertIn('대조군 확대', self.cli('show','EXP-2-1')['text'])
        self.assertEqual(self.cli('show','EXP-2-1')['uses'][0]['ref'],'EXP-001@2#mean')
        self.assertEqual(self.cli('show','H-001')['version'],3)
        self.assertNotIn('중복 집계함',str(self.task('T-2')))
        self.assertEqual(self.git('status','--porcelain'),'')
        with self.subTest(variant='lower'):
            alternate=EndToEnd()
            try:
                alternate.setUp()
                alternate.launch_two(other=4)
                self.assertIn('경계값 재측정',alternate.cli('show','EXP-2-1')['text'])
                self.assertNotIn('대조군 확대',alternate.cli('show','EXP-2-1')['text'])
            finally:
                alternate.doCleanups()

    @case("2.14", "SYS-HAI-006 SYS-HAI-007 SYS-CYCLE-003 SYS-CYCLE-021 SYS-CYCLE-009 SYS-CLI-004 SYS-CLI-005")
    def test_web(self):
        self.launch_two()
        def rendered(path):
            req=Request(self.url+path,headers={'Authorization':'Bearer '+READ})
            text=urlopen(req,timeout=5).read().decode()
            self.assertNotIn(READ,text)
            return text
        home=rendered('/?lab=demo')
        self.assertIn(str(self.root),home)
        self.assertIn('2회',home)
        self.assertIn('H-001',home)
        self.assertIn('중복을 제거해도 평균이 4 이상이다',home)
        self.assertNotIn('선택 가능한 연구가 없습니다',home)
        t=self.task()
        page=rendered('/?lab=demo&id=T-1')
        self.assertIn('같은 표본을 중복 집계함',page)
        events=t['history']
        positions=[page.index(f'data-seq="{r["seq"]}" data-event="{r["event"]}"') for r in events]
        self.assertEqual(positions,sorted(positions))
        self.assertIn(t['candidate'],page)
        for e in events:
            if e['event']=='registered':
                url=e['links'][0]['url']
                self.assertIn(e['detail']['commit'],url)
                self.assertIn(url.replace('&','&amp;'),page)
                self.assertIn(e['detail']['commit'],rendered(url))
        self.assertIn('대조군 확대',rendered(self.cli('show','EXP-2-1')['url']))
        second=rendered('/?lab=demo&id=T-2')
        obs=next(e for e in self.task('T-2')['history'] if e['event']=='observation')
        self.assertEqual(obs['detail']['source'],'EXP-001@2#mean')
        proof=self.cli('show',obs['detail']['source'],'--at',t['candidate'])
        self.assertEqual(proof['commit'],t['candidate'])
        self.assertIn(proof['url'], [link['url'] for link in obs['links']])
        self.assertIn(proof['url'].replace('&','&amp;'),second)
        self.assertIn('평균 5',rendered(proof['url']))
