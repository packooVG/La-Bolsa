/* LB retry ledger: only random request IDs and expiry; no credentials or picks. */
(function(g){"use strict";
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const prefix="lb.retry.v2.";const ttl=7*86400000;
function create(storage,clock=Date.now,random=()=>crypto.randomUUID()){
 const memory=new Map();
 function key(project,account,event){if(!/^[a-f0-9]{64}$/.test(account))throw Error("Cuenta inválida");if(!/^[a-z0-9-]+$/.test(project)||!/^[0-9a-f-]{36}$/i.test(event))throw Error("Ámbito inválido");return prefix+project+"."+account+"."+event.toLowerCase()}
 function read(k){let x;try{x=JSON.parse(storage.getItem(k))}catch{x=memory.get(k)};
 if(x&&uuid.test(x.rid)&&Number.isFinite(x.expires)&&x.expires>clock()&&x.expires<=clock()+ttl)return x;return null}
 function remove(k){memory.delete(k);try{storage.removeItem(k)}catch{}}
 const atomic=(k,fn)=>g.navigator?.locks?g.navigator.locks.request(k,{mode:'exclusive'},fn):Promise.resolve().then(fn);
 const ledger=Object.freeze({
 get(project,account,event){const k=key(project,account,event),old=read(k);if(old)return old.rid;const x={rid:random(),expires:clock()+ttl};memory.set(k,x);try{storage.setItem(k,JSON.stringify(x))}catch{}return x.rid},
 confirm(project,account,event,rid){const k=key(project,account,event);if(read(k)?.rid===rid)remove(k)},
 async acquire(project,account,event){const k=key(project,account,event);return atomic(k,()=>ledger.get(project,account,event))},
 async acknowledge(project,account,event,rid){const k=key(project,account,event);return atomic(k,()=>ledger.confirm(project,account,event,rid))},
 prune(){try{for(let i=storage.length-1;i>=0;i--){const k=storage.key(i);if(k?.startsWith("lb.retry.v1.")||(k?.startsWith(prefix)&&!read(k)))remove(k)}}catch{}}
 });
 return ledger;
}
g.LBRetry=Object.freeze({create,async scope(project,uid){if(!/^[a-z0-9-]+$/.test(project)||!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(uid))throw Error("Identidad inválida");const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode("lb-retry-v2:"+project+":"+uid.toLowerCase()));return Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join("")}});
})(typeof window!=="undefined"?window:globalThis);
