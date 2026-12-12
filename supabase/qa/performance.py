import asyncio, asyncpg, time, json, math, uuid, os
def pct(xs,p):
    return round(sorted(xs)[max(0,math.ceil(len(xs)*p)-1)],3) if xs else None
async def main():
    pool=await asyncpg.create_pool(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test',min_size=40,max_size=40)
    owner=uuid.UUID(int=1)
    async with pool.acquire() as c:
        await c.execute("insert into auth.users(id) values($1) on conflict do nothing",owner)
        for rep in range(3):
          for level in [100,500,1000]:
            eid=uuid.uuid4()
            users=[uuid.uuid4() for _ in range(level)]
            await c.executemany("insert into auth.users(id) values($1)",[(u,) for u in users])
            await c.execute("insert into public.lb_sync_events(id,name,format,close_at,items,status,created_by) values($1,$2,'football',now()+interval '1 hour','[{\"home\":\"A\",\"away\":\"B\"}]','published',$3)",eid,f'Stress {level}',owner)
            gate=asyncio.Event()
            async def request(uid,rid):
                await gate.wait()
                start=time.perf_counter()
                try:
                    async with pool.acquire() as conn:
                        async with conn.transaction():
                            await conn.execute("set local role authenticated")
                            await conn.fetchval("select set_config('request.jwt.claim.sub',$1,true)",str(uid))
                            receipt=await conn.fetchval("select public.lb_connected_submit($1,$2,$3::jsonb,2)",eid,rid,'{"m1":"L"}')
                    return ('ok',(time.perf_counter()-start)*1000,json.loads(receipt)['id'])
                except Exception as ex:
                    return ('limit' if 'LIMIT_REACHED' in str(ex) else 'error',(time.perf_counter()-start)*1000,str(ex))
            ids=[uuid.uuid4() for _ in users]
            tasks=[asyncio.create_task(request(u,r)) for u,r in zip(users,ids)]
            start=time.perf_counter();gate.set();results=await asyncio.gather(*tasks);elapsed=time.perf_counter()-start
            ok=[x for x in results if x[0]=='ok'];limits=[x for x in results if x[0]=='limit'];errors=[x for x in results if x[0]=='error']
            count=await c.fetchval("select count(*) from public.lb_connected_entries where event_id=$1",eid)
            distinct=await c.fetchval("select count(distinct owner_id) from public.lb_connected_entries where event_id=$1",eid)
            # Retry exactly the successful requests, with identical payload.
            retry_start=time.perf_counter()
            retry=await asyncio.gather(*(request(u,r) for u,r,x in zip(users,ids,results) if x[0]=='ok'))
            retry_elapsed=time.perf_counter()-retry_start
            matches=sum(x[0]=='ok' and x[2]==y[2] for x,y in zip(retry,ok))
            after=await c.fetchval("select count(*) from public.lb_connected_entries where event_id=$1",eid)
            row=dict(retry_per_s=round(len(retry)/retry_elapsed,2),retry_p95_ms=pct([x[1] for x in retry],.95),phase=os.environ['BENCH_PHASE'],rep=rep,level=level,pool_max=40,accepted=len(ok),expected_limit=len(limits),unexpected_errors=len(errors),rows=count,duplicates=count-distinct,retry_matches=matches,elapsed_s=round(elapsed,3),requests_per_s=round(level/elapsed,2),accepted_per_s=round(len(ok)/elapsed,2),p50_ms=pct([x[1] for x in ok],.50),p95_ms=pct([x[1] for x in ok],.95),p99_ms=pct([x[1] for x in ok],.99),all_p95_ms=pct([x[1] for x in results],.95))
            print('STRESS_METRIC '+json.dumps(row),flush=True)
            assert not errors,errors[:3]
            assert count==distinct==after==len(ok)==min(level,500)
            assert len(limits)==max(0,level-500)
            assert matches==len(ok)
            if os.environ['BENCH_PHASE'] in ('optimized','shared'):
                assert await c.fetchval('select entries from lb_private.event_capacity where event_id=$1',eid)==count
    await pool.close()
    print('STRESS_ASSERTIONS_PASSED',flush=True)
asyncio.run(main())
