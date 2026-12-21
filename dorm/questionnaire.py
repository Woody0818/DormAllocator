"""仅供本机界面展示的问卷信息，与求解器参与者对象分开保存。"""
import re,hashlib,json
from io import BytesIO
import pandas as pd
from .parsing import norm,columns,parse_frame
HEADERS={1:'你的性别',2:'你目前的年级',15:'你是否愿意参加后续模拟宿舍分配反馈？',16:'如果愿意参与后续反馈，请留下你的联系方式。'}
EXTRA_OPTIONS={1:['男','女'],2:['大一','大二','大三','大四','研究生及以上'],15:['愿意参加后续两轮反馈','可以联系我，视具体时间决定','不愿意参加后续反馈']}
CONTACT_OK={norm(s) for s in ('愿意参加后续两轮反馈','可以联系我，视具体时间决定','可以联系我，视具体时间而定')}
def redact_contacts(frame):
    frame=frame.copy();fifteen=[c for c in frame if re.match(r'^15[、.:)）]',norm(c))];sixteen=[c for c in frame if re.match(r'^16[、.:)）]',norm(c))]
    if sixteen:
        consent=frame[fifteen[0]].map(lambda v:norm(v) in CONTACT_OK) if fifteen else pd.Series(False,index=frame.index)
        frame.loc[~consent,sixteen[0]]=''
    return frame
def read_source(source,sheet,cfg):
    blob=source.getvalue() if hasattr(source,'getvalue') else None
    if blob is not None: source=BytesIO(blob)
    if hasattr(source,'seek'): source.seek(0)
    names=list(pd.read_excel(source,sheet_name=sheet,nrows=0).columns);cols=columns(names,cfg)
    extras={}
    for q in (1,2,15,16):
        hits=[c for c in names if re.match(rf'^{q}[、.:)）]',norm(c))]
        if len(hits)>1: raise ValueError(f'Q{q}表头重复')
        if hits: extras[str(q)]=hits[0]
    safe=list(cols.values())+list(extras.values())+[c for c in ('匿名ID','序号') if c in names]
    if blob is not None: source=BytesIO(blob)
    elif hasattr(source,'seek'): source.seek(0)
    return pd.read_excel(source,sheet_name=sheet,dtype=str,usecols=safe).fillna('')
def build_dataset(df,cfg,source_label='',sheet=''):
    df=df.fillna('').copy()
    cols=columns(df.columns,cfg);people,errors,counts=parse_frame(df,cols,cfg)
    if not errors.empty: return None,errors
    extras={}
    for q in (1,2,15,16):
        hits=[c for c in df.columns if re.match(rf'^{q}[、.:)）]',norm(c))]
        if hits: extras[str(q)]=hits[0]
    safe=df[[*cols.values(),*extras.values(),*[c for c in ('匿名ID','序号') if c in df]]].copy()
    respondents={}
    # Q16默认遮蔽；只有Q15明确愿意联系才保存，不进入people或算法。
    if '16' in extras: safe[extras['16']]=''
    for p in people:
        row=df.iloc[p['line']-2];answers=dict(p['raw'])
        for q,col in extras.items(): answers[q]=str(row[col]).strip()
        consent=norm(answers.get('15','')) in CONTACT_OK
        contact=answers.get('16','') if consent else ''
        answers['16']=contact
        if consent and '16' in extras: safe.loc[safe.index[p['line']-2],extras['16']]=contact
        respondents[p['id']]={'answers':answers,'can_contact':consent,'contact':contact}
    payload=dict(people=people,respondents=respondents,frame=safe.to_dict('records'),columns=list(safe.columns),counts=counts,source_label=source_label,sheet=sheet,base_config=cfg)
    payload['version']=hashlib.sha256(json.dumps({'frame':payload['frame'],'config':cfg},ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return payload,errors
def title(q,cfg): return cfg['headers'].get(str(q),f'{q}、'+HEADERS.get(q,''))
def options(q,cfg):
    if str(q) in cfg['options']: return list(cfg['options'][str(q)])
    if q in EXTRA_OPTIONS: return EXTRA_OPTIONS[q]
    if q==13: return list(cfg['priority_labels'])+['三项对我都不太重要']
    if q==14: return cfg['known_q14']+['其他不可违反条件']
    return []
