import asyncio,asyncpg,os,uuid
async def main():
    pool=await asyncpg.create_pool(host='localhost',user='postgres',password=os.environ['PGPASSWORD'],database='lb_test',min_size=4,max_size=4)
    eid=uuid.uuid4(); uid=uuid.uuid4(); uid2=uuid.uuid4(); owner=uuid.uuid4(); rid=uuid.uuid4()
    async with pool.acquire() as c:
        await c.executemany('insert into auth.users(id) values($1)',[(uid,),(uid2,),(owner,)])
        await c.execute("insert into public.lb_sync_staff values($1,'owner')",owner)
        await c.execute("""insert into public.lb_sync_events(id,name,format,close_at,items,status,created_by) values($1,'Lock race','football',now()+interval '1 hour','[{"home":"A","away":"B"}]','published',$2)""",eid,owner)
    async def actor(c,u):
        await c.execute("set local role authenticated")
        await c.fetchval("select set_config('request.jwt.claim.sub',$1,true)",str(u))
    async def submit(c,u,r):
        await actor(c,u)
        return await c.fetchval("select public.lb_connected_submit($1,$2,$3::jsonb,2)",eid,r,'{"m1":"L"}')
    async with pool.acquire() as a,pool.acquire() as b:
        async with a.transaction():
            receipt=await submit(a,uid,rid)
        async with a.transaction():
            await a.fetchval('select id from public.lb_sync_events where id=$1 for share',eid)
            async with b.transaction():
                assert await asyncio.wait_for(submit(b,uid,rid),3)==receipt
        print('SHARED_REPLAY_ASSERTIONS_PASSED',flush=True)
        async with a.transaction():
            await actor(a,owner)
            await a.fetchval("select public.lb_stage_change($1,1,$2::jsonb)",eid,'{"status":"closed"}')
            async def blocked_submit():
                async with b.transaction():
                    return await submit(b,uid2,uuid.uuid4())
            task=asyncio.create_task(blocked_submit())
            await asyncio.sleep(.15)
            assert not task.done(),'submission did not wait for close'
        try:
            await asyncio.wait_for(task,5)
        except asyncpg.PostgresError as e:
            assert 'EVENT_UNAVAILABLE' in str(e),str(e)
        else:
            raise AssertionError('accepted after close')
        async with b.transaction():
            assert await submit(b,uid,rid)==receipt
        assert await a.fetchval('select count(*) from public.lb_connected_entries where event_id=$1',eid)==1
        print('CLOSE_RACE_ASSERTIONS_PASSED',flush=True)
    await pool.close()
asyncio.run(main())
