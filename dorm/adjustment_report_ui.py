"""保存后只读的换寝配置和结果；不创建任何编辑控件或操作按钮。"""
import pandas as pd
import streamlit as st
from .tasks import choices
from .questionnaire import title
from .participation import MODES,resolve_participation
from .presentation import signed_change

def readonly_spec(report):
    spec=report.get('spec',{});cfg=report['config'];people=report['people']
    with st.expander('个人资料核实修正'):
        revisions=spec.get('revisions',[])
        if not revisions: st.caption('本次没有提交个人资料核实修正。')
        for index,revision in enumerate(revisions,1):
            with st.expander(f"核实{index} · {revision['subject']} · Q{revision['question']}"):
                st.write({'申请人':revision['reporter'],'被反映成员':revision['subject'],'证明人':revision['witness'],'修正作答':revision['answer'],'依据':revision.get('reason',''),'证明人已确认':revision.get('witness_confirmed',False),'管理者已核实':revision.get('approved',False)})
        editor=spec.get('revision_editor',{})
        if editor.get('evidence') or editor.get('subject'):
            with st.expander('保存时的核实编辑内容（未提交不生效）'): st.write(editor)
    with st.expander('新建申请任务'):
        tasks=spec.get('tasks',[])
        if not tasks: st.caption('本次没有批量申请任务。')
        for index,task in enumerate(tasks,1):
            with st.expander('申请'+str(task.get('number',index))+' · '+task['applicant']):
                st.write('申请人：'+task['applicant'])
                st.write('不可同住对象：'+('、'.join(task.get('avoid',[])) or '未指定'))
                if task.get('note'): st.write('申请说明：'+task['note'])
                if not task.get('allowed'): st.caption('未设置问题接受范围。')
                for q,accepted in task.get('allowed',{}).items():
                    with st.expander(title(int(q),cfg)):
                        options=list(dict.fromkeys(choices(int(q),cfg,people)+list(accepted)))
                        st.dataframe(pd.DataFrame([{'选项':text,'可接受':text in accepted} for text in options]),hide_index=True,width='stretch')
    with st.expander('参与范围与保护池'):
        st.write('参与模式：'+MODES.get(spec.get('scope_mode','selected'),'未记录'))
        st.write('额外志愿者：'+('、'.join(spec.get('volunteers',[])) or '无'))
        if report.get('before_rooms') and spec.get('tasks'):
            participants=resolve_participation(people,report['before_rooms'],[t['applicant'] for t in spec['tasks']],spec)['participants']
            st.write(f'实际允许参与：{len(participants)}人');st.write('、'.join(participants))
        st.markdown('**保护不可同住关系**')
        if not spec.get('pairs'): st.caption('无新增保护不可同住关系。')
        for index,pair in enumerate(spec.get('pairs',[]),1):
            with st.expander(f'不可同住保护{index}'): st.write('、'.join(pair))
        st.markdown('**绑定同住人员**')
        if not spec.get('groups'): st.caption('无新增绑定组。')
        for index,group in enumerate(spec.get('groups',[]),1):
            with st.expander(f'绑定同住{index}'): st.write('、'.join(group))
        if report.get('seconds') is not None: st.write(f"每阶段求解时限：{report['seconds']}秒")

def show_one(report):
    readonly_spec(report)
    st.subheader('最终成果')
    if report.get('reason'): st.write(report['reason'])
    if report.get('proposal'):
        from .tasks_ui import show_changes
        show_changes({'people':report['people']},report['before_rooms'],report['proposal'])
    else:
        st.caption('旧记录未保存足够的前后寝室名单，无法准确恢复个人变化；以下保留已记录指标与最终名单。')
        before=report.get('stored_before');after=report.get('stored_after')
        if before and after:
            rows=[{'指标':k,'调整前':before.get(k),'调整后':after.get(k),'变化':None if before.get(k) is None or after.get(k) is None else after[k]-before[k]} for k in ('平均满意度','最低满意度','Jain指数')]
            st.dataframe(pd.DataFrame(rows).style.format({'变化':signed_change},na_rep='未定义'),hide_index=True,width='stretch')
    st.subheader('最终寝室分配结果')
    st.dataframe(pd.DataFrame(report['final_roster']),hide_index=True,width='stretch')

def saved_adjustment_view(archive,item,dataset):
    from .adjustment_reports import reports_for
    reports=reports_for(archive,item,dataset)
    if not reports: return
    with st.expander('查看换寝申请配置'):
        if len(reports)==1: show_one(reports[0])
        else:
            for index,report in enumerate(reports,1):
                with st.expander(f"第{index}次调整 · {report.get('created','')}"): show_one(report)
