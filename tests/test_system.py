import unittest,tempfile,copy,itertools
from pathlib import Path
import pandas as pd
from dorm.parsing import config,load,parse_frame,columns,priority,rules,requirement_display,scan
from dorm.costs import capacities,directed,evaluate,audit,alphas
from dorm.solver import solve,baseline
from dorm.adjustments import preview,recommend,local_reallocate,dominated_filter,stability_count
from dorm.exporting import tables,excel

def person(i,sleep=3,noise=2,clean=3):
    return dict(id=f'T{i:03d}',line=i+2,raw={'13':'三项对我都不太重要','14':'没有绝对不能违反的条件'},sleep=sleep,early=sleep==1,noise=noise,clean=clean,stability=0,weights=[3,3,3],tolerances=[0,0,0],priority={'sleep':1.,'noise':1.,'clean':1.},quiet=False,odor=False,requirements=[{'text':'没有绝对不能违反的条件','kind':'none'}])
def frame(n=12):
    cfg=config();rows=[]
    for i in range(n):
        row={'匿名ID':f'DEMO_{i+1:03d}','序号':str(i+1)}
        for q in range(3,13):
            choices=list(cfg['options'][str(q)])
            row[cfg['headers'][str(q)]]=choices[(i+q)%len(choices)]
        row[cfg['headers']['13']]='→'.join(cfg['priority_labels'])
        row[cfg['headers']['14']]='没有绝对不能违反的条件'
        rows.append(row)
    return pd.DataFrame(rows)
def partitions8():
    for others in itertools.combinations(range(1,8),3):
        first={0,*others};yield [1 if i in first else 2 for i in range(8)]

