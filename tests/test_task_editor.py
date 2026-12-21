import unittest,tempfile,copy
from pathlib import Path
from dorm.task_editor import migrate_editor,sync_rules,validate_editor
from dorm.archive import Archive

class TaskEditorTests(unittest.TestCase):
    def test_old_tasks_migrate_without_losing_rules(self):
        spec=dict(tasks=[dict(id='old',applicant='A',avoid=['B'],allowed={'3':['option1'],'6':['stable']},note='原说明')],pairs=[['C','D']],groups=[['E','F']],revisions=[])
        before=copy.deepcopy(spec);migrate_editor(spec);sync_rules(spec);validate_editor(spec)
        self.assertEqual(spec['tasks'][0]['allowed'],before['tasks'][0]['allowed'])
        self.assertEqual(spec['tasks'][0]['number'],1);self.assertEqual(spec['tasks'][0]['note'],'原说明')
        self.assertEqual(spec['pairs'],before['pairs']);self.assertEqual(spec['groups'],before['groups'])
        self.assertEqual(spec['next_task_number'],2)
        again=copy.deepcopy(spec);migrate_editor(spec);self.assertEqual(spec,again)
    def test_optional_fields_and_unfinished_cards(self):
        spec=dict(tasks=[dict(id='one',applicant='A',avoid=[],allowed={},note='')],pairs=[],groups=[],revisions=[])
        migrate_editor(spec);sync_rules(spec);validate_editor(spec)
        spec['tasks'][0]['questions'].append(dict(id='q',question=None,answers=[]))
        with self.assertRaisesRegex(ValueError,'未选择题目'): validate_editor(spec)
        spec['tasks'][0]['questions'][0].update(question=3,answers=['early']);sync_rules(spec);validate_editor(spec)
        self.assertEqual(spec['tasks'][0]['allowed'],{'3':['early']})
        spec['tasks'][0]['questions'].clear();sync_rules(spec);self.assertEqual(spec['tasks'][0]['allowed'],{})
    def test_protection_is_root_to_targets_not_targets_to_each_other(self):
        spec=dict(tasks=[],pairs=[],groups=[]);migrate_editor(spec)
        spec['pair_cards']=[dict(id='p',person='A',others=['B','C'])]
        sync_rules(spec);validate_editor(spec)
        self.assertEqual(spec['pairs'],[['A','B'],['A','C']])
        spec['pair_cards'].append(dict(id='empty',person='',others=[]))
        with self.assertRaisesRegex(ValueError,'未选完整'): validate_editor(spec)
    def test_questionnaire_scope_saved_independently_of_scheme_tasks(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Archive(Path(tmp)/'test.sqlite3');d=a.add_dataset('合成问卷',{});other=a.add_dataset('另一问卷',{})
            s=a.save_scheme(d,'方案1',{});s2=a.save_scheme(d,'方案2',{})
            self.assertIsNone(a.participation_scope(d))
            scope=dict(volunteers=['A'],restrict_rooms=False)
            a.save_participation_scope(d,scope)
            self.assertEqual(Archive(a.path).participation_scope(d),scope)
            a.save_task_spec(s,dict(tasks=[],volunteers=[]));a.delete_scheme(s)
            self.assertEqual(a.participation_scope(d),scope);self.assertIsNotNone(a.scheme(s2))
            self.assertIsNone(a.participation_scope(other))
            a.delete_participation_scope(d);self.assertIsNone(a.participation_scope(d))
