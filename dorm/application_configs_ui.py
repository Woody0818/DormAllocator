"""完整申请配置的命名保存、来源校验和显式加载。"""
import copy
import streamlit as st
from .application_configs import snapshot,source_key
from .participation import MODES

def dismiss_save(): st.session_state.workspace.pop('save_config_pending',None)

@st.dialog('保存本批申请配置',on_dismiss=dismiss_save)
def save_dialog(archive,dataset_id,base_id,dataset,draft,spec,seconds,state):
    name=st.text_input('申请配置名称',value='本批换寝申请',key='config_dialog_name_'+base_id)
    st.caption(f"保存全部{len(spec['tasks'])}条申请、资料核实、保护池、参与范围及每阶段{seconds}秒时限；不会启动求解。")
    if st.button('确认保存申请配置',type='primary',key='config_dialog_confirm_'+base_id):
        if not name.strip(): st.error('请输入申请配置名称');return
        payload=snapshot(dataset,draft,spec,seconds)
        sid=archive.save_application_config(dataset_id,base_id,name,payload)
        state['configuration_notice']='申请配置保存成功：'+name.strip()
        state['configuration_selected']=sid;state.pop('save_config_pending',None);st.rerun()

def configuration_panel(archive,dataset_id,base_id,dataset,draft,spec,seconds,state,running,prefix):
    st.markdown('**本批申请配置**')
    if st.button('保存本批申请配置',key=prefix+'save_config',disabled=running): state['save_config_pending']=base_id
    if state.get('save_config_pending')==base_id: save_dialog(archive,dataset_id,base_id,dataset,draft,spec,seconds,state)
    if state.get('configuration_notice'): st.success(state['configuration_notice'])
    with st.expander('已保存申请配置',expanded=True):
        records=archive.application_configs(dataset_id)
        if not records: st.caption('尚无命名保存的申请配置。');return
        sources={s['id']:s['name'] for s in archive.schemes(dataset_id)}
        values=[r['id'] for r in records];selected_id=state.get('configuration_selected')
        index=values.index(selected_id) if selected_id in values else 0
        token=':'.join(values)
        chosen=st.selectbox('选择已保存申请配置',values,index=index,format_func=lambda sid:next(r['name']+' · 来源 '+sources.get(r['base_id'],'已删除') for r in records if r['id']==sid),key=prefix+'config_list_'+token,disabled=running)
        record=archive.application_config(chosen);payload=record['payload']
        st.caption('保存于 '+record['created']+f" · {len(payload['spec']['tasks'])}条申请 · 每阶段{payload['seconds']}秒")
        restore_source=False
        if record['base_id']:
            source=archive.draft(record['base_id']) or archive.scheme(record['base_id'])['payload']
            data=source.get('dataset_snapshot',archive.dataset(dataset_id)['payload'])
            changed=source_key(data,source)!=payload['source_key']
            if changed:
                st.warning('此配置保存后，来源草稿或资料版本已变化。加载需恢复保存时的来源草稿，当前草稿将被替换；正式保存的分配方案不会覆盖。')
                restore_source=st.checkbox('同时恢复配置保存时的来源草稿',key=prefix+'config_restore_'+chosen+'_'+source_key(data,source)[:12],disabled=running)
        else:
            changed=True;st.warning('来源方案已删除，此配置保留供查看，但不能直接加载。')
        with st.expander('查看配置全部内容'):
            st.write({'资料版本':payload['dataset_version'],'申请任务':payload['spec']['tasks'],'资料核实修正':payload['spec']['revisions'],'额外志愿者':payload['spec']['volunteers'],'参与范围':MODES[payload['spec'].get('scope_mode','selected')],'保护不可同住':payload['spec']['pairs'],'绑定同住':payload['spec']['groups']})
        st.caption('加载会替换当前申请编辑内容，并切换到配置对应的来源方案；不会自动运行。')
        if st.button('加载申请配置',key=prefix+'load_config',type='primary',disabled=running or not record['base_id'] or (changed and not restore_source)):
            state['pending_configuration']={'id':chosen,'restore_source':restore_source}
            state['adjust_base']=record['base_id'];state['adjust_selector_version']=state.get('adjust_selector_version',0)+1
            state.pop('machine_result',None);st.rerun()
        if st.button('删除申请配置',key=prefix+'delete_config',disabled=running): state['delete_config_pending']=chosen
        if state.get('delete_config_pending')==chosen:
            st.warning('确认删除“'+record['name']+'”？只删除这份申请配置，不删除分配结果。')
            if st.button('确认删除申请配置',key=prefix+'delete_config_yes',disabled=running):
                archive.delete_application_config(chosen);state.pop('delete_config_pending',None);state.pop('configuration_selected',None);st.rerun()
