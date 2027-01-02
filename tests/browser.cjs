const {chromium}=require(process.env.ORF_PLAYWRIGHT||'playwright-core');
const assert=require('node:assert/strict');
const x=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
(async()=>{
 const b=await chromium.launch({executablePath:process.env.ORF_CHROME,headless:true,
     args:['--disable-background-networking','--disable-sync','--disable-default-apps']});
 try{
 const errors=[];
 async function open(width,key=x.pi) {
    const p=await b.newPage({viewport:{width,height:844}});
    p.setDefaultTimeout(5000);
    p.on('pageerror',e=>errors.push(e.message));
    await p.route('**/*',r=>r.request().url().startsWith(x.url+'/')?r.continue():r.abort());
    await p.goto(x.url+'/?lab=demo');
    await p.locator('[name=key]').fill(key);
    await p.locator('button[type=submit],form button').first().click();
    await p.locator('h1').filter({hasText:'연구 현황'}).waitFor();
    return p;
 }
 const text=async(p,s)=>p.getByText(s,{exact:false}).first().waitFor();
 const link=async(p,s)=>p.getByRole('link',{name:s,exact:true}).first().click();
 async function fit(p){
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert(!await p.locator('main').innerText().then(s=>s.includes(x.pi)||s.includes(x.read)));
    assert.equal(await p.locator('[name=chat]').count(),0);
 }
 async function switchTo(p,name){
    const tab=p.getByRole('navigation',{name:'연구 현황 보기'});
    const target=tab.getByRole('link',{name,exact:true});
    await target.click();
    await target.and(p.locator('[aria-current=page]')).waitFor();
 }
 if(x.scenario==='comparison'){
   for(const width of [390,1280]){
     const p=await open(width,width===390?x.pi:x.read);
     await text(p,'설계 비교');
     const card=p.locator('.comparison');
     assert.equal(await card.locator('.measurement').count(),0);
     await card.getByRole('link',{name:/T-1/}).first().click();
     await p.locator('h1').filter({hasText:'T-1'}).waitFor();
     await text(card,'불리');
     await text(card,'상온은 미확인.');
     await text(card,'오차가 더 크다');
     await text(card,'실행 실패');
     await text(card,'판정 근거');
     assert.equal(await card.locator('.measurement:visible').count(),0);
     await card.getByText('측정표 2행',{exact:false}).first().click();
     assert.equal(await card.locator('.measurement:visible').count(),2);
     await text(card,'25ms');
     await text(card,x.revision);
     await p.getByRole('button',{name:'최종 검토로 이동'}).click();
     const final=p.locator('.history [data-part=approval]');
     await text(final,'원문 끝');
     await p.waitForFunction(()=>{const r=document.querySelector('.history [data-part=approval]').getBoundingClientRect();return r.top>=0&&r.top<innerHeight});
     await p.locator('a[href*="id=EXP-1-1&at="]').last().click();
     const approval=p.locator('details.approval');
     await text(p,'처음 등록한 과제 · T-1');
     await text(approval,'해당 판본을 승인한 검토 원문 · T-1');
     assert(!(await approval.locator('p').last().isVisible()));
     await approval.locator('summary').first().click();
     await text(approval,'원문 끝');
     assert(!(await approval.getByText('센서 입력이 다르다',{exact:false}).isVisible()));
     await approval.locator('details summary').click();
     await text(approval,'센서 입력이 다르다');
     await text(approval,'둘 다 동일');
     await fit(p);
     await link(p,"설정");
     if(width===390){
       const mode=p.getByLabel('설계 비교 추적');
       await mode.waitFor();
       assert.equal(await mode.inputValue(),'on');
     }else await text(p,'설계 비교 추적 켜짐');
     await fit(p);
     await p.close();
   }
   assert.deepEqual(errors,[]);return;
 }
 if(x.scenario==='leads'){
    for(const width of [390,1280]){
      const p=await open(width,x.read);
      await switchTo(p,'과제 이력');
      await p.locator('a[href$="id=T-1"]').first().click();
      const block=p.locator('[data-event="proposal"]');
      await text(block,'단서 57건 · 이 과제에서 미사용');
      assert.equal(await block.count(),1);
      assert.equal((await block.innerText()).split('동일한 사유').length,2);
      await block.locator('summary').click();
      assert.equal(await block.locator('a').count(),57);
      await fit(p);
      await block.locator('a[href$="id=P-9"]').click();
      await text(p,'분포가 바뀌면?');
      await text(p,'T-1 · 미사용');
      await text(p,'T-2 · 사용');
      await text(p,'분포 변화 전후를 비교');
      await fit(p);
      await link(p,'T-2 · 사용');
      await text(p,'단서 1건 · 이 과제에서 사용');
      await p.close();
    }
    assert.deepEqual(errors,[]);
    return;
 }
 if(x.scenario==='prompts'){
    const reader=await open(390,x.read),pi=await open(1280);
    const panel=(p,k)=>p.locator('[data-part="'+k+'"]');
    const edit=(p,k)=>panel(p,k).getByRole('button',{name:'크게 편집'}).click();
    const box=p=>p.locator('dialog[open] textarea');
    const content=(p,k)=>panel(p,k).locator('.prompt-copy').textContent();
    for(const p of [reader,pi]){
       await link(p,'설정');
       await link(p,'Director 프롬프트');
       for(const [role,name] of [['director','Director'],['research-reviewer','검토자'],['researcher','연구자']]){
          if(role!=='director')await link(p,name);
          await p.locator('[data-prompt="'+role+'"]').waitFor();
          for(const k of ['startup','common','extra','launch']){
             assert.equal(await content(p,k),x.prompts[role][k]);
          }
          await fit(p);
       }
    }
    assert.equal(await reader.locator('form,button[data-edit]').count(),0);
    await edit(pi,'common');
    assert.equal(await box(pi).inputValue(),x.prompts.researcher.common);
    const rect=await box(pi).boundingBox();
    assert(rect.height>500 && rect.width>800);
    const src='연구실 역할\n</textarea><img src=x onerror=alert(1)>\n'+('새 판단 & 확인\n'.repeat(60));
    await box(pi).fill(src);
    const dialog=pi.locator('dialog[open]');
    await dialog.getByText('저장', {exact:true}).click();
    await text(pi,'다음 실행부터');
    await pi.locator('dialog[open]').waitFor({state:'detached'});
    assert.equal(await content(pi,'common'),src);
    assert.equal(await content(pi,'extra'),'별도의 연구실 안내');
    assert.equal(await pi.locator('main img').count(),0);
    await reader.locator('#refresh').click();
    await text(reader,'연구실 역할');
    for(const width of [320,390]){
       await pi.setViewportSize({width,height:740});
       await edit(pi,'common');
       const mobile=await box(pi).boundingBox();
       assert(mobile.height>400 && mobile.width>width-75);
       assert.equal(await box(pi).inputValue(),src);
       await fit(pi);
       await dialog.getByText('취소',{exact:true}).click();
    }
    await edit(pi,'common');
    pi.once('dialog',q=>q.accept());
    await dialog.getByText('기본값 복원',{exact:true}).click();
    await dialog.waitFor({state:'detached'});
    assert.equal(await content(pi,'common'),x.prompts.researcher.common);
    await edit(pi,'startup');
    await box(pi).fill('저장하지 않은 문구');
    await pi.request.post(x.url+'/api',{headers:{Authorization:'Bearer '+x.pi},data:{lab:'demo',args:['set','scope','--text','변경'] }});
    await dialog.getByText('저장',{exact:true}).click();
    await text(pi,'판본 변경');
    assert.equal(await box(pi).inputValue(),'저장하지 않은 문구');
    assert.deepEqual(errors,[]);
    return;
 }
 if(x.scenario==='origins'){
    for(const [width,key] of [[375,x.read],[1160,x.pi]]){
       const p=await open(width,key);
       const table=p.getByRole('table',{name:'질문과 가설의 첫 등록'});
       assert.equal(await table.count(),1);
       const counts=label=>table.getByRole('row').filter({hasText:label}).getByRole('cell').allTextContents();
       assert.deepEqual(await counts('발굴 과제'),['1','0']);
       assert.deepEqual(await counts('기존 가설 연구'),x.pending?['0','0']:['2','1']);
       assert.deepEqual(await counts('과제 미확인'),['2','1']);
       await fit(p);
       if(!x.pending){
          const h=p.locator('[data-hypothesis="H-2-1"]');
          assert.equal(await h.count(),1);
          assert.equal(await h.locator('.tags a').count(),2);
          await h.getByRole('link',{name:'노출 순서를 바꾸면 잊는 양이 달라진다'}).click();
          await p.locator('details.approval summary').first().click();
          await text(p.locator('details.approval'),'질문과 예측을 확인했다');
          await link(p,'처음 등록한 과제 · T-2 · 활용');
          await p.getByText('연구 보고',{exact:true}).first().click();
          await text(p,'노출 순서의 영향을 구별한다');
          await fit(p);
       }
       await p.close();
    }
    assert.deepEqual(errors,[]);
    return;
 }
 if(x.scenario==='navigation'){
    const p=await open(390);
    let release;
    const gate=new Promise(ok=>{release=ok});
    await p.route('**/*id=research-goal',async route=>{
      const response=await route.fetch();
      await gate;
      // 빠른 화면 이동으로 취소된 요청일 수도 있다.
      await route.fulfill({response}).catch(()=>{});
    });
    const requested=p.waitForRequest(r=>r.url().endsWith('id=research-goal'));
    await link(p,'연구 목적');
    await requested;
    await link(p,'받은 편지함');
    await p.locator('h1').filter({hasText:'받은 편지함'}).waitFor();
    release();
    await p.waitForLoadState('networkidle');
    assert.match(await p.locator('h1').innerText(),/^받은 편지함/);
    assert.match(p.url(),/id=inbox$/);
    await p.goBack();
    await p.locator('h1').filter({hasText:'연구 현황'}).waitFor();
    assert.deepEqual(errors,[]);
    return;
 }else if(x.scenario==='authenticated'){
    const p=await b.newPage({viewport:{width:390,height:844}});
    p.setDefaultTimeout(4000);
    p.on('pageerror',e=>errors.push(e.message));
    await p.route('**/*',r=>{
       const req=r.request();
       if(!req.url().startsWith(x.url+'/'))return r.abort();
       if(req.headers().authorization)errors.push('브라우저에서 불필요한 인증 헤더를 보냈습니다.');
       return r.continue({headers:{...req.headers(),authorization:'Bearer '+x.pi}});
    });
    await p.goto(x.url+'/?lab=demo&id=settings');
    await fit(p);
    assert.deepEqual(errors,[]);
    await p.getByLabel('연구 범위').fill('웹에서 갱신');
    await p.getByText('범위 저장').click();
    await p.getByRole('status').waitFor();
    await link(p,'연구 목적');
    await text(p,'반복 관측의 독립성');
    await p.getByRole('button',{name:'새로고침'}).click();
    await p.reload();
    await text(p,'반복 관측의 독립성');
    await link(p,'설정');
    assert.equal(await p.getByLabel('연구 범위').inputValue(),'웹에서 갱신');
    assert.deepEqual(errors,[]);
    return;
 }
 const p=await open(390);
 if(x.scenario==='dashboard'){
    for(const v of [p,await open(1280,x.read)]){
       const strategy=v.locator('details.strategy');
       assert.equal(await strategy.locator('summary small').innerText(),'T-1 배정 기준');
       assert.equal(await strategy.locator('summary span').innerText(),x.strategy);
       for(const id of ['H-001','H-002']){
          const h=v.locator('[data-hypothesis="'+id+'"]');
          assert.equal(await h.count(),1);
          assert.equal(await h.locator('.tags a').count(),2);
          assert(await h.getByText('관측 '+id,{exact:true}).isVisible());
          const info=await h.innerText();
          for(const s of id==='H-001'?['근거 상충','보류','완료 0회','현재 판단']:
                 ['관측 H-002','조건부 지지','완료 1회','현재 판단','제한',x.cause])assert(info.includes(s),s);
       }
       await fit(v);
       const judgement=v.locator('[data-hypothesis="H-002"] .assessment');
       await judgement.getByText('분석 결과',{exact:true}).waitFor();
       await link(v,'T-1 검토 기록');
       await v.getByRole('heading',{name:/^T-1 ·/}).waitFor();
    }
 }else if(x.scenario==='filtered'){
    for(const v of [p,await open(1280,x.read)]){
       const items=v.locator('[data-hypothesis]');
       async function expectIds(ids){
          await v.locator('main:not([aria-busy])').waitFor();
          assert.deepEqual(await items.evaluateAll(es=>es.map(e=>e.dataset.hypothesis)),ids.map(i=>'H-'+String(i).padStart(3,'0')));
          assert.equal(await v.locator('[data-question],.entry,.rank').count(),0);
          await fit(v);
       }
       async function filter(key,val){
          const newURL=new URL(v.url());
          newURL.searchParams.set(key,val);
          newURL.searchParams.delete('cursor');
          await v.locator('select[name='+key+']').selectOption(val);
          await v.waitForURL(newURL.href);
       }
       const range=start=>Array.from({length:20},(_,i)=>start+i);
       await expectIds(range(1));
       await link(v,'다음');
       await expectIds([21,22,23,24,25]);
       await filter('evidence','supported');
       await expectIds([2,3]);
       await filter('availability','ready');
       await expectIds([3]);
       await filter('availability','held');
       await expectIds([2]);
       await filter('evidence','refuted');
       await expectIds([]);
       await text(v,'조건에 맞는 가설 0개');
       await link(v,'필터 해제');
       await expectIds(range(1));
       await filter('evidence','unknown');
       await expectIds(range(5));
       await link(v,'다음');
       await expectIds([25]);
       await link(v,'이전');
       await expectIds(range(5));
       await v.getByRole('button',{name:'새로고침'}).click();
       await expectIds(range(5));
       await v.getByText('Director의 현재 전략').click();
       const y=await v.evaluate(()=>{scrollTo(0,document.documentElement.scrollHeight);return scrollY});
       assert(y>0);
       const position=async()=>(await items.last().boundingBox()).y;
       const top=await position();
       await link(v,'H-024');
       await text(v,'이 가설이 답하는 질문');
       await v.goBack();
       await text(v,'조건에 맞는 가설 21개');
       await expectIds(range(5));
       assert.equal(await v.locator('select[name=evidence]').inputValue(),'unknown');
       assert(await v.locator('details.strategy[open]').isVisible());
       assert(Math.abs(await position()-top)<=1);
       assert(Math.abs(await v.evaluate(()=>scrollY)-y)<=1);
       await switchTo(v,'과제 이력');
       await text(v,'첫 과제를 기다리고 있습니다');
       assert.equal(await v.locator('[data-question],[data-hypothesis]').count(),0);
       await fit(v);
    }
 }else if(x.scenario==='question-map'){
    for(const v of [p,await open(1280,x.read)]){
       await text(v,'아직 확정된 전략이 없습니다.');
       assert.equal(await v.locator('details.strategy').count(),0);
       const a=v.locator('[data-hypothesis="H-001"]'), b=v.locator('[data-hypothesis="H-002"]');
       for(const [h,ids] of [[a,['Q-001','Q-002']],[b,['Q-002']]]){
          await h.getByRole('heading',{name:/가설/}).waitFor();
          assert.deepEqual(await h.locator('.tags code').allTextContents(),ids);
       }
       const long=b.getByText('긴 용어 '+'LongTermMemory'.repeat(7),{exact:true});
       assert(await long.isVisible());
       assert(await long.evaluate(e=>e.scrollHeight<=e.clientHeight+1&&e.scrollWidth<=e.clientWidth+1));
       const version=new URL(await a.getByRole('link',{name:'행동 비용이 거리 순서를 결정한다'}).getAttribute('href'),x.url).searchParams.get('at');
       assert(version);
       await a.getByText('조건과 비교 대상이 같다.',{exact:true}).click();
       await v.getByRole('heading',{level:1,name:/행동 비용이 거리 순서를 결정한다/}).waitFor();
       assert.equal(new URL(v.url()).searchParams.get('at'),version);
       await v.goBack();
       await a.waitFor();
       assert.equal(await v.locator('[data-question]').count(),0);
       await a.locator('.tags').getByRole('link',{name:/새 제목으로 바뀐 질문/}).click();
       await text(v,'이 질문에 대한 가설');
       assert.equal(new URL(v.url()).searchParams.get('at'),version);
       assert.equal(await v.locator('.connected a').count(),2);
       await v.goBack();
       await switchTo(v,'연구 질문');
       assert.equal(await v.locator('[data-hypothesis],.entry').count(),0);
       assert.equal(await v.locator('[data-question]').count(),3);
       for(const [id,label] of [['Q-001','가설 1개'],['Q-002','가설 2개'],['Q-003','연결된 가설이 없습니다']]){
          const q=v.locator('[data-question="'+id+'"]');
          await q.getByRole('heading',{name:/연구 질문/}).waitFor();
          await text(q,label);
       }
       await fit(v);
       await link(v,'학습 속도를 높일 수 있을까?');
       await v.getByRole('heading',{level:1,name:/학습 속도를 높일 수 있을까/}).waitFor();
       await v.goBack();
       await v.locator('[data-question]').first().waitFor();
       await switchTo(v,'가설');
       await link(v,'행동 비용이 거리 순서를 결정한다');
       await v.getByRole('heading',{level:1,name:/가설/}).waitFor();
       await text(v,'이 가설이 답하는 질문');
       const context=await v.locator('.record').innerText();
       for(const background of ['관측이 바뀌는 조건을 살핀다.', '판본이 달라졌다.']){
          assert(context.includes(background));
          assert(context.indexOf(background)<context.indexOf('조건과 비교 대상이 같다.'));
       }
       assert(!context.includes('발상만 인용한 질문이다.'));
       assert.equal(await v.getByRole('link',{name:'학습 속도를 높일 수 있을까?'}).count(),0);
       await link(v,'새 제목으로 바뀐 질문');
       await v.getByRole('heading',{level:1,name:/연구 질문/}).waitFor();
       await text(v,'이 질문에 대한 가설');
       await link(v,'반복이 오차를 낮춘다');
       await text(v,'이 가설이 답하는 질문');
       await fit(v);
    }
    await p.setViewportSize({width:320,height:700});
    const old=await p.request.get(x.url+'/?lab=demo&id=H-001&at='+x.before,{headers:{Authorization:'Bearer '+x.read}});
    const html=await old.text();
    assert(html.includes('계획 비용을 예측할 수 있을까?'));
    assert(html.includes('id=Q-002&amp;at='+x.before));
    assert(!html.includes('새 제목으로 바뀐 질문'));
    assert(html.includes('행동 비용과 비교한다.'));
    assert(!html.includes('판본이 달라졌다.'));
    await link(p,'demo 연구실');
    await text(p,'표현은 언제 전이될까?');
    await fit(p);
 }else if(x.scenario==='reading'){
    for(const v of [p,await open(1280,x.read)]){
       await link(v,x.title);
       const card=v.locator('.record');
       await card.getByText(x.lead,{exact:true}).waitFor();
       assert((await card.innerText()).includes('조건부 지지'));
       assert.equal(await v.locator('main pre:visible').count(),0);
       await v.getByText('연구 과정과 근거',{exact:true}).click();
       await text(v,'비가 올 때만 차이가 났다.');
       assert.equal(await v.locator('.prose li').count(),1);
       await fit(v);
    }
    await p.setViewportSize({width:320,height:760});
    await p.setExtraHTTPHeaders({Authorization:'Bearer '+x.read});
    await p.goto(x.url+'/?lab=demo&id=H-001&at='+x.before);
    await text(p,'미판별');
    await p.getByText('연구 과정과 근거',{exact:true}).click();
    await p.locator('.prose').getByRole('heading',{name:'비교 방법'}).waitFor();
    assert.equal(await p.locator('.prose strong').innerText(),'경로');
    assert.equal(await p.locator('.prose img,.prose [onerror],.prose a[href^="javascript:"]').count(),0);
    assert.equal((await p.locator('main').innerText()).split(x.title).length,2);
    await p.getByText('Markdown 원문과 판본',{exact:true}).click();
    assert((await p.locator('pre:visible').innerText()).includes('## 비교 방법'));
    await fit(p);
 }else if(x.scenario==='correction'){
    const h=p.locator('[data-hypothesis="H-001"]');
    await text(h,'원자료 변경으로 재검토 중');
    await h.getByRole('link',{name:'H-001',exact:true}).first().click();
    await text(p.locator('.record'),'EXP-001@2');
    await text(p.locator('.record'),'사용 제한');
    await p.getByText('논증과 연결된 기록').click();
    await text(p.locator('.graph'),'인용 당시 조건부 지지');
    await text(p.locator('.graph'),'현재 반증');
    await text(p.locator('.graph'),'현재 미판별');
    await fit(p);
    await link(p,'demo 연구실');
    await switchTo(p,'연구 질문');
    const q=p.locator('[data-question="Q-001"]');
    await text(q,'원자료 변경으로 재검토 중');
    await q.getByRole('link',{name:'Q-001'}).click();
    await text(p.locator('.record'),'원자료 변경으로 재검토 중');
    await text(p.locator('.record'),'EXP-001@2');
    await link(p,'Q-002');
    await text(p.locator('.record h1'),'Q-002');
    assert.equal(new URL(p.url()).searchParams.get('id'),'Q-002');
    await link(p,'Q-001');
    await text(p.locator('.record h1'),'Q-001');
    assert.equal(new URL(p.url()).searchParams.get('id'),'Q-001');
    await fit(p);
 }else if(x.scenario==='sources'){
    await text(p,x.root);
    await link(p,'연구 목적');
    await text(p,x.root+'/research_goal.md');
    await text(p,'반복 관측의 독립성');
    await fit(p);
    for(const [what,result] of [['LIT-001@1#R1','문헌 원본 판본'],['EXP-001@1','실험 원본 판본']]){
       await link(p,'demo 연구실');
       await link(p,'H-001');
       await text(p,'현재 판단');
       await p.locator('.assessment').getByText('연구자 변경 부분',{exact:true}).waitFor();
       await p.getByRole('link',{name:'T-1 검토 기록'}).waitFor();
       await p.getByText('논증과 연결된 기록').click();
       await text(p,'논증 1');
       await link(p,what);
       await text(p,result);
       await fit(p);
    }
    await link(p,'demo 연구실');
    assert.equal(await p.getByRole('link',{name:/^T-1 ·/}).count(),0);
    await switchTo(p,'과제 이력');
    assert.equal(await p.locator('[data-question],[data-hypothesis]').count(),0);
    await p.getByRole('link',{name:/^T-1 ·/}).first().click();
    await text(p,'판정 사유');
    await text(p,x.base);
    await text(p,x.submitted);
    assert(!(await p.content()).includes('+연구자 변경 부분'));
    await link(p,'검토한 변경');
    await text(p,'+연구자 변경 부분');
    await p.locator('summary').filter({hasText:'변경 파일'}).click();
    await link(p,'research/literature/index.md');
    await text(p,'+목록 시작');
    await fit(p);
    let file='';
    for(;;){
      file+=await p.locator('pre code').textContent();
      if(!await p.getByRole('link',{name:'다음 쪽'}).count())break;
      const url=p.url();
      await link(p,'다음 쪽');
      await p.waitForURL(u=>u.href!==url);
    }
    assert(file.includes('한글🧪<&>'.repeat(3500)+'\n+목록 끝'));
    await fit(p);
    await link(p,'이전 쪽');
    await text(p,'한글🧪');
    await link(p,'과제 이력으로 돌아가기');
    await text(p,'판정 사유');
    await fit(p);
 }else if(x.scenario==='settings'){
    const reader=await open(1280,x.read);
    for(const v of [reader,p]){
       await link(v,'설정');
       await text(v,'설정 '+x.version+'판');
       await fit(v);
    }
    assert.equal(await reader.locator('form').count(),0);
    assert.equal(await p.locator('input[name=experiments]').count(),0);
    assert.equal(await p.locator('input[name=researchers]').count(),1);
    const scope=p.getByLabel('연구 범위');
    assert.equal(await scope.inputValue(),'기존 범위');
    await scope.fill('새 범위');
    await p.getByText('범위 저장').click();
    await text(p,'설정 '+(x.version+1)+'판');
    await p.getByLabel('PI의 추가 요청').fill('지금은 <표본 A>부터 확인');
    await p.getByText('요청 저장').click();
    await text(p,'설정 '+(x.version+2)+'판');
    await reader.getByRole('button',{name:'새로고침'}).click();
    await text(reader,'설정 '+(x.version+2)+'판');
    await text(reader,'지금은 <표본 A>부터 확인');
    await link(reader,'demo 연구실');
    await switchTo(reader,'과제 이력');
    await text(reader,'배정 기록 없음');
    assert(!/PI의 추가 요청|표본 A|지정하지 않음/.test(await reader.locator('main').innerText()));
    await p.getByText('요청 지우기').click();
    await text(p,'설정 '+(x.version+3)+'판');
    await link(reader,'설정');
    await text(reader,'설정 '+(x.version+3)+'판');
    assert(!/PI의 추가 요청|표본 A/.test(await reader.locator('main').innerText()));
    await link(p,'연구 단서');
    await p.getByLabel('단서 종류').selectOption('question');
    await p.getByLabel('제안 내용').fill('새 질문?');
    await p.getByText('제안 보내기').click();
    await text(p,'새 질문?');
    await p.getByLabel('P-1 수정').fill('보완한 질문?');
    await p.getByText('수정 저장').click();
    await text(p,'보완한 질문?');
    await p.getByText('접수 취소').click();
    await text(p,'P-1 · 취소');
    await fit(p);
 }else if(x.scenario==='decisions'){
    for(const v of [await open(1280,x.read),p]){
        const strategy=v.locator('details.strategy');
        const lead='반복 측정 때문에 결과가 달라졌을까?';
        const full=lead+'\n\n집단을 바꿔서 대조한다. <표본 A & B>';
        assert.equal(await strategy.locator('summary span').innerText(),lead);
        assert(!await strategy.locator('p').isVisible());
        await strategy.getByText('Director의 현재 전략').click();
        assert.equal(await strategy.locator('p').innerText(),full);
        assert(!await strategy.locator('summary span').isVisible());
        await fit(v);
        await switchTo(v,'연구 질문');
        assert.equal(await strategy.locator('summary span').innerText(),lead);
        await text(v,'중복 측정에 영향을 받는다.');
        await text(v,'별도 집단에서도 같은가?');
        await text(v,'아직 검토된 답이 없습니다.');
        await switchTo(v,'과제 이력');
        await text(v,'Exploration 목표');
        await text(v,'최근 2건 중 1건 (50.0%)');
        await text(v,'답변 대기');
        assert(!/연구 배정|최근 선택과 이유|표본 수에 따른 편향 조사/.test(await v.locator('main').innerText()));
        assert.equal(await v.getByText('관측이 독립적인가?',{exact:true}).count(),1);
        await v.getByText('Director의 현재 전략').click();
        assert.equal(await strategy.locator('p').innerText(),full);
        const taskLink=v.getByRole('link',{name:/^T-1 ·/});
        assert.equal(await taskLink.count(),1);
        await taskLink.click();
        await text(v,'반복 측정과 새 표본 구별');
        await text(v,'표본 수에 따른 편향 조사');
        await v.getByText('배정 당시 Director 전략').click();
        await text(v,'먼저 표본 수에 따른 편향을 확인한다.');
        assert(!await v.locator('main').innerText().then(s=>s.includes(lead)));
        await fit(v);
        await link(v,'demo 연구실');
        await switchTo(v,'받은 편지함');
        assert.equal(await v.locator('.badge').innerText(),'2');
        await text(v,'독립 표본에서 반복한 관측');
        await text(v,'Novelty');
        await text(v,'Importance');
        await text(v,'기존 실험의 표본 중복 편향을 분리했다.');
        await text(v,'중복 기록이 있는 두 집단의 모집 인원 기준을 측정 수에서 고유 참여자 수로 바꾼다.');
        await text(v,'LIT-001 원문');
        await text(v,'T-1 검토 기록');
        assert((await v.getByText('LIT-001 원문').getAttribute('href')).includes('&at='));
        await text(v,'새 연구 배정 보류');
        await text(v,'H-001 원문');
        await fit(v);
    }
    await p.locator('[data-cmd="reply R-1"]').getByText('거절').click();
    await text(p,'답변 완료 · 거절');
    assert.equal(await p.locator('.badge').innerText(),'1');
 }else if(x.scenario==='literature'){
    for(const v of [p,await open(1280,x.read),await open(320,x.read)]){
        await switchTo(v,'선행연구');
        await fit(v);
        const rows=v.locator('[data-literature]');
        assert.equal(await rows.count(),20);
        assert.equal(await rows.first().getAttribute('data-literature'),'LIT-1-1');
        await text(rows.first(),'자료를 바꾸면 효과가 사라졌다.');
        await text(rows.nth(1),'처음 등록한 과제를 확인할 수 없습니다');
        assert.equal(await v.locator('[data-question],[data-hypothesis]').count(),0);
        const query=v.getByRole('searchbox',{name:'선행연구 검색'});
        async function search(q,expected){
            await query.fill(q);
            await query.press('Enter');
            await text(v,expected);
            assert.equal(new URL(v.url()).searchParams.get('q'),q);
        }
        await search('이전 논문 A+B & C','조사 기록 21건');
        await link(v,'다음');
        await text(v,'21–21 / 21');
        assert.equal(await query.inputValue(),'이전 논문 A+B & C');
        await search('SeedOnly','일치하는 조사 기록이 없습니다');
        await search('paper?a=1&b=2','조사 기록 1건');
        assert.equal(await rows.count(),1);
        await rows.first().locator('.origin').click();
        await text(v.locator('h1'),'T-1');
        await v.goBack();
        await text(v,'조사 기록 1건');
        assert.equal(await query.inputValue(),'paper?a=1&b=2');
        await link(v,'두 조건에서 예시를 비교했다');
        await text(v.locator('.reading'),'Sample Study');
        await text(v.locator('.origin'),'T-1');
        await fit(v);
        await v.goBack();
        await link(v,'전체 보기');
        await text(v,'조사 기록 22건');
    }
 }else if(x.scenario==='connections'){
    await switchTo(p,'선행연구');
    await link(p,'LIT-001');
    const graph=p.locator('.graph');
    await graph.locator('summary').click();
    await text(p.locator('.reading'),'새 자료');
    await text(graph,'LIT-001@1#R1 · 용도 전제 · 논증 1');
    await text(graph,'용도 발상');
    await text(graph,'용도 원자료');
    await text(graph,'용도 반례');
    assert.equal(await graph.locator('.citation').count(),6);
    await graph.getByRole('link',{name:/Q-001@2/}).click();
    await text(p.locator('h1'),'Q-001');
    await graph.locator('summary').click();
    await text(graph,'예시 수 → 성적 변화');
    await link(p,'LIT-001@1#R1');
    await text(p.locator('h1'),'LIT-001');
    await text(p.locator('.reading'),'첫 자료');
    await graph.locator('summary').click();
    await text(graph,'예시 추가 → 새 문제의 오답 감소');
    assert.equal(await graph.locator('.citation').count(),2);
    assert.equal(await graph.locator('.citation').filter({hasText:'Q-002'}).count(),0);
    await graph.getByRole('link',{name:/H-001@2/}).first().click();
    await text(p.locator('h1'),'H-001');
    assert.equal(new URL(p.url()).searchParams.get('at'),x.updated);
    await graph.locator('summary').click();
    await text(graph,'반복 제시 → 오답 감소');
    await text(graph,'논증 1');
    await fit(p);
    await p.goBack();
    await text(p.locator('.graph[open]'),'이 기록을 인용한 곳');
 }else if(x.scenario==='task-state'){
    for(const v of [p,await open(1280,x.read)]){
       await switchTo(v,'과제 이력');
       const state=v.locator('.task-state');
       assert.deepEqual(await state.allInnerTexts(),['검토자']);
       assert.equal((await v.locator('.entry').innerText()).split('검토자').length,2);
       await fit(v);
       await v.locator('.entry a').first().click();
       await v.locator('h1').filter({hasText:'T-1'}).waitFor();
       assert.deepEqual(await state.allInnerTexts(),['검토자']);
       await fit(v);
    }
 }else if(x.scenario==='inbox'){
    await link(p,'받은 편지함');
    await text(p,'접근 필요');
    await text(p,'확인 필요 1');
    assert.deepEqual(await p.locator('.task-state').allInnerTexts(),['확인 필요','확인 필요']);
    await text(p,'자료 부족');
    await text(p,'원문 확인 후 재개');
    assert.equal(await p.locator('a[href*="id=T-1"]').count(),2);
    await p.getByLabel('R-1 답변').fill('동의');
    await p.locator('form[data-cmd="reply R-1"]').getByText('답변 보내기').click();
    await text(p,'답변 완료 · 동의');
    await text(p,'답변 대기 · 응답 후 재개');
    await text(p,'확인 필요 1');
    await p.getByRole('button',{name:'거절'}).click();
    await text(p,'답변 완료 · 거절');
    await text(p,'확인 필요 0');
    await fit(p);
    await p.locator('a[href*="id=T-1"]').first().click();
    await p.locator('[data-event="reply"]').first().waitFor();
    const replies=await p.locator('[data-event="reply"]').allInnerTexts();
    assert.equal(replies.length,2);
    assert.match(replies[0],/R-1[\s\S]*동의/);
    assert.match(replies[1],/R-2[\s\S]*거절/);
    assert.doesNotMatch(replies.join(' '),/접근 필요|발행 여부|연구자/);
    await fit(p);
 }else if(x.scenario==='role-model'){
    for(const v of [await open(1280,x.read),p]){
       await link(v,'설정');
       const roles=v.locator('.prompt-list a');
       await roles.first().waitFor();
       assert.equal(await roles.count(),3);
       for(const row of await roles.all()){
          assert.match(await row.innerText(),/other-model[\s\S]*Effort high/);
       }
       await fit(v);
       if(v===p){
          // Director의 요청이 아직 응답하지 않았을 때 Researcher로 이동한다.
          let release,seen;
          const pause=new Promise(resolve=>{release=resolve});
          const request=new Promise(resolve=>{seen=resolve});
          let lookups=0;
          await v.route('**/api',async route=>{
             if(route.request().postDataJSON().args.join(' ')==='list models'){
                lookups++;seen();await pause;
             }
             await route.fallback();
          });
          await roles.first().click();
          await request;
          await v.locator('.roles a').nth(1).click();
          await v.locator('[data-prompt="researcher"]').waitFor();
          release();
          await v.locator('option[value="other-model"]').waitFor({state:'attached'});
          assert.equal(lookups,1);
       }else await roles.nth(1).click();
       await v.locator('.prompts>.run-model').filter({hasText:'other-model'}).waitFor();
       if(v===p){
          const form=v.locator('form.model-settings');
          const model=form.locator('[name=model]');
          const effort=form.locator('[name=effort]');
          await form.locator('button[type=submit]:enabled').first().waitFor();
          await model.locator('option[value="other-model"]').waitFor({state:'attached'});
          assert.equal(await model.inputValue(),'other-model');
          assert.equal(await effort.inputValue(),'high');
          assert.equal(await model.locator('option[value=hidden]').count(),0);
          await model.selectOption('example-model');
          assert.deepEqual(await effort.locator('option').allTextContents(),['Effort 선택','low','xhigh']);
          await effort.selectOption('xhigh');
          await fit(v);
          await form.getByRole('button',{name:'모델 설정 저장'}).click();
          await v.locator('.prompts>.run-model').filter({hasText:'example-model'}).waitFor();
       }else assert.equal(await v.locator('.model-settings').count(),0);
       await fit(v);
       await v.goBack();
       if(v===p){await v.locator('[data-prompt="director"]').waitFor();await v.goBack()}
       await v.locator('.prompt-list').waitFor();
       await v.goBack();
       await switchTo(v,'과제 이력');
       await v.locator('a[href*="id=T-1"]').first().click();
       const runs=v.locator('[data-event="started"]');
       await runs.first().waitFor();
       assert.equal(await runs.count(),2);
       for(const event of await runs.all()){
          assert.match(await event.innerText(),/example-model[\s\S]*Effort xhigh/);
       }
       assert(!(await v.locator('main').innerText()).includes('other-model'));
       await fit(v);
    }
 }else if(x.scenario==='model'){
    await link(p,'설정');
    await p.getByRole('button',{name:x.button,exact:true}).click();
    await text(p,x.connected);
    await fit(p);
 }else if(x.scenario==='live'){
    await text(p,x.hypothesis);
    await text(p,x.comparison);
    await text(p,'완료 '+x.cycles+'회');
    await text(p,'누적 과제 '+x.tasks);
    await link(p,x.hypothesis);
    await text(p,x.question);
    await text(p,x.background);
    await text(p,x.comparison);
    await fit(p);
 }else throw Error('알 수 없는 시험');
 assert.deepEqual(errors,[]);
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
