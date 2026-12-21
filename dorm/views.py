"""页面展示组件；联系人仅本机展示，不传入求解器或匿名导出。"""
import html,math
import pandas as pd
import streamlit as st
from .costs import evaluate,matrices,audit
from .parsing import norm,requirement_display
from .questionnaire import options,title
from .presentation import room_labels,ordered_rooms,person_relations,METRICS,summary_table
from .review import axis_domain

def feedback(dataset,sid):
    return dataset.get('respondents',{}).get(sid,{'answers':{},'can_contact':False,'contact':''})
def contact_line(dataset,sid):
    record=feedback(dataset,sid)
    st.markdown(('<span class="yes-feedback">● 可联系反馈</span>' if record['can_contact'] else '<span class="no-feedback">● 不参与联系</span>'),unsafe_allow_html=True)
    if record['can_contact'] and record.get('contact'): st.text(record['contact'])

def person_detail(dataset,candidate,cfg,sid,prefix,state):
    st.markdown('<div class="selected-person">正在查看：'+html.escape(sid)+'</div>',unsafe_allow_html=True)
    st.subheader('偏好与要求')
    from .presentation import answer_rows
    st.dataframe(pd.DataFrame(answer_rows(dataset,sid,cfg)),hide_index=True,width='stretch')
    if candidate:
        rows=person_relations(dataset['people'],candidate['rooms'],cfg,sid)
        st.subheader('匹配满意度')
        if rows: st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        else: st.info('本寝室没有其他室友')


def roster(dataset,candidate,cfg,prefix,state):
    people=dataset['people'];rooms=candidate['rooms'];ev=evaluate(people,rooms,cfg);labels=room_labels(rooms)
    from .feedback_export import contact_ids,feedback_workbook
    contacts=set(contact_ids(dataset));flag=prefix+'_feedback_highlight'
    if st.button('取消反馈成员寝室标红' if state.get(flag) else '查看所有可联系反馈的人',key=prefix+'_feedback_toggle'):
        state[flag]=not state.get(flag,False);st.rerun()
    if contacts:
        st.download_button('导出可联系的人的分寝室情况',data=feedback_workbook(dataset,candidate,cfg),file_name='反馈分寝表.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',key=prefix+'_feedback_export')
    else: st.caption('当前问卷没有可联系反馈的成员')
    highlighted={rooms[i] for i,p in enumerate(people) if p['id'] in contacts} if state.get(flag) else set()
    a,b,c=st.columns([2,2,1])
    sort=a.selectbox('寝室排序',['寝室号','平均满意度','最低个人满意度'],key=prefix+'_room_sort')
    descending=b.radio('排列方向',['由低到高','由高到低'],horizontal=True,key=prefix+'_room_dir')=='由高到低'
    perrow=c.number_input('每排寝室数',2,6,4,key=prefix+'_perrow')
    query=st.text_input('搜索成员编号',key=prefix+'_search')
    matches=[p['id'] for p in people if query.strip().lower() in p['id'].lower()] if query.strip() else []
    located=None
    if matches:
        target=st.selectbox('匹配成员',matches,key=prefix+'_match')
        located=rooms[next(i for i,p in enumerate(people) if p['id']==target)]
        if st.button('定位此人',key=prefix+'_locate'): state['room']=located;state['person']=target;st.rerun()
    elif query: st.caption('没有找到该成员编号')
    data=ordered_rooms(people,rooms,cfg,sort,descending)
    st.write(f'共 {len(data)} 间寝室，{len(people)} 人')
    for start in range(0,len(data),int(perrow)):
        columns=st.columns(int(perrow))
        for col,row in zip(columns,data[start:start+int(perrow)]):
            r=row['内部寝室']
            with col.container(border=True):
                if st.button(f"寝室 {row['寝室号']} · {row['实际人数']}人",key=prefix+f'_room_{r}',type='primary' if r==located or r in highlighted else 'secondary',width='stretch'): state['room']=r;state['person']=None;st.rerun()
                st.caption(f"平均 {row['平均匹配度']:.2f}　最低 {row['最低个人匹配度']:.2f}")
    r=state.get('room')
    if r not in set(rooms): return
    st.subheader(f'寝室 {labels[r]}')
    roomrow=next(row for row in ev['room_rows'] if row['寝室']==r)
    st.write(f"平均满意度 {roomrow['平均匹配度']:.2f}　最低个人满意度 {roomrow['最低个人匹配度']:.2f}")
    member_order=st.radio('个人满意度顺序',['由低到高','由高到低'],horizontal=True,key=prefix+'_member_dir')
    indices=sorted([i for i in range(len(people)) if rooms[i]==r],key=lambda i:ev['S'][i],reverse=member_order=='由高到低')
    columns=st.columns(len(indices))
    for col,i in zip(columns,indices):
        sid=people[i]['id']
        with col.container(border=True):
            if sid==state.get('person'): st.markdown('<div class="selected-person">'+html.escape(sid)+'</div>',unsafe_allow_html=True)
            else:
                color='yes-feedback' if feedback(dataset,sid)['can_contact'] else 'no-feedback'
                st.markdown('<span class="'+color+'">'+html.escape(sid)+'</span>',unsafe_allow_html=True)
            if st.button(sid,key=prefix+'_member_'+sid,width='stretch'): state['person']=sid;st.rerun()
            st.write(f'个人满意度 {ev["S"][i]:.2f}');contact_line(dataset,sid)
    if state.get('person') in [people[i]['id'] for i in indices]: person_detail(dataset,candidate,cfg,state['person'],prefix,state)

