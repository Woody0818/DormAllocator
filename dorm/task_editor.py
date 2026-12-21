"""可逐条编辑的申请卡片与保护卡片；兼容原任务存储格式。"""
import uuid,copy
import streamlit as st
from .tasks import QUESTIONS,choices,initial_allowed
from .questionnaire import title
from .people_picker import pick_people

def migrate_editor(spec):
    for index,task in enumerate(spec['tasks'],1):
        task.setdefault('number',index)
        if 'questions' not in task:
            task['questions']=[dict(id=uuid.uuid4().hex[:8],question=int(q),answers=list(a)) for q,a in task.get('allowed',{}).items()]
    spec.setdefault('next_task_number',max([t['number'] for t in spec['tasks']]+[0])+1)
    if 'pair_cards' not in spec:
        spec['pair_cards']=[dict(id=uuid.uuid4().hex[:8],person=a,others=[b]) for a,b in spec.get('pairs',[])]
    if 'group_cards' not in spec:
        spec['group_cards']=[dict(id=uuid.uuid4().hex[:8],members=list(g)) for g in spec.get('groups',[])]

def sync_rules(spec):
    for task in spec['tasks']:
        task['allowed']={str(item['question']):list(item['answers']) for item in task['questions'] if item['question'] is not None}
    spec['pairs']=[list(pair) for pair in sorted({tuple(sorted((card['person'],other))) for card in spec['pair_cards'] if card.get('person') for other in card['others']})]
    spec['groups']=[list(card['members']) for card in spec['group_cards'] if card['members']]

def validate_editor(spec):
    for task in spec['tasks']:
        label='申请'+str(task['number'])
        if not task['applicant']: raise ValueError(label+'尚未选择申请人')
        if task['applicant'] in task['avoid']: raise ValueError(label+'不能选择自己为不可同住对象')
        for item in task['questions']:
            if item['question'] is None: raise ValueError(label+'还有未选择题目的问题条目，请选择或删除')
            if not item['answers']: raise ValueError(label+'的Q'+str(item['question'])+'至少接受一个答案')
    for index,card in enumerate(spec['pair_cards'],1):
        if not card['person'] or not card['others']: raise ValueError(f'不可同住保护{index}未选完整，请补充或删除该条目')
        if card['person'] in card['others']: raise ValueError('保护关系不能包含本人和本人')
    for index,card in enumerate(spec['group_cards'],1):
        if not 2<=len(card['members'])<=4: raise ValueError(f'绑定同住{index}需要2至4人，请补充或删除该条目')

def application_cards(spec,people,rooms,cfg,prefix,save,running):
    byid={p['id']:p for p in people}
    for task in spec['tasks']:
        label='申请'+str(task['number']);key=prefix+'card_'+task['id']+'_'
        with st.expander(label+(' · '+task['applicant'] if task['applicant'] else ' · 待选择申请人'),expanded=True):
            def set_applicant(values,task=task):
                new=values[0] if values else ''
                if new!=task['applicant']:
                    task['applicant']=new
                    for item in task['questions']:
                        if item['question'] is not None: item['answers']=initial_allowed(byid[new],item['question'],cfg,people) if new else []
                save()
            pick_people(label+' · 申请人',people,rooms,key+'applicant',[task['applicant']] if task['applicant'] else [],running,1,set_applicant)
            def set_avoid(values,task=task): task['avoid']=values;save()
            pick_people(label+' · 不可同住对象（可不选）',people,rooms,key+'avoid',task['avoid'],running,on_change=set_avoid)
            for index,item in enumerate(task['questions'],1):
                qkey=key+'question_'+item['id'];q=item['question']
                used={x['question'] for x in task['questions'] if x is not item};available=[None]+[x for x in QUESTIONS if x not in used]
                st.session_state[qkey]=q
                def set_question(item=item,qkey=qkey,task=task):
                    item['question']=st.session_state[qkey];sid=task['applicant']
                    item['answers']=initial_allowed(byid[sid],item['question'],cfg,people) if sid and item['question'] else []
                    save()
                with st.container(border=True):
                    st.selectbox(label+f' · 问题{index}',available,format_func=lambda value:'请选择题目' if value is None else title(value,cfg),key=qkey,on_change=set_question,disabled=running)
                    if q is not None:
                        akey=qkey+'_answers';st.session_state[akey]=item['answers']
                        def set_answers(item=item,akey=akey): item['answers']=st.session_state[akey];save()
                        st.multiselect(label+' · 接受的答案 · Q'+str(q),choices(q,cfg,people),key=akey,on_change=set_answers,disabled=running or not task['applicant'])
                        if not task['applicant']: st.caption('先选择申请人，系统会自动带入原容忍范围。')
                    if st.button('删除问题',key=qkey+'_delete',disabled=running): task['questions'].remove(item);save();st.rerun()
            if st.button('添加问题',key=key+'add_question',disabled=running or len(task['questions'])>=5):
                task['questions'].append(dict(id=uuid.uuid4().hex[:8],question=None,answers=[]));save();st.rerun()
            note_key=key+'note';st.session_state[note_key]=task.get('note','')
            def set_note(task=task,note_key=note_key): task['note']=st.session_state[note_key];save()
            st.text_input(label+' · 申请说明（可不填）',key=note_key,on_change=set_note,disabled=running)
            if st.button('删除申请',key=key+'delete',disabled=running): spec['tasks'].remove(task);save();st.rerun()
    if st.button('添加申请任务',key=prefix+'add_task',disabled=running):
        number=spec['next_task_number'];spec['next_task_number']+=1
        spec['tasks'].append(dict(id=uuid.uuid4().hex[:8],number=number,applicant='',avoid=[],allowed={},questions=[],note=''))
        save();st.rerun()

def protection_cards(spec,people,rooms,prefix,save,running):
    st.markdown('**保护池不可同住人员**')
    for index,card in enumerate(spec['pair_cards'],1):
        key=prefix+'pair_card_'+card['id']+'_';label=f'不可同住保护{index}'
        with st.container(border=True):
            st.markdown('**'+label+'**')
            def set_person(values,card=card): card['person']=values[0] if values else '';save()
            pick_people(label+' · 成员',people,rooms,key+'person',[card['person']] if card['person'] else [],running,1,set_person)
            def set_others(values,card=card): card['others']=values;save()
            pick_people(label+' · 不可同住对象',people,rooms,key+'others',card['others'],running,on_change=set_others)
            if st.button('删除保护关系',key=key+'delete',disabled=running): spec['pair_cards'].remove(card);save();st.rerun()
    if st.button('添加不可同住成员',key=prefix+'add_pair',disabled=running):
        spec['pair_cards'].append(dict(id=uuid.uuid4().hex[:8],person='',others=[]));save();st.rerun()
    st.markdown('**绑定同住人员**')
    for index,card in enumerate(spec['group_cards'],1):
        key=prefix+'group_card_'+card['id']+'_';label=f'绑定同住{index}'
        with st.container(border=True):
            def set_members(values,card=card): card['members']=values;save()
            pick_people(label+' · 成员（2至4人）',people,rooms,key+'members',card['members'],running,4,set_members)
            if st.button('删除绑定组',key=key+'delete',disabled=running): spec['group_cards'].remove(card);save();st.rerun()
    if st.button('添加同住人员',key=prefix+'add_group',disabled=running):
        spec['group_cards'].append(dict(id=uuid.uuid4().hex[:8],members=[]));save();st.rerun()
