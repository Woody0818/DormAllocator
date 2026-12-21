"""单一弹出选人面板：编号搜索或寝室方格，公用同一选择集合。"""
import streamlit as st
from .presentation import room_labels

def pick_people(label,people,rooms,key,defaults=(),disabled=False,max_selected=None,on_change=None):
    ids=[p['id'] for p in people];labels=room_labels(rooms)
    if key not in st.session_state: st.session_state[key]=[s for s in defaults if s in ids]
    # 业务对象为真值来源；防止删除条目或更换申请人后带回旧选择。
    if on_change is not None: st.session_state[key]=[s for s in defaults if s in ids]
    selected=list(st.session_state[key]);description='、'.join(selected[:4])+('…' if len(selected)>4 else '') or '点击选择'
    def update(values):
        values=[s for s in ids if s in values]
        st.session_state[key]=values
        if on_change: on_change(values)
    def number_changed(): update(st.session_state[key+'_ids'])
    def member_changed(sid,widgetkey):
        current=list(st.session_state[key])
        if st.session_state[widgetkey]:
            current=[sid] if max_selected==1 else list(dict.fromkeys(current+[sid]))
        else: current=[s for s in current if s!=sid]
        update(current)
    st.caption(label)
    with st.popover(description+' ▾',disabled=disabled,use_container_width=True):
        mode=st.radio('选择方式',['按编号','按寝室'],horizontal=True,key=key+'_mode',disabled=disabled)
        if mode=='按编号':
            st.session_state[key+'_ids']=selected
            st.multiselect(label,ids,key=key+'_ids',max_selections=max_selected,disabled=disabled,on_change=number_changed,placeholder='输入编号搜索')
        else:
            current=st.session_state.get(key+'_room')
            for start in range(0,len(labels),4):
                columns=st.columns(4)
                for col,r in zip(columns,sorted(labels,key=lambda r:labels[r])[start:start+4]):
                    count=rooms.count(r)
                    if col.button(f'寝室{labels[r]} · {count}人',key=key+'_open_'+str(r),type='primary' if r==current else 'secondary',disabled=disabled,use_container_width=True):
                        st.session_state[key+'_room']=r;st.rerun()
            if current in labels:
                st.markdown(f'**寝室{labels[current]}成员**')
                members=[p['id'] for i,p in enumerate(people) if rooms[i]==current]
                columns=st.columns(min(4,len(members)))
                for col,sid in zip(columns,members):
                    widgetkey=key+'_member_'+sid;st.session_state[widgetkey]=sid in selected
                    full=max_selected is not None and max_selected>1 and len(selected)>=max_selected and sid not in selected
                    col.checkbox(sid,key=widgetkey,disabled=disabled or full,on_change=member_changed,args=(sid,widgetkey))
            else: st.caption('点击寝室方格，再选择其中的成员。')
        if selected: st.caption('已选择：'+'、'.join(selected))
        if st.button('清空选择',key=key+'_clear',disabled=disabled or not selected): update([]);st.rerun()
    return list(st.session_state[key])
