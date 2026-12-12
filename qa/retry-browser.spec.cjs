const {test,expect}=require('@playwright/test');
const fs=require('node:fs');
const html=fs.readFileSync('connected/index.html','utf8');
const eid='10000000-0000-4000-8000-000000000001';
test('lost receipt, reload, account switch and recovery',async({page,context})=>{
 const entries=new Map(),attempts=[];let lost=true;
 const uid=a=>'00000000-0000-4000-8000-00000000000'+a;
 await context.route('https://lb.test/**',r=>r.fulfill({contentType:'text/html',body:html}));
 await context.routeWebSocket('wss://qa-isolated.supabase.co/**',ws=>ws.close());
 await context.route('https://qa-isolated.supabase.co/**',async r=>{
  const q=r.request(),u=new URL(q.url()),p=u.pathname,b=q.postDataJSON()||{},a=q.headers().authorization?.endsWith('2')?'2':'1';
  const reply=(body,status=200)=>r.fulfill({status,contentType:'application/json',headers:{'access-control-allow-origin':'*','access-control-allow-headers':'*','access-control-allow-methods':'GET,POST,OPTIONS'},body:JSON.stringify(body)});
  if(q.method()==='OPTIONS')return reply({});
  if(p.endsWith('lb_stage_check'))return reply(true);
  if(p.endsWith('/token'))return reply({access_token:'synthetic-token-'+(b.email.startsWith('b')?'2':'1'),refresh_token:'synthetic-refresh',expires_in:3600});
  if(p.endsWith('/user'))return reply({id:uid(a)});
  if(p.endsWith('lb_sync_role'))return reply(null);
  if(p.endsWith('/logout'))return reply({});
  if(p.endsWith('lb_sync_events'))return reply([{id:eid,name:'QA Jornada',format:'football',close_at:'2099-01-01T12:00:00Z',items:[{home:'A',away:'B'}],status:'published',hidden:false,version:2}]);
  if(p.endsWith('lb_connected_mine'))return reply(entries.has(a)?[entries.get(a)]:[]);
  if(p.endsWith('lb_connected_submit')){
   attempts.push({a,rid:b.rid});let e=entries.get(a);
   if(e&&e.rid!==b.rid)return reply({},409);
   if(!e){e={id:'receipt-'+a,name:'QA Jornada',alias:'Fan '+a,rid:b.rid};entries.set(a,e)}
   if(lost){lost=false;return r.abort('internetdisconnected')}
   return reply(e);
  }
  return reply({},404);
 });
 async function login(email,connect=false){
  if(connect){await page.locator('#url').fill('https://qa-isolated.supabase.co');await page.locator('#key').fill('sb_publishable_synthetic');await page.getByRole('button',{name:'Conectar catálogo'}).click()}
  await expect(page.locator('#auth')).toBeVisible();await page.locator('#email').fill(email);await page.locator('#pass').fill('synthetic-password');await page.getByRole('button',{name:'Iniciar sesión'}).click();await expect(page.locator('#status')).toContainText('Sesión de prueba iniciada');
 }
 async function submit(){await page.getByRole('button',{name:'Pronósticos de prueba'}).click();await page.getByRole('button',{name:'Local · encuentro 1'}).click();await page.locator('#detail input').fill('2');await page.getByRole('button',{name:'Registrar pronósticos de prueba'}).click()}
 await page.goto('https://lb.test/#player');await login('a@example.test',true);await submit();await expect.poll(()=>attempts.length).toBe(1);
 await expect.poll(()=>page.evaluate(()=>localStorage.length)).toBe(1);
 const stored=await page.evaluate(()=>JSON.stringify(Object.entries(localStorage)));expect(stored).not.toMatch(/synthetic|example\.test|m1|password|refresh_token/);
 await page.reload();await login('b@example.test',true);await submit();await expect(page.getByText('Participación registrada')).toBeVisible();expect(attempts[1].rid).not.toBe(attempts[0].rid);
 await page.locator('#logout').click();await login('a@example.test');await submit();await expect(page.getByText('Participación registrada')).toBeVisible();expect(attempts[2].rid).toBe(attempts[0].rid);expect(entries.size).toBe(2);await expect.poll(()=>page.evaluate(()=>localStorage.length)).toBe(0);
});

test('two real tabs allocate same pending UUID and cannot resurrect confirmed ID',async({context})=>{
 await context.route('https://lb.test/**',r=>r.fulfill({contentType:'text/html',body:html}));
 const a=await context.newPage(),b=await context.newPage();
 await Promise.all([a.goto('https://lb.test/#player'),b.goto('https://lb.test/#player')]);
 const init=async page=>page.evaluate(()=>{window.testLedger=LBRetry.create(localStorage);return !!navigator.locks});
 expect(await init(a)).toBe(true);expect(await init(b)).toBe(true);
 const args=['qa-isolated','a'.repeat(64),eid];
 for(let i=0;i<20;i++){
  const [x,y]=await Promise.all([a.evaluate(v=>testLedger.acquire(...v),args),b.evaluate(v=>testLedger.acquire(...v),args)]);
  expect(x).toBe(y);
  await a.evaluate(v=>testLedger.acknowledge(...v),[...args,x]);
  expect(await b.evaluate(()=>localStorage.length)).toBe(0);
  const fresh=await b.evaluate(v=>testLedger.acquire(...v),args);expect(fresh).not.toBe(x);
  await a.evaluate(v=>testLedger.acknowledge(...v),[...args,x]);
  expect(await b.evaluate(v=>testLedger.acquire(...v),args)).toBe(fresh);
  await b.evaluate(v=>testLedger.acknowledge(...v),[...args,fresh]);
 }
 await a.close();await b.close();
});
