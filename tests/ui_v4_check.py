"""完整界面测试：临时问卷与临时档案，不访问或修改data。"""
from pathlib import Path
import sys,os,tempfile,time,threading,json
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P));os.chdir(P)
import pandas as pd
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from tests.test_system import frame
from dorm.parsing import config
from dorm.archive import Archive
from dorm.solver import solve as real_solve

def check(app):
    assert not app.exception,[x.message for x in app.exception]
    assert not app.error,[x.value for x in app.error]
def button(app,label): return next(x for x in app.button if x.label==label)
def widget(app,kind,key): return next(x for x in getattr(app,kind) if x.key==key)
def field(app,kind,label): return next(x for x in getattr(app,kind) if x.label==label)
def drain(app):
    deadline=time.monotonic()+60
    while app.session_state['allocation_job_v4'] is not None and time.monotonic()<deadline:
        time.sleep(.03);app.run();check(app)
    assert app.session_state['allocation_job_v4'] is None

with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp);file=tmp/'synthetic.xlsx';db=Archive(tmp/'archive.sqlite3');cfg=config();df=frame(8)
    for i in range(8):
        for q in (4,8,11): df.loc[i,cfg['headers'][str(q)]]=list(cfg['options'][str(q)])[2]
        for q in (5,9,12): df.loc[i,cfg['headers'][str(q)]]=list(cfg['options'][str(q)])[0]
        df.loc[i,cfg['headers']['3']]=list(cfg['options']['3'])[0 if i<4 else 4]
        df.loc[i,cfg['headers']['6']]=list(cfg['options']['6'])[0]
        for q in (7,10): df.loc[i,cfg['headers'][str(q)]]=list(cfg['options'][str(q)])[1]
        df.loc[i,cfg['headers']['13']]='三项对我都不太重要'
    df['1、你的性别']='女';df['2、你目前的年级']='大三'
    df['15、你是否愿意参加后续模拟宿舍分配反馈？']='愿意参加后续两轮反馈'
    df['16、如果愿意参与后续反馈，请留下你的联系方式。']='DEMO_VISIBLE'
    df.loc[1,'15、你是否愿意参加后续模拟宿舍分配反馈？']='不愿意参加后续反馈'
    df.loc[1,'16、如果愿意参与后续反馈，请留下你的联系方式。']='DEMO_HIDDEN'
    df.to_excel(file,index=False)
    gate=threading.Event();calls=[]
    def gated(*args,**kwargs): calls.append(1);gate.wait(15);return real_solve(*args,**kwargs)
    with patch.dict(os.environ,{'DORM_ARCHIVE_PATH':str(db.path)}),patch('dorm.parsing.scan',return_value=[file]),patch('dorm.solver.solve',side_effect=gated):
        app=AppTest.from_file(str(P/'app.py'),default_timeout=60).run();check(app)
        field(app,'checkbox','使用这个已有文件').check().run();check(app)
        field(app,'text_input','问卷名称').set_value('界面测试问卷').run()
        button(app,'导入并保存问卷').click().run();check(app)
        did=app.session_state['workspace']['dataset_id'];assert len(db.datasets())==1
        assert 'DEMO_HIDDEN' not in str(db.dataset(did))
        field(app,'multiselect','指定人员必须同住（每组最多4人）').set_value(['DEMO_001','DEMO_002']).run();check(app)
        button(app,'添加同住组').click().run();check(app)
        field(app,'number_input','每个求解阶段的时间上限（秒）').set_value(2).run()
        field(app,'checkbox','生成6个ε候选（0、0.02、0.04、0.06、0.08、0.10）').check().run();check(app)
        button(app,'进行两阶段分配').click().run();check(app)
        assert widget(app,'radio','main_page').value=='分配具体情况'
        assert len(db.schemes(did))==0
        widget(app,'radio','main_page').set_value('分配设置').run();check(app)
        assert field(app,'number_input','每个求解阶段的时间上限（秒）').disabled
        app.session_state['seconds_'+did]=599;app.session_state['dense_'+did]=False
        app.run();check(app)
        assert field(app,'number_input','每个求解阶段的时间上限（秒）').value==2
        assert field(app,'checkbox','生成6个ε候选（0、0.02、0.04、0.06、0.08、0.10）').value
        assert len(calls)==1
        widget(app,'radio','main_page').set_value('分配具体情况').run();gate.set();drain(app)
        assert len(app.session_state['workspace']['temporary'][did])==6
        assert len(db.schemes(did))==0
        button(app,'保存方案').click().run();check(app)
        field(app,'text_input','方案保存名称').set_value('方案A')
        button(app,'确认保存').click().run();app.run();check(app)
        assert button(app,'已保存').disabled
        assert any('保存成功' in x.value for x in app.success)
        button(app,'查看所有可联系反馈的人').click().run();check(app)
        assert button(app,'取消反馈成员寝室标红')
        first=db.schemes(did)[0]['id'];assert len(db.schemes(did))==1
        assert field(app,'radio','查看范围').value=='本次运行'
        assert len(field(app,'radio','方案目录').options)==7
        choices=[x['ref'] for x in app.session_state['workspace']['temporary'][did]]
        field(app,'radio','方案目录').set_value(choices[1]).run();check(app)
        button(app,'保存方案').click().run();check(app)
        field(app,'text_input','方案保存名称').set_value('另一候选')
        button(app,'确认保存').click().run();app.run();check(app)
        assert button(app,'已保存').disabled
        assert len(db.schemes(did))==2
        assert len(field(app,'radio','方案目录').options)==7
        before=[item['id'] for item in app.session_state['workspace']['temporary'][did]]
        widget(app,'radio','main_page').set_value('分配设置').run();check(app)
        widget(app,'radio','main_page').set_value('分配具体情况').run();check(app)
        assert [item['id'] for item in app.session_state['workspace']['temporary'][did]]==before
        field(app,'radio','方案目录').set_value('overall').run();check(app)
        assert len(app.dataframe[0].value)==6
        assert list(app.dataframe[0].value.columns)==['方案','平均满意度','最低满意度','Jain指数','后10%平均满意度','满意度标准差']
        assert field(app,'checkbox','Jain指数').disabled
        button(app,'清空指标选择').click().run();check(app)
        assert not field(app,'checkbox','Jain指数').disabled
        field(app,'checkbox','Jain指数').check().run();check(app)
        assert field(app,'checkbox','平均满意度').disabled
        assert field(app,'checkbox','后10%平均满意度').disabled
        assert len(app.get('arrow_vega_lite_chart'))==1
        field(app,'radio','查看范围').set_value('已保存方案').run();check(app)
        field(app,'radio','方案目录').set_value('overall').run();check(app)
        assert len(app.dataframe[0].value)==2
        field(app,'radio','方案目录').set_value('saved:'+first).run();check(app)
        field(app,'text_input','搜索成员编号').set_value('DEMO_002').run();check(app)
        button(app,'定位此人').click().run();check(app)
        assert app.session_state['workspace']['person']=='DEMO_002'
        answers=next(table.value for table in app.dataframe if list(table.value.columns)==['题目','作答'])
        assert len(answers)==16
        assert not any(expander.label=='查看此人的完整问卷' for expander in app.expander)
        assert any(heading.value=='匹配满意度' for heading in app.subheader)
        assert not any(b.label.startswith('查看 DEMO_') for b in app.button)
        assert not any('DEMO_HIDDEN' in str(x.value) for x in app.text)
        widget(app,'radio','main_page').set_value('换宿申请与局部调整').run();check(app)
        original=db.scheme(first)['payload'];people=db.dataset(did)['payload']['people'];ids=[p['id'] for p in people];rooms=original['candidate']['rooms']
        a='DEMO_003';b=next(s for s,r in zip(ids,rooms) if r!=rooms[ids.index(a)] and s not in ('DEMO_001','DEMO_002'))
        other=next(s for s,r in zip(ids,rooms) if r!=rooms[0])
        field(app,'selectbox','选择另一寝室的成员').set_value(other).run();check(app)
        button(app,'预览交换').click().run()
        assert any('不可修改' in message.value for message in app.error)
        assert button(app,'确认修改').disabled
        assert db.draft(first) is None
        field(app,'selectbox','选择第一位成员').set_value(a).run();check(app)
        field(app,'selectbox','选择另一寝室的成员').set_value(b).run();check(app)
        button(app,'预览交换').click().run();check(app)
        button(app,'确认修改').click().run();check(app)
        assert len(db.draft(first)['history'])==1
        assert db.scheme(first)['payload']['candidate']['rooms']==rooms
        button(app,'回滚以上全部变化').click().run();check(app)
        assert db.draft(first)['candidate']['rooms']==rooms
        button(app,'预览交换').click().run();check(app)
        button(app,'确认修改').click().run();check(app)
        field(app,'radio','快速申请').set_value('机器调整').run();check(app)
        button(app,'添加申请任务').click().run();check(app)
        field(app,'multiselect','申请1 · 申请人').set_value([a]).run();check(app)
        field(app,'multiselect','申请1 · 不可同住对象（可不选）').set_value([b]).run();check(app)
        field(app,'number_input','任务求解每阶段时限（秒）').set_value(2).run();check(app)
        button(app,'运行本批申请任务').click().run();check(app);drain(app)
        assert app.session_state['workspace']['machine_result']['result']['proposal']
        button(app,'确认本批任务调整').click().run();check(app)
        assert len(db.draft(first)['history'])==2
        field(app,'text_input','新方案名称').set_value('调整后方案').run()
        button(app,'保留此次修改作为新方案').click().run();check(app)
        assert len(db.schemes(did))==3;assert db.scheme(first)['payload']['candidate']['rooms']==rooms
        # 下一次实际开始运行时，旧临时批次立即清空，已保存内容不受影响。
        widget(app,'radio','main_page').set_value('分配设置').run();check(app)
        field(app,'radio','此问卷已有保存方案').set_value('重新生成').run();check(app)
        gate.clear()
        button(app,'进行两阶段分配').click().run();check(app)
        assert app.session_state['workspace']['temporary'][did]==[]
        assert len(db.schemes(did))==3
        gate.set();drain(app)
        assert len(app.session_state['workspace']['temporary'][did])==6
        assert not set(before)&{item['id'] for item in app.session_state['workspace']['temporary'][did]}
        reopened=AppTest.from_file(str(P/'app.py'),default_timeout=60).run();check(reopened)
        field(reopened,'radio','问卷来源').set_value('问卷档案库').run();check(reopened)
        button(reopened,'打开此问卷').click().run();check(reopened)
        assert reopened.session_state['workspace']['temporary']=={}
        button(reopened,'查看该问卷的方案档案').click().run();check(reopened)
        assert widget(reopened,'radio','main_page').value=='分配具体情况'
        # 删除父方案不会删除它派生的调整方案。
        field(reopened,'radio','方案目录').set_value('saved:'+first).run();check(reopened)
        button(reopened,'删除此方案').click().run();check(reopened)
        button(reopened,'确认删除方案').click().run();check(reopened)
        assert len(db.schemes(did))==2
        assert any(s['kind']=='adjusted' for s in db.schemes(did))
        assert len(calls)==2
        result={'passed':True,'ui_schema':5,'checks':['import','three_pages','must_live_together','async_stages','frozen_parameters','temporary_preserved_across_pages','temporary_replaced_only_on_new_run','save_stays_in_run_context','separate_run_and_saved_comparison','five_metric_overview_no_differences','single_chart_exclusive_metrics','named_save','candidate_saved_once_with_dialog','search_person','all_16_answers_inline','no_redundant_Q14_or_questionnaire','contact_redaction','hard_violation_disables_confirm','manual_preview_confirm','rollback_all','machine_adjustment','new_version_preserves_source','restart_recovers_saved_only','delete_saved_preserves_descendants'],'data':'temporary synthetic only'}
        (P/'求解/ui_validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print('V5 UI PASS',flush=True)



