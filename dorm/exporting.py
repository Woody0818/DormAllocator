from io import BytesIO
import json
import pandas as pd
from openpyxl.styles import Font,PatternFill,Alignment
from .costs import evaluate,matrices,alphas
from .parsing import requirement_display
def tables(people,candidate,cfg,counts,bundle=None,history=None):
    rooms=candidate.get('rooms');tabs={};roster=[]
    ev=evaluate(people,rooms,cfg) if rooms else None
    tabs['寝室总览']=pd.DataFrame(ev['room_rows'] if ev else [])
    for i,p in enumerate(people):
        row={'匿名ID':p['id'],'寝室':rooms[i] if rooms else '', '来源行':p['line'],'个人满意度':ev['S'][i] if ev else None,'个人不匹配度':ev['C'][i] if ev else None}
        row.update({f'Q{q}':v for q,v in p['raw'].items()})
        row.update({f'权重_{d}':float(v) for d,v in zip(('作息','安静','卫生'),alphas(p))});roster.append(row)
    tabs['参与者偏好与要求']=pd.DataFrame(roster)
    tabs['Q14逐项处理']=pd.DataFrame([r for p in people for r in requirement_display(p,cfg)])
    summary={'算法':candidate.get('algorithm','CP-SAT两阶段Minimax与epsilon约束'),'状态':candidate.get('status'),'有效人数':len(people),'容量':candidate.get('capacities'),'epsilon':candidate.get('epsilon'),'阶段一已证最优':bundle.get('certified') if bundle else None,'阶段一状态':bundle.get('stage1',{}).get('status') if bundle else None,'阶段一不匹配下界':bundle.get('stage1',{}).get('bound')/cfg['scale'] if bundle and bundle.get('stage1',{}).get('bound') is not None else None,'所选阶段目标':candidate.get('objective'),'所选阶段目标界':candidate.get('bound'),'求解秒数':candidate.get('seconds'),'说明':'最终满意度用未舍入公式重算；整数精度误差上界每人0.0015分；早睡规则需本人明确选择；性别年级不约束；Jain全零时未定义'}
    if ev: summary.update(ev['metrics'])
    if bundle and bundle.get('run_parameters'):
        run=bundle['run_parameters']
        summary.update({'总运行秒数':run['elapsed'],'每阶段时限秒':run['seconds_per_stage'],'本次epsilon列表':run['epsilon_values'],'已完成阶段':run['completed_stages'],'计划阶段':run['planned_stages']})
    tabs['运行摘要']=pd.DataFrame([{'项目':k,'值':str(v)} for k,v in summary.items()])
    cost,conflicts=matrices(people,cfg);audit=[]
    for i in range(len(people)):
        for j in range(i+1,len(people)):
            same=rooms is not None and rooms[i]==rooms[j];why=conflicts.get((i,j),[])
            if same or why: audit.append({'学生1':people[i]['id'],'学生2':people[j]['id'],'同室':same,'i受j影响':cost[i,j],'j受i影响':cost[j,i],'互斥原因':'；'.join(why),'违反硬约束':bool(same and why)})
    tabs['约束审计']=pd.DataFrame(audit)
    index={p['id']:i for i,p in enumerate(people)}
    tabs['同住组审计']=pd.DataFrame([{'必须同住成员':'、'.join(group),'满足':len({rooms[index[s]] for s in group})==1 if rooms else None} for group in cfg.get('same_room_groups',[])])
    if bundle:
        tabs['候选方案比较']=pd.DataFrame([{'方案':v['label'],'状态':v['status'],'epsilon':v.get('epsilon'),'公平参考已证最优':bundle['certified'],**v.get('evaluation',{}).get('metrics',{})} for v in [bundle['stage1']]+bundle['candidates']])
        tabs['锁定记录']=pd.DataFrame([{'匿名ID':sid,'寝室':r} for sid,r in bundle.get('locks',{}).items()])
    tabs['数据警告']=pd.DataFrame(counts.get('warnings',[]))
    tabs['自动处理记录']=pd.DataFrame(counts.get('notes',[]))
    tabs['人工调整记录']=pd.DataFrame(history or [])
    tabs['配置快照']=pd.DataFrame([{'配置JSON':json.dumps(cfg,ensure_ascii=False)}])
    return tabs
def excel(tabs):
    b=BytesIO()
    with pd.ExcelWriter(b,engine='openpyxl') as writer:
        for name,df in tabs.items():
            df.to_excel(writer,sheet_name=name[:31],index=False)
            ws=writer.sheets[name[:31]];ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
            for cell in ws[1]: cell.font=Font(color='FFFFFF',bold=True);cell.fill=PatternFill('solid',fgColor='234E70')
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width=min(65,max(14,max(len(str(c.value or '')) for c in col)*1.1))
                for cell in col[1:]:
                    if isinstance(cell.value,str) and cell.value.startswith(('=','+','-','@')): cell.data_type='s'
                    cell.alignment=Alignment(wrap_text=True,vertical='top')
            for row in range(2,ws.max_row+1): ws.row_dimensions[row].height=75
    return b.getvalue()
