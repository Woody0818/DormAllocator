import unittest,copy,tempfile,itertools
from pathlib import Path
from dorm.tasks import choices,initial_allowed,effective_dataset,compile_tasks,task_worker
from dorm.parsing import config
from dorm.questionnaire import build_dataset
from dorm.costs import matrices,evaluate,audit
from dorm.archive import Archive
from tests.test_system import frame,partitions8

class TaskTests(unittest.TestCase):
    def setUp(self):
        self.cfg=config();df=frame(8)
        # 所有人相同行为，只有任务造成新冲突；允许零分改善。
        for q in range(3,13): df[self.cfg['headers'][str(q)]]=choices(q,self.cfg)[0 if q==6 else 2 if q in (3,7,10) else 0]
        self.dataset,errors=build_dataset(df,self.cfg);self.assertTrue(errors.empty)
        self.ids=[p['id'] for p in self.dataset['people']];self.rooms=[1]*4+[2]*4
        self.spec=dict(tasks=[],revisions=[],pairs=[],groups=[],volunteers=[],restrict_rooms=True)
    def task(self,who=0,avoid=(1,),allowed=None):
        return dict(id='t'+str(who),applicant=self.ids[who],avoid=[self.ids[i] for i in avoid],allowed=allowed or {},note='测试')
    def run_tasks(self):
        cfg=copy.deepcopy(self.cfg);cfg['_task_request']={'dataset':self.dataset,'spec':self.spec,'rooms':self.rooms}
        return task_worker(self.dataset['people'],cfg,3)
    def test_initial_ranges_and_noncontinuous_whitelist(self):
        p=copy.deepcopy(self.dataset['people'][0]);p['clean']=3;p['tolerances'][2]=1
        self.assertEqual(initial_allowed(p,10,self.cfg),choices(10,self.cfg)[1:4])
        p['sleep']=1;p['tolerances'][0]=4
        self.assertEqual(initial_allowed(p,3,self.cfg),choices(3,self.cfg))
        self.assertEqual(initial_allowed(p,6,self.cfg),choices(6,self.cfg))
        self.spec['tasks']=[self.task(allowed={'10':[choices(10,self.cfg)[0],choices(10,self.cfg)[4]]})]
        cfg,apps=compile_tasks(self.dataset,self.cfg,self.spec);_,conflicts=matrices(self.dataset['people'],cfg)
        self.assertIn((0,1),conflicts);self.assertEqual(len(apps),1)
        self.spec['tasks'][0]['allowed']['10']=[]
        with self.assertRaises(ValueError): compile_tasks(self.dataset,self.cfg,self.spec)
    def test_q14_multi_subset_and_ignored_none(self):
        raw=self.dataset['people'][1]['raw'];raw['14']=self.cfg['no_rule'][0]+'┋'+self.cfg['quiet_rules'][0]+'┋其他不可违反条件〖特殊条件〗'
        self.spec['tasks']=[self.task(avoid=(),allowed={'14':[self.cfg['quiet_rules'][0]]})]
        cfg,_=compile_tasks(self.dataset,self.cfg,self.spec);self.assertIn((0,1),matrices(self.dataset['people'],cfg)[1])
        self.spec['tasks'][0]['allowed']['14'].append('其他不可违反条件〖特殊条件〗')
        cfg,_=compile_tasks(self.dataset,self.cfg,self.spec);self.assertNotIn((0,1),matrices(self.dataset['people'],cfg)[1])
    def test_revisions_confirmation_provenance_and_conflicts(self):
        original=copy.deepcopy(self.dataset)
        rev=dict(reporter=self.ids[0],subject=self.ids[1],witness=self.ids[2],question=6,answer=choices(6,self.cfg)[3],witness_confirmed=False,approved=False)
        a=effective_dataset(self.dataset,[rev]);self.assertEqual(a['people'][1]['stability'],0)
        rev.update(witness_confirmed=True,approved=True);b=effective_dataset(self.dataset,[rev])
        self.assertEqual(b['people'][1]['stability'],3);self.assertNotEqual(b['version'],a['version']);self.assertEqual(self.dataset,original)
        bad={**rev,'answer':choices(6,self.cfg)[2]}
        with self.assertRaisesRegex(ValueError,'冲突'): effective_dataset(self.dataset,[rev,bad])
        with self.assertRaises(ValueError): effective_dataset(self.dataset,[{**rev,'witness':rev['subject']}])
    def test_minimum_moves_fixed_nonconsenting_and_exhaustive(self):
        self.spec['tasks']=[self.task()];self.spec['volunteers']=[self.ids[4]]
        result=self.run_tasks();p=result['proposal'];self.assertIsNotNone(p)
        self.assertEqual(set(p['moved']),{self.ids[0],self.ids[4]})
        self.assertEqual(p['rooms'][1:4],[1]*3);self.assertTrue(result['certified'])
        self.assertFalse(audit(result['dataset']['people'],p['rooms'],result['config']))
        self.assertEqual(p['max_loss'],0);self.assertEqual(p['before']['metrics']['Jain指数'],1)
        self.assertIn(self.ids[1],p['affected']);self.assertEqual(len(p['affected']),8)
        self.assertEqual([r['目标值'] for r in result['phases']],[2,0,0])
        # 所有八人两寝室组合，验证最少搬动人数。
        best=8
        for new in itertools.product((1,2),repeat=8):
            if new.count(1)!=4 or new[0]==new[1]: continue
            if any(new[i]!=self.rooms[i] for i in (1,2,3,5,6,7)): continue
            best=min(best,sum(a!=b for a,b in zip(new,self.rooms)))
        self.assertEqual(len(p['moved']),best)
    def test_scope_no_volunteer_and_fixed_conflict(self):
        self.spec['tasks']=[self.task()]
        self.assertEqual(self.run_tasks()['status'],'INFEASIBLE')
        self.spec['pairs']=[[self.ids[2],self.ids[3]]]
        self.assertIn('均未同意',self.run_tasks()['diagnostic'])
    def test_binding_conflict(self):
        self.spec['tasks']=[self.task()];self.spec['groups']=[[self.ids[0],self.ids[1]]]
        with self.assertRaisesRegex(ValueError,'绑定组'): self.run_tasks()
    def test_no_change_is_valid_and_same_metric_basis(self):
        self.spec['tasks']=[self.task(avoid=(4,))]
        self.spec['revisions']=[dict(reporter=self.ids[0],subject=self.ids[1],witness=self.ids[2],question=6,answer=choices(6,self.cfg)[3],witness_confirmed=True,approved=True)]
        result=self.run_tasks();p=result['proposal'];self.assertIsNotNone(p);self.assertEqual(p['moved'],[])
        self.assertEqual(p['before']['S'],p['evaluation']['S']);self.assertEqual(p['delta'],[0.]*8)
        self.assertEqual(len(p['affected']),4)
    def test_task_archive_and_delete(self):
        with tempfile.TemporaryDirectory() as d:
            db=Archive(Path(d)/'a.sqlite3');did=db.add_dataset('测试',self.dataset);sid=db.save_scheme(did,'方案',{})
            self.spec['tasks']=[self.task()];db.save_task_spec(sid,self.spec)
            self.assertEqual(Archive(db.path).task_spec(sid),self.spec)
            db.delete_scheme(sid);self.assertEqual(db.task_spec(sid)['tasks'],[])
    def test_saved_acceptance_rechecks_corrected_answers(self):
        self.spec['tasks']=[self.task(avoid=(),allowed={'6':[choices(6,self.cfg)[0]]})]
        cfg,_=compile_tasks(self.dataset,self.cfg,self.spec)
        self.assertNotIn((0,1),matrices(self.dataset['people'],cfg)[1])
        rev=dict(reporter=self.ids[0],subject=self.ids[1],witness=self.ids[2],question=6,answer=choices(6,self.cfg)[3],witness_confirmed=True,approved=True)
        corrected=effective_dataset(self.dataset,[rev])
        self.assertIn((0,1),matrices(corrected['people'],cfg)[1])
        # 原有数值公式不改；修正版对全体两份名单统一算分。
        self.assertEqual(cfg['lambda'],.1)
    def test_profile_version_export_and_formula_unchanged(self):
        from dorm.exporting import tables,excel
        from openpyxl import load_workbook
        from io import BytesIO
        self.spec['tasks']=[self.task(avoid=(4,))]
        result=self.run_tasks();proposal=result['proposal']
        tabs=tables(result['dataset']['people'],dict(rooms=proposal['rooms'],capacities=[4,4],evaluation=proposal['evaluation'],status='TASK_ADJUSTED',algorithm='CP-SAT任务局部调整'),result['config'],self.dataset['counts'],history=[{'任务':self.spec}])
        wb=load_workbook(BytesIO(excel(tabs)),read_only=True)
        self.assertIn('人工调整记录',wb.sheetnames)
        self.assertEqual(dict(wb['运行摘要'].values)['算法'],'CP-SAT任务局部调整')
