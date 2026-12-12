-- LB-SYNC-003: incremental staging-only hardening.
begin;
-- A trusted administrator must configure this marker separately after verifying isolation.
create table public.lb_stage_identity(singleton boolean primary key default true check(singleton), project_ref text not null check(project_ref ~ '^[a-z0-9-]+$'));
alter table public.lb_stage_identity enable row level security;
revoke all on public.lb_stage_identity from public,anon,authenticated;
create function public.lb_stage_check(ref text) returns boolean language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.lb_stage_identity where singleton and project_ref=ref)
$$;
revoke all on function public.lb_stage_check(text) from public,anon,authenticated;
grant execute on function public.lb_stage_check(text) to anon,authenticated;
-- Require a version for every client update. Existing insertion policy remains.
revoke update(name,format,close_at,items,status,hidden) on public.lb_sync_events from authenticated;
create function public.lb_stage_change(eid uuid, expected integer, patch jsonb) returns jsonb
language plpgsql security definer set search_path='' as $$
declare e public.lb_sync_events%rowtype;
begin
 if auth.uid() is null or coalesce(public.lb_sync_role(),'') not in ('owner','operator') then raise exception 'FORBIDDEN'; end if;
 if expected is null or expected<1 or patch is null or jsonb_typeof(patch)<>'object' or patch='{}'::jsonb or (patch-'status'-'hidden')<>'{}'::jsonb then raise exception 'INVALID_PATCH'; end if;
 if (patch?'status' and jsonb_typeof(patch->'status')<>'string') or (patch?'hidden' and jsonb_typeof(patch->'hidden')<>'boolean') then raise exception 'INVALID_PATCH'; end if;
 select * into e from public.lb_sync_events where id=eid for update;
 if not found or e.version<>expected then raise exception 'STALE_VERSION'; end if;
 update public.lb_sync_events set status=coalesce(patch->>'status',e.status),hidden=coalesce((patch->>'hidden')::boolean,e.hidden) where id=eid returning * into e;
 return to_jsonb(e)-'created_by';
end $$;
revoke all on function public.lb_stage_change(uuid,integer,jsonb) from public,anon,authenticated;
grant execute on function public.lb_stage_change(uuid,integer,jsonb) to authenticated;
create function public.lb_stage_archive_guard() returns trigger language plpgsql security definer set search_path='' as $$
begin
 if new.status='archived' and old.status<>'archived' and not exists(select 1 from public.lb_connected_results where event_id=new.id) then raise exception 'RESULTS_REQUIRED'; end if;
 return new;
end $$;
revoke all on function public.lb_stage_archive_guard() from public,anon,authenticated;
create trigger lb_stage_archive before update on public.lb_sync_events for each row execute function public.lb_stage_archive_guard();
create function public.lb_stage_result_revision() returns trigger language plpgsql security definer set search_path='' as $$
begin
 update public.lb_sync_events set updated_at=clock_timestamp() where id=new.event_id;
 return new;
end $$;
revoke all on function public.lb_stage_result_revision() from public,anon,authenticated;
create trigger lb_stage_result_revision after insert on public.lb_connected_results for each row execute function public.lb_stage_result_revision();
-- No direct access to private entries: staff receive aggregate counts only.
create function public.lb_stage_counts(eid uuid) returns jsonb language plpgsql stable security definer set search_path='' as $$
begin
 if auth.uid() is null or coalesce(public.lb_sync_role(),'') not in ('owner','operator','analyst') then raise exception 'FORBIDDEN'; end if;
 return jsonb_build_object('event_id',eid,'entries',(select count(*) from public.lb_connected_entries where event_id=eid),'final',exists(select 1 from public.lb_connected_results where event_id=eid));
end $$;
revoke all on function public.lb_stage_counts(uuid) from public,anon,authenticated;
grant execute on function public.lb_stage_counts(uuid) to authenticated;
-- Anonymous Auth accounts must not submit practice entries.
alter function public.lb_connected_submit(uuid,uuid,jsonb,integer) rename to lb_connected_submit_internal;
revoke all on function public.lb_connected_submit_internal(uuid,uuid,jsonb,integer) from public,anon,authenticated;
create function public.lb_connected_submit(eid uuid,rid uuid,p jsonb,t integer default null) returns jsonb language plpgsql security definer set search_path='' as $$
begin
 if auth.uid() is null or coalesce((nullif(current_setting('request.jwt.claims',true),'')::jsonb->>'is_anonymous')::boolean,false) then raise exception 'AUTH_REQUIRED'; end if;
 return public.lb_connected_submit_internal(eid,rid,p,t);
end $$;
revoke all on function public.lb_connected_submit(uuid,uuid,jsonb,integer) from public,anon,authenticated;
grant execute on function public.lb_connected_submit(uuid,uuid,jsonb,integer) to authenticated;
commit;
