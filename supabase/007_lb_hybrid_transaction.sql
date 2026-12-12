-- Staging only. Fast committed receipt lookup; exclusive new submission path.
begin;
create or replace function public.lb_connected_submit_internal(eid uuid,rid uuid,p jsonb,t integer default null)
returns jsonb language plpgsql security definer set search_path='' as $$
declare e public.lb_sync_events%rowtype; old public.lb_connected_entries%rowtype; uid uuid:=auth.uid(); n integer; serial_no bigint; cap integer;
begin
 if uid is null or rid is null then raise exception 'AUTH_REQUIRED'; end if;
 -- Existing committed receipts are immutable through the client API.
 select * into old from public.lb_connected_entries where event_id=eid and owner_id=uid;
 if found then
  if old.request_id=rid and old.picks=p and old.tie is not distinct from t then
   return jsonb_build_object('id',old.id,'event_id',eid,'alias',old.alias,'is_test',true);
  end if;
  raise exception 'ALREADY_SUBMITTED_OR_CONFLICT';
 end if;
 -- No shared-to-exclusive lock upgrade. A miss takes the exclusive path.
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
