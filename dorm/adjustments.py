"""换宿模拟、Pareto筛选、志愿池与局部CP-SAT依次优化。"""
from itertools import permutations
import math,time
import numpy as np
from ortools.sat.python import cp_model
from .costs import capacities,evaluate,audit,matrices,integer_costs
from .solver import Model,result
def preview(people,rooms,new,cfg,applicants,consenting=(),locks=None):
    ids={p['id']:i for i,p in enumerate(people)}
    if len(rooms)!=len(new): raise ValueError('分配人数不一致')
    expected=capacities(len(people));labels=sorted(set(rooms))
    occupancy=[new.count(r) for r in labels]
    if sorted(occupancy)!=sorted(expected): return None
    # 允许余数寝室的位置变化，但任何时候都只有至多一间不足四人。
    errors=audit(people,new,cfg,occupancy,locks)
    if errors: return None
    before=evaluate(people,rooms,cfg);after=evaluate(people,new,cfg)
    moved=[i for i in range(len(people)) if rooms[i]!=new[i]]
    affected_rooms={r for i in moved for r in (rooms[i],new[i])}
    affected=[i for i,r in enumerate(rooms) if r in affected_rooms]
    if not affected: return None
    delta=np.asarray(after['S'])-np.asarray(before['S'])
    app=[ids[a] for a in applicants];others=[i for i in affected if i not in app]
    pending=[people[i]['id'] for i in moved if people[i]['id'] not in set(consenting)|set(applicants)]
    return dict(rooms=list(new),evaluation=after,moved=[people[i]['id'] for i in moved],affected=[people[i]['id'] for i in affected],pending=pending,delta=delta.tolist(),applicant_gain=float(min(delta[app])) if app else 0.,improved_applicants=sum(delta[i]>=5-1e-8 for i in app),local_mean_change=float(np.mean(delta[affected])),max_loss=float(max(0.,-min(delta[affected]))),others_max_loss=float(max(0.,-min(delta[others]))) if others else 0.,local_floor=float(min(after['S'][i] for i in affected)),harmed=sum(delta[i]<-2-1e-8 for i in affected),hard_violations=0,global_mean_change=after['metrics']['平均满意度']-before['metrics']['平均满意度'],status='待沟通' if pending else '已获搬动人员同意，可预览确认')
def dominated_filter(items):
    def vec(x): return (x['applicant_gain'],-x['max_loss'],x['local_mean_change'])
    result=[]
    for i,item in enumerate(items):
        a=vec(item)
        if any(all(v>=u-1e-9 for u,v in zip(a,vec(other))) and any(v>u+1e-9 for u,v in zip(a,vec(other))) for j,other in enumerate(items) if i!=j): continue
        result.append(item)
    return result
def groups(items):
    return {'申请人改善优先':sorted(items,key=lambda a:(-a['applicant_gain'],a['max_loss'])),
            '最小扰动优先':sorted(items,key=lambda a:(a['max_loss'],a['harmed'],len(a['moved']))),
            '公平底线优先':sorted(items,key=lambda a:(-a['local_floor'],-a['evaluation']['metrics']['后10%平均满意度'])),
            '整体改善优先':sorted(items,key=lambda a:-a['global_mean_change'])}
