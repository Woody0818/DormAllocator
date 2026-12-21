"""严格读取问卷；仅投影读取所需字段，原始问卷永不改写。"""
import json,re,unicodedata,hashlib
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
DIMS=('sleep','noise','clean')
def config(): return json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
def norm(x):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',str(x))).replace('—','-').replace('–','-')
def scan(folder):
    p=Path(folder).expanduser()
    if not p.is_dir(): raise ValueError('数据文件夹不存在')
    return sorted(f for f in p.iterdir() if f.is_file() and f.suffix.lower()=='.xlsx' and not f.name.startswith('~$'))
def columns(names,cfg):
    result={}
    for q in range(3,15):
        key=str(q);override=cfg.get('column_overrides',{}).get(key)
        prefix=[n for n in names if re.match(rf'^{q}[、.:)）]',norm(n))]
        if not override and len(prefix)>1: raise ValueError(f'Q{q}存在重复题号列，请显式配置column_overrides或核对源表头')
        hits=[n for n in names if norm(n)==norm(override or cfg['headers'][key])]
        if not hits and not override: hits=[n for n in names if re.match(rf'^{q}[、.:)）]',norm(n))]
        if len(hits)!=1: raise ValueError(f'Q{q}列缺失或重复，请检查表头或配置column_overrides')
        result[key]=hits[0]
    return result
def read_frame(path,sheet,cfg):
    names=pd.read_excel(path,sheet_name=sheet,nrows=0).columns
    cols=columns(names,cfg)
    safe=list(cols.values())+[n for n in ('匿名ID','序号') if n in names]
    return pd.read_excel(path,sheet_name=sheet,usecols=safe,dtype=str).fillna(''),cols
def priority(raw,cfg):
    if norm('三项对我都不太重要') in norm(raw): return dict.fromkeys(DIMS,1.0)
    tokens=[norm(x) for x in re.split(r'→|>|＞|➡',raw)]
    mapping={norm(k):v for k,v in cfg['priority_labels'].items()}
    try: ranked=[mapping[t] for t in tokens]
    except KeyError: raise ValueError('Q13排序中包含未知项目')
    if len(set(ranked))!=len(ranked) or not 1<=len(ranked)<=3: raise ValueError('Q13排序数量错误或重复')
    out=dict.fromkeys(DIMS,1.)
    for k,w in zip(ranked,[2.2] if len(ranked)==1 else [1.8,1.4,1.]): out[k]=w
    return out
def requirements(raw,cfg):
    # 先取完整自由文本，再拆多选，防止自由文本内部的分号被误拆。
    pattern=r'其他不可违反条件\s*[〖【\[](.*?)[〗】\]]'
    free=re.findall(pattern,raw,flags=re.S)
    remaining=re.sub(pattern,'',raw,flags=re.S)
    selected=[s.strip() for s in re.split(r'[;；\n┋|]',remaining) if s.strip()]
    no={norm(s) for s in cfg['no_rule']};quiet={norm(s) for s in cfg['quiet_rules']}
    has_other=bool(free) or any(norm(s) not in no for s in selected)
    details=[]
    for text in selected:
        kind='quiet' if norm(text) in quiet else (('ignored_none' if has_other else 'none') if norm(text) in no else 'manual')
        details.append({'text':text,'kind':kind})
    for text in free: details.append({'text':'其他不可违反条件〖'+text+'〗','kind':'odor' if '臭' in text else 'manual'})
    return details
def rules(raw,cfg):
    details=requirements(raw,cfg)
    return any(d['kind']=='quiet' for d in details),any(d['kind']=='odor' for d in details)
def requirement_display(p,cfg):
    out=[]
    for d in p.get('requirements',[]):
        kind=d['kind']
        status={'ignored_none':'与其他要求同时选择，已忽略本项，按其他具体要求处理','none':'无额外硬要求','manual':'待人工核查','odor':'命中关键词：臭；已作为硬约束纳入分配','quiet':'已作为硬约束纳入分配（本人23点前入睡）' if p['early'] else '保留原始要求；非早睡档，本规则未触发，待人工核查'}[kind]
        out.append({'匿名ID':p['id'],'原始要求':d['text'],'处理结果':status})
    return out
