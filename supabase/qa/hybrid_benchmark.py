import asyncio,asyncpg,os,uuid,time,random,json,math
def p95(xs): return round(sorted(xs)[math.ceil(len(xs)*.95)-1],3) if xs else None
async def main():
 pool=await asyncpg.create_pool(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test',min_size=40,max_size=40)
 phase=os.environ['BENCH_PHASE']
 async def run(c,level,ratio,rep,warm=False):
  eid=uuid.uuid4(); owner=uuid.UUID('00000000-0000-4000-8000-000000000001')
  nr=round(level*ratio); nn=level-nr
  # capacity equal across architectures; spread 1000 requests over two events if necessary is not needed: expected rejections are measured.
  users=[uuid.uuid4() for _ in range(nr+nn)]; rids=[uuid.uuid4() for _ in users]
  await c.executemany('insert into auth.users(id) values($1)',[(u,) for u in users])
  await c.execute("""insert into public.lb_sync_events(id,name,format,close_at,items,status,created_by) values($1,'Mixed QA','football',now()+interval '1 hour','[{"home":"A","away":"B"}]','published',$2)""",eid,owner)
  async def req(i):
   start=time.perf_counter()
   try:
    async with pool.acquire() as db:
     async with db.transaction():
      await db.execute('set local role authenticated')
      await db.fetchval("select set_config('request.jwt.claim.sub',$1,true)",str(users[i]))
      raw=await db.fetchval("select public.lb_connected_submit($1,$2,$3::jsonb,2)",eid,rids[i],'{"m1":"L"}')
    return i,'ok',(time.perf_counter()-start)*1000,json.loads(raw)['id']
   except Exception as e:
    return i,'limit' if 'LIMIT_REACHED' in str(e) else 'error',(time.perf_counter()-start)*1000,str(e)
  # Seed at most 250 existing receipts, cycling replay tasks for higher retry ratios.
  seed=min(nr,250)
  pre=await asyncio.gather(*(req(i) for i in range(seed)))
  assert all(x[1]=='ok' for x in pre),pre[:3]
  receipts={x[0]:x[3] for x in pre}
  order=[i%seed for i in range(nr)] + list(range(nr,nr+nn))
  random.Random(rep*10000+level+int(ratio*100)).shuffle(order)
  t=time.perf_counter(); out=await asyncio.gather(*(req(i) for i in order)); elapsed=time.perf_counter()-t
  replay=[x for x in out if x[0]<nr]; new=[x for x in out if x[0]>=nr]
  accepted=sum(x[1]=='ok' for x in new); limits=sum(x[1]=='limit' for x in new)
  assert all(x[1]=='ok' and x[3]==receipts[x[0]] for x in replay)
  assert accepted==min(nn,500-seed) and limits==nn-accepted
  count=await c.fetchval('select count(*) from public.lb_connected_entries where event_id=$1',eid)
  assert count==seed+accepted
  assert count==await c.fetchval('select count(distinct owner_id) from public.lb_connected_entries where event_id=$1',eid)
  if phase!='baseline': assert count==await c.fetchval('select entries from lb_private.event_capacity where event_id=$1',eid)
  if not warm: print('MIXED_METRIC '+json.dumps(dict(phase=phase,level=level,ratio=ratio,rep=rep,requests_per_s=round(level/elapsed,2),p95_ms=p95([x[2] for x in out]),new_p95_ms=p95([x[2] for x in new if x[1]=='ok']),retry_p95_ms=p95([x[2] for x in replay]),accepted=accepted,limits=limits,replays=len(replay),duplicates=0,errors=0)),flush=True)
 async with pool.acquire() as c:
  await run(c,100,.5,0,True)
  cases=[(n,r) for n in (100,500,1000) for r in (0,.5,.9)]
  for rep in range(3):
   order=cases[:]; random.Random(rep).shuffle(order)
   for n,r in order: await run(c,n,r,rep)
 await pool.close()
 print('MIXED_ASSERTIONS_PASSED',phase,flush=True)
asyncio.run(main())
