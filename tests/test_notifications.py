import unittest
from pathlib import Path
from unittest.mock import patch

from engine import DEFAULTS, notify


class NotificationTests(unittest.TestCase):
    root = Path("/tmp/sample workspace #1")
    task = root / ".forge" / "sample-task-a1b2c3d4"

    def setUp(self):
        patch("engine.sys.platform", "darwin").start()
        self.which = patch("engine.shutil.which").start()
        self.launch = patch("engine.subprocess.Popen").start()
        patch("engine.sys.stdout").start().isatty.return_value = False
        self.addCleanup(patch.stopall)

    def test_planning_click_opens_parent_task_directory(self):
        self.which.return_value = "/tmp/bin/terminal-notifier"
        notify(DEFAULTS, "onBlocked", "Step 01: BLOCKED", root=self.root,
               plan=self.task / "planning" / "draft001", planning=True)
        self.assertEqual(self.launch.call_args.args[0], [
            "/tmp/bin/terminal-notifier", "-title", "FORGE · sample workspace #1",
            "-subtitle", "Task · sample-task-a1b2c3d4",
            "-message", "Planning · Step 01: BLOCKED",
            "-open", "file:///tmp/sample%20workspace%20%231/.forge/sample-task-a1b2c3d4",
        ])

    def test_legacy_plan_uses_its_own_directory(self):
        plan = self.root / "docs" / "ai-workflow"
        self.which.return_value = "/tmp/bin/terminal-notifier"
        notify(DEFAULTS, "onCompleted", "All steps accepted", root=self.root, plan=plan)
        self.assertEqual(self.launch.call_args.args[0][-2:], ["-open", plan.as_uri()])

    def test_builtin_banner_preserves_context(self):
        self.which.return_value = None
        notify(DEFAULTS, "onCompleted", "All steps accepted", root=self.root, plan=self.task)
        command = self.launch.call_args.args[0]
        self.assertEqual(command[0], "osascript")
        self.assertEqual(command[-3:], [
            "All steps accepted", "FORGE · sample workspace #1",
            "Task · sample-task-a1b2c3d4",
        ])

    def test_disabled_event_does_not_launch_a_notifier(self):
        config = {"notifications": dict(DEFAULTS["notifications"], onBlocked=False)}
        notify(config, "onBlocked", "Step 01: BLOCKED", root=self.root, plan=self.task)
        self.which.assert_not_called()
        self.launch.assert_not_called()

    @patch("engine.print")
    def test_next_step_replaces_pause_title_without_alerts(self, output):
        with patch("engine.sys.stdout.isatty", return_value=True):
            notify(DEFAULTS, "onStepAccepted", "Step 01 ACCEPTED — next step in 30s",
                   root=self.root, plan=self.task)
            self.assertIn("next step", output.call_args.args[0])
            output.reset_mock()
            self.launch.reset_mock()
            notify(DEFAULTS, "onStepStarted", "Step 02/03 RUNNING", root=self.root, plan=self.task)
            output.assert_called_once_with(
                "\033]0;FORGE · sample workspace #1 · sample-task-a1b2c3d4 · Step 02/03 RUNNING\007",
                end="", flush=True)
            self.launch.assert_not_called()

    @patch("engine.print")
    def test_step_title_respects_settings_and_redirects(self, output):
        for tty, overrides in [(False, {}), (True, {"windowTitle": False}), (True, {"enabled": False})]:
            config = {"notifications": dict(DEFAULTS["notifications"], **overrides)}
            with patch("engine.sys.stdout.isatty", return_value=tty):
                notify(config, "onStepStarted", "Step 02/03 RUNNING", root=self.root, plan=self.task)
        output.assert_not_called()
        self.launch.assert_not_called()
