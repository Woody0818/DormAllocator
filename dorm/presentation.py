"""展示编号、排序、方案对照；不改变个人匹配公式。"""
import copy
import pandas as pd
from .costs import evaluate,matrices,alphas,audit
METRICS=['平均满意度','最低满意度','Jain指数','后10%平均满意度','满意度标准差']
def room_labels(rooms):
    ids=sorted(set(rooms));full=[r for r in ids if rooms.count(r)==4];partial=[r for r in ids if rooms.count(r)!=4]
    return {r:i+1 for i,r in enumerate(full+partial)}
def normalized_candidate(candidate,people,cfg):
    out=copy.deepcopy(candidate);labels=room_labels(out['rooms']);out['rooms']=[labels[r] for r in out['rooms']]
    out['capacities']=[out['rooms'].count(r) for r in range(1,max(out['rooms'])+1)];out['evaluation']=evaluate(people,out['rooms'],cfg)
    return out
def summary_table(items):
    return pd.DataFrame([{'方案':x['name'],**{k:x['candidate']['evaluation']['metrics'].get(k) for k in METRICS}} for x in items])
def badges(candidate,others):
    if not others: return []
    m=candidate['evaluation']['metrics'];out=[]
    for key in ('平均满意度','最低满意度'):
        values=[x['evaluation']['metrics'][key] for x in others]
        for extreme,label in ((max(values),'最高'),(min(values),'最低')):
            if abs(m[key]-extreme)<1e-7:
                tied=sum(abs(v-extreme)<1e-7 for v in values)>1
                out.append(key+label+('（并列）' if tied else ''))
    return out
def comparisons(candidate,saved):
    current=candidate['evaluation']['metrics'];rows=[]
    for item in saved:
        old=item['candidate']['evaluation']['metrics'];gain=current['平均满意度']-old['平均满意度'];delta=current['最低满意度']-old['最低满意度']
        rows.append({'对照方案':item['name'],'平均满意度变化':gain,'最低满意度变化':delta,'每提高1分平均所需底线让步':-delta/gain if gain>=.01 and delta<0 else None})
    return pd.DataFrame(rows)
def ordered_rooms(people,rooms,cfg,key='寝室号',descending=False):
    data=evaluate(people,rooms,cfg)['room_rows'];labels=room_labels(rooms)
    for row in data: row['内部寝室']=row['寝室'];row['寝室号']=labels[row['寝室']]
    column={'寝室号':'寝室号','平均满意度':'平均匹配度','最低个人满意度':'最低个人匹配度'}[key]
    return sorted(data,key=lambda x:x[column],reverse=descending)
def person_relations(people,rooms,cfg,sid):
    ix=next(i for i,p in enumerate(people) if p['id']==sid);cost,_=matrices(people,cfg);rows=[]
    for j,p in enumerate(people):
        if j==ix or rooms[j]!=rooms[ix]: continue
        rows.append({'室友':p['id'],'作息档':p['sleep'],'夜间声音档':p['noise'],'卫生档':p['clean'],'不匹配影响':float(cost[ix,j]),'匹配满意度':100*(1-float(cost[ix,j]))})
    return rows
def manual_swap(people,rooms,cfg,a,b):
    from .adjustments import preview
    ids={p['id']:i for i,p in enumerate(people)};i=ids[a];j=ids[b]
    if i==j or rooms[i]==rooms[j]: raise ValueError('请选择不同寝室的两个人')
    new=list(rooms);new[i],new[j]=new[j],new[i]
    violations=audit(people,new,cfg,[rooms.count(r) for r in range(1,max(rooms)+1)])
    if violations: raise ValueError('；'.join(violations))
    proposal=preview(people,rooms,new,cfg,[a,b],[a,b])
    if proposal is None: raise ValueError('交换违反容量、不可同住或必须同住要求')
    return proposal

def signed_change(value):
    if pd.isna(value): return '—'
    if abs(value)<.00005: return '0.0000'
    return f'{value:+.4f}'

def answer_rows(dataset,sid,cfg):
    from .questionnaire import title
    record=dataset.get('respondents',{}).get(sid,{})
    person=next(p for p in dataset['people'] if p['id']==sid)
    answers={**person['raw'],**record.get('answers',{})}
    return [{'题目':title(q,cfg),'作答':('未同意联系，不展示联系方式' if q==16 and not record.get('can_contact',False) else answers.get(str(q),'') or '未填写／源表未提供')} for q in range(1,17)]

def metric_allowed(selected,metric):
    pair={'平均满意度','最低满意度'}
    if metric in selected or not selected: return True
    return set(selected)<=pair and metric in pair
