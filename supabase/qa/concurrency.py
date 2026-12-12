import concurrent.futures as cf
import subprocess
import threading

def sql(q, ok=True):
    p=subprocess.run(['psql','-h','localhost','-U','postgres','-d','lb_test','-X','-qAt','-v','ON_ERROR_STOP=1','-c',q],capture_output=True,text=True)
    if ok and p.returncode: raise AssertionError(p.stderr)
    return p

event='10000000-0000-4000-8000-000000000099'
owner='00000000-0000-4000-8000-000000000001'
players=['00000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000003']
def actor(uid,q):
    return f"set role authenticated; select set_config('request.jwt.claim.sub','{uid}',false); {q}"
def parallel(tasks):
    gate=threading.Barrier(len(tasks))
    def execute(q):
        gate.wait(timeout=10)
        return sql(q,False)
    with cf.ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        return list(pool.map(execute,tasks))
def submit(uid,rid):
    return actor(uid,f"""select public.lb_connected_submit('{event}','{rid}','{{"m1":"L"}}',2);""")
sql(f"""insert into public.lb_sync_staff values ('{owner}','owner');
insert into public.lb_sync_events(id,name,format,close_at,items,status,created_by) values ('{event}','Concurrency QA','football',now()+interval '1 hour','[{{"home":"A","away":"B"}}]','published','{owner}');""")
rids=['20000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000002']
r=parallel([submit(players[0],rids[0]),submit(players[0],rids[0]),submit(players[1],rids[1])])
assert all(x.returncode==0 for x in r),[x.stderr for x in r]
assert r[0].stdout==r[1].stdout
assert sql(f"select count(*) from public.lb_connected_entries where event_id='{event}'").stdout.strip()=='2'
print('CONCURRENT_IDEMPOTENT_SUBMISSIONS_PASSED')
r=parallel([actor(owner,f"""select public.lb_stage_change('{event}',1,'{{"hidden":true}}');"""),actor(owner,f"""select public.lb_stage_change('{event}',1,'{{"status":"closed"}}');""")])
assert sum(x.returncode==0 for x in r)==1
assert any('STALE_VERSION' in x.stderr for x in r)
assert sql(f"select version from public.lb_sync_events where id='{event}'").stdout.strip()=='2'
print('CONCURRENT_ADMIN_VERSION_PASSED')
