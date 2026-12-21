import copy,threading,time,unittest
import pandas as pd
from dorm.runtime import AllocationJob,duration
from dorm.review import axis_domain,tradeoffs,candidate_chart
from dorm.solver import solve
from dorm.parsing import config
from tests.test_system import person

class RuntimeTests(unittest.TestCase):
    def test_elapsed_format(self):
        self.assertEqual(duration(125.9),'125秒（2分钟05秒）')
        self.assertEqual(duration(0),'0秒（0分钟00秒）')
    def test_snapshot_immutable_single_job_and_error(self):
        gate=threading.Event();calls=[]
        def fake(people,cfg,seconds,**kwargs):
            calls.append(seconds);kwargs['progress']({'stage':'ε=0.02','state':'solving','index':3,'total':7,'completed':2})
            gate.wait(2);return {'seconds':seconds,'n':len(people)}
        people=[person(0)];cfg=config();eps=[0,.02,.04,.06,.08,.1]
        job=AllocationJob(fake,people,cfg,59,{},eps).start()
        try:
            people.clear();eps.clear();cfg['scale']=1
            deadline=time.monotonic()+2
            while not calls and time.monotonic()<deadline: time.sleep(.005)
            view=job.snapshot()
            self.assertFalse(view['done']);self.assertEqual(view['completed'],2)
            self.assertEqual(view['stage'],'ε=0.02');self.assertEqual(job.context['seconds'],59)
            self.assertEqual(job.context['cfg']['scale'],100000);self.assertEqual(len(job.context['epsilon_values']),6)
            self.assertGreaterEqual(view['elapsed'],0)
        finally: gate.set();job.thread.join(3)
        self.assertEqual(calls,[59]);self.assertEqual(job.outcome(),{'seconds':59,'n':1})
        def fail(*args,**kwargs): raise ValueError('测试异常')
        bad=AllocationJob(fail,[person(0)],config(),1,{},[0]).start();bad.thread.join(2)
        self.assertTrue(bad.done)
        with self.assertRaises(RuntimeError): bad.outcome()
    def test_real_solver_stage_events(self):
        events=[];cfg=config()
        solve([person(i) for i in range(5)],cfg,2,epsilon_values=[0,.02],progress=events.append)
        self.assertEqual(events[0]['state'],'building');self.assertEqual(events[-1]['state'],'finished')
        self.assertEqual(events[-1]['completed'],3)
        self.assertEqual([e['stage'] for e in events if e['state']=='solving'],['阶段一：保护最低满意度','ε=0.00','ε=0.02'])
        self.assertEqual([e['completed'] for e in events],sorted(e['completed'] for e in events))
    def test_chart_zoom_and_no_negative_cost_ratio(self):
        def candidate(label,mean,floor): return {'label':label,'evaluation':{'metrics':{'平均满意度':mean,'最低满意度':floor}}}
        candidates=[candidate('ε=0.00',97.80,84.10),candidate('ε=0.02',97.81,84.11),candidate('ε=0.04',97.82,83.9)]
        lo,hi=axis_domain([97.8,97.81,97.82]);self.assertLess(hi-lo,.1)
        self.assertLess(lo,97.8);self.assertGreater(hi,97.82)
        chart=candidate_chart(candidates).to_dict();self.assertIn('params',chart)
        table=tradeoffs(candidates)
        self.assertTrue(pd.isna(table.iloc[0]['每提高1分平均所需底线让步']))
        # 平均与底线同时提高时不显示负的“牺牲代价”。
        self.assertIn('同时提高',table.iloc[0]['说明'])
        duplicate=candidate_chart([candidates[0],copy.deepcopy(candidates[0])]).to_dict()
        self.assertTrue(duplicate)

if __name__=='__main__': unittest.main()
