const {test,expect}=require('@playwright/test');
const fs=require('node:fs');
const html=fs.readFileSync('connected/index.html','utf8');
const eid='10000000-0000-4000-8000-000000000001';
for(const viewport of [{width:320,height:568},{width:360,height:800},{width:390,height:844},{width:430,height:932},{width:844,height:390}]) test('mobile Admin and Player '+viewport.width+'x'+viewport.height,async({browser},testInfo)=>{
 const events=[],entries=[],calls=[],errors=[];
 const setup=async(mode)=>{
  const context=await browser.newContext({viewport,isMobile:true,hasTouch:true,deviceScaleFactor:1}); const page=await context.newPage();
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('https://lb.test/**',r=>r.fulfill({contentType:'text/html',body:html}));
  await page.route('https://qa-isolated.supabase.co/**',async r=>{
   const q=r.request(),u=new URL(q.url()),p=u.pathname,b=q.postDataJSON()||{},auth=q.headers().authorization||'',role=auth.includes('owner')?'owner':'player';
   const reply=(body,status=200)=>r.fulfill({status,contentType:'application/json',headers:{'access-control-allow-origin':'*','access-control-allow-headers':'*','access-control-allow-methods':'GET,POST,OPTIONS'},body:JSON.stringify(body)});
   if(q.method()==='OPTIONS')return reply({});
   calls.push(p);
   if(p.endsWith('lb_stage_check'))return reply(true);
   if(p.endsWith('/token'))return reply({access_token:b.email?.startsWith('admin')?'owner-token':'player-token',refresh_token:'test-refresh',expires_in:3600});
   if(p.endsWith('/auth/v1/user'))return reply({id:role==='owner'?'00000000-0000-4000-8000-000000000001':'00000000-0000-4000-8000-000000000002'});
   if(p.endsWith('lb_sync_role'))return reply(role);
   if(p.endsWith('/logout'))return reply({});
   if(p.endsWith('lb_connected_mine'))return reply(entries.filter(x=>x.role===role));
   if(p.endsWith('lb_stage_counts'))return reply({entries:entries.length,final:false});
   if(p.endsWith('lb_stage_change')){const e=events.find(x=>x.id===b.eid);Object.assign(e,b.patch,{version:e.version+1});return reply(e)}
   if(p.endsWith('lb_connected_submit')){const e={id:'receipt-1',name:events[0].name,alias:'Fan 001',role};entries.push(e);return reply(e)}
   if(p.endsWith('lb_connected_set_results'))return reply({final:true});
   if(p.endsWith('lb_connected_ranking'))return reply([{rank:1,alias:'Fan 001',points:1,tieDistance:0}]);
   if(p.endsWith('lb_sync_events')){if(q.method()==='POST'){const e={...b,id:eid,status:'draft',hidden:false,version:1};events.push(e);return reply([e])}return reply(events.filter(e=>auth.includes('owner')||(!e.hidden&&e.status!=='draft')))}
   return reply({},404);
  });
  await page.routeWebSocket('wss://qa-isolated.supabase.co/**',ws=>ws.close());
  await page.goto('https://lb.test/#'+mode);
  await page.locator('#url').fill('https://qa-isolated.supabase.co');await page.locator('#key').fill('sb_publishable_test');
  await page.getByRole('button',{name:'Conectar catálogo'}).click();
  await expect(page.locator('#auth')).toBeVisible();
  await page.locator('#email').fill(mode==='admin'?'admin@example.test':'player@example.test');await page.locator('#pass').fill('fake-password');
  await page.getByRole('button',{name:'Iniciar sesión'}).click();
  await expect(page.locator('#logout')).toBeVisible();return page;
 };
 const a=await setup('admin'),p=await setup('player');
 const visual=async(page,name)=>{const metrics=await page.evaluate(()=>({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,small:[...document.querySelectorAll('button,input,select,textarea')].filter(x=>x.getClientRects().length&&x.getBoundingClientRect().height<44).map(x=>x.id||x.textContent)}));expect(metrics.scroll).toBeLessThanOrEqual(metrics.width+1);expect(metrics.small).toEqual([]);await page.screenshot({path:testInfo.outputPath(name+'.png'),fullPage:true,animations:'disabled'});};
 await visual(a,'admin-editor');await visual(p,'player-catalog');
 await a.locator('#ename').fill('QA Jornada');await a.locator('#close').fill('2099-01-01T12:00');await a.locator('#items').fill('A | B');
 await a.getByRole('button',{name:'Crear borrador'}).click();
 await expect(a.getByText('QA Jornada')).toBeVisible();await expect(p.getByText('QA Jornada')).toHaveCount(0);
 await a.getByRole('button',{name:'Publicar'}).click();await expect(p.getByText('QA Jornada')).toBeVisible({timeout:15000});
 await p.getByRole('button',{name:'Pronósticos de prueba'}).click();await p.getByRole('button',{name:'Local · encuentro 1'}).click();await p.locator('#detail input').fill('2');await visual(p,'player-picks');
 await p.getByRole('button',{name:'Registrar pronósticos de prueba'}).click();await expect(p.getByText('Participación registrada')).toBeVisible();
 await a.getByRole('button',{name:'Cerrar',exact:true}).click();await a.getByRole('button',{name:'Resultados',exact:true}).click();await a.getByRole('button',{name:'Local · encuentro 1'}).click();await a.locator('#detail input').fill('2');a.once('dialog',d=>d.accept());await a.getByRole('button',{name:'Confirmar resultados de prueba'}).click();await expect(a.getByText('Fan 001')).toBeVisible();
 await p.locator('#refresh').click();await p.getByRole('button',{name:'Clasificación'}).click();await expect(p.locator('#detail')).toContainText('Fan 001');await visual(p,'player-ranking');await visual(a,'admin-results');
 await p.locator('#logout').click();await expect(p.locator('#auth')).toBeVisible();await expect(p.locator('#history')).toBeHidden();await expect(p.locator('#detail')).toBeHidden();expect(calls).toContain('/auth/v1/logout');expect(errors).toEqual([]);
});

