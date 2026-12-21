import unittest,tempfile,copy
from pathlib import Path
from dorm.archive import Archive
from dorm.application_configs import snapshot,restore,feedback_five_tasks,source_key
from dorm.task_editor import validate_editor
from dorm.questionnaire import build_dataset
from dorm.parsing import config
from dorm.tasks import choices,compile_tasks
from tests.test_system import frame

class ApplicationConfigTests(unittest.TestCase):
    def setUp(self):
        self.dataset,errors=build_dataset(frame(8),config());self.assertTrue(errors.empty)
        self.draft=dict(candidate={'rooms':[1]*4+[2]*4},config=config(),history=[],settings={})
        self.spec=dict(tasks=[],revisions=[],pairs=[],groups=[],volunteers=['DEMO_001'],restrict_rooms=False)
    def test_complete_snapshot_load_and_restart(self):
        self.spec['revisions']=[dict(reporter='DEMO_001',subject='DEMO_002',witness='DEMO_003',question=6,answer='待核实',witness_confirmed=False,approved=False)]
        self.spec['pairs']=[['DEMO_001','DEMO_002']];self.spec['groups']=[['DEMO_003','DEMO_004']]
        payload=snapshot(self.dataset,self.draft,self.spec,37)
        with tempfile.TemporaryDirectory() as tmp:
            db=Archive(Path(tmp)/'a.sqlite3');did=db.add_dataset('合成',self.dataset);sid=db.save_scheme(did,'基准',self.draft)
            cid=db.save_application_config(did,sid,'整批申请',payload)
            db=Archive(db.path);record=db.application_config(cid)
            spec,seconds=restore(db,record,self.dataset,self.draft)
            self.assertEqual(seconds,37);self.assertEqual(spec['revisions'],self.spec['revisions']);self.assertEqual(spec['volunteers'],self.spec['volunteers'])
            self.assertEqual(spec['groups'],self.spec['groups']);self.assertEqual(spec['pairs'],self.spec['pairs']);self.assertEqual(db.scheme(sid)['payload'],self.draft)
            self.assertEqual(payload['execution'],'NOT_RUN')
            self.assertEqual(db.application_configs(did)[0]['id'],cid)
    def test_source_change_requires_explicit_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Archive(Path(tmp)/'a.sqlite3');did=db.add_dataset('合成',self.dataset);sid=db.save_scheme(did,'基准',self.draft)
            cid=db.save_application_config(did,sid,'配置',snapshot(self.dataset,self.draft,self.spec,15));record=db.application_config(cid)
            changed=copy.deepcopy(self.draft);changed['candidate']['rooms'][0]=2
            with self.assertRaisesRegex(ValueError,'已变化'): restore(db,record,self.dataset,changed)
            self.assertIsNone(db.draft(sid))
            restore(db,record,self.dataset,changed,True);self.assertEqual(db.draft(sid),self.draft)
    def test_names_parent_integrity_and_delete_without_source_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Archive(Path(tmp)/'a.sqlite3');did=db.add_dataset('合成',self.dataset);other=db.add_dataset('另一问卷',self.dataset);sid=db.save_scheme(did,'基准',self.draft)
            payload=snapshot(self.dataset,self.draft,self.spec,15)
            with self.assertRaises(ValueError): db.save_application_config(did,sid,' ',payload)
            with self.assertRaises(ValueError): db.save_application_config(other,sid,'错问卷',payload)
            cid=db.save_application_config(did,sid,'配置',payload);db.delete_application_config(cid);self.assertEqual(db.scheme(sid)['payload'],self.draft)
            cid=db.save_application_config(did,sid,'配置',payload);db.delete_scheme(sid);record=db.application_config(cid)
            self.assertIsNone(record['base_id'])
            with self.assertRaisesRegex(ValueError,'已删除'): restore(db,record,self.dataset,self.draft)
    def test_five_requests_exactly_as_user_provided(self):
        df=frame(51);df['匿名ID']=[f'S{i:04d}' for i in range(1,52)]
        dataset,errors=build_dataset(df,config());self.assertTrue(errors.empty)
        spec=feedback_five_tasks(dataset);validate_editor(spec)
        self.assertEqual([t['applicant'] for t in spec['tasks']],['S0001','S0028','S0034','S0037','S0048'])
        self.assertEqual(spec['tasks'][0]['allowed']['3'],choices(3,config())[:3]);self.assertEqual(len(spec['tasks'][0]['allowed']['6']),2)
        self.assertEqual(spec['tasks'][1]['avoid'],['S0005']);self.assertEqual(spec['tasks'][3]['avoid'],[])
        self.assertNotIn('不能在宿舍使用香薰、浓烈香水等有明显气味的物品',spec['tasks'][2]['allowed']['14'])
        self.assertNotIn('我入睡后，宿舍内不能进行电话、语音或外放',spec['tasks'][4]['allowed']['14'])
        self.assertEqual(spec['volunteers'],[]);self.assertEqual(spec['revisions'],[])
        cfg,applicants=compile_tasks(dataset,dataset['base_config'],spec);self.assertEqual(len(applicants),5)
