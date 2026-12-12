-- LB-SYNC-002 slice 1. Apply after 001_lb_sync.sql ONLY in a dedicated staging project.
begin;
create table public.lb_connected_entries (
 id uuid primary key default gen_random_uuid(),
 event_id uuid not null references public.lb_sync_events(id),
 owner_id uuid not null references auth.users(id),
 request_id uuid not null,
 picks jsonb not null,
 tie integer,
 alias text not null,
 created_at timestamptz not null default now(),
 unique(event_id,owner_id), unique(event_id,alias)
);
create table public.lb_connected_results (
 event_id uuid primary key references public.lb_sync_events(id),
 picks jsonb not null,
 tie integer,
 created_at timestamptz not null default now()
);
alter table public.lb_connected_entries enable row level security;
alter table public.lb_connected_results enable row level security;
revoke all on public.lb_connected_entries,public.lb_connected_results from public,anon,authenticated;
-- No direct client privileges; every operation checks actor and event inside a narrow RPC.
create function public.lb_connected_valid(fmt text, items jsonb, p jsonb, t integer)
returns boolean language plpgsql immutable set search_path='' as $$
declare i integer; k text; m text;
begin
 if fmt not in ('football','combo','nba','nfl','ufc') or p is null or jsonb_typeof(p)<>'object' then return false; end if;
 if fmt='ufc' then
  if t is not null then return false; end if;
 else
  if t is null or t not between 0 and 10000 then return false; end if;
 end if;
 if (select count(*) from jsonb_object_keys(p)) <> jsonb_array_length(items)*(case when fmt='ufc' then 2 else 1 end) then return false; end if;
 for i in 1..jsonb_array_length(items) loop
  k:='m'||i;
  if jsonb_typeof(p->k) is distinct from 'string' then return false; end if;
  if fmt in ('football','combo','nfl') then
   if p->>k not in ('L','E','V') then return false; end if;
  elsif p->>k not in ('L','V') then return false;
  end if;
  if fmt='ufc' then
   m:=k||'method';
   if jsonb_typeof(p->m) is distinct from 'string' or p->>m not in ('KO','SUB','DEC') then return false; end if;
  end if;
 end loop;
 return true;
end $$;
create function public.lb_connected_submit(eid uuid,rid uuid,p jsonb,t integer default null)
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
 select count(*) into n from public.lb_connected_entries where event_id=eid;
 if n>=500 then raise exception 'LIMIT_REACHED'; end if;
 insert into public.lb_connected_entries(event_id,owner_id,request_id,picks,tie,alias)
 values(eid,uid,rid,p,t,'Fan '||lpad((n+1)::text,3,'0')) returning * into old;
 return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
end $$;
create function public.lb_connected_mine()
returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
 if auth.uid() is null then raise exception 'AUTH_REQUIRED'; end if;
 return coalesce((select jsonb_agg(jsonb_build_object('id',x.id,'event_id',x.event_id,'name',e.name,'alias',x.alias,'picks',x.picks,'tie',x.tie,'created_at',x.created_at) order by x.created_at desc)
 from public.lb_connected_entries x join public.lb_sync_events e on e.id=x.event_id where x.owner_id=auth.uid()),'[]'::jsonb);
end $$;
create function public.lb_connected_set_results(eid uuid,expected integer,p jsonb,t integer default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare e public.lb_sync_events%rowtype;
begin
 if coalesce(public.lb_sync_role(),'') not in ('owner','operator') then raise exception 'FORBIDDEN'; end if;
 select * into e from public.lb_sync_events where id=eid for update;
 if not found or e.version is distinct from expected or e.status<>'closed' then raise exception 'INVALID_STATE_OR_VERSION'; end if;
 if not public.lb_connected_valid(e.format,e.items,p,t) then raise exception 'INVALID_RESULTS'; end if;
 if exists(select 1 from public.lb_connected_results where event_id=eid) then raise exception 'RESULTS_LOCKED'; end if;
 insert into public.lb_connected_results(event_id,picks,tie) values(eid,p,t);
 return jsonb_build_object('event_id',eid,'final',true);
end $$;
create function public.lb_connected_ranking(eid uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare e public.lb_sync_events%rowtype; r public.lb_connected_results%rowtype;
begin
 select * into e from public.lb_sync_events where id=eid;
 if not found or e.hidden or e.status not in ('closed','archived') then return '[]'::jsonb; end if;
 select * into r from public.lb_connected_results where event_id=eid;
 if not found then return '[]'::jsonb; end if;
 return coalesce((select jsonb_agg(jsonb_build_object('alias',alias,'points',points,'tieDistance',distance,'rank',pos) order by pos,alias)
 from (select *,rank() over(order by points desc,distance asc nulls last) as pos from
 (select x.alias,(select count(*) from jsonb_each_text(x.picks) q where r.picks->>q.key=q.value) as points,
 case when r.tie is null then null else abs(x.tie-r.tie) end as distance
 from public.lb_connected_entries x where x.event_id=eid) scored) ranked),'[]'::jsonb);
end $$;
revoke all on function public.lb_connected_valid(text,jsonb,jsonb,integer) from public,anon,authenticated;
revoke all on function public.lb_connected_submit(uuid,uuid,jsonb,integer),public.lb_connected_mine(),public.lb_connected_set_results(uuid,integer,jsonb,integer),public.lb_connected_ranking(uuid) from public,anon,authenticated;
grant execute on function public.lb_connected_submit(uuid,uuid,jsonb,integer),public.lb_connected_mine(),public.lb_connected_set_results(uuid,integer,jsonb,integer) to authenticated;
grant execute on function public.lb_connected_ranking(uuid) to anon,authenticated;
commit;
