import unittest
import test_nursing
from family import family_summary


class FamilyTests(unittest.TestCase):
    setUp = test_nursing.NursingTests.setUp
    tearDown = test_nursing.NursingTests.tearDown
    payload = test_nursing.NursingTests.payload
    draft = test_nursing.NursingTests.draft

    def summary(self,day='2026-08-28'):
        return family_summary(self.service,day,{'display_name':'王奶奶'})

    def test_only_confirmed_on_selected_day_and_no_raw_note(self):
        row=self.draft(self.service.create(self.payload()))
        self.assertEqual(self.summary()['items'],[])
        self.service.confirm(row['observation_id'],row['revision'])
        result=self.summary()
        self.assertEqual(len(result['items']),1)
        self.assertEqual(result['items'][0]['text'],'观察薄荷')
        self.assertNotIn('note',result['items'][0])
        self.assertTrue(result['items'][0]['confirmed_by'])
        self.assertEqual(result['items'][0]['source_ids'],[row['observation_id']])
        self.assertTrue(result['review_required'])
        self.assertEqual(self.summary('2026-08-27')['items'],[])
        self.assertEqual(self.summary('2026-08-29')['items'],[])

    def test_day_only_memory_avoids_other_days(self):
        row=self.draft(self.service.create(self.payload()))
        self.service.confirm(row['observation_id'],row['revision'])
        self.assertEqual(len(self.service.memory('2026-08-29')['events']),1)
        self.assertFalse(self.service.memory('2026-08-29',day_only=True)['events'])


if __name__=='__main__':unittest.main()
