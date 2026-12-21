"""批量换宿任务：版本化资料、答案白名单、范围保护和词典序优化。"""
import copy,hashlib,json,math
import pandas as pd
from ortools.sat.python import cp_model
from .parsing import norm,requirements,parse_frame
from .costs import matrices,evaluate,audit,integer_costs
from .solver import Model
from .grouping import normalize_groups

QUESTIONS=(3,6,7,10,14)

def choices(q,cfg,people=()):
    if q!=14:
        # 配置可能同时包含A/B编码和同义词；按编码去重，展示中文。
        groups={}
        for text,value in cfg['options'][str(q)].items():
            code=value['code'] if isinstance(value,dict) else value
            if code not in groups or len(text)>len(groups[code]): groups[code]=text
        return [groups[k] for k in sorted(groups)]
    result=list(cfg['known_q14'])
    for p in people:
        for item in requirements(p['raw']['14'],cfg):
            if item['text'] not in result: result.append(item['text'])
    return result

def answer_code(q,text,cfg):
    mapping={norm(k):v for k,v in cfg['options'][str(q)].items()}
    if norm(text) not in mapping: raise ValueError(f'Q{q}未知答案：{text}')
    value=mapping[norm(text)];return value['code'] if isinstance(value,dict) else value

def initial_allowed(person,q,cfg,people=()):
    values=choices(q,cfg,people)
    if q in (6,14): return values
    field,index={3:('sleep',0),7:('noise',1),10:('clean',2)}[q]
    return [a for a in values if abs(answer_code(q,a,cfg)-person[field])<=person['tolerances'][index]]

def token14(raw,cfg):
    return {norm(x['text']) for x in requirements(raw,cfg) if x['kind']!='ignored_none'}

