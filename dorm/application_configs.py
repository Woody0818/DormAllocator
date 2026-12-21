"""整批申请配置：独立于分配结果，包含完整待办和来源快照，不启动求解。"""
import copy,hashlib,json
from .archive import now
from .task_editor import migrate_editor,sync_rules

def source_key(dataset,draft):
    return hashlib.sha256(json.dumps({'dataset_version':dataset['version'],'rooms':draft['candidate']['rooms'],'config':draft['config'],'history':draft.get('history',[])},sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def snapshot(dataset,draft,spec,seconds):
    if not 1<=int(seconds)<=600: raise ValueError('每阶段时限应为1至600秒')
    spec=copy.deepcopy(spec);migrate_editor(spec);sync_rules(spec)
    # 保存草案允许尚未填写完成；运行时仍严格校验所有条目。
    return dict(schema=1,spec=spec,seconds=int(seconds),dataset_version=dataset['version'],source_key=source_key(dataset,draft),source_draft=copy.deepcopy(draft),saved_at=now(),execution='NOT_RUN')

def restore(archive,record,dataset,draft,allow_restore=False):
    payload=record['payload'];base_id=record['base_id']
    if not base_id: raise ValueError('来源分配方案已删除，无法加载；配置记录仍保留')
    base=archive.scheme(base_id)
    if base['dataset_id']!=record['dataset_id']: raise ValueError('来源问卷不匹配')
    if source_key(dataset,draft)!=payload['source_key'] and not allow_restore: raise ValueError('来源草稿或资料版本已变化，请明确确认恢复保存时的来源草稿')
    if source_key(dataset,draft)!=payload['source_key']: archive.save_draft(base_id,payload['source_draft'])
    spec=copy.deepcopy(payload['spec']);migrate_editor(spec);sync_rules(spec)
    archive.save_task_spec(base_id,spec)
    return spec,int(payload['seconds'])

def feedback_five_tasks(dataset):
    """用户2026-11-29指定的五条申请；无额外志愿者或未经核实资料修正。"""
    from .tasks import choices
    cfg=dataset['base_config'];people=dataset['people'];known={p['id'] for p in people}
    required={'S0001','S0028','S0034','S0037','S0048','S0005','S0019','S0004'}
    if not required<=known: raise ValueError('目标问卷缺少指定成员，不能录入')
    quiet='我入睡后，宿舍内不能进行电话、语音或外放'
    perfume='不能在宿舍使用香薰、浓烈香水等有明显气味的物品'
    q14=choices(14,cfg,people)
    if quiet not in q14 or perfume not in q14: raise ValueError('问卷Q14选项不符，请核实')
    specs=[('S0001',['S0048'],{'3':choices(3,cfg)[:3],'6':choices(6,cfg)[:2]},'S0048入睡时间太晚且太不稳定，希望调整。'),('S0028',['S0005'],{'7':choices(7,cfg)[:2]},'不能接受23点后电话或语音。'),('S0034',['S0019'],{'14':[a for a in q14 if a!=perfume]},'按本次指定申请，不接受室友提出禁香薰、浓烈香水要求。'),('S0037',[],{'7':choices(7,cfg)[:2]},'希望23点后保持安静。'),('S0048',['S0004'],{'14':[a for a in q14 if a!=quiet]},'按本次指定申请，不接受室友提出入睡后禁电话、语音或外放要求。')]
    result=dict(tasks=[],revisions=[],pairs=[],groups=[],volunteers=[],restrict_rooms=True)
    for number,(sid,avoid,allowed,note) in enumerate(specs,1):
        result['tasks'].append(dict(id='feedback20261129_'+sid,number=number,applicant=sid,avoid=avoid,allowed=allowed,note=note))
    migrate_editor(result);sync_rules(result);return result
