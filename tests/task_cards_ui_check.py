"""逐条申请与单弹出选人、临时范围和问卷级保留的交互回归。"""
import os,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P));os.chdir(P)
from streamlit.testing.v1 import AppTest
from dorm.archive import Archive
from dorm.parsing import config
from dorm.questionnaire import build_dataset
from dorm.costs import evaluate
from tests.test_system import frame

def field(app,kind,label): return next(x for x in getattr(app,kind) if x.label==label)
def check(app):
    assert not app.exception,[x.message for x in app.exception]
    assert not app.error,[x.value for x in app.error]
def setfield(app,kind,label,value): field(app,kind,label).set_value(value).run();check(app)
def click(app,label): field(app,'button',label).click().run();check(app)

with tempfile.TemporaryDirectory() as tmp:
    db=Archive(Path(tmp)/'a.sqlite3');cfg=config();data,errors=build_dataset(frame(8),cfg);assert errors.empty
    ids=[p['id'] for p in data['people']];rooms=[1]*4+[2]*4;did=db.add_dataset('卡片测试',data)
    payload=dict(candidate=dict(label='原始',rooms=rooms,capacities=[4,4],evaluation=evaluate(data['people'],rooms,cfg)),config=cfg,settings={},history=[])
    sid=db.save_scheme(did,'方案1',payload);second=db.save_scheme(did,'方案2',payload)
    with patch.dict(os.environ,DORM_ARCHIVE_PATH=str(db.path)):
        app=AppTest.from_file(str(P/'app.py'),default_timeout=60).run();check(app)
        setfield(app,'radio','主目录','换宿申请与局部调整');setfield(app,'radio','快速申请','机器调整')
        click(app,'添加申请任务');assert len(db.task_spec(sid)['tasks'])==1
        setfield(app,'multiselect','申请1 · 申请人',[ids[0]])
        picker=field(app,'multiselect','申请1 · 申请人').key.removesuffix('_ids')
        next(x for x in app.radio if x.key==picker+'_mode').set_value('按寝室').run();check(app)
        next(x for x in app.button if x.key==picker+'_open_1').click().run();check(app)
        next(x for x in app.checkbox if x.key==picker+'_member_'+ids[1]).check().run();check(app)
        assert db.task_spec(sid)['tasks'][0]['applicant']==ids[1]
        assert app.session_state[picker]==[ids[1]]
        next(x for x in app.radio if x.key==picker+'_mode').set_value('按编号').run();check(app)
        assert field(app,'multiselect','申请1 · 申请人').value==[ids[1]]
        for index,q in enumerate((3,6,7,10,14),1):
            click(app,'添加问题');setfield(app,'selectbox',f'申请1 · 问题{index}',q)
        assert field(app,'button','添加问题').disabled
        assert len(db.task_spec(sid)['tasks'][0]['allowed'])==5
        field(app,'button','删除问题').click().run();check(app)
        assert '3' not in db.task_spec(sid)['tasks'][0]['allowed']
        # 删除其余问题，保留只有申请人的合法申请。
        for _ in range(4): field(app,'button','删除问题').click().run();check(app)
        assert db.task_spec(sid)['tasks'][0]['allowed']=={}
        click(app,'添加申请任务');setfield(app,'multiselect','申请2 · 申请人',[ids[4]])
        assert len(db.task_spec(sid)['tasks'])==2
        click(app,'添加申请任务')
        last=db.task_spec(sid)['tasks'][-1]['id']
        next(x for x in app.button if x.key.endswith('card_'+last+'_delete')).click().run();check(app)
        click(app,'添加申请任务');assert db.task_spec(sid)['tasks'][-1]['number']==4
        last=db.task_spec(sid)['tasks'][-1]['id']
        next(x for x in app.button if x.key.endswith('card_'+last+'_delete')).click().run();check(app)
        click(app,'添加不可同住成员');setfield(app,'multiselect','不可同住保护1 · 成员',[ids[0]])
        setfield(app,'multiselect','不可同住保护1 · 不可同住对象',[ids[4],ids[5]])
        assert len(db.task_spec(sid)['pairs'])==2
        click(app,'添加不可同住成员');assert len(db.task_spec(sid)['pair_cards'])==2
        for _ in range(2): click(app,'删除保护关系')
        click(app,'添加同住人员');setfield(app,'multiselect','绑定同住1 · 成员（2至4人）',[ids[0],ids[1]])
        click(app,'删除绑定组');assert db.task_spec(sid)['groups']==[]
        setfield(app,'multiselect','额外同意参与调整的志愿者',[ids[7]])
        assert db.participation_scope(did) is None
        setfield(app,'number_input','任务求解每阶段时限（秒）',2);click(app,'运行本批申请任务')
        deadline=time.monotonic()+60
        while app.session_state['allocation_job_v4'] is not None and time.monotonic()<deadline: time.sleep(.05);app.run();check(app)
        result=app.session_state['workspace']['machine_result']['result'];assert result['proposal']
        assert result['spec']['volunteers']==[ids[7]] # 未保存也必须生效。
        click(app,'保存本批申请配置')
        field(app,'text_input','申请配置名称').set_value('完整测试配置')
        click(app,'确认保存申请配置');app.run();check(app)
        assert db.application_configs(did)[0]['name']=='完整测试配置'
        restarted=AppTest.from_file(str(P/'app.py'),default_timeout=60).run();check(restarted)
        setfield(restarted,'radio','主目录','换宿申请与局部调整');setfield(restarted,'radio','快速申请','机器调整')
        click(restarted,'加载申请配置')
        assert field(restarted,'multiselect','额外同意参与调整的志愿者').value==[ids[7]]
        field(restarted,'selectbox','选择要调整的已保存方案').set_value(next(s for s in db.schemes(did) if s['id']==second)).run();check(restarted)
        click(restarted,'加载申请配置')
        assert field(restarted,'multiselect','额外同意参与调整的志愿者').value==[ids[7]]
        click(restarted,'删除申请配置');click(restarted,'确认删除申请配置');assert db.application_configs(did)==[]
        print('TASK CARDS UI PASS: numbered drafts, optional fields, five questions, room picker, multiple protection cards, live scope and saved questionnaire defaults')
