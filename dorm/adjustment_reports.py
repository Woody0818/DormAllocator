"""每次确认换寝的不可变快照；旧方案只在来源可验证时恢复个人对比。"""
import copy,uuid
from .archive import now
from .costs import evaluate
from .presentation import room_labels

def final_roster(people,rooms,cfg):
    ev=evaluate(people,rooms,cfg);labels=room_labels(rooms)
    return [{'寝室号':labels[r['寝室']],'人数':r['实际人数'],'成员':r['成员'],'平均满意度':r['平均匹配度'],'最低满意度':r['最低个人匹配度']} for r in sorted(ev['room_rows'],key=lambda r:labels[r['寝室']])]

def make_report(dataset,cfg,before_rooms,after_rooms,spec=None,affected=None,seconds=None,phases=None,kind='tasks',reason=''):
    people=dataset['people'];before=evaluate(people,before_rooms,cfg);after=evaluate(people,after_rooms,cfg)
    moved=[p['id'] for i,p in enumerate(people) if before_rooms[i]!=after_rooms[i]]
    if affected is None:
        involved={r for i,p in enumerate(people) if p['id'] in moved for r in (before_rooms[i],after_rooms[i])}
        affected=[p['id'] for i,p in enumerate(people) if before_rooms[i] in involved or after_rooms[i] in involved]
    delta=[b-a for a,b in zip(before['S'],after['S'])]
    proposal=dict(rooms=list(after_rooms),before=before,evaluation=after,delta=delta,moved=moved,affected=list(affected),max_loss=max([0.]+[-d for d in delta]),local_floor=min([after['S'][i] for i,p in enumerate(people) if p['id'] in affected] or after['S']),hard_violations=0)
    return copy.deepcopy(dict(schema=1,id=uuid.uuid4().hex,created=now(),kind=kind,reason=reason,spec=spec or {},people=people,config=cfg,dataset_version=dataset.get('version'),before_rooms=list(before_rooms),proposal=proposal,seconds=seconds,phases=phases or [],final_roster=final_roster(people,after_rooms,cfg)))

def reports_for(archive,item,dataset,source_id=None):
    if item.get('adjustment_reports'): return copy.deepcopy(item['adjustment_reports'])
    history=item.get('history',[]);steps=[(i,h) for i,h in enumerate(history) if h.get('任务及人工核实')]
    if not steps: return []
    index,entry=steps[-1];spec=entry['任务及人工核实'];cfg=item['config'];people=dataset['people']
    # 保存了指标但未保存前后名单的旧记录：不得推测或伪造个人变化。
    fallback=dict(schema=0,id='legacy',created=entry.get('时间',''),kind='tasks',spec=copy.deepcopy(spec),people=copy.deepcopy(people),config=copy.deepcopy(cfg),proposal=None,stored_before=entry.get('调整前指标'),stored_after=entry.get('调整后指标'),final_roster=final_roster(people,item['candidate']['rooms'],cfg))
    parent=source_id or item.get('parent_id')
    if not parent and item.get('id'):
        try: parent=archive.scheme(item['id']).get('parent_id')
        except ValueError: pass
    if not parent: return [fallback]
    try: source=archive.scheme(parent)['payload']
    except ValueError: return [fallback]
    # 只恢复“来源方案之后仅发生一次任务调整”的明确情况。
    source_history=source.get('history',[])
    if index!=len(source_history) or history[:index]!=source_history or index!=len(history)-1: return [fallback]
    before_rooms=source['candidate']['rooms'];after_rooms=item['candidate']['rooms']
    if len(before_rooms)!=len(people): return [fallback]
    before=evaluate(people,before_rooms,cfg)['metrics'];after=evaluate(people,after_rooms,cfg)['metrics']
    def same(a,b):
        return bool(b) and all((a[k] is None and b.get(k) is None) or (a[k] is not None and b.get(k) is not None and abs(a[k]-b[k])<1e-6) for k in ('平均满意度','最低满意度','Jain指数'))
    if not same(before,entry.get('调整前指标')) or not same(after,entry.get('调整后指标')): return [fallback]
    from .participation import resolve_participation
    apps=[t['applicant'] for t in spec.get('tasks',[])]
    pool=set(resolve_participation(people,before_rooms,apps,spec)['participants'])
    involved={r for i,p in enumerate(people) if p['id'] in pool or before_rooms[i]!=after_rooms[i] for r in (before_rooms[i],after_rooms[i])}
    affected=[p['id'] for i,p in enumerate(people) if before_rooms[i] in involved or after_rooms[i] in involved]
    report=make_report(dataset,cfg,before_rooms,after_rooms,spec,affected,phases=entry.get('阶段',[]));report['created']=entry.get('时间','');report['recovered']=True
    return [report]
