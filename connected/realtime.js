/* LB-SYNC-004: Supabase Phoenix v1 public revision subscription, never private data. */
(function(g){
"use strict";
g.LBRealtime=Object.freeze({start(base,key,onChange,onState=()=>{}){
 const u=new URL(base);if(u.protocol!=="https:"||!/^([a-z0-9-]+)\.supabase\.co$/.test(u.hostname))throw Error("Invalid Realtime origin");
 const url=new URL("wss://"+u.hostname+"/realtime/v1/websocket");url.searchParams.set("apikey",key);url.searchParams.set("vsn","1.0.0");
 const topic="realtime:lb-revision";let ws=null,stopped=false,retry=null,beat=null,deadline=null,attempt=0,seq=0,pending=null,joined=false;
 function clear(){clearTimeout(deadline);clearInterval(beat);pending=null;joined=false}
 function send(event,payload,channel=topic){const ref=String(++seq);ws.send(JSON.stringify({topic:channel,event,payload,ref}));return ref}
 function schedule(){if(stopped||retry!==null)return;onState("fallback");const ms=Math.min(30000,1000*2**Math.min(attempt++,5))+Math.random()*500;retry=setTimeout(()=>{retry=null;connect()},ms)}
 function connect(){if(stopped||ws)return;onState("connecting");let s;try{s=new WebSocket(url.href)}catch{schedule();return}ws=s;
 const fail=()=>{if(ws!==s)return;ws=null;clear();try{s.close()}catch{}schedule()};
 deadline=setTimeout(fail,12000);
 s.onopen=()=>{if(ws!==s)return;pending=send("phx_join",{config:{broadcast:{ack:false,self:false},presence:{key:""},postgres_changes:[{event:"UPDATE",schema:"public",table:"lb_realtime_revision"}],private:false},...(key.startsWith("sb_publishable_")?{}:{access_token:key})})};
 s.onmessage=e=>{if(ws!==s)return;let m;try{m=JSON.parse(e.data)}catch{return}
 if(m.event==="phx_error"||m.event==="phx_close"){fail();return}
 if(m.event==="system"&&m.payload?.status==="error"){fail();return}
 if(m.event==="phx_reply"&&m.ref===pending){if(m.payload?.status!=="ok"){fail();return}pending=null;clearTimeout(deadline);
 if(!joined){joined=true;attempt=0;onState("live");onChange();beat=setInterval(()=>{if(ws!==s)return;if(pending){fail();return}pending=send("heartbeat",{},"phoenix");deadline=setTimeout(fail,10000)},25000)}return}
 if(joined&&m.topic===topic&&m.event==="postgres_changes"&&m.payload?.data?.schema==="public"&&m.payload?.data?.table==="lb_realtime_revision")onChange();
 };
 s.onerror=fail;s.onclose=fail;
 }
 function resume(){if(stopped)return;if(retry!==null){clearTimeout(retry);retry=null}if(!ws)connect();onChange()}
 g.addEventListener("online",resume);connect();
 return ()=>{stopped=true;clearTimeout(retry);clear();g.removeEventListener("online",resume);const s=ws;ws=null;if(s)try{s.close()}catch{}onState("off")};
}});
})(window);
