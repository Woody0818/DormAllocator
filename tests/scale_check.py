from pathlib import Path
import sys,json,time
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P))
from tests.test_system import person
from dorm.solver import solve
from dorm.parsing import config
from dorm.costs import audit
records=[]
for n in (51,52,80):
    people=[]
    for i in range(n):
        p=person(i,1+(i*3)%5,1+(i*2)%5,1+i%5);p['stability']=i%4;p['tolerances']=[1,1,1];p['weights']=[1+i%5,1+(i*2)%5,1+(i*3)%5];people.append(p)
    cfg=config();start=time.monotonic();b=solve(people,cfg,6,epsilon_values=[0,.05,.1] if n<80 else [])
    row={'n':n,'stage1_status':b['stage1']['status'],'certified':b['certified'],'seconds':time.monotonic()-start,'found':b['stage1']['rooms'] is not None,'candidates':[]}
    if b['stage1']['rooms']: row['stage1_audit']=audit(people,b['stage1']['rooms'],cfg)
    for c in b['candidates']:
        row['candidates'].append({'epsilon':c['epsilon'],'status':c['status'],'audit':audit(people,c['rooms'],cfg),'metrics':c['evaluation']['metrics']})
    records.append(row);print(json.dumps(row,ensure_ascii=False),flush=True)
(P/'求解/scale_validation.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
assert all(r['found'] for r in records)
assert all(not c['audit'] for r in records for c in r['candidates'])
