const adapter=function adapter(base,key,send=fetch){
 const u=new URL(base);if(u.protocol!=="https:"||!(/^[a-z0-9-]+\.supabase\.co$/.test(u.hostname))||u.pathname!=="/"||u.search||u.hash||u.username||u.password||u.port)throw Error("Usa la URL HTTPS del proyecto de pruebas *.supabase.co");
 if(!/^sb_publishable_[A-Za-z0-9_-]+$/.test(key)){let role;try{role=JSON.parse(atob(key.split(".")[1].replace(/-/g,"+").replace(/_/g,"/"))).role}catch{}if(role!=="anon")throw Error("Solo se permite la clave pública publishable o anon");}
 const fields="id,name,format,close_at,items,status,hidden,version,updated_at";let token=null;
 async function req(path,method="GET",body,auth=false,prefer=false){
  const headers={apikey:key,"Content-Type":"application/json"};if(auth){if(!token)throw Error("Inicia sesión");headers.Authorization="Bearer "+token;}else if(!key.startsWith("sb_publishable_"))headers.Authorization="Bearer "+key;if(prefer)headers.Prefer="return=representation";
  const r=await send(u.origin+path,{method,headers,...(body===undefined?{}:{body:JSON.stringify(body)})});if(!r.ok)throw Error("Solicitud rechazada ("+r.status+")");return r.status===204?null:r.json();
 }
 return {
  async login(email,password){token=null;const a=await req("/auth/v1/token?grant_type=password","POST",{email,password});if(typeof a.access_token!=="string")throw Error("Sesión inválida");token=a.access_token;try{const role=await req("/rest/v1/rpc/lb_sync_role","POST",{},true);if(!["owner","operator","analyst"].includes(role))throw Error("Sin permiso administrativo");return role;}catch(e){token=null;throw e;}},
  logout(){token=null;},
  list(admin=false){return req("/rest/v1/lb_sync_events?select="+fields+"&order=close_at.asc"+(admin?"":"&status=in.(published,closed)&hidden=eq.false"),"GET",undefined,admin);},
  async create(d){const rows=await req("/rest/v1/lb_sync_events?select="+fields,"POST",d,true,true);if(rows?.length!==1)throw Error("No se creó el borrador");return rows[0];},
  async update(row,patch){if(!/^[0-9a-f-]{36}$/i.test(row.id)||!Number.isSafeInteger(row.version)||row.version<1)throw Error("Identificador inválido");const rows=await req("/rest/v1/lb_sync_events?select="+fields+"&id=eq."+row.id+"&version=eq."+row.version,"PATCH",patch,true,true);if(rows?.length!==1)throw Error("Versión obsoleta o sin permiso; recarga");return rows[0];}
 };
};
module.exports=adapter;
