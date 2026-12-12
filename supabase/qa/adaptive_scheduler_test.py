import asyncio,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'experimental'))
from adaptive_traffic import AdaptiveTraffic
class SchedulerTests(unittest.IsolatedAsyncioTestCase):
 async def test_bounded_fair_priority_and_order(self):
  s=AdaptiveTraffic(8,window=32,per_event=2)
  order=list(range(300))
  active={}; starts=[]
  async def op(i):
   e=i%4; replay=i%5==0
   starts.append(i)
   if not replay:
    active[e]=active.get(e,0)+1
    self.assertLessEqual(active[e],2)
   await asyncio.sleep(.001)
   if not replay: active[e]-=1
   return i
  self.assertEqual(await s.run(order,lambda i:i%4,lambda i:i%5==0,op),order)
  self.assertLessEqual(s.stats['peak_pending'],32)
  self.assertLessEqual(s.stats['peak_inflight'],8)
  self.assertGreater(s.stats['backpressure_cycles'],0)
  self.assertEqual(starts[0]%5,0)
  self.assertTrue(any(i%5!=0 for i in starts[:8]))
 async def test_adjustment(self):
  s=AdaptiveTraffic(40)
  s.feedback(40,30)
  self.assertLess(s.target,40)
  before=s.target
  s._last_adjust=0
  s.feedback(20,0)
  self.assertGreater(s.target,before)
 async def test_failure_cleanup(self):
  s=AdaptiveTraffic(4,window=8)
  active=0
  async def op(i):
   nonlocal active
   active+=1
   try:
    if i==0: raise RuntimeError('test')
    await asyncio.sleep(10)
   finally: active-=1
  with self.assertRaises(RuntimeError):
   await s.run(range(20),lambda i:i%3,lambda i:False,op)
  self.assertEqual(active,0)
if __name__=='__main__': unittest.main(verbosity=2)
