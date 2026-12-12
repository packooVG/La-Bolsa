"""Experimental server-side traffic scheduler; not wired to Supabase HTTP.
Trusted caller marks replay candidates; SQL always authenticates and validates.
Bounded admission, round-robin event queues, weighted replay priority.
"""
import asyncio, collections, time

class AdaptiveTraffic:
    def __init__(self, maximum, window=1024, per_event=2):
        if maximum<1 or window<maximum or per_event<1: raise ValueError('invalid limits')
        self.maximum=maximum
        self.target=maximum
        self.minimum=max(1,maximum//4)
        self.window=window
        self.per_event=per_event
        self.stats={}
        self._last_adjust=0
    def feedback(self, active, waiting):
        # Only use observed DB contention; conservative additive recovery.
        now=time.monotonic()
        if now-self._last_adjust<.2: return
        self._last_adjust=now
        old=self.target
        if waiting>=max(2,self.target//3):
            self.target=max(self.minimum,int(self.target*.8))
        elif waiting<=max(1,self.target//10):
            self.target=min(self.maximum,self.target+max(1,self.maximum//10))
        if old!=self.target:
            self.stats['adjustments']=self.stats.get('adjustments',0)+1

    async def run(self, order, event_of, is_replay, operation):
        # Order is an iterable owned by upstream. Never spawn all tasks at once.
        source=iter(enumerate(order))
        queues={}; ready=collections.deque(); running={}
        writes=collections.Counter(); pending=0; exhausted=False
        results={}; streak=0
        self.stats={'peak_pending':0,'peak_inflight':0,'peak_event_writes':0,'adjustments':0,'min_target':self.target,'backpressure_cycles':0}
        def fill():
            nonlocal pending,exhausted
            while not exhausted and pending+len(running)<self.window:
                try: pos,i=next(source)
                except StopIteration: exhausted=True; break
                e=event_of(i)
                if e not in queues:
                    queues[e]=(collections.deque(),collections.deque())
                    ready.append(e)
                queues[e][0 if is_replay(i) else 1].append((pos,i))
                pending+=1
            self.stats['peak_pending']=max(self.stats['peak_pending'],pending)
            if not exhausted and pending+len(running)>=self.window:
                self.stats['backpressure_cycles']+=1
        def pick():
            nonlocal pending,streak
            # Global weighted priority: after 3 replay dispatches, try a write.
            for typ in ((1,0) if streak>=3 else (0,1)):
                for _ in range(len(ready)):
                    e=ready.popleft(); q=queues[e]
                    if q[typ] and (typ==0 or writes[e]<self.per_event):
                        pos,i=q[typ].popleft(); pending-=1
                        if q[0] or q[1]: ready.append(e)
                        else: del queues[e]
                        streak=streak+1 if typ==0 else 0
                        return pos,i,e,typ
                    ready.append(e)
            return None
        try:
            while True:
                fill()
                while len(running)<self.target:
                    item=pick()
                    if item is None: break
                    pos,i,e,typ=item
                    if typ==1:
                        writes[e]+=1
                        self.stats['peak_event_writes']=max(self.stats['peak_event_writes'],writes[e])
                    task=asyncio.create_task(operation(i)); running[task]=(pos,e,typ)
                    self.stats['peak_inflight']=max(self.stats['peak_inflight'],len(running))
                self.stats['min_target']=min(self.stats['min_target'],self.target)
                if not running:
                    if exhausted and not pending: break
                    if pending: raise RuntimeError('scheduler stalled')
                    continue
                done,_=await asyncio.wait(running,return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    pos,e,typ=running.pop(task)
                    if typ==1: writes[e]-=1
                    results[pos]=task.result()
            return [results[i] for i in range(len(results))]
        finally:
            for task in running: task.cancel()
            if running: await asyncio.gather(*running,return_exceptions=True)
