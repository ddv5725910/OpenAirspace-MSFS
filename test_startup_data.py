import unittest, tempfile, json, datetime as dt
from unittest.mock import patch
from pathlib import Path
import startup_data as s

def stamp(x):return dt.datetime.fromisoformat(x).replace(tzinfo=dt.timezone.utc).timestamp()
def detail(effective='From December 30, 2026 at 1800 UTC To December 31, 2026 at 0200 UTC',begin='December 30, 2026 at 1800 UTC',end='December 31, 2026 at 0200 UTC'):
    return 'Issue Date : December 30, 2026 at 1200 UTC Location : Test Beginning Date and Time : '+begin+' Ending Date and Time : '+end+' Reason for NOTAM : Test Airspace Definition: Altitude: From the surface up to and including 2500 feet AGL Effective Date(s): '+effective+' ENDSECTION1'
def feed(url,params=None):
    if url==s.WFS:return {'features':[{'properties':{'NOTAM_KEY':'6/1234-1-FDC-F','GID':1,'LAST_MODIFICATION_DATETIME':'1'},'geometry':{'type':'Polygon','coordinates':[[[-122,37],[-121.9,37],[-121.9,37.1],[-122,37]]]}}],'numberMatched':1}
    if url==s.LIST:return [{'notam_id':'6/1234','mod_abs_time':'1'}]
    if url==s.DETAIL:return [{'text':detail()}]
    raise AssertionError(url)
class StartupTests(unittest.TestCase):
    def test_validity(self):
        self.assertEqual(s.parse_detail(detail())[0]['intervals'],[(stamp('2026-12-30T18:00'),stamp('2026-12-31T02:00'))])
        for at,expected in [('2026-12-30T17:59',0),('2026-12-30T18:00',1),('2026-12-31T02:00',0)]:
            self.assertEqual(len(s.fetch_tfr({},stamp(at),feed)['features']),expected)
    def test_daily_midnight(self):
        p=s.parse_detail(detail('In UTC: 2300 to 0300 UTC Daily starting December 30 and ending December 31. In Local PST: 1500 to 1900 PST Daily starting December 30 and ending December 31.',begin='December 30, 2026 UTC',end='December 31, 2026 UTC'))[0]
        self.assertEqual(p['intervals'],[(stamp('2026-12-30T23:00'),stamp('2026-12-31T03:00')),(stamp('2026-12-31T23:00'),stamp('2027-01-01T03:00'))])
    def test_unknown_limits(self):
        with self.assertRaises(ValueError):s.parse_detail(detail().replace('2500 feet AGL','Unlimited'))
    def test_incomplete_and_cached(self):
        def partial(url,params=None):
            r=feed(url,params)
            if url==s.WFS:r['numberMatched']=2
            return r
        with self.assertRaises(ValueError):s.fetch_tfr({},stamp('2026-12-30T20:00'),partial)
        old=s.fetch_tfr({},stamp('2026-12-30T20:00'),feed)
        def cached(url,params=None):
            if url==s.DETAIL:raise AssertionError('unchanged details fetched again')
            return feed(url,params)
        new=s.fetch_tfr(old,stamp('2026-12-30T20:01'),cached);self.assertEqual(old['digest'],new['digest']);self.assertEqual(len(new['features']),1)
    def test_atomic_json(self):
        with tempfile.TemporaryDirectory() as d:
            x=Path(d)/'p.json';s.atomic_json(x,{'a':1});s.atomic_json(x,{'a':2});self.assertEqual(json.loads(x.read_text()),{'a':2})
    def test_fixed_revision_avoids_full_download(self):
        old={'revision':['item',123,123],'bbox':None,'digest':'test'}
        with patch('startup_data.layer_revision',return_value=old['revision']), patch('build_airspace.fetch') as fetch:
            self.assertIs(s.fetch_fixed('B',old),old);fetch.assert_not_called()
    def test_fixed_revision_change_during_fetch_is_rejected(self):
        with patch('startup_data.layer_revision',side_effect=[['item',123,123],['item',124,123]]), patch('build_airspace.fetch',return_value={'features':[]}):
            with self.assertRaises(ValueError):s.fetch_fixed('B',{})
    def test_installed_digest_avoids_source_generation(self):
        with tempfile.TemporaryDirectory() as d:
            fc={'features':[],'digest':s.digest([])}
            with patch('startup_data.fetch_fixed',return_value=fc),patch('build_airspace.generate') as gen:
                result=s.startup(d,('B',),True,satisfied={'B':fc['digest']})
                gen.assert_not_called();self.assertEqual(result['layers']['B']['status'],'fresh')
if __name__=='__main__':unittest.main()
