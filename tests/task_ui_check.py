"""仅使用合成问卷验证新任务、核实、保护和另存流程。"""
import os,sys,tempfile,time,copy,json
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P));os.chdir(P)
from streamlit.testing.v1 import AppTest
from dorm.archive import Archive
from dorm.questionnaire import build_dataset
from dorm.parsing import config
from dorm.tasks import choices
from dorm.costs import evaluate
from tests.test_system import frame

def field(app,kind,label): return next(x for x in getattr(app,kind) if x.label==label)
def click(app,label): field(app,'button',label).click().run();check(app)
def check(app):
    assert not app.exception,[x.message for x in app.exception]
    assert not app.error,[x.value for x in app.error]
def setfield(app,kind,label,value): field(app,kind,label).set_value(value).run();check(app)

with tempfile.TemporaryDirectory() as tmp:
    db=Archive(Path(tmp)/'a.sqlite3');cfg=config();df=frame(8)
    for q in range(3,13): df[cfg['headers'][str(q)]]=choices(q,cfg)[0 if q==6 else 2 if q in (3,7,10) else 0]
    dataset,errors=build_dataset(df,cfg);assert errors.empty;ids=[p['id'] for p in dataset['people']];rooms=[1]*4+[2]*4
    did=db.add_dataset('任务检查',dataset)
    candidate=dict(label='原始方案',rooms=rooms,capacities=[4,4],evaluation=evaluate(dataset['people'],rooms,cfg),status='OPTIMAL')
    payload=dict(candidate=candidate,config=cfg,settings={},history=[],dataset_version=dataset['version'],kind='initial')
    sid=db.save_scheme(did,'基准',payload)
    with patch.dict(os.environ,DORM_ARCHIVE_PATH=str(db.path)):
        app=AppTest.from_file(str(P/'app.py'),default_timeout=60).run();check(app)
        setfield(app,'radio','主目录','换宿申请与局部调整');setfield(app,'radio','快速申请','机器调整')
        assert not any(x.label in ('申请人至少改善','最大个人损失','局部最低满意度') for x in app.number_input)
        click(app,'添加申请任务')
        assert db.task_spec(sid)['tasks'][0]['applicant']==''
        setfield(app,'multiselect','申请1 · 申请人',[ids[0]])
        setfield(app,'multiselect','申请1 · 不可同住对象（可不选）',[ids[1]])
        click(app,'添加问题')
        setfield(app,'selectbox','申请1 · 问题1',6)
        assert len(field(app,'multiselect','申请1 · 接受的答案 · Q6').value)==4
        setfield(app,'multiselect','申请1 · 接受的答案 · Q6',choices(6,cfg)[:2])
        assert len(db.task_spec(sid)['tasks'])==1
        # 通过寝室选择志愿者，申请人不需要再次勾选。
        pickerkey=field(app,'multiselect','额外同意参与调整的志愿者').key.removesuffix('_ids')
        next(x for x in app.radio if x.key==pickerkey+'_mode').set_value('按寝室').run();check(app)
        next(x for x in app.button if x.key==pickerkey+'_open_2').click().run();check(app)
        next(x for x in app.checkbox if x.key==pickerkey+'_member_'+ids[4]).check().run();check(app)
        assert app.session_state[pickerkey]==[ids[4]]
        assert db.participation_scope(did) is None
        assert db.application_configs(did)==[] # 未保存配置也能求解。
        # 新增一份有独立证明人的资料核实，未通过不生效。
        for label,value in [('资料核实申请人（选1人）',ids[0]),('被反映成员（选1人）',ids[2]),('证明人（选1人）',ids[3])]: setfield(app,'multiselect',label,[value])
        setfield(app,'selectbox','核实题目',6);setfield(app,'selectbox','核实后的答案',choices(6,cfg)[1]);setfield(app,'text_area','核实依据','合成数据核实记录')
        click(app,'提交资料核实申请');assert not db.task_spec(sid)['revisions'][0]['approved']
        assert field(app,'button','管理者核实通过').disabled
        click(app,'记录证明人已确认');click(app,'管理者核实通过')
        click(app,'添加不可同住成员')
        setfield(app,'multiselect','不可同住保护1 · 成员',[ids[0]])
        setfield(app,'multiselect','不可同住保护1 · 不可同住对象',[ids[1]])
        click(app,'添加同住人员')
        setfield(app,'multiselect','绑定同住1 · 成员（2至4人）',[ids[2],ids[3]])
        # 跨页面保留、重启后任务档案仍在。
        setfield(app,'radio','主目录','分配设置');setfield(app,'radio','主目录','换宿申请与局部调整')
        assert len(db.task_spec(sid)['tasks'])==1
        setfield(app,'number_input','任务求解每阶段时限（秒）',2);click(app,'运行本批申请任务')
        deadline=time.monotonic()+60
        while app.session_state['allocation_job_v4'] is not None and time.monotonic()<deadline: time.sleep(.05);app.run();check(app)
        assert app.session_state['allocation_job_v4'] is None
        result=app.session_state['workspace']['machine_result']['result'];assert result['proposal']
        assert result['proposal']['rooms'][0]!=result['proposal']['rooms'][1]
        assert result['proposal']['rooms'][2]==result['proposal']['rooms'][3]
        assert result['dataset']['people'][2]['stability']==1
        summary=next(x.value for x in app.dataframe if '指标' in x.value.columns)
        assert 'Jain指数' in summary['指标'].tolist()
        click(app,'确认本批任务调整');assert db.draft(sid)['dataset_snapshot']['people'][2]['stability']==1
        assert db.dataset(did)['payload']['people'][2]['stability']==0
        setfield(app,'text_input','新方案名称','任务调整版');click(app,'保留此次修改作为新方案')
        saved=db.schemes(did)[-1]['id'];assert saved!=sid
        saved_payload=db.scheme(saved)['payload']
        assert len(saved_payload['adjustment_reports'])==1
        report=saved_payload['adjustment_reports'][0]
        assert len(report['final_roster'])==2
        assert report['spec']['tasks'][0]['applicant']==ids[0]
        assert db.scheme(saved)['payload']['dataset_snapshot']['people'][2]['stability']==1
        assert db.scheme(sid)['payload']==payload
        setfield(app,'radio','主目录','分配设置');setfield(app,'radio','问卷来源','问卷档案库');click(app,'打开此问卷');click(app,'查看该问卷的方案档案')
        setfield(app,'radio','方案目录','saved:'+saved)
        labels=[x.label for x in app.expander]
        for label in ('查看换寝申请配置','个人资料核实修正','新建申请任务','参与范围与保护池'): assert label in labels,labels
        assert any(label.startswith('申请1 · ') for label in labels)
        assert '查看设置和人工决策' in labels
        assert labels.index('查看设置和人工决策')<labels.index('查看换寝申请配置')
        assert not any(x.label in ('添加申请任务','添加问题','删除问题','删除申请','运行本批申请任务','记录证明人已确认') for x in app.button)
        assert any('寝室号' in x.value.columns and '成员' in x.value.columns for x in app.dataframe)
        assert any('调整前满意度' in x.value.columns for x in app.dataframe)
        assert any('指标' in x.value.columns and 'Jain指数' in x.value['指标'].tolist() for x in app.dataframe)
        setfield(app,'text_input','搜索成员编号',ids[2]);click(app,'定位此人')
        answers=next(x.value for x in app.dataframe if '题目' in x.value.columns and '作答' in x.value.columns)
        assert answers.iloc[5]['作答']==choices(6,cfg)[1]
        restarted=AppTest.from_file(str(P/'app.py'),default_timeout=60).run();check(restarted)
        setfield(restarted,'radio','问卷来源','问卷档案库');click(restarted,'打开此问卷');click(restarted,'查看该问卷的方案档案')
        setfield(restarted,'radio','方案目录','saved:'+saved)
        assert '查看换寝申请配置' in [x.label for x in restarted.expander]
        assert db.scheme(saved)['payload']==saved_payload
        assert len(db.schemes(did))==2
        print('TASK UI PASS: tasks, room selection, approval, scope, solve, Jain, confirm, versioned save and archived display')