test('session expiry, refresh rejection and network recovery in Chromium',async({page})=>{
 let calls=0, rejectRefresh=false, offline=false;
 await page.route('https://lb.test/**',r=>r.fulfill({contentType:'text/html',body:html}));
 await page.route('https://qa-isolated.supabase.co/**',async r=>{
  const q=r.request(),u=new URL(q.url()),p=u.pathname;
  const reply=(body,status=200)=>r.fulfill({status,contentType:'application/json',headers:{'access-control-allow-origin':'*','access-control-allow-headers':'*','access-control-allow-methods':'GET,POST,OPTIONS'},body:JSON.stringify(body)});
  if(q.method()==='OPTIONS')return reply({});
  if(offline)return r.abort('internetdisconnected');
  if(p.endsWith('lb_stage_check'))return reply(true);
  if(p.endsWith('/token')){
   if(u.searchParams.get('grant_type')==='refresh_token'){calls++;if(rejectRefresh)return reply({},401);return reply({access_token:'renewed',refresh_token:'rotated',expires_in:3600})}
   return reply({access_token:'initial',refresh_token:'initial-refresh',expires_in:1});
  }
  if(p.endsWith('/auth/v1/user'))return reply({id:'00000000-0000-4000-8000-000000000001'});
  if(p.endsWith('lb_sync_role'))return reply('owner');
  if(p.endsWith('lb_sync_events'))return reply([]);
  return reply({},404);
 });
 await page.routeWebSocket('wss://qa-isolated.supabase.co/**',ws=>ws.close());
 await page.goto('https://lb.test/#admin');
 await page.locator('#url').fill('https://qa-isolated.supabase.co');
 await page.locator('#key').fill('sb_publishable_test');
 await page.getByRole('button',{name:'Conectar catálogo'}).click();
 await expect(page.locator('#auth')).toBeVisible();
 await page.locator('#email').fill('admin@example.test');await page.locator('#pass').fill('fake-password');
 await page.getByRole('button',{name:'Iniciar sesión'}).click();
 await expect(page.locator('#status')).toContainText('Sesión de prueba iniciada');
 expect(calls).toBe(1);
 offline=true;await page.locator('#refresh').click();
 await expect(page.locator('#status')).not.toContainText('Sesión de prueba iniciada');
 await expect(page.locator('#logout')).toBeVisible();
 offline=false;await page.locator('#refresh').click();
 await expect(page.locator('#status')).toContainText('Catálogo actualizado');
 await page.clock.install();rejectRefresh=true;await page.clock.fastForward(3601000);
 await page.locator('#refresh').click();
 await expect(page.locator('#auth')).toBeVisible();
 await expect(page.locator('#editor')).toBeHidden();
 await expect(page.locator('#history')).toBeHidden();
});
