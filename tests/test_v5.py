import unittest,tempfile,copy
from pathlib import Path
from dorm.archive import Archive
from dorm.parsing import config
from dorm.presentation import answer_rows,badges,metric_allowed,signed_change,manual_swap
from dorm.questionnaire import build_dataset
from tests.test_system import frame,person

class V5Tests(unittest.TestCase):
    def test_signed_differences_and_metric_selection(self):
        self.assertEqual(signed_change(.5772),'+0.5772')
        self.assertEqual(signed_change(-.9057),'-0.9057')
        self.assertEqual(signed_change(-.00000001),'0.0000')
        self.assertEqual(signed_change(None),'—')
        self.assertTrue(metric_allowed(['平均满意度'],'最低满意度'))
        self.assertFalse(metric_allowed(['平均满意度'],'Jain指数'))
        self.assertFalse(metric_allowed(['Jain指数'],'平均满意度'))
        self.assertFalse(metric_allowed(['Jain指数'],'后10%平均满意度'))
        self.assertTrue(metric_allowed([],'满意度标准差'))
    def test_extremes_including_ties(self):
        def c(a,b): return {'evaluation':{'metrics':{'平均满意度':a,'最低满意度':b}}}
        a,b,candidate=c(97,84),c(98,84),c(96,82)
        tags=badges(b,[a,b,candidate]);self.assertIn('平均满意度最高',tags)
        self.assertIn('最低满意度最高（并列）',tags)
        self.assertIn('平均满意度最低',badges(candidate,[a,b,candidate]))
    def test_person_answer_table_and_contact_redaction(self):
        df=frame(2);df['1、你的性别']='女';df['2、你目前的年级']='大三';df['15、反馈']='不愿意参加后续反馈';df['16、联系方式']='DO_NOT_SHOW'
        cfg=config();dataset,errors=build_dataset(df,cfg);self.assertTrue(errors.empty)
        rows=answer_rows(dataset,'DEMO_001',cfg)
        self.assertEqual(len(rows),16)
        self.assertEqual(rows[0]['作答'],'女');self.assertEqual(rows[13]['作答'],df.iloc[0][cfg['headers']['14']])
        self.assertNotIn('DO_NOT_SHOW',str(rows))
        self.assertEqual(set(rows[13]),{'题目','作答'})
    def test_delete_only_chosen_scheme_and_draft_preserve_children(self):
        with tempfile.TemporaryDirectory() as temp:
            db=Archive(Path(temp)/'a.sqlite3');did=db.add_dataset('问卷',{})
            parent=db.save_scheme(did,'原方案',{'candidate':{'rooms':[1]}})
            child=db.save_scheme(did,'调整方案',{'parent_id':parent,'candidate':{'rooms':[1]}},kind='adjusted',parent_id=parent)
            other=db.save_scheme(did,'无关方案',{})
            db.save_draft(parent,{'草稿':True});db.save_draft(child,{'草稿':'子方案'})
            self.assertTrue(db.delete_scheme(parent));self.assertFalse(db.delete_scheme(parent))
            self.assertIsNone(db.draft(parent));self.assertEqual(db.draft(child),{'草稿':'子方案'})
            self.assertEqual({s['id'] for s in db.schemes(did)},{child,other})
            self.assertEqual(db.dataset(did)['name'],'问卷')
            saved=db.scheme(child);self.assertIsNone(saved['parent_id']);self.assertIsNone(saved['payload']['parent_id'])
            self.assertEqual(saved['payload']['deleted_parent']['name'],'原方案')
            db.save_scheme(did,'仍可另存子方案',saved['payload'],kind='adjusted',parent_id=saved['payload']['parent_id'])
    def test_invalid_manual_swap_reports_actual_hard_rule(self):
        cfg=config();cfg['same_room_groups']=[['T000','T001']]
        with self.assertRaisesRegex(ValueError,'必须同住'):
            manual_swap([person(i) for i in range(8)],[1]*4+[2]*4,cfg,'T000','T004')

if __name__=='__main__': unittest.main()
