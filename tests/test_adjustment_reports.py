import unittest,copy,tempfile
from pathlib import Path
from dorm.adjustment_reports import make_report,reports_for
from dorm.archive import Archive
from dorm.parsing import config
from dorm.questionnaire import build_dataset
from dorm.costs import evaluate
from tests.test_system import frame

class AdjustmentReportTests(unittest.TestCase):
    def setUp(self):
        self.cfg=config();self.dataset,errors=build_dataset(frame(8),self.cfg);self.assertTrue(errors.empty)
        self.before=[1]*4+[2]*4;self.after=[2,1,1,1,1,2,2,2]
        self.spec=dict(tasks=[dict(id='x',number=1,applicant='DEMO_001',avoid=['DEMO_002'],allowed={},note='测试')],revisions=[],volunteers=['DEMO_005'],pairs=[],groups=[],restrict_rooms=True)
    def test_immutable_full_snapshot_and_restart(self):
        r=make_report(self.dataset,self.cfg,self.before,self.after,self.spec,seconds=15)
        self.spec['tasks'].clear();self.assertEqual(len(r['spec']['tasks']),1)
        self.assertEqual(r['proposal']['affected'],[p['id'] for p in self.dataset['people']])
        self.assertEqual(r['proposal']['moved'],['DEMO_001','DEMO_005'])
        self.assertEqual(r['final_roster'][0]['成员'],'DEMO_002, DEMO_003, DEMO_004, DEMO_005')
        self.assertEqual(sum(x['人数'] for x in r['final_roster']),8)
        for a,b,d in zip(r['proposal']['before']['S'],r['proposal']['evaluation']['S'],r['proposal']['delta']): self.assertAlmostEqual(b-a,d)
        with tempfile.TemporaryDirectory() as tmp:
            db=Archive(Path(tmp)/'db.sqlite3');did=db.add_dataset('合成',self.dataset)
            sid=db.save_scheme(did,'结果',dict(adjustment_reports=[r],candidate={'rooms':self.after}))
            item=Archive(db.path).scheme(sid)['payload'];self.assertEqual(reports_for(db,item,self.dataset),[r])
    def test_old_record_recovery_requires_matching_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Archive(Path(tmp)/'db.sqlite3');did=db.add_dataset('合成',self.dataset)
            parent=db.save_scheme(did,'原方案',dict(candidate={'rooms':self.before},history=[]))
            entry={'任务及人工核实':self.spec,'时间':'test','调整前指标':evaluate(self.dataset['people'],self.before,self.cfg)['metrics'],'调整后指标':evaluate(self.dataset['people'],self.after,self.cfg)['metrics']}
            item=dict(candidate={'rooms':self.after},config=self.cfg,history=[entry],parent_id=parent)
            recovered=reports_for(db,item,self.dataset)[0];self.assertTrue(recovered['recovered']);self.assertEqual(recovered['before_rooms'],self.before)
            altered=copy.deepcopy(item);altered['history'][0]['调整前指标']['平均满意度']-=1
            fallback=reports_for(db,altered,self.dataset)[0];self.assertIsNone(fallback['proposal']);self.assertEqual(len(fallback['final_roster']),2)
            db.delete_scheme(parent)
            self.assertIsNone(reports_for(db,item,self.dataset)[0]['proposal'])
    def test_repeated_reports_retain_separate_states(self):
        r1=make_report(self.dataset,self.cfg,self.before,self.after,self.spec)
        r2=make_report(self.dataset,self.cfg,self.after,self.before,self.spec)
        self.assertNotEqual(r1['id'],r2['id']);self.assertEqual(r1['proposal']['rooms'],self.after)
        self.assertEqual(r2['final_roster'][0]['成员'],'DEMO_001, DEMO_002, DEMO_003, DEMO_004')
