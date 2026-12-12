begin;
insert into auth.users(id) values ('00000000-0000-4000-8000-000000000091'),('00000000-0000-4000-8000-000000000092'),('00000000-0000-4000-8000-000000000093');
insert into public.lb_sync_events(id,name,format,close_at,items,status,created_by) values ('10000000-0000-4000-8000-000000000091','Alias QA','football',now()+interval '1 hour','[{"home":"A","away":"B"}]','published','00000000-0000-4000-8000-000000000091');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000091',true);
select public.lb_connected_submit('10000000-0000-4000-8000-000000000091','20000000-0000-4000-8000-000000000091','{"m1":"L"}',2);
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000092',true);
select public.lb_connected_submit('10000000-0000-4000-8000-000000000091','20000000-0000-4000-8000-000000000092','{"m1":"L"}',2);
delete from public.lb_connected_entries where owner_id='00000000-0000-4000-8000-000000000091' and event_id='10000000-0000-4000-8000-000000000091';
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000093',true);
select public.lb_connected_submit('10000000-0000-4000-8000-000000000091','20000000-0000-4000-8000-000000000093','{"m1":"L"}',2);
do $$ begin
 if not exists(select 1 from lb_private.event_capacity where event_id='10000000-0000-4000-8000-000000000091' and entries=2 and last_alias=3) then raise exception 'COUNTER_DRIFT'; end if;
 if not exists(select 1 from public.lb_connected_entries where event_id='10000000-0000-4000-8000-000000000091' and alias='Fan 003') then raise exception 'ALIAS_COLLISION'; end if;
 if has_schema_privilege('authenticated','lb_private','USAGE') or has_schema_privilege('anon','lb_private','USAGE') then raise exception 'PRIVATE_SCHEMA_EXPOSED'; end if;
end $$;
rollback;
select 'PERFORMANCE_ALIAS_ASSERTIONS_PASSED';
