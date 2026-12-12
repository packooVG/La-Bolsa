"""Disposable PostgreSQL only. Bursts are queued through a bounded connection pool."""
import asyncio,asyncpg,os,uuid,time,random,json,math,collections
def pct(xs,p): return round(sorted(xs)[math.ceil(len(xs)*p)-1],3) if xs else None
def host():
 with open('/proc/stat') as f: cpu=list(map(int,f.readline().split()[1:]))
 with open('/proc/meminfo') as f: mem={l.split(':')[0]:int(l.split()[1]) for l in f if l.split()[1].isdigit()}
 return sum(cpu[:8]),cpu[3]+cpu[4],mem['MemTotal']-mem['MemAvailable']
async def main():
 pool=await asyncpg.create_pool(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test',min_size=40,max_size=40)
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
 async def run(level,ne,cap,skew,warm=False):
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
    await asyncio.sleep(.1)
  mon=asyncio.create_task(monitor()); t=time.perf_counter()
  try: out=await asyncio.gather(*(one(i) for i in order))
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
  metric=dict(level=level,events=ne,capacity=cap,distribution='hotspot' if skew else 'uniform',accepted=sum(got.values()),replays=replays,limits=limits,errors=errors,duplicates=0,elapsed_s=round(elapsed,3),requests_per_s=round(level/elapsed,2),p50_ms=pct([x[1] for x in out],.5),p95_ms=pct([x[1] for x in out],.95),p99_ms=pct([x[1] for x in out],.99),retry_p95_ms=pct([x[1] for i,x in zip(order,out) if i<seed],.95),new_p95_ms=pct([x[1] for i,x in zip(order,out) if i>=seed and x[0]=='ok'],.95),peak_active=max((x[0] for x in samples),default=0),peak_lock_waiters=max((x[1] for x in samples),default=0),host_cpu_pct=round(100*(1-(after[1]-before[1])/max(1,after[0]-before[0])),2),host_peak_used_mib=round(max([before[2],after[2]]+[x[2] for x in samples])/1024,1),samples=len(samples))
  if not warm: print('MASSIVE_METRIC '+json.dumps(metric),flush=True)
  return events,users,ids,mapping,pre
 await run(100,2,500,False,True)
 for level,ne,cap in [(1000,1,1000),(2500,5,500),(5000,10,1000),(10000,20,2500),(25000,50,5000),(50000,100,10000)]:
  for skew in (False,True): await run(level,ne,cap,skew)
 # Rollback and concurrent close check on dedicated synthetic events.
 es,us,rs,mp,pre=await run(100,5,500,False,True)
 await admin.execute("insert into public.lb_sync_staff values($1,'owner') on conflict do nothing",owner)
 async def close(e):
  async with pool.acquire() as db:
   async with db.transaction():
    await db.execute('set local role authenticated')
    await db.fetchval("select set_config('request.jwt.claim.sub',$1,true)",str(owner))
    await db.fetchval("select public.lb_stage_change($1,1,$2::jsonb)",e,'{"status":"closed"}')
 await asyncio.gather(*(close(e) for e in es))
 for i in range(len(pre)):
  x=await req(mp[i],us[i],rs[i]); assert x[0]=='ok' and x[2]==pre[i][2]
 fresh=uuid.uuid4(); await admin.execute('insert into auth.users values($1)',fresh)
 for e in es:
  x=await req(e,fresh,uuid.uuid4()); assert x[0]=='error' and 'EVENT_UNAVAILABLE' in x[2]
 # A transaction that inserts successfully but rolls back must not leave receipt or counter drift.
 eid=uuid.uuid4(); rid=uuid.uuid4()
 await admin.execute("""insert into public.lb_sync_events(id,name,format,close_at,items,status,created_by) values($1,'Rollback QA','football',now()+interval '1 hour','[{"home":"A","away":"B"}]','published',$2)""",eid,owner)
 async with pool.acquire() as db:
  tx=db.transaction(); await tx.start()
  await db.execute('set local role authenticated')
  await db.fetchval("select set_config('request.jwt.claim.sub',$1,true)",str(fresh))
  await db.fetchval("select public.lb_connected_submit($1,$2,$3::jsonb,2)",eid,rid,'{"m1":"L"}')
  await tx.rollback()
 assert await admin.fetchval('select entries from lb_private.event_capacity where event_id=$1',eid)==0
 assert await admin.fetchval('select count(*) from public.lb_connected_entries where event_id=$1',eid)==0
 assert (await req(eid,fresh,rid))[0]=='ok'
 print('MASSIVE_CLOSE_ROLLBACK_ASSERTIONS_PASSED',flush=True)
 await admin.close(); await pool.close()
 print('MASSIVE_ASSERTIONS_PASSED',flush=True)
asyncio.run(main())
