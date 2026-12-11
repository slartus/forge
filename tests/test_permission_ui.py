import unittest
from pathlib import Path
from unittest.mock import patch
from agent_policy import executor_launch
class PermissionUI(unittest.TestCase):
    def test_no_prompt(self):
        with patch('agent_policy.read_effective_config',return_value={'agent':{'a':{'permission':{'edit':'ask','bash':'ask'}}}}), patch('agent_policy.verify_registered'), patch('interactive.menu') as menu:
            executor_launch(Path('.'),'a',{},set())
            menu.assert_not_called()
