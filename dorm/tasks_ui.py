"""换宿任务界面；所有核实均由管理员记录，不伪装成在线身份认证。"""
import copy,uuid,json,hashlib
import pandas as pd
import streamlit as st
from .archive import now
from .tasks import QUESTIONS,choices,initial_allowed,effective_dataset,compile_tasks,specification_key,task_worker
from .questionnaire import title
from .runtime import AllocationJob
from .presentation import room_labels,normalized_candidate,signed_change
from .costs import audit,evaluate

from .people_picker import pick_people as _pick_people
from .task_editor import migrate_editor,sync_rules,validate_editor,application_cards,protection_cards
from .participation import MODES,resolve_participation

def pick_people(label,people,rooms,key,defaults=(),disabled=False):
    return _pick_people(label,people,rooms,key,defaults,disabled,max_selected=1 if '选1人' in label else None)

def show_changes(dataset,old_rooms,proposal):
    before=proposal['before'];after=proposal['evaluation'];people=dataset['people'];old_labels=room_labels(old_rooms);new_labels=room_labels(proposal['rooms'])
    rows=[]
    for i,p in enumerate(people):
        if p['id'] in proposal['affected']:
            rows.append({'成员':p['id'],'原寝室':old_labels[old_rooms[i]],'新寝室':new_labels[proposal['rooms'][i]],'是否搬动':p['id'] in proposal['moved'],'调整前满意度':before['S'][i],'调整后满意度':after['S'][i],'变化':proposal['delta'][i]})
    def color(col):
        if col.name not in ('调整前满意度','调整后满意度'): return ['']*len(col)
        return ['background-color:#dcfce7' if v==col.max() else 'background-color:#fee2e2' if v==col.min() else '' for v in col]
    st.subheader('参与者及其寝室全部成员')
    st.dataframe(pd.DataFrame(rows).style.apply(color).format({'调整前满意度':'{:.4f}','调整后满意度':'{:.4f}','变化':signed_change}),hide_index=True,width='stretch')
    summary=[]
    for metric in ('平均满意度','最低满意度','Jain指数'):
        a=before['metrics'][metric];b=after['metrics'][metric]
        summary.append({'指标':metric,'调整前':a,'调整后':b,'变化':None if a is None or b is None else b-a})
    st.dataframe(pd.DataFrame(summary).style.format({'调整前':'{:.6f}','调整后':'{:.6f}','变化':signed_change},na_rep='未定义'),hide_index=True,width='stretch')
    st.metric('全体最大个人损失',f"{proposal['max_loss']:.4f}")
    roomrows=[]
    oldmap={r['寝室']:r for r in before['room_rows']};newmap={r['寝室']:r for r in after['room_rows']}
    affected_rooms={r for i,p in enumerate(people) if p['id'] in proposal['affected'] for r in (old_rooms[i],proposal['rooms'][i])}
    for r in sorted(affected_rooms):
        a=oldmap[r];b=newmap[r]
        roomrows.append({'原寝室号':old_labels[r],'新寝室号':new_labels[r],'原成员':a['成员'],'新成员':b['成员'],'原平均':a['平均匹配度'],'新平均':b['平均匹配度'],'平均变化':b['平均匹配度']-a['平均匹配度'],'原最低':a['最低个人匹配度'],'新最低':b['最低个人匹配度'],'最低变化':b['最低个人匹配度']-a['最低个人匹配度']})
    st.subheader('受影响寝室')
    st.dataframe(pd.DataFrame(roomrows).style.format({'平均变化':signed_change,'最低变化':signed_change}),hide_index=True,width='stretch')

