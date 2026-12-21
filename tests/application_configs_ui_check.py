"""完整配置加载流程；明确禁止启动任何求解。只使用合成51人问卷。"""
import os,sys,tempfile,copy
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P));os.chdir(P)
from streamlit.testing.v1 import AppTest
from dorm.archive import Archive
from dorm.application_configs import snapshot,feedback_five_tasks
from dorm.tasks import choices
from dorm.costs import evaluate,capacities
from dorm.parsing import config
from dorm.questionnaire import build_dataset
from tests.test_system import frame

def field(app,kind,label): return next(x for x in getattr(app,kind) if x.label==label)
def check(app):
    assert not app.exception,[x.message for x in app.exception]
    assert not app.error,[x.value for x in app.error]
def click(app,label): field(app,'button',label).click().run();check(app)
def setfield(app,kind,label,value): field(app,kind,label).set_value(value).run();check(app)

with tempfile.TemporaryDirectory() as tmp:
    db=Archive(Path(tmp)/'a.sqlite3');cfg=config();df=frame(51);df['匿名ID']=[f'S{i:04d}' for i in range(1,52)]
    dataset,errors=build_dataset(df,cfg);assert errors.empty;rooms=[r+1 for r,c in enumerate(capacities(51)) for _ in range(c)]
    did=db.add_dataset('合成51人',dataset)
    draft=dict(candidate=dict(label='ε=0.06',rooms=rooms,capacities=capacities(51),evaluation=evaluate(dataset['people'],rooms,cfg)),config=cfg,settings={},history=[])
    sid=db.save_scheme(did,'ε=0.06',draft)
    cid=db.save_application_config(did,sid,'五人反馈申请',snapshot(dataset,draft,feedback_five_tasks(dataset),15))
    with patch.dict(os.environ,DORM_ARCHIVE_PATH=str(db.path)),patch('dorm.runtime.AllocationJob.start',side_effect=AssertionError('不允许启动求解')):
        app=AppTest.from_file(str(P/'app.py'),default_timeout=60).run();check(app)
        setfield(app,'radio','主目录','换宿申请与局部调整');setfield(app,'radio','快速申请','机器调整');click(app,'加载申请配置')
        assert len(db.task_spec(sid)['tasks'])==5
        assert field(app,'multiselect','申请1 · 接受的答案 · Q3').value==choices(3,cfg)[:3]
        assert field(app,'multiselect','申请2 · 接受的答案 · Q7').value==choices(7,cfg)[:2]
        assert field(app,'multiselect','申请4 · 不可同住对象（可不选）').value==[]
        for label,s in [('资料核实申请人（选1人）','S0001'),('被反映成员（选1人）','S0002'),('证明人（选1人）','S0003')]: setfield(app,'multiselect',label,[s])
        setfield(app,'selectbox','核实题目',6);setfield(app,'text_area','核实依据','合成核实依据');click(app,'提交资料核实申请');click(app,'记录证明人已确认')
        setfield(app,'text_area','核实依据','尚未提交的编辑内容也保存')
        setfield(app,'multiselect','额外同意参与调整的志愿者',['S0002'])
        setfield(app,'radio','参与范围（三选一）','rooms')
        click(app,'添加不可同住成员');setfield(app,'multiselect','不可同住保护1 · 成员',['S0001']);setfield(app,'multiselect','不可同住保护1 · 不可同住对象',['S0005'])
        click(app,'添加同住人员');setfield(app,'multiselect','绑定同住1 · 成员（2至4人）',['S0010','S0011'])
        setfield(app,'number_input','任务求解每阶段时限（秒）',23)
        click(app,'保存本批申请配置');field(app,'text_input','申请配置名称').set_value('完整批次');click(app,'确认保存申请配置');app.run();check(app)
        record=db.application_config(db.application_configs(did)[0]['id']);spec=record['payload']['spec']
        assert len(spec['tasks'])==5 and spec['pairs']==[['S0001','S0005']] and spec['groups']==[['S0010','S0011']]
        assert spec['revisions'][0]['witness_confirmed'] and not spec['revisions'][0]['approved']
        assert spec['revision_editor']['evidence']=='尚未提交的编辑内容也保存'
        assert spec['scope_mode']=='rooms'
        click(app,'删除申请');click(app,'撤销此修正');click(app,'删除保护关系');click(app,'删除绑定组')
        click(app,'加载申请配置')
        assert len(db.task_spec(sid)['tasks'])==5
        assert field(app,'multiselect','不可同住保护1 · 不可同住对象').value==['S0005']
        assert field(app,'number_input','任务求解每阶段时限（秒）').value==23
        assert field(app,'radio','参与范围（三选一）').value=='rooms'
        assert field(app,'text_area','核实依据').value=='尚未提交的编辑内容也保存'
        # 来源已变化，必须明确选择恢复，不能静默覆盖。
        changed=copy.deepcopy(draft);changed['history']=[{'操作':'合成来源变化'}];db.save_draft(sid,changed);app.run();check(app)
        assert field(app,'button','加载申请配置').disabled
        setfield(app,'checkbox','同时恢复配置保存时的来源草稿',True);click(app,'加载申请配置')
        assert db.draft(sid)==draft and db.scheme(sid)['payload']==draft
        assert 'allocation_job_v4' not in app.session_state or app.session_state['allocation_job_v4'] is None
        assert len(db.schemes(did))==1
        print('FULL CONFIG UI PASS: five requests, whole-batch save/load, proof editor, protections, scope, seconds, source mismatch guard; solver never started')