def settings_view(settings,cfg,people=None,candidate=None):
    rows=[{'设置项目':'每阶段时间上限（秒）','值':str(settings.get('seconds','—'))}]
    if settings.get('epsilon') is not None: rows.append({'设置项目':'本方案ε','值':f"{settings['epsilon']:.2f}"})
    if settings.get('epsilon_values') is not None: rows.append({'设置项目':'候选ε','值':'、'.join(f'{v:.2f}' for v in settings['epsilon_values'])})
    st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
    if cfg.get('roommate_acceptance_rules'):
        st.markdown('**已启用的室友答案接受范围（硬约束）**')
        st.dataframe(pd.DataFrame([{'任务':r['task_id'],'申请人':r['applicant'],'题目':'Q'+str(r['question']),'允许室友选择':'；'.join(r['allowed'])} for r in cfg['roommate_acceptance_rules']]),hide_index=True,width='stretch')
    if settings.get('task_adjustment'):
        with st.expander('任务调整参数与资料版本'): st.write(settings['task_adjustment'])
    if settings.get('stages'):
        st.dataframe(pd.DataFrame([{'阶段':s['label'],'用时（秒）':s['elapsed'],'已完成':s['value']} for s in settings['stages']]),hide_index=True,width='stretch')
    st.markdown('**人工核实的不可同住关系**')
    pairs=cfg.get('manual_incompatibilities',[])
    if pairs: st.dataframe(pd.DataFrame([{'成员':'、'.join(r['students']),'理由':r['reason']} for r in pairs]),hide_index=True,width='stretch')
    else: st.caption('无')
    st.markdown('**指定人员必须同住**')
    groups=cfg.get('same_room_groups',[])
    if groups: st.dataframe(pd.DataFrame([{'同住组':'、'.join(g)} for g in groups]),hide_index=True,width='stretch')
    else: st.caption('无')
    if people and candidate:
        st.markdown('**硬性要求满足情况**')
        rooms=candidate['rooms'];errors=audit(people,rooms,cfg,candidate['capacities']);_,conflicts=matrices(people,cfg)
        rows=[{'要求':'寝室人数与容量','满足':not any('人数' in e or '寝室数' in e for e in errors)}]
        rows.extend({'要求':'、'.join(people[i]['id'] for i in pair)+' 不可同住','满足':rooms[pair[0]]!=rooms[pair[1]]} for pair in conflicts)
        ids={p['id']:i for i,p in enumerate(people)}
        rows.extend({'要求':'、'.join(group)+' 必须同住','满足':len({rooms[ids[s]] for s in group})==1} for group in groups)
        st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        pending=sum(d['kind']=='manual' or (d['kind']=='quiet' and not p['early']) for p in people for d in p.get('requirements',[]))
        if pending: st.caption(f'另有 {pending} 项Q14内容需人工核查，未描述为算法已经满足。')