def validate_config(cfg):
    if type(cfg.get('scale')) is not int or not 1000<=cfg['scale']<=1000000: raise ValueError('整数计算精度scale须为1000至1000000的整数')
    if cfg.get('quiet_rule_mode','personal')!='personal': raise ValueError('当前确认口径仅支持personal早睡规则，请勿静默切换为全体早睡禁配')
    if cfg.get('lambda')!=.1: raise ValueError('文档规定lambda固定为0.1')
    for q in range(3,13):
        seen={}
        for text,value in cfg['options'][str(q)].items():
            if norm(text) in seen and seen[norm(text)]!=value: raise ValueError(f'Q{q}存在归一化后冲突的选项')
            seen[norm(text)]=value
            v=value.get('code') if isinstance(value,dict) else value
            low,high=(0,3) if q==6 else ((0,4) if q in (5,9,12) else (1,5))
            if type(v) is not int or not low<=v<=high: raise ValueError(f'Q{q}编码必须为{low}至{high}整数')
            if q==3 and (not isinstance(value,dict) or type(value.get('early')) is not bool or value['early']!=(v==1)):
                raise ValueError('Q3只有第1档为23点前入睡')
def load(path,sheet,cfg):
    validate_config(cfg);df,cols=read_frame(path,sheet,cfg)
    return parse_frame(df,cols,cfg)
def parse_frame(df,cols,cfg):
    validate_config(cfg)
    people=[];errors=[];warnings=[];notes=[];ids=set();source_ids=set();seen={};blank=0
    for idx,row in df.iterrows():
        line=idx+2
        if all(not str(v).strip() for v in row): blank+=1;continue
        raw={q:str(row[col]).strip() for q,col in cols.items()}
        row_errors=[];values={}
        for q,v in raw.items():
            if not v: row_errors.append({'Excel行':line,'题号':'Q'+q,'原始答案':'','问题':'答案为空'})
            elif int(q)<=12:
                mapping={norm(k):val for k,val in cfg['options'][q].items()}
                if norm(v) not in mapping: row_errors.append({'Excel行':line,'题号':'Q'+q,'原始答案':v,'问题':'未识别选项，不自动猜测，请核对问卷配置'})
                else: values[int(q)]=mapping[norm(v)]
        if row_errors: errors.extend(row_errors);continue
        try:
            explicit=str(row.get('匿名ID','')).strip();serial=str(row.get('序号','')).strip()
            sid=explicit or f'S{line-1:04d}'
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',sid): raise ValueError('匿名ID格式错误（仅支持字母数字下划线短横线）')
            if sid in ids: raise ValueError('匿名ID重复')
            if serial and serial in source_ids: raise ValueError('原始序号重复，请核实是否重复提交')
            ids.add(sid);source_ids.add(serial)
            pri=priority(raw['13'],cfg);details=requirements(raw['14'],cfg)
            sig=tuple(raw.values())
            if sig in seen: warnings.append({'Excel行':line,'问题':f'与行{seen[sig]}回答相同，不能据此认定同一人；已保留，请人工核查'})
            seen[sig]=line
            if norm('三项对我都不太重要') in norm(raw['13']) and norm(raw['13'])!=norm('三项对我都不太重要'):
                notes.append({'Excel行':line,'题号':'Q13','处理':'优先按“三项对我都不太重要”处理；忽略同时出现的排序，三个修正系数均为1，保留原文'})
            if any(d['kind']=='ignored_none' for d in details):
                notes.append({'Excel行':line,'题号':'Q14','处理':'忽略“没有绝对不能违反的条件”，按同时选择的其他具体要求处理，保留原文'})
            weights=[values[q] for q in (4,8,11)];weighted=[w*pri[d] for w,d in zip(weights,DIMS)];total=sum(weighted)
            p=dict(id=sid,line=line,raw=raw,sleep=values[3]['code'],early=values[3]['early'],noise=values[7],clean=values[10],stability=values[6],weights=weights,tolerances=[values[q] for q in (5,9,12)],priority=pri,alpha=[v/total for v in weighted],requirements=details,quiet=any(d['kind']=='quiet' for d in details),odor=any(d['kind']=='odor' for d in details))
            people.append(p)
        except (ValueError,TypeError,KeyError) as e: errors.append({'Excel行':line,'问题':str(e)})
    counts=dict(total=len(df),valid=len(people),invalid=len({e['Excel行'] for e in errors}),blank=blank,warnings=warnings,notes=notes)
    return people,pd.DataFrame(errors),counts
def fingerprint(path,sheet,cfg):
    return hashlib.sha256(Path(path).read_bytes()+str(sheet).encode()+json.dumps(cfg,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
