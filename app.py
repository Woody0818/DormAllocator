"""本机宿舍分配工作台。以 python -m streamlit run app.py 启动。"""
from pathlib import Path
from io import BytesIO
import copy,hashlib,html,json,os,uuid
import pandas as pd
import streamlit as st
from dorm.archive import Archive,now
from dorm.parsing import ROOT,config,scan,norm
from dorm.questionnaire import read_source,build_dataset,CONTACT_OK
from dorm.costs import capacities,evaluate,audit,matrices
from dorm.grouping import normalize_groups
from dorm.solver import solve
from dorm.runtime import AllocationJob,duration
from dorm.presentation import normalized_candidate,room_labels,summary_table,comparisons,badges,manual_swap,signed_change
from dorm.views import roster,person_detail,settings_view,overall
from dorm.adjustments import preview
from dorm.exporting import tables,excel
from dorm.layout import fit_result_panel

st.set_page_config(page_title='宿舍分配工作台',layout='wide')
st.markdown("""<style>.selected-person{background:#dbeafe;color:#1d4ed8;border:1px solid #93c5fd;border-radius:8px;padding:10px;font-weight:600}.yes-feedback{color:#dc2626;font-weight:600}.no-feedback{color:#94a3b8}div[data-testid="stRadio"]>div{gap:.8rem}</style>""",unsafe_allow_html=True)
st.title('宿舍分配工作台')

st.markdown("""<style>
div[data-testid="stColumn"]:has(.st-key-scheme_directory){position:sticky;top:5rem;align-self:flex-start;}
div[data-testid="stColumn"]:has(div[class*="st-key-scheme_content_"]){position:sticky;top:5rem;align-self:flex-start;}
.st-key-scheme_directory{max-height:calc(100dvh - 10rem);overflow-y:auto;}
div[class*="st-key-scheme_content_"]{height:calc(100dvh - 36rem);min-height:240px;overflow-y:auto;overflow-x:hidden;overscroll-behavior-y:contain;padding-right:.6rem;scrollbar-gutter:stable;}
@media(max-width:700px){div[class*="st-key-scheme_content_"]{min-height:220px;height:40dvh;}}
</style>""",unsafe_allow_html=True)

archive=Archive(os.environ.get('DORM_ARCHIVE_PATH',str(ROOT/'storage'/'archive.sqlite3')))
if 'workspace' not in st.session_state: st.session_state.workspace={'temporary':{},'settings':{}}
w=st.session_state.workspace
w.setdefault('result_modes',{});w.setdefault('saved_selections',{});w.setdefault('saved_known_ids',{});w.setdefault('batch_ids',{})
persist_prefixes=('config_dialog_name_','dialog_name_','dataset_source','main_page','import_file','import_use_existing','import_sheet','import_editor_','import_name_','archive_dataset_choice','archive_member_search_','pair_a_','pair_b_','pair_reason_','group_members_','seconds_','dense_','existing_action_','scheme_nav_','result_scope_','saved_subset_','save_name_','adjust_dataset','adjust_base_','adjust_mode','manual_first_','manual_second_','manual_note_','machine_category','machine_note_','applicant_','volunteer_','gain_','loss_','floor_','machine_cycle_length','machine_target_','recommend_group','recommend_choice','machine_seconds_','adjust_save_name_')
for key in list(st.session_state):
    keep=key.startswith(persist_prefixes) or (key.startswith('overall_') and not key.endswith(('_reset','_clear_metrics'))) or (key.startswith('roster_') and key.endswith(('_room_sort','_room_dir','_perrow','_search','_match','_member_dir')))
    if key.startswith('taskui_'):
        suffix=key.split('_',2)[-1]
        keep=suffix in ('reporter','subject','witness','revision_q','rev14','revfree','evidence','new_applicant','volunteers','restrict','pair','group','seconds') or suffix.startswith(('reporter_room_','subject_room_','witness_room_','revanswer_','new_applicant_room_','volunteers_room_','pair_room_','group_room_','avoid_','enabled_','allowed_','note_'))
        if suffix.endswith(('_mode','_ids','_answers')) or '_member_' in suffix: keep=True
        if suffix.startswith(('card_','pair_card_','group_card_')):
            keep=not suffix.endswith(('_delete','_add_question','_clear')) and '_open_' not in suffix
    if keep and not key.startswith('import_editor_'): st.session_state[key]=st.session_state[key]
