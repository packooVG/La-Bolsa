/* LB-SYNC-002: staging-only REST/RPC adapter. No credentials in storage. */
(function(g){"use strict";
function connect(base,key,send=fetch){
 const u=new URL(base);
 if(u.protocol!=="https:"||!(/^[a-z0-9-]+\.supabase\.co$/.test(u.hostname))||u.pathname!=="/"||u.search||u.hash||u.username||u.password||u.port)throw Error("URL HTTPS de Supabase inválida");
 if(!/^sb_publishable_[A-Za-z0-9_-]+$/.test(key)){let role;try{role=JSON.parse(atob(key.split(".")[1].replace(/-/g,"+").replace(/_/g,"/"))).role}catch{}if(role!=="anon")throw Error("Utiliza exclusivamente una clave pública");}
 let token=null, refreshToken=null, expires=0, verified=false, account=null;
 let stopRealtime=null;
 const clear=()=>{token=null;refreshToken=null;expires=0;account=null};
 const accept=r=>{if(!r?.access_token||!r?.refresh_token)throw Error('Sesión inválida');token=r.access_token;refreshToken=r.refresh_token;expires=Date.now()+Number(r.expires_in||3600)*1000};
 const fields="id,name,format,close_at,items,status,hidden,version,updated_at";
 async function request(path,method="GET",body,session=false,prefer=false){
  const headers={apikey:key,"Content-Type":"application/json"};
  if(session){if(!verified)throw Error('Staging no verificado');if(token&&Date.now()>=expires-30000){try{accept(await request('/auth/v1/token?grant_type=refresh_token','POST',{refresh_token:refreshToken}))}catch(e){clear();throw e}}if(!token)throw Error("Inicia sesión de prueba");headers.Authorization="Bearer "+token;}
  else if(!key.startsWith("sb_publishable_"))headers.Authorization="Bearer "+key;
  if(prefer)headers.Prefer="return=representation";
  const r=await send(u.origin+path,{method,headers,cache:"no-store",redirect:"error",...(body===undefined?{}:{body:JSON.stringify(body)})});
  if(!r.ok){if(r.status===401)clear();throw Error("Solicitud rechazada ("+r.status+")");}
  return r.status===204?null:r.json();
 }
 const rpc=(name,body,auth=true)=>request("/rest/v1/rpc/"+name,"POST",body,auth);
 const id=x=>{if(typeof x!=="string"||!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(x))throw Error("ID inválido");return x};
 const version=x=>{if(!Number.isSafeInteger(x)||x<1)throw Error("Versión inválida");return x};
 return Object.freeze({
 watch(onChange,onState){if(!verified)throw Error("Staging no verificado");stopRealtime?.();stopRealtime=LBRealtime.start(u.origin,key,onChange,onState);return stopRealtime},
 stopWatch(){stopRealtime?.();stopRealtime=null},
 async verify(){verified=false;verified=await rpc("lb_stage_check",{ref:u.hostname.split(".")[0]},false)===true;if(!verified)throw Error("Proyecto staging no autorizado");return true},
 async login(email,password){if(!verified)throw Error("Staging no verificado");clear();try{accept(await request("/auth/v1/token?grant_type=password","POST",{email,password}));const user=await request("/auth/v1/user","GET",undefined,true);account=await LBRetry.scope(u.hostname.split(".")[0],user.id);return await rpc("lb_sync_role",{})||"player"}catch(e){clear();throw e}},
 async logout(){try{if(token)await request('/auth/v1/logout?scope=local','POST',undefined,true)}finally{clear()}}, signedIn(){return !!token}, retryScope(){if(!token||!account)throw Error("Identidad no verificada");return account}, role(){return rpc("lb_sync_role",{})},
 list(admin=false){if(!verified)throw Error("Staging no verificado");return request("/rest/v1/lb_sync_events?select="+fields+"&order=close_at.asc"+(admin?"":"&status=in.(published,closed)&hidden=eq.false"),"GET",undefined,admin)},
 async create(d){const r=await request("/rest/v1/lb_sync_events?select="+fields,"POST",d,true,true);if(r?.length!==1)throw Error("No se creó borrador");return r[0]},
 change(e,p){return rpc("lb_stage_change",{eid:id(e.id),expected:version(e.version),patch:p})},
 counts(eid){return rpc("lb_stage_counts",{eid:id(eid)})},
 submit(eid,rid,p,t){return rpc("lb_connected_submit",{eid:id(eid),rid:id(rid),p,t})},
 mine(){return rpc("lb_connected_mine",{})},
 results(e,p,t){return rpc("lb_connected_set_results",{eid:id(e.id),expected:version(e.version),p,t})},
 ranking(eid){if(!verified)throw Error("Staging no verificado");return rpc("lb_connected_ranking",{eid:id(eid)},false)}
 });
}
g.LBConnected=Object.freeze({connect});
})(typeof window!=="undefined"?window:globalThis);