def effective_dataset(dataset,revisions):
    out=copy.deepcopy(dataset);cfg=out['base_config'];ids={p['id'] for p in out['people']};accepted={}
    for revision in revisions:
        a,b,c=revision['reporter'],revision['subject'],revision['witness'];q=int(revision['question'])
        if len({a,b,c})!=3 or not {a,b,c}<=ids: raise ValueError('申请人、被反映人、证明人必须是三位不同的有效成员')
        if q not in QUESTIONS: raise ValueError('不支持的资料修正题目')
        if not revision.get('witness_confirmed') or not revision.get('approved'): continue
        key=(b,str(q));value=revision['answer']
        if key in accepted and accepted[key]!=value: raise ValueError(f'{b}的Q{q}存在冲突修正，请撤销冲突项后再运行')
        accepted[key]=value
    rows=[]
    for person in out['people']:
        raw=copy.deepcopy(person['raw'])
        for (sid,q),value in accepted.items():
            if sid==person['id']: raw[q]=value
        rows.append({'匿名ID':person['id'],**{cfg['headers'][q]:v for q,v in raw.items()}})
    people,errors,_=parse_frame(pd.DataFrame(rows),{str(q):cfg['headers'][str(q)] for q in range(3,15)},cfg)
    if not errors.empty: raise ValueError('修正资料不能解析：'+errors.to_json(force_ascii=False))
    out['people']=people
    for person in people:
        if person['id'] in out.get('respondents',{}): out['respondents'][person['id']]['answers'].update(person['raw'])
    # frame也同步到修正版，避免导出/再次核查读取旧值；源dataset完全不变。
    for row,person in zip(out.get('frame',[]),people):
        for q,value in person['raw'].items(): row[cfg['headers'][q]]=value
    out['parent_version']=dataset['version'];out['revisions']=copy.deepcopy(revisions)
    out['version']=hashlib.sha256(json.dumps({'parent':dataset['version'],'answers':[p['raw'] for p in people]},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return out

def compile_tasks(dataset,cfg,spec):
    cfg=copy.deepcopy(cfg);people=dataset['people'];ids={p['id'] for p in people};byid={p['id']:p for p in people};applicants=set()
    pairs=cfg.setdefault('manual_incompatibilities',[])
    for task in spec.get('tasks',[]):
        sid=task['applicant'];applicants.add(sid)
        if sid not in ids: raise ValueError('申请人不存在')
        for other in task.get('avoid',[]):
            if other not in ids or other==sid: raise ValueError('不可同住对象无效')
            pairs.append({'students':[sid,other],'reason':'任务'+task['id']+'：指定不可同住'})
        for q,allowed in task.get('allowed',{}).items():
            q=int(q)
            if q not in QUESTIONS or not allowed: raise ValueError(f'{sid}的Q{q}可接受选项不能为空')
            if q!=14:
                codes={answer_code(q,text,cfg) for text in allowed}
            else:
                if any(text not in choices(14,cfg,people) for text in allowed): raise ValueError('Q14包含未核实选项')
                tokens={norm(text) for text in allowed}
            cfg.setdefault('roommate_acceptance_rules',[]).append({'applicant':sid,'question':q,'allowed':list(allowed),'task_id':task['id']})
    for pair in spec.get('pairs',[]): pairs.append({'students':pair,'reason':'保护池新增不可同住'})
    cfg['same_room_groups']=normalize_groups(cfg.get('same_room_groups',[])+spec.get('groups',[]),list(ids))
    _,conflicts=matrices(people,cfg);indices={p['id']:i for i,p in enumerate(people)}
    for group in cfg['same_room_groups']:
        for a in group:
            for b in group:
                if a!=b and tuple(sorted((indices[a],indices[b]))) in conflicts: raise ValueError('绑定组与不可同住要求冲突：'+a+'、'+b)
    return cfg,sorted(applicants)

def specification_key(spec):
    return hashlib.sha256(json.dumps(spec,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def task_worker(people,cfg,seconds,locks=None,epsilon_values=None,caps=None,progress=None):
    request=cfg.pop('_task_request');dataset=effective_dataset(request['dataset'],request['spec'].get('revisions',[]));spec=request['spec'];people=dataset['people']
    cfg,applicants=compile_tasks(dataset,cfg,spec);rooms=request['rooms'];ids={p['id']:i for i,p in enumerate(people)}
    if not applicants: raise ValueError('请至少添加一条申请任务')
    from .participation import resolve_participation
    participation=resolve_participation(people,rooms,applicants,spec)
    pool=set(participation['participants']);open_rooms=set(participation['open_rooms'])
    fixed={p['id']:rooms[i] for i,p in enumerate(people) if p['id'] not in pool}
    for sid,r in (locks or {}).items(): fixed[sid]=r
    # 未搬动成员之间若已违反新增条件，直接解释为什么不能求解。
    _,conflicts=matrices(people,cfg)
    blocked=[people[i]['id']+'、'+people[j]['id'] for i,j in conflicts if people[i]['id'] in fixed and people[j]['id'] in fixed and rooms[i]==rooms[j]]
    if blocked: return {'proposal':None,'status':'INFEASIBLE','diagnostic':'新增条件要求分开，但双方均未同意搬动：'+'；'.join(blocked),'dataset':dataset,'config':cfg}
    if progress: progress(dict(stage='建立任务与保护模型',state='building',index=1,total=3,completed=0))
    model=Model(people,cfg,locks=fixed,allowed={s:sorted(open_rooms) for s in pool},caps=[rooms.count(r) for r in range(1,max(rooms)+1)],hint=rooms)
    m=model.m;old=integer_costs(people,rooms,cfg);moved=[]
    for i in range(len(people)):
        b=m.new_bool_var(f'task_moved_{i}');m.add(model.room[i]!=rooms[i]).only_enforce_if(b);m.add(model.room[i]==rooms[i]).only_enforce_if(b.Not());moved.append(b)
    loss=m.new_int_var(0,model.scale+4,'task_max_loss');m.add_max_equality(loss,[0]+[model.C[i]-old[i] for i in range(len(people))])
    phases=[('最少搬动人数',sum(moved)),('最小最大个人损失',loss),('提高整体平均满意度',model.total)]
    records=[];new=None;certified=True;status='UNKNOWN'
    for index,(label,expr) in enumerate(phases,1):
        if progress: progress(dict(stage=label,state='solving',index=index,total=3,completed=index-1))
        m.minimize(expr);solver,state,solution=model.run(seconds);status=solver.status_name(state)
        records.append({'阶段':label,'状态':status,'目标值':solver.objective_value if solution else None,'界':solver.best_objective_bound,'seconds':solver.wall_time})
        if progress: progress(dict(stage=label,state='stage_complete',index=index,total=3,completed=index))
        if solution is None: certified=False;break
        new=solution;certified=certified and state==cp_model.OPTIMAL;m.add(expr==round(solver.objective_value))
    proposal=None
    if new is not None:
        errors=audit(people,new,cfg,model.caps,fixed)
        if errors: raise ValueError('结果未通过硬约束校验：'+'；'.join(errors))
        before=evaluate(people,rooms,cfg);after=evaluate(people,new,cfg)
        moved_ids=[p['id'] for i,p in enumerate(people) if rooms[i]!=new[i]]
        involved={r for i,p in enumerate(people) if p['id'] in pool or p['id'] in moved_ids for r in (rooms[i],new[i])}
        affected=[p['id'] for i,p in enumerate(people) if rooms[i] in involved or new[i] in involved]
        delta=[b-a for a,b in zip(before['S'],after['S'])]
        proposal={'rooms':new,'evaluation':after,'before':before,'delta':delta,'moved':moved_ids,'affected':affected,'max_loss':max([0.]+[-d for d in delta]),'local_floor':min(after['S'][i] for i,p in enumerate(people) if p['id'] in affected),'hard_violations':0,'pending':[]}
    diagnostic='' if proposal else ('硬要求、绑定关系、人数和参与范围无法同时满足。请核对任务，扩大范围须另行获得参与同意。' if status=='INFEASIBLE' else '时限内未找到可行解，不能判断为无解；可增加每阶段时限重试。')
    return {'proposal':proposal,'status':status,'diagnostic':diagnostic,'dataset':dataset,'config':cfg,'phases':records,'certified':certified,'spec':spec,'spec_key':specification_key(spec),'base_rooms':rooms,'participation':participation}
