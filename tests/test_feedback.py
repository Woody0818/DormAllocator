import unittest
from io import BytesIO
from openpyxl import load_workbook
from dorm.feedback_export import feedback_workbook,contact_ids
from dorm.parsing import config
from dorm.questionnaire import build_dataset
from tests.test_system import frame

class FeedbackTests(unittest.TestCase):
    def test_layout_and_only_opted_in_sheets(self):
        cfg=config();df=frame(5);dataset,errors=build_dataset(df,cfg)
        self.assertTrue(errors.empty)
        ids=[p['id'] for p in dataset['people']]
        dataset['respondents']={sid:{'can_contact':i in (0,4),'answers':{'16':'=secret'},'contact':'=secret'} for i,sid in enumerate(ids)}
        dataset['people'][0]['raw']['14']='=raw rule'
        blob=feedback_workbook(dataset,{'rooms':[1,1,1,1,2]},cfg)
        wb=load_workbook(BytesIO(blob));self.assertEqual(wb.sheetnames,[ids[0],ids[4]])
        ws=wb[ids[0]];self.assertEqual(ws['A2'].value,ids[0]);self.assertEqual(ws['F2'].value,'=raw rule');self.assertEqual(ws['F2'].data_type,'s')
        self.assertEqual({ws.cell(r,1).value for r in (3,4,5)},set(ids[1:4]))
        self.assertEqual(ws['P8'].value,'=secret');self.assertEqual(ws['P8'].data_type,'s')
        self.assertTrue(all(ws.cell(7,c).value for c in range(1,17)))
        self.assertEqual(wb[ids[4]]['A2'].value,ids[4]);self.assertIsNone(wb[ids[4]]['A3'].value)
        self.assertEqual(ws.max_row,8);self.assertEqual(ws.max_column,16)
        dataset['respondents']={}
        self.assertEqual(contact_ids(dataset),[])
        with self.assertRaises(ValueError): feedback_workbook(dataset,{'rooms':[1,1,1,1,2]},cfg)
