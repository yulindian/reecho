import unittest
from unittest.mock import patch
import review_queue as q

class ReviewQueueTests(unittest.TestCase):
    def test_context_and_pagination_without_mutation(self):
        turns=[{'id':str(i),'text':str(i)} for i in range(4)]
        issues=[{'turn_id':str(i),'reasons':['brief_speaker_switch']} for i in (1,2)]
        with patch.object(q.quality,'inspect',return_value={'issues':issues,'counts':{}}), patch.object(q.quality,'_fingerprint',return_value='fingerprint'), patch.object(q.docs,'read_json',return_value=turns):
            result=q.build('.',0,1)
        self.assertEqual(result['items'][0]['context'],turns[:3])
        self.assertEqual(result['next_offset'],1)
        self.assertFalse(result['automatic_approval'])
        self.assertEqual(len(turns),4)
    def test_invalid_pagination(self):
        for offset,limit in [(-1,20),(0,0),(0,101)]:
            with self.assertRaises(ValueError):q.build('.',offset,limit)
    def test_empty_queue(self):
        with patch.object(q.quality,'inspect',return_value={'issues':[],'counts':{}}), patch.object(q.quality,'_fingerprint',return_value='f'), patch.object(q.docs,'read_json',return_value=[]):
            self.assertIsNone(q.build('.')['next_offset'])
