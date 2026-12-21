"""CP-SAT两阶段公平优化，时限内未证最优时明确标记参考底线。"""
import math,time
from ortools.sat.python import cp_model
from .costs import capacities,matrices,evaluate,audit,directed_fraction
class Model:
    def __init__(self,people,cfg,locks=None,allowed=None,caps=None,hint=None):
        self.people=people;self.cfg=cfg;self.caps=caps or capacities(len(people));n=len(people);R=len(self.caps)
        if sum(self.caps)!=n or any(not 1<=c<=4 for c in self.caps): raise ValueError('容量总和或范围错误')
        self.m=cp_model.CpModel();m=self.m;scale=int(cfg.get('scale',100000));self.scale=scale
        if hint is None and not locks and not allowed:
            hint=[r+1 for r,c in enumerate(self.caps) for _ in range(c)]
        self.x=[[m.new_bool_var(f'x_{i}_{r}') for r in range(R)] for i in range(n)]
        self.room=[m.new_int_var(1,R,f'room_{i}') for i in range(n)]
        idmap={p['id']:i for i,p in enumerate(people)}
        from .grouping import normalize_groups
        self.same_room_groups=normalize_groups(cfg.get('same_room_groups',[]),list(idmap))
        for i in range(n):
            m.add_exactly_one(self.x[i]);m.add(self.room[i]==sum((r+1)*self.x[i][r] for r in range(R)))
            if hint:
                m.add_hint(self.room[i],hint[i])
                for r in range(R): m.add_hint(self.x[i][r],int(hint[i]==r+1))
        for r,c in enumerate(self.caps): m.add(sum(row[r] for row in self.x)==c)
        for group in self.same_room_groups:
            for sid in group[1:]: m.add(self.room[idmap[sid]]==self.room[idmap[group[0]]])
        for sid,r in (locks or {}).items():
            if sid not in idmap or not 1<=int(r)<=R: raise ValueError('锁定包含未知学生或寝室：'+sid)
            m.add(self.x[idmap[sid]][int(r)-1]==1)
        for sid,rs in (allowed or {}).items():
            if sid not in idmap or not rs: raise ValueError('局部候选寝室为空或学生未知')
            for r in range(R):
                if r+1 not in rs: m.add(self.x[idmap[sid]][r]==0)
        # 相同容量的空闲寝室按成员序号和排序；有锁定/局部限制时禁用该对称性约束。
        if not locks and not allowed:
            for r in range(R-1):
                if self.caps[r]==self.caps[r+1]: m.add(sum(i*self.x[i][r] for i in range(n))<=sum(i*self.x[i][r+1] for i in range(n)))
        cost,self.conflicts=matrices(people,cfg);terms=[[] for _ in people]
        for i in range(n):
            for j in range(i+1,n):
                if (i,j) in self.conflicts:
                    for r in range(R): m.add(self.x[i][r]+self.x[j][r]<=1)
                    continue
                fi=directed_fraction(people[i],people[j])[0]
                fj=directed_fraction(people[j],people[i])[0]
                for r,c in enumerate(self.caps):
                    if c==1: continue
                    ci=fi*(6//(c-1));cj=fj*(6//(c-1))
                    if not ci and not cj: continue
                    y=m.new_bool_var(f'y_{i}_{j}_{r}')
                    if hint: m.add_hint(y,int(hint[i]==r+1 and hint[j]==r+1))
                    m.add(y<=self.x[i][r]);m.add(y<=self.x[j][r]);m.add(y>=self.x[i][r]+self.x[j][r]-1)
                    if ci: terms[i].append(ci*y)
                    if cj: terms[j].append(cj*y)
        self.C=[m.new_int_var(0,scale+4,f'C_{i}') for i in range(n)]
        hints=[]
        for i,(v,t) in enumerate(zip(self.C,terms)):
            denominator=directed_fraction(people[i],people[i])[1]*6
            numerator=m.new_int_var(0,denominator,f'numerator_{i}')
            m.add(numerator==sum(t))
            m.add_division_equality(v,numerator*scale+denominator-1,denominator)
            if hint:
                mates=[j for j in range(n) if i!=j and hint[i]==hint[j]]
                num=sum(directed_fraction(people[i],people[j])[0]*(6//len(mates)) for j in mates) if mates else 0
                val=(num*scale+denominator-1)//denominator
                m.add_hint(numerator,num);m.add_hint(v,val);hints.append(val)
        self.z=m.new_int_var(0,scale+4,'z');m.add_max_equality(self.z,self.C)
        if hints: m.add_hint(self.z,max(hints))
        self.total=sum(self.C)
    def run(self,seconds=20,seed=42):
        s=cp_model.CpSolver();s.parameters.max_time_in_seconds=float(seconds);s.parameters.num_search_workers=8;s.parameters.random_seed=seed
        if len(self.people)>=30: s.parameters.cp_model_presolve=False
        status=s.solve(self.m);ok=status in (cp_model.OPTIMAL,cp_model.FEASIBLE)
        rooms=[s.value(r) for r in self.room] if ok else None
        return s,status,rooms
def result(people,cfg,model,s,status,rooms,label,locks=None):
    out=dict(label=label,status=s.status_name(status),rooms=rooms,capacities=model.caps,seconds=s.wall_time,objective=s.objective_value if rooms else None,bound=s.best_objective_bound if rooms else None)
    if rooms:
        errors=audit(people,rooms,cfg,model.caps,locks)
        if errors: raise RuntimeError('解后校验失败：'+'；'.join(errors))
        out['evaluation']=evaluate(people,rooms,cfg);out['z_integer']=s.value(model.z)
    return out
def solve(people,cfg,seconds=20,locks=None,epsilon_values=None,caps=None,progress=None):
    epsilons=list(epsilon_values if epsilon_values is not None else cfg.get('epsilon_values',[0,.05,.1]))
    total=1+len(epsilons)
    def emit(stage,state,index,completed):
        if progress: progress(dict(stage=stage,state=state,index=index,total=total,completed=completed))
    start=time.monotonic();emit('阶段一：保护最低满意度','building',1,0)
    model=Model(people,cfg,locks=locks,caps=caps);model.m.minimize(model.z)
    emit('阶段一：保护最低满意度','solving',1,0)
    s,status,rooms=model.run(seconds);first=result(people,cfg,model,s,status,rooms,'阶段一：保护最低满意度',locks)
    bundle={'stage1':first,'candidates':[],'seconds':0,'scale':model.scale,'locks':locks or {},'certified':status==cp_model.OPTIMAL}
    emit(first['label'],'stage_complete',1,1)
    if rooms:
        z=s.value(model.z);bundle['reference_z']=z/model.scale
        for index,eps in enumerate(epsilons,2):
            if not 0<=eps<=1: raise ValueError('epsilon应为0至1的小数，0.05对应5分')
            emit(f'ε={eps:.2f}','building',index,index-1)
            second=Model(people,cfg,locks=locks,hint=rooms,caps=model.caps)
            second.m.add(second.z<=z+math.floor(eps*model.scale+1e-8));second.m.minimize(second.total)
            emit(f'ε={eps:.2f}','solving',index,index-1)
            ss,st,rr=second.run(seconds)
            item=result(people,cfg,second,ss,st,rr,f'ε={eps:.2f}',locks)
            item.update(epsilon=eps,reference_certified=bundle['certified'],fairness_limit=100*(1-z/model.scale-eps))
            if rr is None:
                # 阶段一可行解必定满足第二阶段的底线；时限没找到解时保留此已审计解，不能误称无解。
                item.update(rooms=list(rooms),evaluation=first['evaluation'],fallback=True,status='STAGE1_FALLBACK',objective=None,bound=None)
            bundle['candidates'].append(item)
            emit(item['label'],'stage_complete',index,index)
    bundle['seconds']=time.monotonic()-start
    emit('运行结束','finished',total if rooms else 1,total if rooms else 1)
    return bundle
def diagnostic(people,bundle,cfg):
    first=bundle.get('stage1',bundle)
    if first.get('rooms'):
        return '第一阶段已证明最优；ε候选的最优状态请分别查看。' if bundle.get('certified') else '第一阶段只得到可行解，尚未证明公平最优；ε以当前可行底线为参考，不得解读为精确Pareto前沿。'
    if first['status']=='INFEASIBLE':
        _,conflicts=matrices(people,cfg);minimum=min(first['capacities']);bad=[]
        for i,p in enumerate(people):
            count=sum(1 for j in range(len(people)) if i!=j and tuple(sorted((i,j))) not in conflicts)
            if count<minimum-1: bad.append(p['id'])
        return '已证明当前容量、互斥与锁定无法同时满足。'+('可兼容室友不足：'+','.join(bad) if bad else '可能为组合冲突或锁定冲突，不能据此归因某一人。')+'请检查冲突清单及锁定；不会自动删人或放松条件。'
    return '时限内未找到可行解或模型异常，不能判断为无解。可增加时限或减少锁定后重试。'
def baseline(people,cfg,seconds=20,seed=42,random=False,locks=None,caps=None):
    model=Model(people,cfg,locks=locks,caps=caps)
    if random:
        import random as rng
        r=rng.Random(seed);model.m.minimize(sum(r.randint(0,10000)*x for row in model.x for x in row))
    else: model.m.minimize(model.total)
    s,st,rooms=model.run(seconds,seed)
    return result(people,cfg,model,s,st,rooms,'随机可行基线（非均匀抽样）' if random else '只优化平均满意度',locks)