if w.pop('pending_page',None): st.session_state['main_page']=w.pop('next_page')
job=st.session_state.get('allocation_job_v4');running=job is not None and not job.done

def navigate(page): w['pending_page']=True;w['next_page']=page;st.rerun()
def choose_dataset(sid):
    if running: st.warning('运行中不能切换问卷');return
    w['dataset_id']=sid;w['room']=None;w['person']=None;w['archive_person']=None;w['view_ref']=None;w['nav_version']=w.get('nav_version',0)+1
def saved_items(dataset_id):
    items=[{'id':r['id'],'ref':'saved:'+r['id'],'name':r['name'],**archive.scheme(r['id'])['payload']} for r in archive.schemes(dataset_id)]
    counts={item['name']:sum(other['name']==item['name'] for other in items) for item in items}
    for item in items:
        if counts[item['name']]>1: item['name']+=' · '+item['id'][:6]
    return items
def change_view(ref):
    w.pop('delete_pending',None)
    w['view_ref']=ref;w['room']=None;w['person']=None;w['nav_version']=w.get('nav_version',0)+1
def current_settings(dataset):
    return w['settings'].setdefault(w['dataset_id'],{'pairs':[],'groups':[],'seconds':15,'dense':False})

if job is not None and job.done:
    meta=w.get('job_meta',{});st.session_state['allocation_job_v4']=None
    try:
        result=job.outcome();view=job.snapshot()
        if meta.get('kind')=='initial':
            did=meta['dataset_id'];dataset=archive.dataset(did)['payload'];batch=[]
            if result['stage1']['rooms']:
                for candidate in result['candidates']:
                    candidate=normalized_candidate(candidate,dataset['people'],job.context['cfg'])
                    ident=uuid.uuid4().hex;settings={'seconds':job.context['seconds'],'epsilon':candidate['epsilon'],'epsilon_values':job.context['epsilon_values'],'total_seconds':view['elapsed'],'stages':view.get('stages',[])}
                    batch.append({'id':ident,'ref':'temp:'+ident,'name':candidate['label'],'candidate':candidate,'config':job.context['cfg'],'settings':settings,'history':[],'dataset_version':dataset['version'],'kind':'initial'})
                w['temporary'][did]=batch;w['result_modes'][did]='run'
                if batch: w['dataset_id']=did;change_view(batch[0]['ref'])
                w['notice']='运行完成。结果暂存于本次会话，点击“保存方案”后才长期保留。'
            else:
                status=result['stage1']['status']
                if status=='INFEASIBLE': w['notice']='当前不可同住、必须同住关系与寝室容量无法同时满足，请核对设置。未生成新方案，已有方案保留。'
                elif status=='UNKNOWN': w['notice']='在设定时限内未找到可行分配，不能判断为无解。可增加时限后重试，已有方案保留。'
                else: w['notice']='本次未生成新方案，请检查设置后重试。已有方案保留。'
            w['last_run']={'elapsed':view['elapsed'],'stages':view.get('stages',[]),'dataset_id':did}
        else:
            w['machine_result']={'base_id':meta['base_id'],'base_rooms':meta['base_rooms'],'settings':meta.get('settings',{}),'task_signature':meta.get('task_signature'),'result':result}
            w['notice']='机器调整完成，请预览后确认。'
    except Exception as error: w['notice']='运行失败，设置已解锁，已有档案与方案保留：'+str(error)
    job=None;running=False

page=st.radio('主目录',['分配设置','分配具体情况','换宿申请与局部调整'],horizontal=True,key='main_page')
if w.get('notice'): st.info(w['notice'])

@st.fragment(run_every=1.0)
def progress_panel(task):
    view=task.snapshot()
    if view['done']: st.rerun()
    box=st.status('正在运行 · '+view['stage'],state='running',expanded=True)
    box.write('总运行时间：'+duration(view['elapsed']))
    box.write(f"已完成 {view['completed']}/{view['total']} 个阶段")
    stages=view.get('stages',[])
    if not stages:
        box.progress(view['completed']/view['total'],text=f"已完成 {view['completed']}/{view['total']} 个阶段")
    for stage in stages:
        status={'waiting':'等待运行','running':'正在运行','done':'运行完成','skipped':'未执行','error':'运行失败'}.get(stage['status'],stage['status'])
        box.markdown(f"**{stage['label']}**　{status}　{duration(stage['elapsed'])}")
        box.progress(float(stage['value']),text=str(stage['value']))