def comparison_chart(items,metrics,kind,adaptive=True):
    import altair as alt
    df=summary_table(items)
    if kind=='点图' and set(metrics)=={'平均满意度','最低满意度'}:
        base=alt.Chart(df).mark_point(size=150,filled=True).encode(x=alt.X('平均满意度:Q',scale=alt.Scale(zero=False,domain=axis_domain(df['平均满意度']) if adaptive else [0,100])),y=alt.Y('最低满意度:Q',scale=alt.Scale(zero=False,domain=axis_domain(df['最低满意度']) if adaptive else [0,100])),color='方案:N',tooltip=[alt.Tooltip('方案:N'),*[alt.Tooltip(f'{m}:Q',format='.4f') for m in METRICS]])
    else:
        data=df.melt(id_vars='方案',value_vars=metrics,var_name='指标',value_name='值').merge(df,on='方案',how='left').dropna(subset=['值'])
        if data.empty:
            return alt.Chart(pd.DataFrame({'方案':[],'值':[]})).mark_point().encode(x='方案:N',y='值:Q').properties(height=250,title='暂无可计算数值')
        scale=alt.Scale(zero=not adaptive)
        if adaptive:
            domain=axis_domain(data['值'])
            if metrics==['Jain指数']:
                lo,hi=data['值'].min(),data['值'].max();pad=max((hi-lo)*.18,.0001);domain=[max(0.,lo-pad),min(1.,hi+pad)]
            scale=alt.Scale(zero=False,domain=domain)
        base=alt.Chart(data).encode(x=alt.X('方案:N',sort=df['方案'].tolist(),axis=alt.Axis(labelAngle=-25 if len(df)>4 else 0,labelLimit=160)),y=alt.Y('值:Q',scale=scale),color='指标:N',tooltip=['方案:N','指标:N',alt.Tooltip('值:Q',format='.4f'),*[alt.Tooltip(f'{m}:Q',format='.4f') for m in METRICS]])
        base=base.mark_bar(clip=True).encode(xOffset='指标:N') if kind=='条形图' else base.mark_line(point=True,clip=True)
    return base.properties(height=350).interactive()
def clear_metrics(prefix):
    for metric in METRICS: st.session_state[prefix+'_metric_'+metric]=False

def metric_changed(prefix,metric):
    if not st.session_state.get(prefix+'_metric_'+metric,False): return
    pair={'平均满意度','最低满意度'}
    for other in METRICS:
        if other!=metric and (metric not in pair or other not in pair):
            st.session_state[prefix+'_metric_'+other]=False

def overall(items,prefix):
    if not items: st.info('当前范围内没有可展示的方案。');return
    df=summary_table(items)
    order=st.selectbox('总体排序指标',METRICS,key=prefix+'_order');direction=st.radio('总体排序方向',['由高到低','由低到高'],horizontal=True,key=prefix+'_direction')
    df=df.sort_values(order,ascending=direction=='由低到高').reset_index(drop=True)
    def color(col):
        if col.name not in METRICS or len(col.dropna())<2: return ['']*len(col)
        return ['background-color:#dcfce7;color:#166534' if abs(v-col.max())<1e-7 else 'background-color:#fee2e2;color:#991b1b' if abs(v-col.min())<1e-7 else '' for v in col]
    st.dataframe(df.style.apply(color).format({k:'{:.4f}' for k in METRICS},na_rep='—'),hide_index=True,width='stretch')
    kind=st.radio('图表形式',['条形图','点图'],horizontal=True,key=prefix+'_kind')
    from .presentation import metric_allowed
    for metric in METRICS:
        key=prefix+'_metric_'+metric
        if key not in st.session_state: st.session_state[key]=metric in ('平均满意度','最低满意度')
    selected=[m for m in METRICS if st.session_state[prefix+'_metric_'+m]]
    columns=st.columns(5)
    for column,metric in zip(columns,METRICS):
        column.checkbox(metric,key=prefix+'_metric_'+metric,disabled=not metric_allowed(selected,metric),on_change=metric_changed,args=(prefix,metric))
    st.button('清空指标选择',key=prefix+'_clear_metrics',on_click=clear_metrics,args=(prefix,))
    fit=st.checkbox('按数据范围自适应',value=True,key=prefix+'_fit')
    if st.button('自适应／重置缩放',key=prefix+'_reset'): st.session_state[prefix+'_chart_version']=st.session_state.get(prefix+'_chart_version',0)+1
    version=st.session_state.get(prefix+'_chart_version',0)
    def item_key(item):
        value=item['candidate']['evaluation']['metrics'].get(order)
        return (value is None,-value if value is not None and direction=='由高到低' else value or 0)
    items=sorted(items,key=item_key)
    if selected: st.altair_chart(comparison_chart(items,selected,kind,fit),use_container_width=True,key=prefix+f'_main_chart_{version}')
