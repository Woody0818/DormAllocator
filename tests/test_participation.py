import unittest,copy
from dorm.participation import resolve_participation
from dorm.tasks import task_worker,choices
from dorm.parsing import config
from dorm.questionnaire import build_dataset
from tests.test_system import frame

class ParticipationTests(unittest.TestCase):
    def setUp(self):
        self.cfg=config();df=frame(8)
        for q in range(3,13): df[self.cfg['headers'][str(q)]]=choices(q,self.cfg)[0 if q==6 else 2 if q in (3,7,10) else 0]
        self.dataset,errors=build_dataset(df,self.cfg);self.assertTrue(errors.empty)
        self.people=self.dataset['people'];self.ids=[p['id'] for p in self.people];self.rooms=[1]*4+[2]*4
        self.spec=dict(tasks=[dict(id='x',applicant=self.ids[0],avoid=[],allowed={})],volunteers=[self.ids[4]],pairs=[[self.ids[1],self.ids[2]]],groups=[],revisions=[],restrict_rooms=True)
    def solve(self,mode):
        cfg=copy.deepcopy(self.cfg);spec={**self.spec,'scope_mode':mode}
        cfg['_task_request']=dict(dataset=self.dataset,spec=spec,rooms=self.rooms)
        return task_worker(self.people,cfg,3)
    def test_expansion_modes_and_old_config_default(self):
        selected=resolve_participation(self.people,self.rooms,[self.ids[0]],self.spec)
        self.assertEqual(selected['participants'],[self.ids[0],self.ids[4]])
        rooms=resolve_participation(self.people,self.rooms,[self.ids[0]],{**self.spec,'scope_mode':'rooms'})
        self.assertEqual(rooms['participants'],self.ids)
        all_people=resolve_participation(self.people,self.rooms,[self.ids[0]],{'scope_mode':'all'})
        self.assertEqual(all_people['participants'],self.ids);self.assertEqual(all_people['open_rooms'],[1,2])
        with self.assertRaises(ValueError): resolve_participation(self.people,self.rooms,[],{'scope_mode':'invalid'})
    def test_room_expansion_releases_previously_fixed_members(self):
        self.assertEqual(self.solve('selected')['status'],'INFEASIBLE')
        result=self.solve('rooms');p=result['proposal'];self.assertIsNotNone(p)
        self.assertNotEqual(p['rooms'][1],p['rooms'][2]);self.assertEqual(result['participation']['participants'],self.ids)
        self.assertTrue(set(p['moved'])&{self.ids[1],self.ids[2]})
    def test_full_reassembly_opens_outside_seed_room(self):
        self.spec['volunteers']=[]
        self.assertIsNone(self.solve('rooms')['proposal'])
        result=self.solve('all');self.assertIsNotNone(result['proposal'])
        self.assertEqual(result['participation']['open_rooms'],[1,2]);self.assertEqual(len(result['proposal']['affected']),8)
    def test_room_mode_does_not_include_outside_people(self):
        r=resolve_participation(self.people,self.rooms,[self.ids[0]],{'scope_mode':'rooms'})
        self.assertEqual(r['participants'],self.ids[:4]);self.assertEqual(r['open_rooms'],[1])
