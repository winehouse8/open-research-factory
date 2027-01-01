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
          assert.equal(await h.count(),2);
          await h.first().getByRole('link').first().click();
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
    await p.route('**/*id=intent',async route=>{
      const response=await route.fetch();
      await gate;
      // 빠른 화면 이동으로 취소된 요청일 수도 있다.
      await route.fulfill({response}).catch(()=>{});
    });
    const requested=p.waitForRequest(r=>r.url().endsWith('id=intent'));
    await link(p,'연구 목적');
    await requested;
    await link(p,'받은 편지함');
    await p.locator('h1').filter({hasText:'받은 편지함'}).waitFor();
    release();
    await p.waitForLoadState('networkidle');
    assert.equal(await p.locator('h1').innerText(),'받은 편지함');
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
       for(const q of ['Q-001','Q-002']){
          const card=v.locator('[data-question="'+q+'"]');
          const a=await card.locator('[data-hypothesis="H-001"]').innerText();
          const h=await card.locator('[data-hypothesis="H-002"]').innerText();
          for(const s of ['근거 상충','보류','완료 0회','Novelty 2위','Importance 1위'])assert(a.includes(s),s);
          for(const s of ['관측 H-002','조건부 지지','완료 1회','Importance 2위','Novelty 1위','제한',x.cause])assert(h.includes(s),s);
       }
       await fit(v);
    }
 }else if(x.scenario==='question-map'){
    for(const v of [p,await open(1280,x.read)]){
       const group=q=>v.locator('[data-question="'+q+'"]');
       const a=group('Q-001'), b=group('Q-002'), c=group('Q-003');
       for(const [card,ids] of [[a,['H-001']],[b,['H-001','H-002']],[c,[]]]){
          await card.getByRole('heading',{name:/연구 질문/}).waitFor();
          const hs=card.locator('[data-hypothesis]');
          assert.deepEqual(await hs.evaluateAll(x=>x.map(el=>el.dataset.hypothesis)),ids);
          for(const id of ids){
             const h=card.locator('[data-hypothesis="'+id+'"]');
             await h.getByRole('heading',{name:/가설/}).waitFor();
             assert((await h.innerText()).includes(id));
             assert((await h.boundingBox()).y>(await card.getByRole('heading',{name:/연구 질문/}).boundingBox()).y);
          }
       }
       await text(c,'연결된 가설이 없습니다');
       await fit(v);
       await a.getByRole('link',{name:'행동 비용이 거리 순서를 결정한다'}).click();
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
 }else if(x.scenario==='sources'){
    await text(p,x.root);
    await link(p,'연구 목적');
    await text(p,x.root+'/intent.md');
    await text(p,'반복 관측의 독립성');
    await fit(p);
    for(const [what,result] of [['LIT-001@1#R1','문헌 원본 판본'],['EXP-001@1','실험 원본 판본']]){
       await link(p,'demo 연구실');
       await link(p,'H-001');
       await link(p,what);
       await text(p,result);
       await fit(p);
    }
    await link(p,'demo 연구실');
    await p.getByRole('link',{name:/^T-1 ·/}).first().click();
    await text(p,'판정 사유');
    await text(p,x.base);
    await text(p,x.submitted);
    assert(!(await p.content()).includes('+연구자 변경 부분'));
    await link(p,'검토한 변경');
    await text(p,'+연구자 변경 부분');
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
    await link(p,'연구 단서');
    await p.getByLabel('질문 제안').fill('새 질문?');
    await p.getByText('질문 보내기').click();
    await text(p,'새 질문?');
    await p.getByLabel('P-1 수정').fill('보완한 질문?');
    await p.getByText('수정 저장').click();
    await text(p,'보완한 질문?');
    await p.getByText('접수 취소').click();
    await text(p,'P-1 · 취소');
    await fit(p);
 }else if(x.scenario==='inbox'){
    await link(p,'받은 편지함');
    await text(p,'접근 필요');
    await text(p,'자료 부족');
    await text(p,'원문 확인 후 재개');
    assert.equal(await p.locator('a[href*="id=T-1"]').count(),2);
    await p.getByLabel('R-1 답변').fill('동의');
    await p.locator('form[data-cmd="reply R-1"]').getByText('답변 보내기').click();
    await text(p,'답변 완료 · 동의');
    await text(p,'답변 대기 · 응답 후 재개');
    await p.getByRole('button',{name:'거절'}).click();
    await text(p,'답변 완료 · 거절');
    await fit(p);
 }else if(x.scenario==='model'){
    await link(p,'설정');
    await p.getByRole('button',{name:x.button,exact:true}).click();
    await text(p,x.connected);
    await fit(p);
 }else if(x.scenario==='live'){
    await text(p,x.question);
    await text(p,x.hypothesis);
    await text(p,x.background);
    await text(p,x.comparison);
    await text(p,'완료 '+x.cycles+'회');
    await text(p,'누적 과제 '+x.tasks);
    await fit(p);
 }else throw Error('알 수 없는 시험');
 assert.deepEqual(errors,[]);
 }finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
