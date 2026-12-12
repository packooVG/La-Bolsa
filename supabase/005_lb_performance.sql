-- LB-SYNC-005.1: staging only; retain event lock and existing authorization wrapper.
begin;
lock table public.lb_sync_events,public.lb_connected_entries in share row exclusive mode;
create schema lb_private;
revoke all on schema lb_private from public,anon,authenticated;
create table lb_private.event_capacity(event_id uuid primary key references public.lb_sync_events(id) on delete cascade, entries integer not null default 0 check(entries>=0), last_alias bigint not null default 0 check(last_alias>=0), capacity integer not null default 500 check(capacity between 1 and 10000), check(entries<=capacity));
alter table lb_private.event_capacity enable row level security;
revoke all on lb_private.event_capacity from public,anon,authenticated;
insert into lb_private.event_capacity(event_id,entries,last_alias) select e.id,count(x.id)::int,coalesce(max(case when x.alias ~ '^Fan [0-9]+ from public.lb_sync_events e left join public.lb_connected_entries x on x.event_id=e.id group by e.id;
create function lb_private.init_capacity() returns trigger language plpgsql security definer set search_path='' as $$ begin insert into lb_private.event_capacity(event_id) values(new.id); return new; end $$;
create trigger lb_capacity_init after insert on public.lb_sync_events for each row execute function lb_private.init_capacity();
create function lb_private.bump_capacity() returns trigger language plpgsql security definer set search_path='' as $$ begin
 if tg_op='INSERT' then update lb_private.event_capacity set entries=entries+1,last_alias=greatest(last_alias,case when new.alias ~ '^Fan [0-9]+;
 else update lb_private.event_capacity set entries=entries-1 where event_id=old.event_id; end if;
 return null;
end $$;
create trigger lb_capacity_bump after insert or delete on public.lb_connected_entries for each row execute function lb_private.bump_capacity();
revoke all on all functions in schema lb_private from public,anon,authenticated;
create or replace function public.lb_connected_submit_internal(eid uuid,rid uuid,p jsonb,t integer default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare e public.lb_sync_events%rowtype; old public.lb_connected_entries%rowtype; uid uuid:=auth.uid(); n integer; serial_no bigint; cap integer;
begin
 if uid is null or rid is null then raise exception 'AUTH_REQUIRED'; end if;
 select * into e from public.lb_sync_events where id=eid for update;
 if not found then raise exception 'EVENT_UNAVAILABLE'; end if;
 if not public.lb_connected_valid(e.format,e.items,p,t) then raise exception 'INVALID_PICKS'; end if;
 select * into old from public.lb_connected_entries where event_id=eid and owner_id=uid;
 if found then
  if old.request_id=rid and old.picks=p and old.tie is not distinct from t then
   return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
  end if;
  raise exception 'ALREADY_SUBMITTED_OR_CONFLICT';
 end if;
 if e.status<>'published' or e.hidden or e.close_at<=clock_timestamp() then raise exception 'EVENT_UNAVAILABLE'; end if;
 select entries,last_alias,capacity into n,serial_no,cap from lb_private.event_capacity where event_id=eid;
 if not found then raise exception 'COUNTER_MISSING'; end if;
 if n>=cap then raise exception 'LIMIT_REACHED'; end if;
 insert into public.lb_connected_entries(event_id,owner_id,request_id,picks,tie,alias)
 values(eid,uid,rid,p,t,'Fan '||lpad((serial_no+1)::text,greatest(3,length((serial_no+1)::text)),'0')) returning * into old;
 return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
end $$;
revoke all on function public.lb_connected_submit_internal(uuid,uuid,jsonb,integer) from public,anon,authenticated;
commit;
 then substring(x.alias from 5)::bigint end),0) from public.lb_sync_events e left join public.lb_connected_entries x on x.event_id=e.id group by e.id;
create function lb_private.init_capacity() returns trigger language plpgsql security definer set search_path='' as $$ begin insert into lb_private.event_capacity(event_id) values(new.id); return new; end $$;
create trigger lb_capacity_init after insert on public.lb_sync_events for each row execute function lb_private.init_capacity();
create function lb_private.bump_capacity() returns trigger language plpgsql security definer set search_path='' as $$ begin
 if tg_op='INSERT' then update lb_private.event_capacity set entries=entries+1 where event_id=new.event_id;
 else update lb_private.event_capacity set entries=entries-1 where event_id=old.event_id; end if;
 return null;
end $$;
create trigger lb_capacity_bump after insert or delete on public.lb_connected_entries for each row execute function lb_private.bump_capacity();
revoke all on all functions in schema lb_private from public,anon,authenticated;
create or replace function public.lb_connected_submit_internal(eid uuid,rid uuid,p jsonb,t integer default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare e public.lb_sync_events%rowtype; old public.lb_connected_entries%rowtype; uid uuid:=auth.uid(); n integer;
begin
 if uid is null or rid is null then raise exception 'AUTH_REQUIRED'; end if;
 select * into e from public.lb_sync_events where id=eid for update;
 if not found then raise exception 'EVENT_UNAVAILABLE'; end if;
 if not public.lb_connected_valid(e.format,e.items,p,t) then raise exception 'INVALID_PICKS'; end if;
 select * into old from public.lb_connected_entries where event_id=eid and owner_id=uid;
 if found then
  if old.request_id=rid and old.picks=p and old.tie is not distinct from t then
   return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
  end if;
  raise exception 'ALREADY_SUBMITTED_OR_CONFLICT';
 end if;
 if e.status<>'published' or e.hidden or e.close_at<=clock_timestamp() then raise exception 'EVENT_UNAVAILABLE'; end if;
 select entries into n from lb_private.event_capacity where event_id=eid;
 if not found then raise exception 'COUNTER_MISSING'; end if;
 if n>=(select capacity from lb_private.event_capacity where event_id=eid) then raise exception 'LIMIT_REACHED'; end if;
 insert into public.lb_connected_entries(event_id,owner_id,request_id,picks,tie,alias)
 values(eid,uid,rid,p,t,'Fan '||lpad((serial_no+1)::text,greatest(3,length((serial_no+1)::text)),'0')) returning * into old;
 return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
end $$;
revoke all on function public.lb_connected_submit_internal(uuid,uuid,jsonb,integer) from public,anon,authenticated;
commit;
 then substring(new.alias from 5)::bigint else 0 end) where event_id=new.event_id;
 else update lb_private.event_capacity set entries=entries-1 where event_id=old.event_id; end if;
 return null;
end $$;
create trigger lb_capacity_bump after insert or delete on public.lb_connected_entries for each row execute function lb_private.bump_capacity();
revoke all on all functions in schema lb_private from public,anon,authenticated;
create or replace function public.lb_connected_submit_internal(eid uuid,rid uuid,p jsonb,t integer default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare e public.lb_sync_events%rowtype; old public.lb_connected_entries%rowtype; uid uuid:=auth.uid(); n integer;
begin
 if uid is null or rid is null then raise exception 'AUTH_REQUIRED'; end if;
 select * into e from public.lb_sync_events where id=eid for update;
 if not found then raise exception 'EVENT_UNAVAILABLE'; end if;
 if not public.lb_connected_valid(e.format,e.items,p,t) then raise exception 'INVALID_PICKS'; end if;
 select * into old from public.lb_connected_entries where event_id=eid and owner_id=uid;
 if found then
  if old.request_id=rid and old.picks=p and old.tie is not distinct from t then
   return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
  end if;
  raise exception 'ALREADY_SUBMITTED_OR_CONFLICT';
 end if;
 if e.status<>'published' or e.hidden or e.close_at<=clock_timestamp() then raise exception 'EVENT_UNAVAILABLE'; end if;
 select entries into n from lb_private.event_capacity where event_id=eid;
 if not found then raise exception 'COUNTER_MISSING'; end if;
 if n>=(select capacity from lb_private.event_capacity where event_id=eid) then raise exception 'LIMIT_REACHED'; end if;
 insert into public.lb_connected_entries(event_id,owner_id,request_id,picks,tie,alias)
 values(eid,uid,rid,p,t,'Fan '||lpad((serial_no+1)::text,greatest(3,length((serial_no+1)::text)),'0')) returning * into old;
 return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
end $$;
revoke all on function public.lb_connected_submit_internal(uuid,uuid,jsonb,integer) from public,anon,authenticated;
commit;
 then substring(x.alias from 5)::bigint end),0) from public.lb_sync_events e left join public.lb_connected_entries x on x.event_id=e.id group by e.id;
create function lb_private.init_capacity() returns trigger language plpgsql security definer set search_path='' as $$ begin insert into lb_private.event_capacity(event_id) values(new.id); return new; end $$;
create trigger lb_capacity_init after insert on public.lb_sync_events for each row execute function lb_private.init_capacity();
create function lb_private.bump_capacity() returns trigger language plpgsql security definer set search_path='' as $$ begin
 if tg_op='INSERT' then update lb_private.event_capacity set entries=entries+1 where event_id=new.event_id;
 else update lb_private.event_capacity set entries=entries-1 where event_id=old.event_id; end if;
 return null;
end $$;
create trigger lb_capacity_bump after insert or delete on public.lb_connected_entries for each row execute function lb_private.bump_capacity();
revoke all on all functions in schema lb_private from public,anon,authenticated;
create or replace function public.lb_connected_submit_internal(eid uuid,rid uuid,p jsonb,t integer default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare e public.lb_sync_events%rowtype; old public.lb_connected_entries%rowtype; uid uuid:=auth.uid(); n integer;
begin
 if uid is null or rid is null then raise exception 'AUTH_REQUIRED'; end if;
 select * into e from public.lb_sync_events where id=eid for update;
 if not found then raise exception 'EVENT_UNAVAILABLE'; end if;
 if not public.lb_connected_valid(e.format,e.items,p,t) then raise exception 'INVALID_PICKS'; end if;
 select * into old from public.lb_connected_entries where event_id=eid and owner_id=uid;
 if found then
  if old.request_id=rid and old.picks=p and old.tie is not distinct from t then
   return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
  end if;
  raise exception 'ALREADY_SUBMITTED_OR_CONFLICT';
 end if;
 if e.status<>'published' or e.hidden or e.close_at<=clock_timestamp() then raise exception 'EVENT_UNAVAILABLE'; end if;
 select entries into n from lb_private.event_capacity where event_id=eid;
 if not found then raise exception 'COUNTER_MISSING'; end if;
 if n>=(select capacity from lb_private.event_capacity where event_id=eid) then raise exception 'LIMIT_REACHED'; end if;
 insert into public.lb_connected_entries(event_id,owner_id,request_id,picks,tie,alias)
 values(eid,uid,rid,p,t,'Fan '||lpad((serial_no+1)::text,greatest(3,length((serial_no+1)::text)),'0')) returning * into old;
 return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
end $$;
revoke all on function public.lb_connected_submit_internal(uuid,uuid,jsonb,integer) from public,anon,authenticated;
commit;
