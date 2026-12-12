/* LB retry ledger: only random request IDs and expiry; no credentials or picks. */
(function(g){"use strict";
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const prefix="lb.retry.v1.";const ttl=7*86400000;
function create(storage,clock=Date.now,random=()=>crypto.randomUUID()){
 const memory=new Map();
 function key(project,event){if(!/^[a-z0-9-]+$/.test(project)||!/^[0-9a-f-]{36}$/i.test(event))throw Error("Ámbito inválido");return prefix+project+"."+event.toLowerCase()}
 function read(k){let x;try{x=JSON.parse(storage.getItem(k))}catch{}if(!x)x=memory.get(k);
 if(x&&uuid.test(x.rid)&&Number.isFinite(x.expires)&&x.expires>clock()&&x.expires<=clock()+ttl)return x;return null}
 function remove(k){memory.delete(k);try{storage.removeItem(k)}catch{}}
 return Object.freeze({
 get(project,event){const k=key(project,event),old=read(k);if(old)return old.rid;const x={rid:random(),expires:clock()+ttl};memory.set(k,x);try{storage.setItem(k,JSON.stringify(x))}catch{}return x.rid},
 confirm(project,event,rid){const k=key(project,event);if(read(k)?.rid===rid)remove(k)},
 prune(){try{for(let i=storage.length-1;i>=0;i--){const k=storage.key(i);if(k?.startsWith(prefix)&&!read(k))remove(k)}}catch{}}
 });
}
g.LBRetry=Object.freeze({create});
})(typeof window!=="undefined"?window:globalThis);
