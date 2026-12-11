import copy, json, unittest
from pathlib import Path
from engine import DEFAULTS, candidates, restricted

class PublicDefaults(unittest.TestCase):
    def test_neutral_defaults(self):
        c=copy.deepcopy(DEFAULTS)
        self.assertFalse(restricted(c))
        self.assertIsNone(c['rpm']); self.assertIsNone(c['tpm'])
        self.assertEqual(c['models']['allowedProviders'],[])
        with self.assertRaises(RuntimeError): candidates(c,'executor',None,{'example/model'})
        self.assertEqual(candidates(c,'executor','example/model',{'example/model'}),['example/model'])
        c['models']['allowedProviders']=['other']
        with self.assertRaises(RuntimeError): candidates(c,'executor','example/model',{'example/model'})
    def test_shipped_config(self):
        c=json.loads((Path(__file__).resolve().parents[1]/'src/config.json').read_text())
        for key in ('models','timezone','days','rpm','tpm','reservePercent','quotaGroup','from','to'):
            self.assertEqual(c[key],DEFAULTS[key])