class Tests(unittest.TestCase):
    def test_capacity_edges_and_actual_solve(self):
        for n,caps in [(1,[1]),(3,[3]),(4,[4]),(5,[4,1]),(51,[4]*12+[3]),(52,[4]*13)]:
            with self.subTest(n=n):
                self.assertEqual(capacities(n),caps)
                people=[person(i) for i in range(n)];bundle=solve(people,config(),5,epsilon_values=[0])
                self.assertIsNotNone(bundle['stage1']['rooms'])
                self.assertFalse(audit(people,bundle['candidates'][0]['rooms'],config()))
    def test_stability_formula_same_time_and_direction(self):
        a=person(0);b=person(1);b['stability']=3
        # alpha_sleep=1/3; (0+0.3)/4 = 0.075。
        self.assertAlmostEqual(directed(a,b),.025)
        self.assertEqual(directed(b,a),0)
        a['sleep']=1;b['sleep']=5
        self.assertLessEqual(directed(a,b),1)
    def test_document_example(self):
        a=person(0,2,5,4);a['weights']=[5,4,3];a['tolerances']=[1,0,1]
        b=person(1,2,4,4);c=person(2,3,5,3);d=person(3,5,2,1)
        self.assertAlmostEqual(directed(a,b),1/12)
        self.assertEqual(directed(a,c),0)
        self.assertAlmostEqual(directed(a,d),7/12)
        self.assertAlmostEqual(evaluate([a,b,c,d],[1]*4,config())['S'][0],77.7777777778)
    def test_priority_normalization(self):
        cfg=config();labels=list(cfg['priority_labels'])
        self.assertEqual(list(priority('→'.join(labels),cfg).values()),[1.8,1.4,1.])
        self.assertEqual(priority(labels[0],cfg)['sleep'],2.2)
        self.assertEqual(priority('→'.join(labels[:2]),cfg)['clean'],1.)
        self.assertEqual(priority(labels[0]+'→三项对我都不太重要',cfg),{'sleep':1.,'noise':1.,'clean':1.})
        a=person(0);a['weights']=[5,4,3];a['priority']={'sleep':1.,'noise':1.8,'clean':1.4}
        self.assertAlmostEqual(alphas(a)[0],5/16.4)
        self.assertAlmostEqual(sum(alphas(a)),1)
    def test_all_options_full_text(self):
        cfg=config();df=frame(20);people,errors,counts=parse_frame(df,columns(df.columns,cfg),cfg)
        self.assertTrue(errors.empty,errors.to_string());self.assertEqual(counts['valid'],20)
        hygiene='垃圾装满后会及时处理；一般会参与每周的公共区域清理'
        self.assertEqual(cfg['options']['10'][hygiene],3)
        self.assertEqual(cfg['options']['8']['比较重要'],3)
        self.assertEqual(len(cfg['options']['7']),5)
        self.assertEqual(cfg['options']['5']['对室友的入睡时间没有特别要求'],4)
    def test_invalid_all_reported_and_no_silent_drop(self):
        cfg=config();df=frame(1)
        df[cfg['headers']['3']]='未知时间';df[cfg['headers']['5']]='未知容忍度'
        _,errors,counts=parse_frame(df,columns(df.columns,cfg),cfg)
        self.assertEqual(len(errors),2);self.assertEqual(counts['invalid'],1);self.assertEqual(counts['valid'],0)
    def test_identical_answers_are_warning_not_duplicate_people(self):
        cfg=config();df=frame(1);df=pd.concat([df,df],ignore_index=True)
        df.loc[1,'匿名ID']='DIFFERENT';df.loc[1,'序号']='2'
        people,errors,counts=parse_frame(df,columns(df.columns,cfg),cfg)
        self.assertTrue(errors.empty);self.assertEqual(len(people),2);self.assertTrue(counts['warnings'])
        df.loc[1,'匿名ID']=df.loc[0,'匿名ID'];_,errors,_=parse_frame(df,columns(df.columns,cfg),cfg)
        self.assertFalse(errors.empty)
    def test_raw_example_and_separator_rules(self):
        cfg=config();df=frame(1)
        answers=['0:00—1:00','比较重要，长期存在差异会给我带来不便','最多相差两档','比较稳定，一周内通常有2—3天相差超过1小时','基本保持安静，偶尔有很短的交流或键盘声','比较重要','只能接受与我处于同一档','垃圾装满后会及时处理；一般会参与每周的公共区域清理','比较重要','最多相差一档','宿舍夜间保持我能够接受的安静程度→室友入睡时间与我接近→室友的卫生习惯与我接近','没有绝对不能违反的条件']
        for q,v in enumerate(answers,3): df[cfg['headers'][str(q)]]=v
        df['16、联系方式']='微信:不应读取';df['来自IP']='不应读取'
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'raw.xlsx';df.to_excel(path,index=False)
            people,errors,counts=load(path,0,cfg)
            self.assertTrue(errors.empty);self.assertEqual(people[0]['clean'],3)
            self.assertNotIn('联系方式',repr(people));self.assertNotIn('不应读取',repr(people))
        text='我入睡后，宿舍内不能进行电话、语音或外放；其他不可违反条件〖太臭；不能接受〗'
        self.assertEqual(rules(text,cfg),(True,True))
        self.assertEqual(rules('其他不可违反条件〖不接受我入睡后，宿舍内不能进行电话、语音或外放〗',cfg),(False,False))
    def test_hard_rules_personal_and_infeasible(self):
        cfg=config();a=person(0,1);b=person(1);b['noise']=3
        self.assertIsNotNone(solve([a,b],cfg,3,epsilon_values=[])['stage1']['rooms'])
        a['quiet']=True
        self.assertEqual(solve([a,b],cfg,3)['stage1']['status'],'INFEASIBLE')
        a['early']=False;a['odor']=True;b['clean']=1
        self.assertEqual(solve([a,b],cfg,3)['stage1']['status'],'INFEASIBLE')
    def test_locks_and_manual_incompatibilities(self):
        cfg=config();people=[person(i) for i in range(5)]
        cfg['manual_incompatibilities']=[{'students':['T000','T001'],'reason':'人工核实'}]
        b=solve(people,cfg,3,locks={'T000':2},epsilon_values=[0])
        self.assertEqual(b['candidates'][0]['rooms'][0],2)
        b=solve(people,cfg,3,locks={'T000':2,'T001':2},epsilon_values=[])
        self.assertEqual(b['stage1']['status'],'INFEASIBLE')
    def test_exact_two_stage_against_exhaustive_partitions(self):
        cfg=config();people=[person(i,1+i%5,1+(i*3)%5,1+(i*2)%5) for i in range(8)]
        for i,p in enumerate(people): p['stability']=i%4;p['weights']=[1+i%5,5-i%5,3]
        all_e=[evaluate(people,r,cfg) for r in partitions8()]
        best_floor=max(e['metrics']['最低满意度'] for e in all_e)
        bundle=solve(people,cfg,10,epsilon_values=[0,.05])
        self.assertTrue(bundle['certified'])
        self.assertAlmostEqual(bundle['stage1']['evaluation']['metrics']['最低满意度'],best_floor,delta=.004)
        for c in bundle['candidates']:
            limit=best_floor-c['epsilon']*100
            possible=[e['metrics']['平均满意度'] for e in all_e if e['metrics']['最低满意度']>=limit-.004]
            self.assertGreaterEqual(c['evaluation']['metrics']['最低满意度'],limit-.004)
            self.assertAlmostEqual(c['evaluation']['metrics']['平均满意度'],max(possible),delta=.004)
    def test_remainder_satisfaction_and_jain(self):
        cfg=config();a=person(0,1);b=person(1,5)
        ev=evaluate([a,b],[1,1],cfg)
        self.assertAlmostEqual(ev['S'][0],100*(1-1/3))
        self.assertAlmostEqual(ev['metrics']['Jain指数'],1)
        self.assertEqual(evaluate([a],[1],cfg)['S'],[100.])
    def test_preview_consent_capacities_and_locks(self):
        cfg=config();people=[person(i) for i in range(7)];rooms=[1]*4+[2]*3
        new=list(rooms);new[0]=2
        prop=preview(people,rooms,new,cfg,['T000'])
        self.assertIsNotNone(prop);self.assertEqual(prop['pending'],[])
        self.assertIsNone(preview(people,rooms,new,cfg,['T000'],locks={'T000':1}))
        people=[person(i) for i in range(5)];rooms=[1]*4+[2];new=[2,1,1,1,2]
        self.assertIsNone(preview(people,rooms,new,cfg,['T000']))
    def test_swap_and_cycle_search(self):
        cfg=config();people=[person(i,1 if i<4 else 5) for i in range(8)]
        rooms=[2,1,1,1,1,2,2,2]
        r=recommend(people,rooms,cfg,'T000',['T004'],[],min_gain=0,max_loss=100,min_floor=0)
        self.assertTrue(r['pareto']);p=r['pareto'][0]
        self.assertEqual(p['pending'],['T004']);self.assertGreater(p['applicant_gain'],0)
        self.assertEqual(p['hard_violations'],0)
        self.assertEqual(stability_count(people,rooms,cfg,['T000','T004'],5,5)['count'],1)
        cfg['manual_incompatibilities']=[{'students':['T000','T001'],'reason':'不可同住'}]
        r=recommend(people,rooms,cfg,'T000',['T004'],['T004'],min_gain=0,max_loss=100,min_floor=0)
        self.assertFalse(r['feasible'])
    def test_local_reallocation_and_frozen_nonvolunteers(self):
        cfg=config();people=[person(i,1 if i<4 else 5) for i in range(8)];rooms=[2,1,1,1,1,2,2,2]
        r=local_reallocate(people,rooms,cfg,['T000'],['T004'],seconds=3,min_gain=5,max_loss=5,min_floor=0)
        self.assertIsNotNone(r['proposal']);new=r['proposal']['rooms']
        self.assertEqual(new[0],1);self.assertEqual(new[4],2)
        for i in (1,2,3,5,6,7): self.assertEqual(new[i],rooms[i])
        self.assertEqual(len(r['phases']),6)
    def test_export_privacy_and_requirement_status(self):
        cfg=config();df=frame(4);people,_,counts=parse_frame(df,columns(df.columns,cfg),cfg)
        people[0]['requirements']=[{'text':'不能在宿舍使用香薰、浓烈香水等有明显气味的物品','kind':'manual'}]
        b=solve(people,cfg,3,epsilon_values=[0]);tabs=tables(people,b['candidates'][0],cfg,counts,b)
        self.assertIn('待人工核查',tabs['Q14逐项处理']['处理结果'].tolist())
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'result.xlsx';path.write_bytes(excel(tabs))
            self.assertEqual(len(pd.read_excel(path,sheet_name='参与者偏好与要求')),4)
            with pd.ExcelFile(path) as book:
                self.assertTrue({'候选方案比较','Q14逐项处理','约束审计'}<=set(book.sheet_names))
    def test_scan_case_and_temp(self):
        with tempfile.TemporaryDirectory() as t:
            for name in ('a.xlsx','b.XLSX','~$a.xlsx','notes.txt'): (Path(t)/name).touch()
            self.assertEqual({p.name for p in scan(t)},{'a.xlsx','b.XLSX'})
    def test_three_and_four_person_cycles(self):
        cfg=config()
        for count in (3,4):
            people=[person(i,1+i//4) for i in range(count*4)]
            rooms=[1+i//4 for i in range(count*4)]
            participants=[j*4 for j in range(count)]
            for j,i in enumerate(participants): rooms[i]=(j+1)%count+1
            result=recommend(people,rooms,cfg,'T000',[people[i]['id'] for i in participants[1:]],min_gain=0,max_loss=100,min_floor=0,cycle_length=count)
            cycles=[p for p in result['feasible'] if p['kind']==f'{count}人交换循环']
            self.assertTrue(cycles)
            self.assertTrue(all(not audit(people,p['rooms'],cfg) for p in cycles))
    def test_whole_remainder_room_lock_prevents_new_member(self):
        cfg=config();cfg['locked_room_capacities']={2:3}
        people=[person(i) for i in range(7)];rooms=[1]*4+[2]*3;new=list(rooms);new[0]=2
        self.assertIsNone(preview(people,rooms,new,cfg,['T000'],locks={'T004':2,'T005':2,'T006':2}))
    def test_duplicate_question_columns_and_q14_specific_overrides_none(self):
        cfg=config();df=frame(1);df['3、重复列']=df[cfg['headers']['3']]
        with self.assertRaises(ValueError): columns(df.columns,cfg)
        df=df.drop(columns='3、重复列');df[cfg['headers']['14']]='没有绝对不能违反的条件；我入睡后，宿舍内不能进行电话、语音或外放'
        people,errors,counts=parse_frame(df,columns(df.columns,cfg),cfg)
        self.assertEqual(counts['invalid'],0);self.assertEqual(len(people),1)
        self.assertTrue(people[0]['quiet']);self.assertTrue(errors.empty)
        self.assertEqual(people[0]['raw']['14'],df.iloc[0][cfg['headers']['14']])
        self.assertTrue(any(d['kind']=='ignored_none' for d in people[0]['requirements']))
        self.assertEqual(counts['notes'][0]['题号'],'Q14')
    def test_mixed_answers_notes_and_constraints(self):
        cfg=config();df=frame(1)
        df[cfg['headers']['13']]='室友入睡时间与我接近→三项对我都不太重要'
        df[cfg['headers']['14']]='没有绝对不能违反的条件；其他不可违反条件〖不能有臭味；还要通风〗'
        people,errors,counts=parse_frame(df,columns(df.columns,cfg),cfg)
        self.assertTrue(errors.empty);self.assertEqual(counts['warnings'],[])
        self.assertEqual({n['题号'] for n in counts['notes']},{'Q13','Q14'})
        self.assertEqual(people[0]['priority'],dict.fromkeys(('sleep','noise','clean'),1.))
        self.assertTrue(people[0]['odor']);self.assertFalse(people[0]['quiet'])
        peer=person(99);peer['clean']=1
        self.assertEqual(solve([people[0],peer],cfg,3,epsilon_values=[])['stage1']['status'],'INFEASIBLE')
        statuses=requirement_display(people[0],cfg)
        self.assertTrue(any('已忽略本项' in d['处理结果'] for d in statuses))
        self.assertEqual(rules('没有绝对不能违反的条件',cfg),(False,False))
if __name__=='__main__': unittest.main()