def grid_people(label,ids,key):
    st.markdown('**'+label+'**');selected=[]
    for start in range(0,len(ids),8):
        columns=st.columns(8)
        for col,sid in zip(columns,ids[start:start+8]):
            if col.checkbox(sid,key=key+'_'+sid,disabled=running): selected.append(sid)
    return selected

def import_panel():
    cfg=config();upload=st.file_uploader('上传问卷Excel',type=['xlsx'],disabled=running,key='import_upload')
    source=None;label=''
    if upload is not None: source=BytesIO(upload.getvalue());label=upload.name
    with st.expander('从本机已有问卷导入'):
        files=scan(ROOT/'data')
        if files:
            file=st.selectbox('已有xlsx文件',files,format_func=lambda p:p.name,disabled=running,key='import_file')
            use=st.checkbox('使用这个已有文件',disabled=running,key='import_use_existing')
            if use: source=file;label=file.name
        else: st.caption('data中没有问卷，可直接上传。')
    if source is None: return
    if hasattr(source,'seek'): source.seek(0)
    with pd.ExcelFile(source) as book: sheets=book.sheet_names
    if upload is not None and not isinstance(source,Path): source=BytesIO(upload.getvalue())
    elif hasattr(source,'seek'): source.seek(0)
    sheet=st.selectbox('工作表',sheets,disabled=running,key='import_sheet')
    frame=read_source(source,sheet,cfg)
    # 拒绝联系的Q16在任何编辑预览之前遮蔽，绝不写入档案。
    from dorm.questionnaire import redact_contacts
    frame=redact_contacts(frame)
    key=hashlib.sha256((label+sheet+frame.to_json(force_ascii=False)).encode()).hexdigest()
    with st.expander('核实问卷内容（修改只影响导入副本）'):
        frame=st.data_editor(frame,hide_index=True,disabled=running,key='import_editor_'+key)
    dataset,errors=build_dataset(frame,cfg,label,sheet)
    if not errors.empty: st.error('请先修正以下答案，原始文件不会被改写。');st.dataframe(errors,hide_index=True);return
    if not dataset['people']: st.warning('没有有效答卷');return
    counts=dataset['counts'];st.write({'问卷人数':counts['valid'],'寝室容量':capacities(counts['valid'])})
    with st.expander('查看选项编码与自动处理记录'):
        st.dataframe(pd.DataFrame([{'题号':q,'选项':text,'编码':v.get('code') if isinstance(v,dict) else v} for q,mapping in cfg['options'].items() for text,v in mapping.items()]),hide_index=True)
        if counts.get('notes'): st.dataframe(pd.DataFrame(counts['notes']),hide_index=True)
    if counts['warnings']: st.dataframe(pd.DataFrame(counts['warnings']),hide_index=True)
    name=st.text_input('问卷名称',value=Path(label).stem,key='import_name_'+key,disabled=running)
    if st.button('导入并保存问卷',type='primary',disabled=running):
        did=archive.add_dataset(name,dataset);choose_dataset(did);w['notice']='问卷已加入档案库，原始xlsx未改动。';navigate('分配设置')

