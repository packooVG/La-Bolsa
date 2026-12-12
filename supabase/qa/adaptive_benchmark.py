"""Disposable PostgreSQL only. Bursts are queued through a bounded connection pool."""
import asyncio,asyncpg,os,uuid,time,random,json,math,collections,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'experimental'))
from adaptive_traffic import AdaptiveTraffic
def pct(xs,p): return round(sorted(xs)[math.ceil(len(xs)*p)-1],3) if xs else None
def host():
 with open('/proc/stat') as f: cpu=list(map(int,f.readline().split()[1:]))
 with open('/proc/meminfo') as f: mem={l.split(':')[0]:int(l.split()[1]) for l in f if l.split()[1].isdigit()}
 return sum(cpu[:8]),cpu[3]+cpu[4],mem['MemTotal']-mem['MemAvailable']
async def main():
 pool=await asyncpg.create_pool(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test',min_size=int(os.environ['POOL_SIZE']),max_size=int(os.environ['POOL_SIZE']))
 admin=await asyncpg.connect(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test')
 owner=uuid.uuid4()
 await admin.execute('insert into auth.users(id) values($1)',owner)
 async def req(e,u,r,p='{"m1":"L"}'):
  start=time.perf_counter()
  try:
   async with pool.acquire(timeout=120) as db:
    async with db.transaction():
     await db.execute('set local role authenticated')
     await db.fetchval("select set_config('request.jwt.claim.sub',$1,true)",str(u))
     raw=await db.fetchval("select public.lb_connected_submit($1,$2,$3::jsonb,2)",e,r,p,timeout=120)
   return 'ok',(time.perf_counter()-start)*1000,json.loads(raw)['id']
  except Exception as ex:
   return ('limit' if 'LIMIT_REACHED' in str(ex) else 'error'),(time.perf_counter()-start)*1000,str(ex)
 async def run(level,ne,cap,skew,warm=False,mode='direct'):
  scheduler=AdaptiveTraffic(int(os.environ['POOL_SIZE'])) if mode=='adaptive' else None
  events=[uuid.uuid4() for _ in range(ne)]
  await admin.executemany("""insert into public.lb_sync_events(id,name,format,close_at,items,status,created_by) values($1,'Massive QA','football',now()+interval '2 hours','[{"home":"A","away":"B"}]','published',$2)""",[(e,owner) for e in events])
  await admin.execute('update lb_private.event_capacity set capacity=$1 where event_id=any($2::uuid[])',cap,events)
  nr=level//5; nn=level-nr; seed=min(nr,ne*10)
  users=[uuid.uuid4() for _ in range(seed+nn)]; ids=[uuid.uuid4() for _ in users]
  await admin.executemany('insert into auth.users(id) values($1)',[(u,) for u in users])
  mapping=[events[i%ne] for i in range(seed)]
  mapping += [events[0] if skew and i%10<8 else events[(i//10)%ne] if skew else events[i%ne] for i in range(nn)]
  async def one(i): return await req(mapping[i],users[i],ids[i])
  pre=await asyncio.gather(*(one(i) for i in range(seed)))
  assert all(x[0]=='ok' for x in pre),pre[:3]
  order=[i%seed for i in range(nr)]+list(range(seed,seed+nn))
  random.Random(level+int(skew)).shuffle(order)
  before=host(); samples=[]; running=True
  async def monitor():
   while running:
    a=await admin.fetchrow("select count(*) filter(where state='active') as active,count(*) filter(where wait_event_type='Lock') as waiting from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()")
    samples.append((a['active'],a['waiting'],host()[2]))
    if scheduler: scheduler.feedback(a['active'],a['waiting'])
    await asyncio.sleep(.1)
  mon=asyncio.create_task(monitor()); t=time.perf_counter()
  async def measured(i):
   status,service,receipt=await one(i)
   return status,(time.perf_counter()-t)*1000,receipt
  try:
   if scheduler: out=await scheduler.run(order,lambda i:mapping[i],lambda i:i<seed,measured)
   else: out=await asyncio.gather(*(measured(i) for i in order))
  finally:
   elapsed=time.perf_counter()-t; running=False; await mon
  after=host()
  expected=collections.Counter(mapping[:seed]); new=collections.Counter(mapping[seed:])
  expected_accept=sum(min(n,cap-expected[e]) for e,n in new.items())
  got=collections.Counter(); replays=limits=errors=0; err=[]
  for i,x in zip(order,out):
   if i<seed:
    assert x[0]=='ok' and x[2]==pre[i][2],(i,x)
    replays+=1
   elif x[0]=='ok': got[mapping[i]]+=1
   elif x[0]=='limit': limits+=1
   else: errors+=1; err.append(x[2])
  rows=await admin.fetch("""select c.event_id,c.entries,c.capacity,count(x.id) as actual,count(distinct x.owner_id) as owners,count(distinct x.alias) as aliases from lb_private.event_capacity c left join public.lb_connected_entries x on x.event_id=c.event_id where c.event_id=any($1::uuid[]) group by c.event_id,c.entries,c.capacity""",events)
  assert not errors,err[:5]
  assert sum(got.values())==expected_accept and limits==nn-expected_accept
  assert replays==nr and len(rows)==ne
  for row in rows:
   e=row['event_id']; assert row['entries']==row['actual']==row['owners']==row['aliases']==expected[e]+got[e]==expected[e]+min(new[e],cap-expected[e]),dict(row)
  metric=dict(mode=mode,pool=int(os.environ['POOL_SIZE']),scheduler=scheduler.stats if scheduler else {},level=level,events=ne,capacity=cap,distribution='hotspot' if skew else 'uniform',accepted=sum(got.values()),replays=replays,limits=limits,errors=errors,duplicates=0,elapsed_s=round(elapsed,3),requests_per_s=round(level/elapsed,2),p50_ms=pct([x[1] for x in out],.5),p95_ms=pct([x[1] for x in out],.95),p99_ms=pct([x[1] for x in out],.99),retry_p95_ms=pct([x[1] for i,x in zip(order,out) if i<seed],.95),new_p95_ms=pct([x[1] for i,x in zip(order,out) if i>=seed and x[0]=='ok'],.95),peak_active=max((x[0] for x in samples),default=0),peak_lock_waiters=max((x[1] for x in samples),default=0),host_cpu_pct=round(100*(1-(after[1]-before[1])/max(1,after[0]-before[0])),2),host_peak_used_mib=round(max([before[2],after[2]]+[x[2] for x in samples])/1024,1),samples=len(samples))
  if not warm: print('ADAPTIVE_METRIC '+json.dumps(metric),flush=True)
  return events,users,ids,mapping,pre
 await run(100,2,500,False,True)
 await run(100,2,500,False,True,'adaptive')
 # Alternate A/B ordering by pool and scenario, identical seeded workload.
 for j,(level,ne,cap) in enumerate([(10000,20,2500),(50000,100,10000)]):
  for skew in (False,True):
   modes=['direct','adaptive']
   if (int(os.environ['POOL_SIZE'])//20+j+int(skew))%2: modes.reverse()
   for mode in modes: await run(level,ne,cap,skew,False,mode)
 await admin.close(); await pool.close()
 print('ADAPTIVE_ASSERTIONS_PASSED',os.environ['POOL_SIZE'],flush=True)
asyncio.run(main())
