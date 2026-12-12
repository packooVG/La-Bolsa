-- LB-SYNC-004: public invalidation only, no private rows in replication.
begin;
create table public.lb_realtime_revision(id integer primary key check(id=1), revision bigint not null default 0);
insert into public.lb_realtime_revision(id) values(1);
alter table public.lb_realtime_revision enable row level security;
revoke all on public.lb_realtime_revision from public,anon,authenticated;
grant select on public.lb_realtime_revision to anon,authenticated;
create policy lb_revision_read on public.lb_realtime_revision for select to anon,authenticated using(true);
create function public.lb_realtime_bump() returns trigger language plpgsql security definer set search_path='' as $$
begin
 update public.lb_realtime_revision set revision=revision+1 where id=1;
 return null;
end $$;
revoke all on function public.lb_realtime_bump() from public,anon,authenticated;
create trigger lb_realtime_events after insert or update or delete on public.lb_sync_events for each statement execute function public.lb_realtime_bump();
-- Only publish the opaque revision; no picks, users, drafts or results.
do $$ begin
 if exists(select 1 from pg_publication where pubname='supabase_realtime') then
 alter publication supabase_realtime add table public.lb_realtime_revision;
 end if;
end $$;
commit;
