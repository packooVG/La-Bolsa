\set ON_ERROR_STOP on
begin;
insert into public.lb_stage_identity(project_ref) values('qa-isolated');
insert into public.lb_sync_staff values ('00000000-0000-4000-8000-000000000001','owner');
insert into public.lb_sync_events(id,name,format,close_at,items,created_by) values ('10000000-0000-4000-8000-000000000001','QA Hardening','football',now()+interval '1 hour','[{"home":"A","away":"B"}]','00000000-0000-4000-8000-000000000001');
set local role anon;
do $$ begin
 if not public.lb_stage_check('qa-isolated') or public.lb_stage_check('production') then raise exception 'stage guard'; end if;
end $$;
reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
do $$ begin
 if has_column_privilege(current_user,'public.lb_sync_events','status','UPDATE') then raise exception 'direct update exposed'; end if;
 perform public.lb_stage_change('10000000-0000-4000-8000-000000000001',1,'{"status":"published"}');
 begin
 perform public.lb_stage_change('10000000-0000-4000-8000-000000000001',1,'{"hidden":true}');
 raise exception 'stale accepted';
 exception when others then if SQLERRM<>'STALE_VERSION' then raise; end if; end;
end $$;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',true);
do $$ begin
 begin
 perform public.lb_stage_change('10000000-0000-4000-8000-000000000001',2,'{"hidden":true}');
 raise exception 'player update';
 exception when others then if SQLERRM<>'FORBIDDEN' then raise; end if; end;
 perform set_config('request.jwt.claims','{"is_anonymous":true}',true);
 begin
 perform public.lb_connected_submit('10000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000001','{"m1":"L"}',2);
 raise exception 'anonymous submit';
 exception when others then if SQLERRM<>'AUTH_REQUIRED' then raise; end if; end;
 perform set_config('request.jwt.claims','{"is_anonymous":false}',true);
 perform public.lb_connected_submit('10000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000001','{"m1":"L"}',2);
end $$;
select set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',true);
do $$ begin
 if (public.lb_stage_counts('10000000-0000-4000-8000-000000000001')->>'entries')::int<>1 then raise exception 'wrong count'; end if;
 perform public.lb_stage_change('10000000-0000-4000-8000-000000000001',2,'{"status":"closed"}');
 begin
 perform public.lb_stage_change('10000000-0000-4000-8000-000000000001',3,'{"status":"archived"}');
 raise exception 'premature archive';
 exception when others then if SQLERRM<>'RESULTS_REQUIRED' then raise; end if; end;
 perform public.lb_connected_set_results('10000000-0000-4000-8000-000000000001',3,'{"m1":"L"}',2);
 if (select version from public.lb_sync_events where id='10000000-0000-4000-8000-000000000001')<>4 then raise exception 'result revision'; end if;
 perform public.lb_stage_change('10000000-0000-4000-8000-000000000001',4,'{"status":"archived"}');
end $$;
reset role;
rollback;
\echo HARDENING_SQL_ASSERTIONS_PASSED
