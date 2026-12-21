"""可联系反馈成员的单工作簿；不包含IP等来源字段。"""
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Alignment,Font,PatternFill
from openpyxl.utils import get_column_letter
from .presentation import answer_rows
from .questionnaire import title
from .costs import matrices

def contact_ids(dataset):
    return [p['id'] for p in dataset['people'] if dataset.get('respondents',{}).get(p['id'],{}).get('can_contact',False)]

def feedback_workbook(dataset,candidate,cfg):
    people=dataset['people'];rooms=candidate['rooms'];ids=contact_ids(dataset)
    if not ids: raise ValueError('当前问卷没有可联系反馈的成员')
    cost,_=matrices(people,cfg);wb=Workbook();wb.remove(wb.active)
    questions=(3,6,7,10,14)
    for sid in ids:
        i=next(i for i,p in enumerate(people) if p['id']==sid)
        ws=wb.create_sheet(sid)
        ws.append(['成员编号']+[title(q,cfg) for q in questions])
        mates=sorted([j for j in range(len(people)) if j!=i and rooms[j]==rooms[i]],key=lambda j:(cost[i,j],people[j]['id']))
        for row,j in enumerate([i]+mates,2):
            ws.cell(row,1,people[j]['id'])
            for col,q in enumerate(questions,2):
                cell=ws.cell(row,col,str(people[j]['raw'].get(str(q),'')));cell.data_type='s'
        answers=answer_rows(dataset,sid,cfg)
        for col,answer in enumerate(answers,1):
            ws.cell(7,col,answer['题目'])
            cell=ws.cell(8,col,str(answer['作答']));cell.data_type='s'
        for row in (1,7):
            for cell in ws[row]:
                cell.fill=PatternFill('solid',fgColor='24476A');cell.font=Font(color='FFFFFF',bold=True)
        for cell in ws[2]: cell.fill=PatternFill('solid',fgColor='DBEAFE')
        for row in ws:
            for cell in row: cell.alignment=Alignment(vertical='top',wrap_text=True)
        for col in range(1,17): ws.column_dimensions[get_column_letter(col)].width=32 if col>1 else 20
        for row in (1,7): ws.row_dimensions[row].height=95
        for row in (2,3,4,5,8): ws.row_dimensions[row].height=125
        ws.freeze_panes='B2';ws.sheet_view.zoomScale=75
    stream=BytesIO();wb.save(stream);return stream.getvalue()
