from lab import Lab, case, READ, PI


class Controls(Lab):
    @case("1.07", "ARC-CLI-001 SYS-CLI-002 SYS-CLI-013 ARC-GOAL-018")
    def test_auth(self):
        second = self.install("second")
        self.start("second="+str(second))
        self.assertIn('--lab',self.cli('set','mode','running',lab=None,fail=True))
        self.cli('set','mode','running',lab='second',token=READ,fail=True)
        self.cli('set','mode','running',lab='second')
        self.cli('approve','T-1',fail=True)
        self.cli('tick',fail=True)
        self.assertEqual(self.cli('status')['mode'],'paused')
        s=self.cli('status',lab='second',token=READ)
        self.assertEqual([s[k] for k in ('account','lab','mode','active','waiting','inbox')],
                         ['reader','second','running',0,0,[]])
        self.assertNotIn('set',s['allowed'])
        self.assertIn('set',self.cli('status')['allowed'])

    @case("1.08", "SYS-CLI-014 SYS-CLI-015 SYS-CLI-016 ARC-CLI-017")
    def test_usage(self):
        help_text = self.cli('set','exploration','--help')
        self.assertIn('orf set exploration 30', help_text)
        self.assertNotIn('orf set selection', help_text)
        self.assertNotIn('--discover-question', help_text)
        self.cli('status',token='invalid-token',fail=True)
        self.cli('set','mode',PI,fail=True)
        self.cli('set','mode','running','--wrong',fail=True)
        self.assertEqual(self.cli('status')['mode'],'paused')

    @case("1.10", "SYS-GOAL-002 SYS-CLI-008 SYS-CLI-020 ARC-STORE-011")
    def test_proposals(self):
        ids=[]
        for kind,flag,text in [('literature','--source','10.1234/a'),('literature','--source','10.1234/b'),
                               ('question','--text','왜?'),('hypothesis','--text','이 경우라면')]:
            ids.append(self.cli('propose',kind,flag,text)['id'])
        self.start()
        self.assertEqual(len(set(ids)),4)
        self.assertEqual(self.cli('show',ids[0])['source'],'10.1234/a')
        self.assertEqual(self.cli('show',ids[3])['text'],'이 경우라면')
        self.assertEqual(self.cli('list','questions')['items'],[])
        self.assertEqual(self.cli('list','hypotheses')['items'],[])
        self.assertEqual(self.cli('status')['tasks'],0)
        page=self.cli('list','proposals','--limit',2)
        self.assertEqual(len(self.cli('list','proposals','--cursor',page['next'])['items']),2)

    @case("1.11", "SYS-CLI-022 SYS-CLI-023 SYS-CLI-024 ARC-CLI-026 SYS-CLI-027")
    def test_edit(self):
        for kind,flag in [('question','--text'),('hypothesis','--text'),('literature','--source')]:
            pid=self.cli('propose',kind,flag,'10.1234/a')['id']
            self.assertIn('edit',self.cli('show',pid)['allowed'])
            self.assertEqual(self.cli('edit',pid,flag,'10.1234/b','--preview')['before']['version'],1)
            self.cli('edit',pid,flag,'10.1234/b',fail=True)
            v=self.cli('edit',pid,flag,'10.1234/b','--if-version',1)
            self.assertEqual((v['id'],v['version'],v[flag[2:]]),(pid,2,'10.1234/b'))
            self.cli('delete',pid,'--if-version',1,fail=True)
            self.cli('delete',pid,fail=True)
            self.assertTrue(self.cli('delete',pid,'--preview')['after']['cancelled'])
            self.assertFalse(self.cli('show',pid)['cancelled'])
            self.cli('delete',pid,'--if-version',2)
            self.assertEqual(self.cli('list','proposals')['items'],[])

    @case("1.12", "ARC-CLI-007 SYS-CLI-009 SYS-CLI-010 SYS-CLI-011 SYS-CLI-012 SYS-GOAL-017")
    def test_settings(self):
        f=self.base/'scope'
        f.write_text('공개 논문')
        v=self.cli('show','settings')['version']
        before=self.cli('set','scope','--file',f,'--preview')
        self.assertEqual(before['before']['version'],v)
        self.assertEqual(before['after']['scope'],'공개 논문')
        self.assertTrue(before['effective'])
        self.cli('set','scope','--file',f,'--if-version',v)
        self.cli('set','scope','--text','오래된','--if-version',v,fail=True)
        self.cli('set','limits','--researchers',0,fail=True)
        self.cli('set','limits','--experiments',-1,fail=True)
        self.cli('set','limits','--researchers',3,'--preview')
        changes=self.cli('set','limits','--researchers',3)
        self.assertTrue(changes['effective'])
        self.start()
        s=self.cli('show','settings')
        self.assertEqual((s['scope'],s['researchers'],s['version'],s['usage']['researchers']),
                         ('공개 논문',3,v+2,0))
        self.assertEqual(self.cli('status')['tasks'],0)

    @case("6.05", "SYS-CLI-003 SYS-CLI-004 SYS-CLI-005 SYS-CLI-008")
    def test_related(self):
        self.seed(2)
        self.doc('LIT-001','x-rf-results: [R1]\n')
        self.doc('EXP-001','x-rf-uses: [{ref: "LIT-001@1#R1", role: 전제, argument: 1}]\n',
                 '[원문](../../literature/LIT-001.md)')
        commit=self.commit()
        p=self.cli('propose','question','--related','H-001','--text','독립성')
        for kind,ref,expected in [('questions','H-001','Q-001'),('hypotheses','Q-001','H-001'),
                                  ('literature','EXP-001','LIT-001'),('experiments','LIT-001','EXP-001'),
                                  ('proposals','H-001',p['id'])]:
            q=expected if kind!='proposals' else '독립성'
            hit=self.cli('list',kind,'--related',ref,'--query',q)['items']
            self.assertEqual([i['id'] for i in hit],[expected])
            record=self.cli('show',expected)
            if kind!='proposals':
                self.assertIn(commit,record['url'])
                self.assertIn('x-rf-id: '+expected,record['text'])
        self.assertEqual(self.cli('list','experiments','--related','H-001')['items'],[])

    @case("6.06", "SYS-FRAME-011 SYS-FRAME-012 ARC-FRAME-013 ARC-FRAME-014")
    def test_instructions(self):
        other=self.install('second')
        self.start('second='+str(other))
        self.cli('set','instructions','researcher','--text','연구실 지침')
        for lab,role,expected in [('demo','researcher','연구실 지침'),
                                  ('demo','research-reviewer',''),('second','researcher','')]:
            response=self.cli('show','instructions',role,lab=lab)
            self.assertEqual(response['extra'],expected)
            self.assertIn('index.md',response['common'])
        self.cli('set','instructions','other','--text','x',fail=True)
        self.cli('set','instructions','researcher','--clear')
        self.assertEqual(self.cli('show','instructions','researcher')['extra'],'')

    @case('6.06b','SYS-FRAME-011 SYS-FRAME-012 SYS-FRAME-027 ARC-FRAME-013 ARC-FRAME-014 ARC-CLI-001 ARC-FRAME-009')
    def test_prompt_parts(self):
        self.start('other='+str(self.install('other')))
        def read(role,**opts):return self.cli('show','instructions',role,**opts)
        for role in ['researcher','director','research-reviewer']:
            built=read(role)
            self.assertIn('agent context',built['launch'])
            self.assertTrue(built['startup'].strip())
            self.assertEqual(built['custom'],[])
            self.cli('set','instructions',role,'--text','원래 추가 지침')
            for part in ['common','startup']:
                args=['set','instructions',role,'--part',part]
                self.cli(*args,'--text','권한 없음',token=READ,fail=True)
                v=read(role)['version']
                tmp=self.base/'instruction.md'
                tmp.write_text('---\n# 개인 원문\n\n'+role+'\n<표본> & 조건\n')
                self.cli(*args,'--file',tmp,'--preview')
                self.assertEqual(read(role)[part],built[part])
                self.cli(*args,'--file',tmp,'--if-version',v)
                r=read(role)
                self.assertEqual((r[part],r['extra']),(tmp.read_text(),'원래 추가 지침'))
                self.assertIn(part,r['custom'])
                self.assertEqual(read(role,lab='other')[part],built[part])
                self.cli(*args,'--text','새 문안','--if-version',v,fail=True)
                self.assertEqual(read(role)[part],tmp.read_text())
                self.cli(*args,'--text','새 문안')
                self.assertEqual(read(role)[part],'새 문안')
                self.cli(*args,'--clear')
                self.assertEqual(read(role)[part],built[part])
                self.assertEqual(read(role)['custom'],['extra'])
            self.cli('set','instructions',role,'--clear')
            self.assertEqual(read(role)['custom'],[])
        self.cli('set','instructions','director','--part','launch','--text','다른 명령',fail=True)
        self.cli('set','instructions','researcher','--part','common','--text',' ',fail=True)