def settings_page():
    source=st.radio('问卷来源',['上传新问卷','问卷档案库'],horizontal=True,key='dataset_source')
    if source=='上传新问卷': import_panel()
    else:
        records=archive.datasets()
        if records:
            index=next((i for i,r in enumerate(records) if r['id']==w.get('dataset_id')),0)
            chosen=st.selectbox('问卷档案',records,index=index,format_func=lambda r:r['name']+' · '+r['created'],disabled=running,key='archive_dataset_choice')
            if st.button('打开此问卷',disabled=running): choose_dataset(chosen['id']);st.rerun()
        else: st.info('还没有问卷档案，请先上传或从本机导入。')
    did=w.get('dataset_id')
    if not did: return
    record=archive.dataset(did);dataset=record['payload'];people=dataset['people'];ids=[p['id'] for p in people];cfg=copy.deepcopy(dataset['base_config']);setting=current_settings(dataset)
    st.subheader(record['name']);st.success(f"{len(people)}人 · {len(capacities(len(people)))}间寝室 · 容量 {capacities(len(people))}")
    with st.expander('查看问卷成员'):
        query=st.text_input('查找问卷成员',key='archive_member_search_'+did)
        members=[s for s in ids if query.lower() in s.lower()]
        for start in range(0,len(members),8):
            cols=st.columns(8)
            for col,sid in zip(cols,members[start:start+8]):
                if col.button(sid,key='archive_person_'+did+sid): w['archive_person']=sid;st.rerun()
        if w.get('archive_person') in ids: person_detail(dataset,None,cfg,w['archive_person'],'archive_'+did,w)
    st.markdown('**人工核实的不可同住关系**')
    a,b,c=st.columns([2,2,3]);first=a.selectbox('成员A',ids,key='pair_a_'+did,disabled=running);second=b.selectbox('成员B',ids,key='pair_b_'+did,disabled=running);reason=c.text_input('核实理由',key='pair_reason_'+did,disabled=running)
    if st.button('添加不可同住关系',disabled=running):
        if first==second: st.error('请选择不同成员')
        else: setting['pairs'].append({'students':[first,second],'reason':reason.strip() or '人工核实'});st.rerun()
    for i,pair in enumerate(setting['pairs']):
        cols=st.columns([5,1]);cols[0].write(' × '.join(pair['students'])+'　'+pair['reason'])
        if cols[1].button('移除',key=f'pair_del_{did}_{i}',disabled=running): setting['pairs'].pop(i);st.rerun()
    group=st.multiselect('指定人员必须同住（每组最多4人）',ids,key='group_members_'+did,disabled=running,max_selections=4)
    if st.button('添加同住组',disabled=running):
        if len(group)<2: st.error('请至少选择2人')
        else:
            try: setting['groups']=normalize_groups(setting['groups']+[group],ids);st.rerun()
            except ValueError as error: st.error(str(error))
    for i,group in enumerate(setting['groups']):
        cols=st.columns([5,1]);cols[0].write('同住：'+'、'.join(group))
        if cols[1].button('移除',key=f'group_del_{did}_{i}',disabled=running): setting['groups'].pop(i);st.rerun()
    if running and w.get('job_meta',{}).get('kind')=='initial':
        st.session_state['seconds_'+did]=job.context['seconds'];st.session_state['dense_'+did]=len(job.context['epsilon_values'])>3
    setting['seconds']=st.number_input('每个求解阶段的时间上限（秒）',1,600,setting['seconds'],key='seconds_'+did,disabled=running)
    setting['dense']=st.checkbox('生成6个ε候选（0、0.02、0.04、0.06、0.08、0.10）',value=setting['dense'],key='dense_'+did,disabled=running)
    eps=[0,.02,.04,.06,.08,.1] if setting['dense'] else [0,.05,.1]
    cfg['manual_incompatibilities']=copy.deepcopy(setting['pairs']);cfg['same_room_groups']=normalize_groups(setting['groups'],ids)
    with st.expander('查看本次设置'): settings_view({'seconds':setting['seconds'],'epsilon_values':eps},cfg)
    existing=archive.schemes(did);run_allowed=True
    if existing:
        action=st.radio('此问卷已有保存方案',['查看已有方案','重新生成'],horizontal=True,key='existing_action_'+did,disabled=running)
        run_allowed=action=='重新生成'
        if not run_allowed and st.button('进入已有分配方案',disabled=running): w['result_modes'][did]='saved';change_view('saved:'+existing[0]['id']);navigate('分配具体情况')
    if st.button('进行两阶段分配',type='primary',disabled=running or not run_allowed):
        # 提前发现组内互斥，避免长时间等待明显无解的同住要求。
        _,conflicts=matrices(people,cfg);index={p['id']:i for i,p in enumerate(people)}
        incompatible_group=any(tuple(sorted((index[a],index[b]))) in conflicts for g in cfg['same_room_groups'] for a in g for b in g if a!=b)
        if incompatible_group: st.error('同住组里存在不可同住关系，请先调整设置。');return
        w['temporary'][did]=[];w['result_modes'][did]='run';w['batch_ids'][did]=uuid.uuid4().hex;w['view_ref']=None
        w['job_meta']={'kind':'initial','dataset_id':did};w.pop('notice',None)
        st.session_state['allocation_job_v4']=AllocationJob(solve,people,cfg,setting['seconds'],{},eps,source_key=did+':'+dataset['version']).start()
        navigate('分配具体情况')
    if running and st.button('查看运行进度'): navigate('分配具体情况')
    if existing and st.button('查看该问卷的方案档案',key='open_existing_'+did): w['result_modes'][did]='saved';change_view('saved:'+existing[0]['id']);navigate('分配具体情况')