def recommend(people,rooms,cfg,applicant,pool,consenting=(),locks=None,min_gain=5,max_loss=5,min_floor=60,cycle_length=2,max_trials=10000,deadline_seconds=15):
    ids={p['id']:i for i,p in enumerate(people)};i=ids[applicant]
    candidates=[ids[s] for s in dict.fromkeys(pool) if s!=applicant and s in ids]
    found=[];feasible=[];seen=set();checked=0;truncated=False;deadline=time.monotonic()+deadline_seconds
    for length in range(2,cycle_length+1):
        for tail in permutations(candidates,length-1):
            if checked>=max_trials or time.monotonic()>deadline: truncated=True;break
            seq=(i,)+tail
            if len({rooms[j] for j in seq})!=length: continue
            new=list(rooms)
            for a,b in zip(seq,seq[1:]+seq[:1]): new[a]=rooms[b]
            key=tuple(new)
            if key in seen: continue
            seen.add(key);checked+=1
            item=preview(people,rooms,new,cfg,[applicant],consenting,locks)
            if item:
                item.update(kind=f'{length}人交换循环',target_room=new[i],counterpart=','.join(people[j]['id'] for j in tail),counterpart_change=min(item['delta'][j] for j in tail))
                feasible.append(item)
        if truncated: break
    # 尝试现有不足四人寝室的空床；若会造成两个不足四人寝室，preview会拒绝。
    for r in sorted(set(rooms)):
        if rooms.count(r)>=4 or r==rooms[i]: continue
        new=list(rooms);new[i]=r;checked+=1
        item=preview(people,rooms,new,cfg,[applicant],consenting,locks)
        if item: item.update(kind='空床迁入',target_room=r,counterpart='空床',counterpart_change=None);feasible.append(item)
    for item in feasible:
        if item['applicant_gain']>=min_gain-1e-8 and item['max_loss']<=max_loss+1e-8 and item['local_floor']>=min_floor-1e-8: found.append(item)
    pareto=dominated_filter(found)
    return dict(feasible=feasible,eligible=found,pareto=pareto,groups=groups(pareto),checked=checked,truncated=truncated)
def stability_count(people,rooms,cfg,pool,min_gain=5,max_loss=5,cycle_length=2,max_trials=10000):
    """在明确志愿池和最大循环长度内计数；截断时仅为已发现数量下界。"""
    ids={p['id']:i for i,p in enumerate(people)};indices=[ids[s] for s in dict.fromkeys(pool) if s in ids]
    seen=set();count=0;trials=0;deadline=time.monotonic()+15;truncated=False
    for length in range(2,cycle_length+1):
        for seq in permutations(indices,length):
            if seq[0]!=min(seq) or len({rooms[i] for i in seq})<length: continue
            if trials>=max_trials or time.monotonic()>deadline: truncated=True;break
            new=list(rooms)
            for a,b in zip(seq,seq[1:]+seq[:1]): new[a]=rooms[b]
            key=tuple(new)
            if key in seen: continue
            seen.add(key);trials+=1
            item=preview(people,rooms,new,cfg,[people[i]['id'] for i in seq],pool)
            if item and all(item['delta'][i]>=min_gain-1e-8 for i in seq) and item['max_loss']<=max_loss+1e-8: count+=1
        if truncated: break
    return dict(count=count,checked=trials,truncated=truncated,cycle_length=cycle_length,pool_size=len(indices))
