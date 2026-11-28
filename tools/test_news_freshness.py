"""Boundary tests for rolling-window rejection; fixtures are not real news."""
import copy,unittest
from news_discovery import dated,validate_selection

class FreshnessChecks(unittest.TestCase):
    def setUp(self):
        self.window={'start':'2026-11-23T12:00:00+00:00','end':'2026-11-24T12:00:00+00:00'}
        self.evidence={'fixture':{'text':'Fixture event recorded at 2026-11-24T11:00:00+00:00'}}
        self.doc={'stories':[{'id':str(i),'event_at':'2026-11-24T11:00:00+00:00','source_id':'fixture','event_timestamp_quote':'2026-11-24T11:00:00+00:00','primary_verification_url':'https://example.org/fixture','primary_retrieval_id':'fixture-only'} for i in range(10)]}
    def test_rejects_older_than_window(self):
        self.doc['stories'][0]['event_at']='2026-11-23T11:59:59+00:00'
        with self.assertRaises(ValueError):validate_selection(self.doc,self.window,self.evidence)
    def test_rejects_future_event(self):
        self.doc['stories'][0]['event_at']='2026-11-24T12:00:01+00:00'
        with self.assertRaises(ValueError):validate_selection(self.doc,self.window,self.evidence)
    def test_rejects_date_only(self):
        with self.assertRaises(ValueError):dated('2026-11-24')
    def test_rejects_missing_timezone(self):
        with self.assertRaises(ValueError):dated('2026-11-24T11:00:00')
    def test_rejects_duplicate_story_id(self):
        self.doc['stories'][1]['id']='0'
        with self.assertRaises(ValueError):validate_selection(self.doc,self.window,self.evidence)
    def test_rejects_shortfall(self):
        self.doc['stories'].pop()
        with self.assertRaises(ValueError):validate_selection(self.doc,self.window,self.evidence)
    def test_rejects_invented_timestamp_quote(self):
        self.doc['stories'][0]['event_timestamp_quote']='not in retrieved text'
        with self.assertRaises(ValueError):validate_selection(self.doc,self.window,self.evidence)
    def test_rejects_missing_primary_receipt(self):
        self.doc['stories'][0]['primary_retrieval_id']=None
        with self.assertRaises(ValueError):validate_selection(self.doc,self.window,self.evidence)
if __name__=='__main__':unittest.main()