def close_save_dialog():
    w.pop('pending_save',None)

@st.dialog('保存方案：请命名',on_dismiss=close_save_dialog)
def save_scheme_dialog(did,item,dataset,mode):
    if mode=='run' and any(x['id']==item['id'] and x.get('saved_id') for x in w['temporary'].get(did,[])):
        st.info('这个候选方案已保存，不能重复保存。');return
    name=st.text_input('方案保存名称',value=item['name'],key='dialog_name_'+item['id'])
    if st.button('确认保存',type='primary',key='dialog_confirm_'+item['id']):
        if not name.strip(): st.error('请输入方案名称');return
        candidate=item['candidate'];cfg=item['config']
        violations=audit(dataset['people'],candidate['rooms'],cfg,candidate['capacities'])
        if violations: st.error('不能保存：'+'；'.join(violations));return
        payload={k:copy.deepcopy(v) for k,v in item.items() if k not in ('id','ref','name','saved_id')}
        sid=archive.save_scheme(did,name.strip(),payload,kind=item.get('kind','initial'),parent_id=item.get('parent_id'))
        if mode=='run':
            for original in w['temporary'][did]:
                if original['id']==item['id']: original['saved_id']=sid
        else:
            w['saved_selections'].setdefault(did,[]).append(sid);change_view('saved:'+sid)
        w.pop('pending_save',None)
        w['save_success']='保存成功：'+name.strip();st.rerun()


