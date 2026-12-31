"""모델을 호출하지 않고 두 실행의 권한, 통신, 실제 Git 반영을 확인한다."""
from lab import Lab, case, ROOT
from test_web import browser


class NativeAgent(Lab):
    @case("3.10b", "ARC-FRAME-015 ARC-FRAME-016 ARC-CYCLE-001 ARC-FRAME-013 ARC-METHOD-006")
    def test_codex_worker(self):
        self.seed()
        exe=self.base/'codex-mock'
        exe.write_text("""#!/usr/bin/python3 -IB
import sys
if sys.argv[1:]==['login','status']:
    print('Logged in using ChatGPT')
    sys.exit()
"""+(ROOT/'tests/actor.py').read_text()+"""
assert sys.argv[1]=='exec' and '--ephemeral' in sys.argv
assert 'web_search="live"' in sys.argv and 'shell_tool' not in sys.argv
assert 'default_permissions="orf"' in sys.argv and 'permissions.orf.network.enabled=true' in sys.argv
assert 'agent context' in sys.argv[-1] and ctx['instructions']['extra']=='추가 안내'
assert os.environ['ORF_TOKEN'] not in str(sys.argv) and os.environ['ORF_TOKEN']!='synthetic-private-operator'
assert 'agent submit' in sys.argv[-1] and 'agent approve' in sys.argv[-1]
policy=next(a for a in sys.argv if a.startswith('permissions.orf.filesystem='))
assert '":minimal"="read"' in policy
assert ('"."="write"' if author else '"."="read"') in policy
for name,expected in [('shared tools',True),('author tools',author)]:
    directory=str(Path(sys.argv[0]).parent/name)
    assert (directory in os.environ['PATH'].split(os.pathsep))==expected, name
    assert ((json.dumps(directory)+'="read"') in policy)==expected, name
    assert (directory in policy)==expected, name
assert all('danger-full-access' not in v for v in sys.argv)
call('set','mode','paused',fail=True)
if author:
    call('agent','approve',task['base'],task['base'],'--checked','--text','거절',fail=True)
    submit('자율 조사 기록')
else:
    call('agent','submit',task['submitted'],'--text','거절',fail=True)
    call('agent','approve',*pair,'--checked','--text','독립 검토')
""")
        exe.chmod(0o700)
        common,private=self.base/'shared tools',self.base/'author tools'
        common.mkdir()
        private.mkdir()
        self.start(ORF_WORKER='codex', ORF_CODEX=str(exe),
                   ORF_TOOLS=str(common), ORF_RESEARCHER_TOOLS=str(private))
        self.cli('set','mode','running',fail=True)
        browser(self,'model',button='기존 Codex 구독 연결',connected='연결됨 · Codex')
        for role in ['researcher','research-reviewer']:
            self.cli('set','instructions',role,'--text','추가 안내')
        self.study()
        nested=common/'sub'
        nested.mkdir()
        for role,stage in [('author','assigned'),('review','done')]:
            private.rmdir()
            private.symlink_to(nested)
            self.assertIn('도구 폴더',self.pulse(role+'-nested',fail=True))
            private.unlink()
            private.mkdir()
            self.run_agent(role,stage)
        self.assertIn('자율 조사 기록',self.git('show','main:research/index.md'))