def local_reallocate(people,rooms,cfg,applicants,volunteers,locks=None,seconds=10,min_gain=5,max_loss=5,min_floor=60,top_k=5,progress=None):
    if not applicants: raise ValueError('请至少选择一名申请人')
    if progress: progress(dict(stage='准备局部调整模型',state='building',index=1,total=6,completed=0))
    if not 1<=top_k<=5: raise ValueError('每人最多开放前5个目标寝室')
    n=len(people);ids={p['id']:i for i,p in enumerate(people)};pool=set(applicants)|set(volunteers)
    if not pool<=set(ids): raise ValueError('候选池含未知学生')
    base=evaluate(people,rooms,cfg);cost,conflicts=matrices(people,cfg);targets={};open_rooms=set()
    for sid in applicants:
        i=ids[sid];scores=[]
        for r in sorted(set(rooms)):
            if r==rooms[i]: continue
            mates=[j for j in range(n) if rooms[j]==r and j!=i]
            scores.append((float(np.mean([cost[i,j] for j in mates])),r))
        targets[sid]=[r for _,r in sorted(scores)[:top_k]]
        open_rooms.update(targets[sid]);open_rooms.add(rooms[i])
    movable={s for s in pool if rooms[ids[s]] in open_rooms}
    fixed=dict(locks or {})
    for p,r in zip(people,rooms):
        if p['id'] not in movable:
            if p['id'] in fixed and fixed[p['id']]!=r: raise ValueError('已有锁定与当前局部范围冲突')
            fixed[p['id']]=r
    allowed={s:sorted(open_rooms) for s in movable}
    caps=[rooms.count(r) for r in range(1,max(rooms)+1)]
    model=Model(people,cfg,locks=fixed,allowed=allowed,caps=caps,hint=rooms);m=model.m;scale=model.scale
    # 计算同一整数近似下的旧C，避免阈值比较混用精度。
    old=integer_costs(people,rooms,cfg)
    improvement=[]
    for sid in applicants:
        i=ids[sid];b=m.new_bool_var('improved_'+sid);cut=old[i]-math.ceil(min_gain*scale/100)
        m.add(model.C[i]<=cut).only_enforce_if(b);m.add(model.C[i]>=cut+1).only_enforce_if(b.Not());improvement.append(b)
    worst=m.new_int_var(0,scale+4,'app_worst');m.add_max_equality(worst,[model.C[ids[s]] for s in applicants])
    others=[i for i,p in enumerate(people) if p['id'] not in applicants]
    loss=m.new_int_var(0,scale+4,'others_loss');m.add_max_equality(loss,[0]+[model.C[i]-old[i] for i in others])
    m.add(loss<=math.floor(max_loss*scale/100))
    harmed=[];moved=[];active=[]
    for i,p in enumerate(people):
        b=m.new_bool_var(f'moved_{i}');m.add(model.room[i]!=rooms[i]).only_enforce_if(b);m.add(model.room[i]==rooms[i]).only_enforce_if(b.Not());moved.append(b)
        h=m.new_bool_var(f'harmed_{i}');m.add(model.C[i]-old[i]>=math.floor(.02*scale)+1).only_enforce_if(h);m.add(model.C[i]-old[i]<=math.floor(.02*scale)).only_enforce_if(h.Not());harmed.append(h)
        if rooms[i] in open_rooms: active.append(model.C[i])
    for r in open_rooms:
        touched=m.new_bool_var(f'touched_{r}')
        m.add_max_equality(touched,[moved[i] if rooms[i]==r else model.x[i][r-1] for i in range(n)])
        for i in range(n):
            if rooms[i]==r: m.add(model.C[i]<=math.floor((1-min_floor/100)*scale)).only_enforce_if(touched)
    phases=[('改善申请人数',sum(improvement),True),('申请人最差不匹配',worst,False),('其他学生最大损失',loss,False),('明显受损人数',sum(harmed),False),('搬动人数',sum(moved),False),('全体不匹配度',model.total,False)]
    records=[];last=None;certified=True
    for index,(label,expr,maximize) in enumerate(phases,1):
        if progress: progress(dict(stage=label,state='solving',index=index,total=6,completed=index-1))
        m.maximize(expr) if maximize else m.minimize(expr)
        s,st,new=model.run(seconds)
        records.append({'阶段':label,'状态':s.status_name(st),'目标值':s.objective_value if new else None,'下界或上界':s.best_objective_bound if new else None})
        if progress: progress(dict(stage=label,state='stage_complete',index=index,total=6,completed=index))
        if new is None: break
        certified=certified and st==cp_model.OPTIMAL
        last=result(people,cfg,model,s,st,new,'批量局部重分配',fixed)
        m.add(expr==round(s.objective_value))
    item=preview(people,rooms,last['rooms'],cfg,applicants,pool,locks) if last else None
    return dict(proposal=item,phases=records,certified=certified and len(records)==len(phases),targets=targets,movable=sorted(movable),open_rooms=sorted(open_rooms),status='NO_CHANGE_OR_NO_SOLUTION' if item is None else 'PROPOSAL')