def result_page():
    if running and w.get('job_meta',{}).get('kind')=='initial': progress_panel(job);return
    did=w.get('dataset_id')
    if not did: st.info('请先在分配设置中导入或打开问卷。');return
    record=archive.dataset(did);dataset=record['payload'];saved=saved_items(did)
    temporary=[{**item,'name':item['candidate']['label']} for item in w['temporary'].get(did,[])]
    st.subheader(record['name'])
    mode=w['result_modes'].get(did,'run' if temporary else 'saved')
    labels={'run':'本次运行','saved':'已保存方案'}
    scope_key=f"result_scope_{did}_{w.get('nav_version',0)}"
    chosen=st.radio('查看范围',list(labels.values()),index=None if scope_key in st.session_state else (0 if mode=='run' else 1),horizontal=True,key=scope_key)
    next_mode='run' if chosen=='本次运行' else 'saved'
    if next_mode!=mode:
        mode=next_mode;w['view_ref']=None;w['room']=None;w['person']=None;w.pop('delete_pending',None)
    w['result_modes'][did]=mode
    if mode=='run':
        items=temporary
        if w.get('last_run',{}).get('dataset_id')==did: st.write('本次运行总用时：'+duration(w['last_run']['elapsed']))
    else:
        ids=[item['id'] for item in saved]
        token=hashlib.sha256('|'.join(ids).encode()).hexdigest()[:10]
        previous=w['saved_selections'].get(did)
        defaults=[sid for sid in previous if sid in ids] if previous is not None else ids
        known=w['saved_known_ids'].get(did,[])
        if previous is not None: defaults.extend(sid for sid in ids if sid not in known and sid not in defaults)
        # 由档案入口明确打开的方案始终包含在查看范围内。
        wanted=w.get('view_ref','') or ''
        if wanted.startswith('saved:') and wanted[6:] in ids and wanted[6:] not in defaults: defaults.append(wanted[6:])
        subset_key='saved_subset_'+did+token
        selected=st.multiselect('选择要查看和比较的已保存方案',ids,default=None if subset_key in st.session_state else defaults,format_func=lambda sid:next(x['name'] for x in saved if x['id']==sid),key=subset_key)
        w['saved_selections'][did]=selected;w['saved_known_ids'][did]=ids;items=[item for item in saved if item['id'] in selected]
    if not items:
        st.info('本次尚无运行结果，请在分配设置中开始分配。' if mode=='run' else '没有选中的已保存方案。')
        return
    lookup={item['ref']:item for item in items};refs=list(lookup)+['overall']
    directory_token=hashlib.sha256('|'.join(refs).encode()).hexdigest()[:10]
    left,right=st.columns([1,4])
    with left:
        with st.container(key='scheme_directory'):
            selection=w.get('view_ref');index=refs.index(selection) if selection in refs else 0
            nav_key=f"scheme_nav_{did}_{mode}_{directory_token}_{w.get('nav_version',0)}"
            ref=st.radio('方案目录',refs,index=None if nav_key in st.session_state else index,format_func=lambda r:'总体判断' if r=='overall' else lookup[r]['name'],key=nav_key)
    if ref!=w.get('view_ref'): w['view_ref']=ref;w['room']=None;w['person']=None;w.pop('delete_pending',None)
    fit_result_panel()
    with right:
        with st.container(key='scheme_content_'+mode+'_'+hashlib.sha256(ref.encode()).hexdigest()[:10]):
            if ref=='overall':
                cohort=w['batch_ids'].get(did,'current') if mode=='run' else 'archive'
                overall(items,'overall_'+did+'_'+mode+'_'+cohort);return
            item=lookup[ref];dataset=item.get('dataset_snapshot',dataset);candidate=item['candidate'];cfg=item['config'];m=candidate['evaluation']['metrics'];st.subheader(item['name'])
            columns=st.columns(2);columns[0].metric('平均满意度',f"{m['平均满意度']:.4f}");columns[1].metric('最低满意度',f"{m['最低满意度']:.4f}")
            tags=badges(candidate,[other['candidate'] for other in items])
            if tags: st.success('　｜　'.join(tags))
            compare=[other for other in items if other['ref']!=ref]
            if compare:
                comparison=comparisons(candidate,compare)
                formats={column:signed_change if column in ('平均满意度变化','最低满意度变化') else '{:.4f}' for column in comparison.columns if column!='对照方案'}
                st.dataframe(comparison.style.format(formats,na_rep='—'),hide_index=True,width='stretch')
            with st.expander('查看设置和人工决策'):
                settings_view(item['settings'],cfg,dataset['people'],candidate)
                if item.get('history'): st.dataframe(history_frame(item['history']),hide_index=True)
            from dorm.adjustment_report_ui import saved_adjustment_view
            saved_adjustment_view(archive,item,dataset)
            already_saved=mode=='run' and bool(item.get('saved_id'))
            if st.button('已保存' if already_saved else ('保存方案' if mode=='run' else '另存为新方案'),key='save_'+item['id'],disabled=already_saved):
                w['pending_save']=item['id']
            if w.get('pending_save')==item['id'] and not already_saved:
                save_scheme_dialog(did,item,dataset,mode)
            if w.get('save_success'):
                st.success(w['save_success'])
            if mode=='saved':
                if st.button('删除此方案',key='delete_'+item['id'],disabled=running): w['delete_pending']=item['id'];st.rerun()
                if w.get('delete_pending')==item['id']:
                    st.warning('确认删除“'+item['name']+'”及它的调整草稿？问卷和其他方案会保留。')
                    yes,no=st.columns(2)
                    if yes.button('确认删除方案',key='delete_yes_'+item['id'],disabled=running):
                        archive.delete_scheme(item['id'])
                        w['saved_selections'][did]=[sid for sid in w['saved_selections'].get(did,[]) if sid!=item['id']]
                        for key in ('manual_proposal','machine_result','recommendations'): w.pop(key,None)
                        if w.get('adjust_base')==item['id']: w.pop('adjust_base',None)
                        w['adjust_selector_version']=w.get('adjust_selector_version',0)+1
                        remaining=[other for other in items if other['id']!=item['id']]
                        change_view(remaining[0]['ref'] if remaining else 'overall');w['notice']='已删除所选方案，问卷和其他方案保留。';st.rerun()
                    if no.button('取消删除',key='delete_no_'+item['id']): w.pop('delete_pending',None);st.rerun()
            st.download_button('下载匿名分配结果',excel(tables(dataset['people'],candidate,cfg,dataset['counts'],history=item.get('history'))),'宿舍分配结果.xlsx',key='export_'+item['id'])
            roster(dataset,candidate,cfg,'roster_'+item['id'],w)


