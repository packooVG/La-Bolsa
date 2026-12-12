"""LB-SYNC-005.6: paced, bounded endurance with real PostgreSQL transactions.
Disposable CI only. Memory trend signals are not proof of leak absence.
"""
import asyncio,asyncpg,os,uuid,time,random,json,math,collections,gc,tracemalloc,statistics,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'experimental'))
from adaptive_traffic import AdaptiveTraffic

def pct(xs,p): return round(sorted(xs)[math.ceil(len(xs)*p)-1],3) if xs else None
def rss():
 with open('/proc/self/status') as f:
  return next(int(l.split()[1]) for l in f if l.startswith('VmRSS:'))/1024
def host_used():
 with open('/proc/meminfo') as f:
  m={l.split(':')[0]:int(l.split()[1]) for l in f if l.split()[1].isdigit()}
 return (m['MemTotal']-m['MemAvailable'])/1024

async def main():
 mode=os.environ['ENDURANCE_MODE']
 seconds=int(os.environ.get('PHASE_SECONDS','120'))
 pool_size=40
 pool=await asyncpg.create_pool(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test',min_size=pool_size,max_size=pool_size)
 admin=await asyncpg.connect(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test')
 owner=uuid.uuid4(); events=[uuid.uuid4() for _ in range(20)]
 await admin.execute('insert into auth.users(id) values($1)',owner)
 await admin.executemany("""insert into public.lb_sync_events(id,name,format,close_at,items,status,created_by) values($1,'Endurance QA','football',now()+interval '2 hours','[{"home":"A","away":"B"}]','published',$2)""",[(e,owner) for e in events])
 await admin.execute('update lb_private.event_capacity set capacity=10000 where event_id=any($1::uuid[])',events)
 seeds=[(events[i%20],uuid.uuid4(),uuid.uuid4(),True) for i in range(200)]
 await admin.executemany('insert into auth.users(id) values($1)',[(u,) for e,u,r,x in seeds])
 async def request(item):
  e,u,r,replay=item
  async with pool.acquire(timeout=30) as c:
   async with c.transaction():
    await c.execute('set local role authenticated')
    await c.fetchval("select set_config('request.jwt.claim.sub',$1,true)",str(u))
    raw=await c.fetchval("select public.lb_connected_submit($1,$2,$3::jsonb,2)",e,r,'{"m1":"L"}',timeout=30)
  return json.loads(raw)['id']
 receipts=await asyncio.gather(*(request(i) for i in seeds))
 lookup={i[2]:r for i,r in zip(seeds,receipts)}
 expected=collections.Counter(i[0] for i in seeds)
 scheduler=AdaptiveTraffic(pool_size,window=1024,per_event=2) if mode=='adaptive' else None
 running=True; samples=[]
 async def monitor():
  while running:
   a=await admin.fetchrow("""select count(*) filter(where state='active') active,count(*) filter(where wait_event_type='Lock') waiting from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()""")
   if scheduler: scheduler.feedback(a['active'],a['waiting'])
   samples.append((a['active'],a['waiting'],host_used()))
   await asyncio.sleep(.25)
 # Monitoring needs its own connection because setup/validation uses admin.
 monitor_db=await asyncpg.connect(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test')
 async def monitor_safe():
  while running:
   a=await monitor_db.fetchrow("""select count(*) filter(where state='active') active,count(*) filter(where wait_event_type='Lock') waiting from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()""")
   if scheduler: scheduler.feedback(a['active'],a['waiting'])
   samples.append((a['active'],a['waiting'],host_used()))
   await asyncio.sleep(.25)
 rng=random.Random(5056); totals=collections.Counter(); memory=[]; latencies=[]; retry_latencies=[]; new_latencies=[]
 async def batch(rate,replay_only=False):
  # One-second offered batch; no overlapping batches or hidden catch-up.
  nn=0 if replay_only else rate//5
  new=[(events[0] if i%10<8 else events[(i//10)%20],uuid.uuid4(),uuid.uuid4(),False) for i in range(nn)]
  if new: await admin.executemany('insert into auth.users(id) values($1)',[(u,) for e,u,r,x in new])
  items=new+[rng.choice(seeds) for _ in range(rate-nn)]
  rng.shuffle(items); start=time.perf_counter()
  async def op(i):
   try: return 'ok',await request(i),(time.perf_counter()-start)*1000
   except Exception as ex: return 'error',str(ex),(time.perf_counter()-start)*1000
  if scheduler: out=await scheduler.run(items,lambda i:i[0],lambda i:i[3],op)
  else: out=await asyncio.gather(*(op(i) for i in items))
  for item,(status,receipt,ms) in zip(items,out):
   if status!='ok': totals['errors']+=1; raise AssertionError((status,receipt))
   if item[3]:
    assert receipt==lookup[item[2]],'receipt mismatch'
    totals['replays']+=1; retry_latencies.append(ms)
   else:
    expected[item[0]]+=1; totals['writes']+=1; new_latencies.append(ms)
   latencies.append(ms)
  totals['requests']+=len(items)
  return time.perf_counter()-start
 async def phase(name,rate,duration,replay_only=False,record=True):
  started=time.monotonic(); tick=started; next_report=started+30
  prev=totals.copy(); missed=0
  while time.monotonic()-started<duration:
   tick=time.monotonic()
   elapsed=await batch(rate,replay_only)
   delay=1-(time.monotonic()-tick)
   if delay>0: await asyncio.sleep(delay)
   else: missed+=1
   now=time.monotonic()
   if now>=next_report or now-started>=duration:
    gc.collect(); current,peak=tracemalloc.get_traced_memory()
    elapsed_phase=now-started
    interval_requests=totals['requests']-prev['requests']
    metric=dict(mode=mode,phase=name,elapsed_s=round(elapsed_phase,2),offered_rate=rate,requests=interval_requests,p95_ms=pct(latencies,.95),p99_ms=pct(latencies,.99),retry_p95_ms=pct(retry_latencies,.95),write_p95_ms=pct(new_latencies,.95),python_live_mib=round(current/1048576,3),python_peak_mib=round(peak/1048576,3),rss_mib=round(rss(),2),host_used_mib=round(host_used(),2),peak_active=max((x[0] for x in samples),default=0),peak_lock_waiters=max((x[1] for x in samples),default=0),missed_pacing_ticks=missed)
    if record: print('ENDURANCE_METRIC '+json.dumps(metric),flush=True); memory.append(metric)
    prev=totals.copy(); latencies.clear(); retry_latencies.clear(); new_latencies.clear(); samples.clear(); next_report=now+30
  elapsed=time.monotonic()-started
  print('ENDURANCE_PHASE '+json.dumps(dict(mode=mode,phase=name,seconds=round(elapsed,3),missed_pacing_ticks=missed)),flush=True)
 tracemalloc.start(5)
 mon=asyncio.create_task(monitor_safe())
 try:
  await phase('warmup',100,30,True,False)
  totals.clear()
  # Replay-only windows distinguish retained client memory from intended DB growth.
  await phase('stable_replay_before',200,seconds,True)
  await phase('mixed_hotspot',400,seconds,False)
  await phase('stable_replay_after',200,seconds,True)
  gc.collect(); before_idle=tracemalloc.get_traced_memory()[0]; rss_before=rss()
  await asyncio.sleep(15)
  gc.collect(); after_idle=tracemalloc.get_traced_memory()[0]; rss_after=rss()
  rows=await admin.fetch("""select c.event_id,c.entries,count(x.id) actual,count(distinct x.owner_id) owners,count(distinct x.alias) aliases from lb_private.event_capacity c left join public.lb_connected_entries x on x.event_id=c.event_id where c.event_id=any($1::uuid[]) group by c.event_id,c.entries""",events)
  assert len(rows)==20
  for row in rows: assert row['entries']==row['actual']==row['owners']==row['aliases']==expected[row['event_id']],dict(row)
  assert totals['errors']==0
  first=[m['python_live_mib'] for m in memory if m['phase']=='stable_replay_before']
  last=[m['python_live_mib'] for m in memory if m['phase']=='stable_replay_after']
  growth=statistics.median(last)-statistics.median(first)
  # Diagnostic threshold, not a claim that all leaks are ruled out.
  trend='review' if growth>max(8,statistics.median(first)*.5) else 'within_threshold'
  print('ENDURANCE_SUMMARY '+json.dumps(dict(mode=mode,totals=dict(totals),live_heap_median_growth_mib=round(growth,3),memory_trend=trend,idle_heap_before_mib=round(before_idle/1048576,3),idle_heap_after_mib=round(after_idle/1048576,3),idle_rss_before_mib=round(rss_before,2),idle_rss_after_mib=round(rss_after,2),events=len(rows),duplicates=0)),flush=True)
  assert trend=='within_threshold','retained heap growth needs investigation'
  print('ENDURANCE_ASSERTIONS_PASSED',mode,flush=True)
 finally:
  running=False; await mon; tracemalloc.stop()
  await monitor_db.close(); await admin.close(); await pool.close()
asyncio.run(main())
