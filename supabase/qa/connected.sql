\set ON_ERROR_STOP on
begin;
insert into public.lb_sync_staff values ('00000000-0000-4000-8000-000000000001','owner'),('00000000-0000-4000-8000-000000000004','analyst');
insert into public.lb_sync_events(id,name,format,close_at,items,created_by) values
('10000000-0000-4000-8000-000000000001','QA Football','football',now()+interval '1 hour','[{"home":"A","away":"B"},{"home":"C","away":"D"}]','00000000-0000-4000-8000-000000000001'),
('10000000-0000-4000-8000-000000000002','QA UFC','ufc',now()+interval '1 hour','[{"home":"E","away":"F"}]','00000000-0000-4000-8000-000000000001');
set local role anon;
do $$ begin
 if exists(select id from public.lb_sync_events) then raise exception 'draft visible'; end if;
 if has_function_privilege(current_user,'public.lb_connected_submit(uuid,uuid,jsonb,integer)','EXECUTE') then raise exception 'anon submit'; end if;
 if has_table_privilege(current_user,'public.lb_connected_entries','SELECT') then raise exception 'anon entry read'; end if;
end $$;
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
update public.lb_sync_events set status='published' where id in ('10000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000002');
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
do $$ declare a jsonb; b jsonb; begin
 if (select count(id) from public.lb_sync_events)<>2 then raise exception 'publication missing'; end if;
 if has_table_privilege(current_user,'public.lb_connected_entries','SELECT') then raise exception 'entry table exposed'; end if;
 begin
  perform public.lb_connected_submit('10000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000001','{"m1":"L"}',4);
  raise exception 'accepted invalid picks';
 exception when others then if SQLERRM <> 'INVALID_PICKS' then raise; end if; end;
 a:=public.lb_connected_submit('10000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000001','{"m1":"L","m2":"E"}',4);
 b:=public.lb_connected_submit('10000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000001','{"m1":"L","m2":"E"}',4);
 if a<>b then raise exception 'idempotency'; end if;
 begin
  perform public.lb_connected_submit('10000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000001','{"m1":"V","m2":"E"}',4);
  raise exception 'accepted conflict';
 exception when others then if SQLERRM <> 'ALREADY_SUBMITTED_OR_CONFLICT' then raise; end if; end;
 perform public.lb_connected_submit('10000000-0000-4000-8000-000000000002','20000000-0000-4000-8000-000000000002','{"m1":"L","m1method":"KO"}',null);
 if jsonb_array_length(public.lb_connected_mine())<>2 then raise exception 'history missing'; end if;
 if jsonb_array_length(public.lb_connected_ranking('10000000-0000-4000-8000-000000000001'))<>0 then raise exception 'premature ranking'; end if;
 begin
 perform public.lb_connected_set_results('10000000-0000-4000-8000-000000000001',2,'{"m1":"L","m2":"E"}',4);
 raise exception 'player settled';
 exception when others then if SQLERRM <> 'FORBIDDEN' then raise; end if; end;
end $$;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000003',true);
do $$ begin
 if jsonb_array_length(public.lb_connected_mine())<>0 then raise exception 'history leak'; end if;
 perform public.lb_connected_submit('10000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000003','{"m1":"L","m2":"E"}',9);
end $$;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000004',true);
do $$ begin
 begin
 perform public.lb_connected_set_results('10000000-0000-4000-8000-000000000001',2,'{"m1":"L","m2":"E"}',4);
 raise exception 'analyst settled';
 exception when others then if SQLERRM <> 'FORBIDDEN' then raise; end if; end;
end $$;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
update public.lb_sync_events set hidden=true where id='10000000-0000-4000-8000-000000000002';
update public.lb_sync_events set status='closed' where id='10000000-0000-4000-8000-000000000001';
select public.lb_connected_set_results('10000000-0000-4000-8000-000000000001',3,'{"m1":"L","m2":"E"}',5);
set local role anon;
do $$ declare r jsonb; begin
 if exists(select id from public.lb_sync_events where id='10000000-0000-4000-8000-000000000002') then raise exception 'hidden leak'; end if;
 r:=public.lb_connected_ranking('10000000-0000-4000-8000-000000000001');
 if jsonb_array_length(r)<>2 or (r->0->>'rank')::int<>1 or (r->0->>'tieDistance')::int<>1 or (r->1->>'rank')::int<>2 then raise exception 'ranking invalid %',r; end if;
 if r->0 ? 'owner_id' or r->0 ? 'picks' then raise exception 'ranking leak'; end if;
end $$;
reset role;
rollback;
\echo CONNECTED_SQL_ASSERTIONS_PASSED