def change_preview(dataset,rooms,proposal):
    people=dataset['people'];rows=[]
    labels_before=room_labels(rooms);labels_after=room_labels(proposal['rooms'])
    for i,p in enumerate(people):
        if p['id'] not in proposal['affected']: continue
        new_score=proposal['evaluation']['S'][i]
        rows.append({'成员':p['id'],'原寝室':labels_before[rooms[i]],'新寝室':labels_after[proposal['rooms'][i]],'原满意度':new_score-proposal['delta'][i],'调整后满意度':new_score,'变化':proposal['delta'][i]})
    st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
    st.write({'搬动成员':proposal['moved'],'最大个人损失':proposal['max_loss'],'调整后局部最低满意度':proposal['local_floor'],'硬约束违规':proposal['hard_violations']})

def history_frame(records):
    return pd.DataFrame([{k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else str(v) for k,v in row.items()} for row in records]).fillna('')
def confirm_draft(base_id,dataset,draft,proposal,reason,decision=None):
    cfg=draft['config'];people=dataset['people'];checked=preview(people,draft['candidate']['rooms'],proposal['rooms'],cfg,proposal['moved'],proposal['moved'])
    if checked is None: st.error('不可修改：当前方案已变化或交换违反硬要求，请重新预览');return
    updated=copy.deepcopy(draft);updated['candidate']=normalized_candidate({**draft['candidate'],'rooms':proposal['rooms']},people,cfg)
    updated['candidate'].update(status='MANUALLY_CONFIRMED',objective=None,bound=None)
    from dorm.adjustment_reports import make_report
    updated.setdefault('adjustment_reports',[]).append(make_report(dataset,cfg,draft['candidate']['rooms'],proposal['rooms'],draft.get('task_spec',{}),checked['affected'],kind='manual',reason=reason))
    record={'时间':now(),'操作':reason,'搬动成员':'、'.join(checked['moved']),'变化':{people[i]['id']:checked['delta'][i] for i in range(len(people)) if people[i]['id'] in checked['affected']},'硬约束违规':0}
    if decision: record['调整设置']=decision
    updated['history'].append(record)
    archive.save_draft(base_id,updated);w.pop('manual_proposal',None);w.pop('recommendations',None);w.pop('machine_result',None);w['notice']='本次修改已确认并保存为调整草稿，原方案没有覆盖。';st.rerun()

