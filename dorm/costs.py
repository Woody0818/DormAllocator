"""原文公式1–6及调整文档Q6、Q13；保留有方向的个人影响。"""
from itertools import combinations
import numpy as np
DIMS=('sleep','noise','clean')
def capacities(n):
    if not isinstance(n,int) or n<1: raise ValueError('至少需要1名有效参与者')
    return [4]*(n//4)+([n%4] if n%4 else [])
def incompatible(a,b):
    why=[]
    for x,y in ((a,b),(b,a)):
        if x['quiet'] and x['early'] and y['noise']>=3: why.append(x['id']+'：本人明确安静要求且23点前入睡，与'+y['id']+'的Q7 C/D/E互斥')
        if x['odor'] and y['clean']==1: why.append(x['id']+'：其他条件含臭，与'+y['id']+'的Q10 A互斥')
    return why
def alphas(a):
    v=[a['weights'][k]*a['priority'][d] for k,d in enumerate(DIMS)]
    return np.asarray(v,dtype=float)/sum(v)
def directed(a,b,lam=.1):
    alpha=alphas(a);out=0.
    for k,d in enumerate(DIMS):
        gap=max(0,abs(a[d]-b[d])-a['tolerances'][k])
        if d=='sleep': gap=min(1.,(gap+lam*b['stability'])/4)
        else: gap/=4
        out+=alpha[k]*gap
    return float(out)
def directed_fraction(a,b):
    """lambda=0.1和Q13系数均为有限小数，精确保留有理数。"""
    weights=[a['weights'][k]*round(a['priority'][d]*10) for k,d in enumerate(DIMS)]
    numerator=0
    for k,d in enumerate(DIMS):
        gap=max(0,abs(a[d]-b[d])-a['tolerances'][k])
        numerator+=weights[k]*(min(40,10*gap+b['stability']) if d=='sleep' else 10*gap)
    return numerator,40*sum(weights)
def integer_costs(people,rooms,cfg):
    out=[];scale=cfg['scale']
    for i,a in enumerate(people):
        mates=[j for j in range(len(people)) if i!=j and rooms[i]==rooms[j]]
        if not mates: out.append(0);continue
        pairs=[directed_fraction(a,people[j]) for j in mates]
        num=sum(t[0] for t in pairs)*scale;den=pairs[0][1]*len(mates)
        out.append((num+den-1)//den)
    return out
def matrices(people,cfg):
    n=len(people);cost=np.zeros((n,n));conflicts={}
    for i,j in combinations(range(n),2):
        cost[i,j]=directed(people[i],people[j],cfg['lambda']);cost[j,i]=directed(people[j],people[i],cfg['lambda'])
        why=incompatible(people[i],people[j])
        if why: conflicts[i,j]=why
    index={p['id']:i for i,p in enumerate(people)}
    if cfg.get('roommate_acceptance_rules'):
        from .tasks import answer_code,token14
        from .parsing import norm
        for rule in cfg['roommate_acceptance_rules']:
            sid=rule['applicant'];q=int(rule['question']);allowed=rule['allowed']
            if sid not in index or not allowed: raise ValueError('可接受答案规则含无效申请人或空选项')
            i=index[sid]
            accepted={norm(v) for v in allowed} if q==14 else {answer_code(q,v,cfg) for v in allowed}
            for j,p in enumerate(people):
                if i==j: continue
                ok=token14(p['raw']['14'],cfg)<=accepted if q==14 else answer_code(q,p['raw'][str(q)],cfg) in accepted
                if not ok: conflicts.setdefault(tuple(sorted((i,j))),[]).append(f'{sid}的任务{rule["task_id"]}：Q{q}接受范围不满足（{p["id"]}）')
    for rule in cfg.get('manual_incompatibilities',[]):
        a,b=rule['students']
        if a not in index or b not in index or a==b: raise ValueError('人工不可同住关系中的学生无效')
        pair=tuple(sorted((index[a],index[b])))
        conflicts.setdefault(pair,[]).append('人工核实：'+rule['reason'])
    return cost,conflicts
def evaluate(people,rooms,cfg):
    if rooms is None or len(rooms)!=len(people): raise ValueError('分配人数不一致')
    cost,conflicts=matrices(people,cfg);n=len(people);C=[];room_rows=[]
    for i in range(n):
        mates=[j for j in range(n) if j!=i and rooms[j]==rooms[i]]
        C.append(float(np.mean([cost[i,j] for j in mates])) if mates else 0.)
    S=100*(1-np.asarray(C));violations=[(i,j,why) for (i,j),why in conflicts.items() if rooms[i]==rooms[j]]
    for r in sorted(set(rooms)):
        ix=[i for i in range(n) if rooms[i]==r]
        room_rows.append({'寝室':r,'实际人数':len(ix),'成员':', '.join(people[i]['id'] for i in ix),'平均匹配度':float(np.mean(S[ix])),'最低个人匹配度':float(np.min(S[ix]))})
    denom=float(n*np.dot(S,S));jain=float(S.sum()**2/denom) if denom else None
    metrics={'平均满意度':float(S.mean()),'最低满意度':float(S.min()),'Jain指数':jain,'后10%平均满意度':float(np.mean(np.sort(S)[:max(1,int(np.ceil(n*.1)))])),'满意度标准差':float(S.std()),'硬约束违规数':len(violations)}
    return dict(C=C,S=S.tolist(),metrics=metrics,room_rows=room_rows,violations=violations)
def audit(people,rooms,cfg,caps=None,locks=None):
    errors=[]
    if len(rooms)!=len(people): return ['人数不一致']
    caps=caps or capacities(len(people))
    if set(rooms)!=set(range(1,len(caps)+1)): errors.append('寝室编号或非空寝室数错误')
    for r,c in enumerate(caps,1):
        if rooms.count(r)!=c: errors.append(f'寝室{r}人数不等于{c}')
    for r,c in cfg.get('locked_room_capacities',{}).items():
        if rooms.count(int(r))!=c: errors.append(f'整间锁定寝室{r}不允许新增或减少成员')
    from .grouping import normalize_groups
    idmap={p['id']:i for i,p in enumerate(people)}
    for group in normalize_groups(cfg.get('same_room_groups',[]),list(idmap)):
        if len({rooms[idmap[sid]] for sid in group})>1: errors.append('必须同住组未满足：'+','.join(group))
    for sid,r in (locks or {}).items():
        ix=next((i for i,p in enumerate(people) if p['id']==sid),None)
        if ix is None or rooms[ix]!=r: errors.append('锁定不满足：'+sid)
    for i,j,why in evaluate(people,rooms,cfg)['violations']: errors.extend(why)
    return errors
