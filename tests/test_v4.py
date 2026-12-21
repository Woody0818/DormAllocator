import unittest,tempfile,copy
from pathlib import Path
from io import BytesIO
import pandas as pd
from dorm.archive import Archive
from dorm.questionnaire import build_dataset,read_source,redact_contacts
from dorm.presentation import room_labels,ordered_rooms,manual_swap,comparisons,normalized_candidate
from dorm.grouping import normalize_groups
from dorm.parsing import config
from dorm.solver import solve
from dorm.costs import audit,evaluate
from dorm.exporting import excel,tables
from dorm.views import comparison_chart
from tests.test_system import frame,person

class V4Tests(unittest.TestCase):
    def dataset(self,n=8):
        df=frame(n);df['1、你的性别']='女';df['2、你目前的年级']='大三'
        df['15、你是否愿意参加后续模拟宿舍分配反馈？']='愿意参加后续两轮反馈';df['16、如果愿意参与后续反馈，请留下你的联系方式。']='DEMO_VISIBLE'
        df.loc[1,'15、你是否愿意参加后续模拟宿舍分配反馈？']='不愿意参加后续反馈';df.loc[1,'16、如果愿意参与后续反馈，请留下你的联系方式。']='DEMO_HIDDEN'
        payload,errors=build_dataset(df,config());self.assertTrue(errors.empty);return payload
    def test_explicit_save_only_and_no_duplicate_settings_check(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'archive.sqlite3';db=Archive(path);dataset=self.dataset()
            did=db.add_dataset('问卷A',dataset)
            self.assertEqual(db.schemes(did),[])
            payload={'config':config(),'settings':{'seconds':10,'epsilon':0},'candidate':{'rooms':[1]*4+[2]*4}}
            first=db.save_scheme(did,'方案A',payload);second=db.save_scheme(did,'同设置再次保存',payload)
            self.assertNotEqual(first,second);self.assertEqual(len(Archive(path).schemes(did)),2)
            self.assertEqual(Archive(path).scheme(first)['payload'],payload)
            db.save_draft(first,{'draft':'confirmed'});self.assertEqual(Archive(path).draft(first),{'draft':'confirmed'})
            self.assertEqual(db.scheme(first)['payload'],payload)
            with self.assertRaises(ValueError): db.save_scheme(did,'',payload)
    def test_contact_visibility_and_algorithm_separation(self):
        payload=self.dataset();self.assertEqual(payload['respondents']['DEMO_001']['contact'],'DEMO_VISIBLE')
        self.assertEqual(payload['respondents']['DEMO_002']['contact'],'')
        self.assertNotIn('DEMO_HIDDEN',str(payload));self.assertNotIn('DEMO_VISIBLE',str(payload['people']))
        cfg=config();result=solve(payload['people'],cfg,3,epsilon_values=[0])
        exported=tables(payload['people'],result['candidates'][0],cfg,payload['counts'])
        self.assertNotIn('DEMO_VISIBLE',str(exported))
    def test_upload_projection_and_no_ip_read(self):
        df=frame(3);df['来自IP']='IP_SECRET';df['15、反馈']='不愿意参加后续反馈';df['16、联系方式']='HIDDEN_CONTACT'
        buf=BytesIO();df.to_excel(buf,index=False);safe=read_source(BytesIO(buf.getvalue()),0,config())
        self.assertNotIn('来自IP',safe.columns)
        safe=redact_contacts(safe);self.assertNotIn('HIDDEN_CONTACT',str(safe.to_dict('records')))
    def test_groups_transitive_capacity_and_infeasible(self):
        ids=[f'T{i:03d}' for i in range(8)]
        self.assertEqual(normalize_groups([[ids[0],ids[1]],[ids[1],ids[2]]],ids),[ids[:3]])
        with self.assertRaises(ValueError): normalize_groups([ids[:4],ids[3:5]],ids)
        people=[person(i) for i in range(8)];cfg=config();cfg['same_room_groups']=[ids[:3]]
        bundle=solve(people,cfg,3,epsilon_values=[0]);rooms=bundle['candidates'][0]['rooms']
        self.assertEqual(len(set(rooms[:3])),1);self.assertFalse(audit(people,rooms,cfg))
        cfg['manual_incompatibilities']=[{'students':ids[:2],'reason':'核实'}]
        self.assertEqual(solve(people,cfg,3,epsilon_values=[])['stage1']['status'],'INFEASIBLE')
    def test_remainder_number_last_but_participates_sort(self):
        people=[person(i,1 if i<4 else 5) for i in range(7)];rooms=[2]*4+[1]*3;cfg=config()
        self.assertEqual(room_labels(rooms),{2:1,1:2})
        sorted_rows=ordered_rooms(people,rooms,cfg,'寝室号',True)
        self.assertEqual(sorted_rows[0]['寝室号'],2)
        c=normalized_candidate({'rooms':rooms},people,cfg);self.assertEqual(c['capacities'],[4,3])
        self.assertEqual(c['rooms'],[1]*4+[2]*3)
    def test_hand_swap_and_source_immutable(self):
        people=[person(i) for i in range(8)];rooms=[1]*4+[2]*4;cfg=config()
        proposal=manual_swap(people,rooms,cfg,'T000','T004');self.assertEqual(rooms,[1]*4+[2]*4)
        self.assertEqual(len(proposal['affected']),8)
        cfg['same_room_groups']=[['T000','T001']]
        with self.assertRaises(ValueError): manual_swap(people,rooms,cfg,'T000','T004')
    def test_charts_all_five_metrics_and_saved_comparison(self):
        people=[person(i) for i in range(8)];cfg=config();c={'rooms':[1]*4+[2]*4};c=normalized_candidate(c,people,cfg)
        items=[{'name':'已保存A','candidate':c},{'name':'已保存B','candidate':copy.deepcopy(c)}]
        for kind in ('点图','条形图'):
            for metrics in (['平均满意度'],['平均满意度','最低满意度'],['Jain指数']):
                spec=comparison_chart(items,metrics,kind).to_dict();self.assertTrue(spec)
                if kind=='条形图': self.assertTrue(spec['mark']['clip'])
                if metrics==['Jain指数']: self.assertLessEqual(spec['encoding']['y']['scale']['domain'][1],1)
        table=comparisons(c,items);self.assertEqual(len(table),2);self.assertNotIn('说明',table.columns)
    def test_undefined_jain_does_not_break_chart(self):
        cfg=config();people=[person(0,1,1,1),person(1,5,5,5)]
        c=normalized_candidate({'rooms':[1,1]},people,cfg)
        self.assertIsNone(c['evaluation']['metrics']['Jain指数'])
        for kind in ('点图','条形图'):
            spec=comparison_chart([{'name':'全零满意度','candidate':c}],['Jain指数'],kind).to_dict()
            self.assertEqual(spec['title'],'暂无可计算数值')

if __name__=='__main__': unittest.main()