def adjustment_page():
    records=archive.datasets()
    if not records: st.info('请先导入问卷并保存一个分配方案。');return
    index=next((i for i,r in enumerate(records) if r['id']==w.get('dataset_id')),0)
    selected=st.selectbox('选择问卷档案',records,index=index,format_func=lambda r:r['name']+' · '+r['created'],disabled=running,key='adjust_dataset')
    did=selected['id'];dataset=archive.dataset(did)['payload'];schemes=archive.schemes(did)
    if not schemes: st.info('此问卷尚无保存方案，请先在分配具体情况中保存。');return
    default=next((i for i,s in enumerate(schemes) if s['id']==w.get('adjust_base')),0)
    base=st.selectbox('选择要调整的已保存方案',schemes,index=default,format_func=lambda s:s['name']+(' · '+s['id'][:6] if sum(x['name']==s['name'] for x in schemes)>1 else ''),disabled=running,key='adjust_base_'+did+'_'+str(w.get('adjust_selector_version',0)))
    base_id=base['id'];original=archive.scheme(base_id)['payload'];draft=archive.draft(base_id) or copy.deepcopy(original);draft.setdefault('history',[])
    dataset=draft.get('dataset_snapshot',dataset)
    people=dataset['people'];ids=[p['id'] for p in people];cfg=draft['config'];rooms=draft['candidate']['rooms'];signature=hashlib.sha256(json.dumps(rooms).encode()).hexdigest()
    if w.get('adjust_signature')!=(base_id,signature):
        w['adjust_signature']=(base_id,signature);w.pop('manual_proposal',None);w.pop('recommendations',None)
    st.write('当前调整来源：'+base['name'])
    with st.expander('查看来源设置与已确认调整'): settings_view(draft['settings'],cfg,people,draft['candidate']);st.dataframe(history_frame(draft['history']),hide_index=True)
    mode=st.radio('快速申请',['手动调整','机器调整'],horizontal=True,key='adjust_mode',disabled=running)
    if mode=='手动调整':
        labels=room_labels(rooms);first=st.selectbox('选择第一位成员',ids,format_func=lambda s:s+f" · 寝室{labels[rooms[ids.index(s)]]}",disabled=running,key='manual_first_'+base_id)
        options=[p['id'] for i,p in enumerate(people) if rooms[i]!=rooms[ids.index(first)]]
        if not options: st.info('当前只有一间寝室，无法跨寝室交换。')
        else:
            second=st.selectbox('选择另一寝室的成员',options,format_func=lambda s:s+f" · 寝室{labels[rooms[ids.index(s)]]}",disabled=running,key='manual_second_'+base_id)
            reason=st.text_input('本次调整记录',value='人工交换',key='manual_note_'+base_id,disabled=running)
            if st.button('预览交换',disabled=running):
                try: w['manual_proposal']={'base_id':base_id,'signature':signature,'first':first,'second':second,'proposal':manual_swap(people,rooms,cfg,first,second)}
                except ValueError as error: w['manual_proposal']={'base_id':base_id,'signature':signature,'first':first,'second':second,'error':str(error)}
            stored=w.get('manual_proposal')
            if stored and stored['base_id']==base_id and stored['signature']==signature and {stored['first'],stored['second']}=={first,second}:
                if stored.get('error'):
                    st.error('不可修改：'+stored['error']);st.button('确认修改',type='primary',disabled=True)
                else:
                    change_preview(dataset,rooms,stored['proposal'])
                    if st.button('确认修改',type='primary',disabled=running): confirm_draft(base_id,dataset,draft,stored['proposal'],reason)
    else:
        from dorm.tasks_ui import task_page
        task_page(archive,base_id,dataset,draft,w,running,job,progress_panel)
    st.divider();a,b=st.columns(2)
    if a.button('回滚以上全部变化',disabled=running):
        archive.save_draft(base_id,original);archive.save_task_spec(base_id,dict(tasks=[],revisions=[],pairs=[],groups=[],volunteers=[],restrict_rooms=True));w.pop('machine_result',None)
        for key in list(w.get('batch_scopes',{})):
            if key.startswith(base_id+':'): w['batch_scopes'].pop(key)
        w['notice']='已恢复到所选原始方案，当前任务与临时范围已清空，已保存的问卷参与范围保留。';st.rerun()
    newname=b.text_input('新方案名称',value=base['name']+' · 调整版',key='adjust_save_name_'+base_id,disabled=running)
    if b.button('保留此次修改作为新方案',disabled=running):
        errors=audit(people,rooms,cfg,draft['candidate']['capacities'])
        if errors: st.error('当前草稿不满足硬要求，不能保存');return
        saved=copy.deepcopy(draft);saved['kind']='adjusted';saved['parent_id']=base_id
        if not saved.get('adjustment_reports'):
            from dorm.adjustment_reports import reports_for
            recovered=reports_for(archive,saved,dataset,source_id=base_id)
            if recovered: saved['adjustment_reports']=recovered
        sid=archive.save_scheme(did,newname,saved,kind='adjusted',parent_id=base_id);archive.save_draft(base_id,original)
        w['adjust_base']=sid;w['adjust_selector_version']=w.get('adjust_selector_version',0)+1;w['notice']='新方案已保存，原方案保留。';st.rerun()

try:
    if page=='分配设置': settings_page()
    elif page=='分配具体情况': result_page()
    else: adjustment_page()
except Exception as error: st.error(f'{type(error).__name__}：{error}')