def task_page(archive,base_id,dataset,draft,state,running,job,progress_panel):
    spec=archive.task_spec(base_id);people=dataset['people'];rooms=draft['candidate']['rooms'];cfg=draft['config'];prefix='taskui_'+base_id+'_'
    pending=state.get('pending_configuration')
    if pending:
        from .application_configs import restore
        record=archive.application_config(pending['id'])
        if record['base_id']==base_id:
            loaded,seconds=restore(archive,record,dataset,draft,pending.get('restore_source',False))
            restored_draft=archive.draft(base_id) or draft
            scope_key=base_id+':'+str(len(restored_draft.get('history',[])))
            state.setdefault('batch_scopes',{})[scope_key]={'volunteers':loaded['volunteers'],'restrict_rooms':loaded['restrict_rooms'],'scope_mode':loaded.get('scope_mode','selected')}
            st.session_state[prefix+'seconds']=seconds
            editor=loaded.get('revision_editor',{})
            for name in ('reporter','subject','witness','rev14'): st.session_state[prefix+name]=editor.get(name,[])
            for name in ('evidence','revfree'): st.session_state[prefix+name]=editor.get(name,'')
            st.session_state[prefix+'revision_q']=editor.get('question',3)
            if editor.get('answer') is not None: st.session_state[prefix+'revanswer_'+str(editor.get('question',3))]=editor['answer']
            state.pop('pending_configuration',None);state.pop('machine_result',None)
            state['configuration_notice']='已加载申请配置：'+record['name'];state['configuration_selected']=record['id'];st.rerun()
    before_editor=copy.deepcopy(spec);migrate_editor(spec)
    if before_editor!=spec: archive.save_task_spec(base_id,spec)
    dataset_id=archive.scheme(base_id)['dataset_id']
    scope_key=base_id+':'+str(len(draft.get('history',[])))
    scopes=state.setdefault('batch_scopes',{})
    if scope_key not in scopes:
        saved_scope=archive.participation_scope(dataset_id)
        legacy={'volunteers':spec.get('volunteers',[]),'restrict_rooms':spec.get('restrict_rooms',True)} if not spec.get('scope_is_temporary') else {'volunteers':[],'restrict_rooms':True}
        scopes[scope_key]=copy.deepcopy(saved_scope if saved_scope is not None else legacy)
    scope=scopes[scope_key];scope.setdefault('scope_mode','selected');spec.update(scope)
    def save():
        sync_rules(spec)
        archive.save_task_spec(base_id,{**spec,'volunteers':[],'restrict_rooms':True,'scope_mode':'selected','scope_is_temporary':True})
        state.pop('machine_result',None)
    def persist(): save();st.rerun()
    st.subheader('批量换宿申请任务')
    with st.expander('个人资料核实修正'):
        st.caption('这是管理员记录的线下确认流程。选择证明人不代表对方已确认；原问卷不覆盖。')
        reporter=pick_people('资料核实申请人（选1人）',people,rooms,prefix+'reporter',disabled=running)
        subject=pick_people('被反映成员（选1人）',people,rooms,prefix+'subject',disabled=running)
        witness=pick_people('证明人（选1人）',people,rooms,prefix+'witness',disabled=running)
        q=st.selectbox('核实题目',QUESTIONS,format_func=lambda q:title(q,cfg),key=prefix+'revision_q',disabled=running)
        values=choices(q,cfg,people)
        replacement=st.multiselect('核实后的Q14选项',values,key=prefix+'rev14',disabled=running) if q==14 else st.selectbox('核实后的答案',values,key=prefix+'revanswer_'+str(q),disabled=running)
        free=st.text_input('Q14其他条件具体内容（如有）',key=prefix+'revfree',disabled=running) if q==14 else ''
        reason=st.text_area('核实依据',key=prefix+'evidence',disabled=running)
        if st.button('提交资料核实申请',key=prefix+'submit_revision',disabled=running):
            if any(len(x)!=1 for x in (reporter,subject,witness)) or len(set(reporter+subject+witness))!=3: st.error('请选择三位不同的成员，各1人')
            elif not reason.strip(): st.error('请填写核实依据')
            elif q==14 and not replacement and not free.strip(): st.error('Q14修正答案不能为空')
            else:
                answer='┋'.join(replacement+(['其他不可违反条件〖'+free.strip()+'〗'] if free.strip() else [])) if q==14 else replacement
                spec['revisions'].append(dict(id=uuid.uuid4().hex,reporter=reporter[0],subject=subject[0],witness=witness[0],question=q,answer=answer,reason=reason.strip(),witness_confirmed=False,approved=False,created=now()));persist()
        for revision in spec['revisions']:
            with st.container(border=True):
                sid=revision['subject'];q=revision['question'];old=next(p for p in people if p['id']==sid)['raw'][str(q)]
                st.write(f"{sid} · Q{q}：{old} → {revision['answer']}")
                st.write({'申请人':revision['reporter'],'证明人':revision['witness'],'依据':revision['reason'],'证明人已确认':revision['witness_confirmed'],'管理者已核实':revision['approved']})
                a,b,c=st.columns(3)
                if a.button('记录证明人已确认',key=prefix+'witness_ok_'+revision['id'],disabled=running or revision['witness_confirmed']): revision['witness_confirmed']=True;revision['witness_time']=now();persist()
                if b.button('管理者核实通过',key=prefix+'approve_'+revision['id'],disabled=running or not revision['witness_confirmed'] or revision['approved']): revision['approved']=True;revision['approved_time']=now();persist()
                if c.button('撤销此修正',key=prefix+'remove_rev_'+revision['id'],disabled=running): spec['revisions'].remove(revision);persist()
    try: effective=effective_dataset(dataset,spec['revisions'])
    except ValueError as error: st.error(str(error));return
    effective_people=effective['people'];sourceversion=effective['version'][:10]
    with st.expander('新建申请任务',expanded=True):
        application_cards(spec,effective_people,rooms,cfg,prefix,save,running)
    applicants=sorted({t['applicant'] for t in spec['tasks'] if t['applicant']})
    st.caption('自动参与调整的申请人：'+('、'.join(applicants) or '尚未选择'))
    with st.expander('参与范围与保护池',expanded=True):
        def change_volunteers(values):
            scope['volunteers']=values;state.pop('machine_result',None)
        _pick_people('额外同意参与调整的志愿者',people,rooms,prefix+'volunteers',scope['volunteers'],running,on_change=change_volunteers)
        mode_key=prefix+'scope_mode';st.session_state[mode_key]=scope['scope_mode']
        def change_mode():
            scope['scope_mode']=st.session_state[mode_key];scope['restrict_rooms']=scope['scope_mode']!='all';state.pop('machine_result',None)
        st.radio('参与范围（三选一）',list(MODES),format_func=lambda value:MODES[value],key=mode_key,on_change=change_mode,disabled=running)
        participation=resolve_participation(people,rooms,applicants,{**spec,**scope})
        st.write(f"实际允许参与调整：{len(participation['participants'])}人，涉及{len(participation['open_rooms'])}间寝室。")
        with st.expander('查看实际参与名单'): st.write('、'.join(participation['participants']) or '尚未选择申请人或志愿者')
        st.caption('第二项自动纳入申请人和志愿者原寝室的所有成员；第三项允许全体重新分配。均保留硬要求和寝室容量，并优先减少搬动，不强制每人搬走。')
        protection_cards(spec,people,rooms,prefix,save,running)
    # 全部折叠编辑区之后，完整配置保存/加载独立于分配结果。
    st.divider();spec.update(scope);sync_rules(spec)
    editor_q=st.session_state.get(prefix+'revision_q',3)
    spec['revision_editor']={name:copy.deepcopy(st.session_state.get(prefix+name,[] if name in ('reporter','subject','witness','rev14') else '')) for name in ('reporter','subject','witness','rev14','evidence','revfree')}
    spec['revision_editor'].update(question=editor_q,answer=st.session_state.get(prefix+'revanswer_'+str(editor_q)))
    management=st.container()
    seconds=st.number_input('任务求解每阶段时限（秒）',1,600,15,key=prefix+'seconds',disabled=running)
    with management:
        from .application_configs_ui import configuration_panel
        configuration_panel(archive,dataset_id,base_id,dataset,draft,spec,seconds,state,running,prefix)
    signature=hashlib.sha256(json.dumps({'rooms':rooms,'spec':spec,'version':dataset['version'],'config':cfg,'seconds':seconds},sort_keys=True).encode()).hexdigest()
    if st.button('运行本批申请任务',key=prefix+'run',type='primary',disabled=running or not applicants):
        try:
            validate_editor(spec)
            compile_tasks(effective,cfg,spec)
        except ValueError as error: st.error(str(error));return
        request_cfg=copy.deepcopy(cfg);request_cfg['_task_request']={'dataset':dataset,'spec':spec,'rooms':rooms}
        state['job_meta']={'kind':'tasks','base_id':base_id,'base_rooms':rooms,'settings':{'任务快照':spec,'每阶段时限':seconds},'task_signature':signature}
        state['task_running_signature']=signature;state.pop('machine_result',None)
        st.session_state['allocation_job_v4']=AllocationJob(task_worker,people,request_cfg,seconds,{},[0,0],source_key=signature).start();st.rerun()
    if running and state.get('job_meta',{}).get('kind')=='tasks': progress_panel(job)
    stored=state.get('machine_result')
    if not stored or stored.get('base_id')!=base_id or stored.get('task_signature')!=signature: return
    result=stored['result'];proposal=result.get('proposal')
    if not proposal: st.warning(result.get('diagnostic','未找到方案'));return
    if not result['certified']: st.info('已找到满足要求的方案，部分阶段尚未证明最优；当前结果不保证最少搬动。')
    else: st.success('全部任务与保护要求满足，三个优化阶段均已证明最优。')
    with st.expander('逐项要求满足情况',expanded=True):
        rows=[{'检查项目':'申请'+str(t.get('number',t['id']))+' · '+t['applicant'],'满足':True,'要求':json.dumps({'不可同住':t['avoid'],'接受答案':t['allowed']},ensure_ascii=False)} for t in spec['tasks']]
        rows.extend({'检查项目':'保护不可同住','满足':True,'要求':'、'.join(p)} for p in spec['pairs'])
        rows.extend({'检查项目':'绑定组','满足':True,'要求':'、'.join(g)} for g in result['config'].get('same_room_groups',[]))
        rows.append({'检查项目':'容量、原有硬要求、参与范围以外人员固定','满足':True,'要求':'解后独立审计通过'})
        st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
    show_changes(result['dataset'],rooms,proposal)
    if st.button('确认本批任务调整',key=prefix+'confirm',disabled=running):
        errors=audit(result['dataset']['people'],proposal['rooms'],result['config'],draft['candidate']['capacities'])
        if errors: st.error('不可修改：'+'；'.join(errors));return
        updated=copy.deepcopy(draft);updated['config']=result['config'];updated['dataset_snapshot']=result['dataset'];updated['dataset_version']=result['dataset']['version']
        updated['candidate']=normalized_candidate({**draft['candidate'],'rooms':proposal['rooms']},result['dataset']['people'],result['config'])
        updated['candidate'].update(status='TASK_ADJUSTED',algorithm='CP-SAT任务局部调整：最少搬动、最小最大损失、提高平均满意度',label='批量任务局部调整',objective=None,bound=None,epsilon=None,seconds=sum(r.get('seconds',0) for r in result['phases']),task_certified=result['certified']);updated['task_spec']=copy.deepcopy(spec)
        from .adjustment_reports import make_report
        updated.setdefault('adjustment_reports',[]).append(make_report(result['dataset'],result['config'],rooms,proposal['rooms'],spec,proposal['affected'],seconds,result['phases']))
        updated['settings']['task_adjustment']={'每阶段时限':seconds,'资料版本':result['dataset']['version'],'来源资料版本':dataset['version'],'优化顺序':['最少搬动','最小最大损失','提高平均满意度'],'各阶段':result['phases'],'已证最优':result['certified'],'参与范围':spec}
        updated['history'].append({'时间':now(),'操作':'批量任务调整','任务及人工核实':spec,'阶段':result['phases'],'调整前指标':proposal['before']['metrics'],'调整后指标':proposal['evaluation']['metrics'],'搬动成员':proposal['moved']})
        archive.save_draft(base_id,updated);archive.save_task_spec(base_id,dict(tasks=[],revisions=[],pairs=[],groups=[],volunteers=[],restrict_rooms=True));state.pop('machine_result',None);state['notice']='本批调整已确认到草稿，可继续调整或另存为新方案。';st.rerun()
