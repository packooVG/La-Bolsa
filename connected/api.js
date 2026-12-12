/* LB-SYNC-002: staging-only REST/RPC adapter. No credentials in storage. */
(function(g){"use strict";
function connect(base,key,send=fetch){
 const u=new URL(base);
 if(u.protocol!=="https:"||!(/^[a-z0-9-]+\.supabase\.co$/.test(u.hostname))||u.pathname!=="/"||u.search||u.hash||u.username||u.password||u.port)throw Error("URL HTTPS de Supabase inválida");
 if(!/^sb_publishable_[A-Za-z0-9_-]+$/.test(key)){let role;try{role=JSON.parse(atob(key.split(".")[1].replace(/-/g,"+").replace(/_/g,"/"))).role}catch{}if(role!=="anon")throw Error("Utiliza exclusivamente una clave pública");}
 let token=null;
 const fields="id,name,format,close_at,items,status,hidden,version,updated_at";
 async function request(path,method="GET",body,session=false,prefer=false){
  const headers={apikey:key,"Content-Type":"application/json"};
  if(session){if(!token)throw Error("Inicia sesión de prueba");headers.Authorization="Bearer "+token;}
  else if(!key.startsWith("sb_publishable_"))headers.Authorization="Bearer "+key;
  if(prefer)headers.Prefer="return=representation";
  const r=await send(u.origin+path,{method,headers,cache:"no-store",redirect:"error",...(body===undefined?{}:{body:JSON.stringify(body)})});
  if(!r.ok){if(r.status===401)token=null;throw Error("Solicitud rechazada ("+r.status+")");}
  return r.status===204?null:r.json();
 }
 const rpc=(name,body,auth=true)=>request("/rest/v1/rpc/"+name,"POST",body,auth);
 const id=x=>{if(typeof x!=="string"||!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(x))throw Error("ID inválido");return x};
 const version=x=>{if(!Number.isSafeInteger(x)||x<1)throw Error("Versión inválida");return x};
 return Object.freeze({
 async login(email,password){token=null;const r=await request("/auth/v1/token?grant_type=password","POST",{email,password});if(typeof r.access_token!=="string"||!r.access_token)throw Error("Sesión inválida");token=r.access_token;try{return await rpc("lb_sync_role",{})||"player"}catch(e){token=null;throw e}},
 logout(){token=null}, signedIn(){return !!token},
 list(admin=false){return request("/rest/v1/lb_sync_events?select="+fields+"&order=close_at.asc"+(admin?"":"&status=in.(published,closed)&hidden=eq.false"),"GET",undefined,admin)},
 async create(d){const r=await request("/rest/v1/lb_sync_events?select="+fields,"POST",d,true,true);if(r?.length!==1)throw Error("No se creó borrador");return r[0]},
 async change(e,p){const r=await request("/rest/v1/lb_sync_events?select="+fields+"&id=eq."+id(e.id)+"&version=eq."+version(e.version),"PATCH",p,true,true);if(r?.length!==1)throw Error("Versión obsoleta o permiso insuficiente");return r[0]},
 submit(eid,rid,p,t){return rpc("lb_connected_submit",{eid:id(eid),rid:id(rid),p,t})},
 mine(){return rpc("lb_connected_mine",{})},
 results(e,p,t){return rpc("lb_connected_set_results",{eid:id(e.id),expected:version(e.version),p,t})},
 ranking(eid){return rpc("lb_connected_ranking",{eid:id(eid)},false)}
 });
}
g.LBConnected=Object.freeze({connect});
})(typeof window!=="undefined"?window:globalThis);
