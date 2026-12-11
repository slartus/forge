import unittest, fnmatch
from unittest.mock import patch
from agent_policy import scoped_bash, tool_inventory
class DiagnosticPolicyTest(unittest.TestCase):
    def test_commands(self):
        rules=scoped_bash({})
        def allowed(cmd): return [v for k,v in rules.items() if fnmatch.fnmatchcase(cmd,k)][-1]=='allow'
        for cmd in ('command -v mvn','mvn -v','java -version','du -sh .','python3 --version'):
            self.assertTrue(allowed(cmd),cmd)
        for cmd in ('command -v mvn; mvn -v','mvn test','python3 -c x','python3 -m json.tool a b','du -sh . > x','mvn -v && rm x'):
            self.assertFalse(allowed(cmd),cmd)
    def test_extensions(self):
        self.assertEqual(scoped_bash({'scopedDiagnosticCommands':['mytool --version']})['mytool --version'],'allow')
        for x in ('python3 *','x; y','x > y'):
            with self.assertRaises(ValueError): scoped_bash({'scopedDiagnosticCommands':[x]})
    def test_inventory(self):
        with patch('shutil.which',side_effect=lambda n:'/bin/mvn' if n=='mvn' else None):
            self.assertTrue(tool_inventory()['mvn']); self.assertFalse(tool_inventory()['gradle'])
