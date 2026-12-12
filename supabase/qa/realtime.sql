begin;
do $$ begin
 if not exists(select 1 from pg_publication_tables where pubname='supabase_realtime' and schemaname='public' and tablename='lb_realtime_revision') then raise exception 'publication missing'; end if;
 if exists(select 1 from pg_publication_tables where pubname='supabase_realtime' and tablename in ('lb_sync_events','lb_sync_staff','lb_connected_entries','lb_connected_results')) then raise exception 'private publication'; end if;
end $$;
update public.lb_sync_events set hidden=hidden where name='Concurrency QA';
set local role anon;
do $$ begin
 if (select revision from public.lb_realtime_revision where id=1)<>1 then raise exception 'revision missing'; end if;
 if has_table_privilege(current_user,'public.lb_realtime_revision','UPDATE') then raise exception 'revision writable'; end if;
end $$;
reset role;
rollback;
\echo REALTIME_REVISION_ASSERTIONS_PASSED
