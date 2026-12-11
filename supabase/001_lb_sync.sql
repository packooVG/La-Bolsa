-- LB-SYNC-001 v1: isolated staging schema. Apply ONLY to a separate Supabase test project.
begin;
create table public.lb_sync_staff (
  user_id uuid primary key references auth.users(id) on delete cascade,
  role text not null check (role in ('owner','operator','analyst'))
);
alter table public.lb_sync_staff enable row level security;
revoke all on public.lb_sync_staff from public, anon, authenticated;
create function public.lb_sync_role() returns text language sql stable security definer set search_path = '' as $$
  select role from public.lb_sync_staff where user_id = (select auth.uid())
$$;
revoke all on function public.lb_sync_role() from public;
grant execute on function public.lb_sync_role() to authenticated;
create function public.lb_sync_items_valid(items jsonb) returns boolean language plpgsql immutable set search_path = '' as $$
declare item jsonb; pair text; seen text[] := '{}';
begin
 if items is null or jsonb_typeof(items) <> 'array' then return false; end if;
 if jsonb_array_length(items) not between 1 and 20 then return false; end if;
 for item in select value from jsonb_array_elements(items) loop
  if jsonb_typeof(item) <> 'object' or not (item ? 'home' and item ? 'away') or
     (item - 'home' - 'away' - 'competition') <> '{}'::jsonb or
     jsonb_typeof(item->'home') <> 'string' or jsonb_typeof(item->'away') <> 'string' or
     (item ? 'competition' and jsonb_typeof(item->'competition') <> 'string') or
     char_length(btrim(item->>'home')) not between 1 and 100 or
     char_length(btrim(item->>'away')) not between 1 and 100 or
     char_length(coalesce(item->>'competition','')) > 100 or
     lower(btrim(item->>'home')) = lower(btrim(item->>'away')) then return false; end if;
  pair := least(lower(btrim(item->>'home')),lower(btrim(item->>'away'))) || chr(31) || greatest(lower(btrim(item->>'home')),lower(btrim(item->>'away')));
  if pair = any(seen) then return false; end if;
  seen := array_append(seen,pair);
 end loop;
 return true;
end $$;
create table public.lb_sync_events (
 id uuid primary key default gen_random_uuid(),
 name text not null check (char_length(btrim(name)) between 3 and 100),
 format text not null check (format in ('football','combo','ufc','nba','nfl','tournament')),
 close_at timestamptz not null,
 items jsonb not null check (public.lb_sync_items_valid(items)),
 status text not null default 'draft' check (status in ('draft','published','closed','archived')),
 hidden boolean not null default false,
 version integer not null default 1 check (version > 0),
 created_by uuid default auth.uid() not null references auth.users(id),
 updated_at timestamptz not null default now()
);
alter table public.lb_sync_events enable row level security;
revoke all on public.lb_sync_events from public, anon, authenticated;
grant select (id,name,format,close_at,items,status,hidden,version,updated_at) on public.lb_sync_events to anon, authenticated;
grant insert (name,format,close_at,items) on public.lb_sync_events to authenticated;
grant update (name,format,close_at,items,status,hidden) on public.lb_sync_events to authenticated;
create policy lb_sync_read_public on public.lb_sync_events for select to anon,authenticated using (status in ('published','closed') and not hidden);
create policy lb_sync_read_staff on public.lb_sync_events for select to authenticated using ((select public.lb_sync_role()) in ('owner','operator','analyst'));
create policy lb_sync_create_staff on public.lb_sync_events for insert to authenticated with check ((select public.lb_sync_role()) in ('owner','operator') and created_by = (select auth.uid()) and status='draft');
create policy lb_sync_update_staff on public.lb_sync_events for update to authenticated using ((select public.lb_sync_role()) in ('owner','operator')) with check ((select public.lb_sync_role()) in ('owner','operator'));
create function public.lb_sync_event_guard() returns trigger language plpgsql set search_path = '' as $$
begin
 if new.status <> old.status and not ((old.status='draft' and new.status='published') or (old.status='published' and new.status='closed') or (old.status='closed' and new.status='archived')) then raise exception 'INVALID_TRANSITION'; end if;
 if old.status <> 'draft' and (new.name,new.format,new.close_at,new.items) is distinct from (old.name,old.format,old.close_at,old.items) then raise exception 'RULES_LOCKED'; end if;
 if new.status='published' and old.status='draft' and new.close_at <= now() then raise exception 'CLOSE_IN_PAST'; end if;
 if old.status='archived' then raise exception 'ARCHIVED'; end if;
 new.version := old.version+1; new.updated_at := now(); return new;
end $$;
create trigger lb_sync_guard before update on public.lb_sync_events for each row execute function public.lb_sync_event_guard();
commit;
-- Bootstrap only in dashboard SQL editor, after creating a test Auth user:
-- insert into public.lb_sync_staff(user_id,role) values ('<test-auth-user-uuid>','owner');
-- No payment tables, no production tables touched; no service-role key needed in clients.
