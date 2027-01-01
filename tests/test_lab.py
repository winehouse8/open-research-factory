from lab import Lab, case


class Opening(Lab):
    @case("1.02", "SYS-FRAME-004 ARC-FRAME-019 SYS-STORE-006 ARC-RUN-013")
    def test_paused(self):
        self.assertEqual(self.git('remote'), '')
        state = self.cli('status')
        self.assertEqual((state['mode'],state['tasks'],state['runs']),('paused',0,0))
        self.assertIn('반복 관측', self.cli('show','intent')['text'])
        self.assertIn('연구 색인', self.cli('show','index')['text'])
        import subprocess as sp
        from lab import BIN, PI
        with sp.Popen([BIN,'serve','--state',self.base/'second-state','dup='+str(self.root)],
                      env=dict(self.env,ORF_TOKEN=PI),stdout=sp.PIPE,stderr=sp.PIPE) as p:
            try:
                self.assertFalse(p.stdout.readline())
                self.assertIn('사용 중',p.stderr.read().decode())
            finally:
                p.kill()

    @case("1.01", "ARC-FRAME-001 ARC-FRAME-007 ARC-FRAME-003")
    def test_layout(self):
        from lab import ROOT
        for directory in ('src','content','spec','tests','web'):
            self.assertTrue((ROOT/directory).is_dir())
        self.assertIn('Open Research Factory',self.web())
        for role in ['researcher','research-reviewer']:
            self.assertEqual(self.cli('show','instructions',role)['common'],
                             (ROOT/'content/prompts'/f'{role}.md').read_text())
        self.assertTrue(self.server.poll() is None)

    @case("1.03", "ARC-FRAME-005 SYS-GOAL-019 ARC-GOAL-020 SYS-STORE-013")
    def test_structure(self):
        (self.root/'research/experiments/index.md').unlink()
        self.commit()
        self.start()
        self.assertIn('experiments/index.md',self.cli('status')['problem'])
        (self.root/'research/experiments/index.md').write_text('# 실험\n')
        p = self.root/'intent.md'
        p.write_text(p.read_text().split('demo')[0]+' \n')
        self.commit()
        self.assertIn('intent.md',self.cli('status')['problem'])
        self.assertIn('intent.md',self.cli('show','selection',fail=True))
        self.assertIn('intent.md',self.cli('show','intent',fail=True))

    @case("1.04", "ARC-STORE-001 ARC-STORE-002 SYS-CLI-021 SYS-GOAL-019")
    def test_head(self):
        path = self.root/'intent.md'
        version = self.git('rev-parse','main')
        text = path.read_text()
        path.write_text(text+'PI 수정')
        result = self.cli('show','intent')
        self.assertEqual((result['commit'],result['text']),(version,text))
        latest = self.commit()
        self.git('switch','-qc','other',version)
        path.write_text(text+'stale')
        self.assertEqual(self.cli('show','intent')['text'],text+'PI 수정')
        self.assertEqual(self.cli('show','intent')['commit'],latest)

    @case("1.05", "ARC-STORE-017 ARC-STORE-018")
    def test_revision(self):
        self.seed()
        p=self.doc('LIT-001','x-rf-results: [R1]\n','최초 주장')
        original=self.commit()
        v=self.cli('show','Q-001')['commit']
        self.doc('LIT-001','x-rf-results: [R1]\n','최신 주장',2)
        self.commit()
        self.assertIn('최초 주장',self.cli('show','LIT-001','--at',v)['text'])
        self.assertIn('최신 주장',self.cli('show','LIT-001')['text'])
        self.assertEqual(self.cli('show','LIT-001@1#R1')['commit'],original)
        self.assertIn('판본',self.cli('show','LIT-001@5',fail=True))
        self.assertIn('본문',self.cli('show','Q-001')['text'])
        self.cli('show','LIT-001','--at','0'*40, fail=True)

    @case("1.06", "ARC-STORE-012 SYS-STORE-013")
    def test_frontmatter(self):
        self.seed(2)
        self.assertIsNone(self.cli('status')['problem'])
        p=self.root/'research/ranking.md'
        p.write_text(p.read_text()+'\n본문 x-rf-importance: [H-002, H-001]')
        base=self.commit()
        self.assertEqual(self.cli('show','H-001')['importance'],1)
        for old,new,filename,detail in [
                ('H-002','H-001','ranking.md','importance'),
                ('H-002','H-001','hypotheses/H-002.md','x-rf-id'),
                ('../questions/Q-001.md','missing.md','hypotheses/H-002.md','missing.md'),
                ('x-rf-hold: false','x-rf-hold: 8','hypotheses/H-001.md','x-rf-hold'),
                ('x-rf-hold: false','x-rf-hold: false\nx-rf-uses: [{ref: "H-002@3", role: 전제, argument: 1}]',
                 'hypotheses/H-001.md','H-002@3')]:
            file=self.root/'research'/filename
            file.write_text(file.read_text().replace(old,new))
            self.commit()
            reason=self.cli('status')['problem']
            self.assertIn(filename,reason)
            self.assertIn(detail,reason)
            self.assertIn('반복 관측',self.cli('show','intent')['text'])
            self.git('reset','--hard',base)
        f=self.root/'research/hypotheses/H-002.md'
        orig=f.read_text()
        for change in ['x-rf-hold: true','x-rf-uses: [{ref: "H-001@7", role: 전제, argument: 1}]']:
            f.write_text(orig.replace('x-rf-hold: false','x-rf-hold: false\n'+change)+'\n[근거](H-001.md)\n')
            self.commit()
            self.assertIn('H-002.md',self.cli('status')['problem'])
            self.assertIn('H-002.md',self.cli('show','H-002',fail=True))
            self.assertEqual(self.cli('show','Q-001')['id'],'Q-001')
            self.assertEqual(self.cli('show','H-001')['importance'],1)
            self.assertNotIn(('revisit','H-002'),self.choices())
            self.assertIn(('discover-question',None),self.choices())
        self.prefer='discover-question'
        self.cli('set','mode','running')
        self.assertEqual(self.pulse('unaffected')['task'],'T-1')
