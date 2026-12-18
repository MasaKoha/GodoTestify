"""実際の入力と拒否、寿命、停止中の応答を同じ接続で検査する。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from godotestify_client import request, write_atomic

GODOT = os.environ.get("GODOT", "/Applications/Godot.app/Contents/MacOS/Godot")


class HeadlessGame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="godotestify-")
        cls.mailbox = Path(cls.temporary.name) / "mailbox"
        cls.mailbox.mkdir()
        (cls.mailbox / ".enabled").touch()
        for name in ("req-stale.json", "res-stale.json", "partial.tmp"):
            (cls.mailbox / name).write_text('{"op":"act","args":"{}"}')
        cls.log = (Path(cls.temporary.name) / "game.log").open("w+")
        cls.process = subprocess.Popen([GODOT, "--headless", "--log-file", str(Path(cls.temporary.name) / "engine.log"), "--path", str(ROOT), *getattr(cls, "scene_arguments", [])], env=dict(os.environ, GODOTESTIFY_MAILBOX=str(cls.mailbox)), stdout=cls.log, stderr=subprocess.STDOUT)
        cls.addClassCleanup(cls.cleanup)
        deadline = time.monotonic() + 10
        while True:
            try:
                request(cls.mailbox, "ping", {}, .3)
                break
            except TimeoutError:
                if time.monotonic() >= deadline:
                    raise
        cls.log.flush()
        cls.log.seek(0)
        if "SCRIPT ERROR:" in cls.log.read():
            raise AssertionError("見本にスクリプトエラーがあります")

    @classmethod
    def cleanup(cls):
        if cls.process.poll() is None:
            cls.process.terminate()
            cls.process.wait(timeout=5)
        cls.log.close()
        cls.temporary.cleanup()

    def call(self, op, **arguments):
        return request(self.mailbox, op, arguments, 15)

    def act(self, action, **arguments):
        arguments.setdefault("expect", [{"kind": "noError"}])
        return self.call("act", action=action, readyTimeoutMs=80, settleMs=30, settleTimeoutMs=100, **arguments)



class MailboxTest(HeadlessGame):
    def test_00_startup_cleans_stale_files(self):
        self.assertFalse((self.mailbox / "res-stale.json").exists())
        self.assertFalse((self.mailbox / "partial.tmp").exists())

    def test_01_observation_and_refusal(self):
        self.assertTrue((self.mailbox / ".gdignore").exists())
        self.assertFalse((self.mailbox.parent / ".gdignore").exists(), "親フォルダがゲーム本体でも無視されてしまう")
        observed = self.call("observe")["text"]
        self.assertIn("size=960x720", observed.splitlines()[0])
        self.assertIn("Secret secretLength=19", observed)
        self.assertNotIn("password-never-show", observed)
        self.assertNotIn("[Button] Hidden", observed)
        self.assertIn("Hidden", self.call("observe", scope="all")["text"])
        for target, reason in (("Disabled", "disabled"), ("Covered", "blocked"), ("Hidden", "hidden"), ("Row9", "clipped"), ("label:Duplicate", "候補")):
            with self.subTest(target=target):
                result = self.act({"click": target})
                self.assertFalse(result["ok"], result)
                self.assertIn(reason, result["message"])
        self.assertTrue(self.call("wait", expect=[{"kind": "state", "key": "sample.count", "op": "eq", "value": 0}])["ok"])
        self.assertTrue(self.act({"click": "Click"}, expect=[{"kind": "checked", "target": "Click"}, {"kind": "state", "key": "sample.count", "op": "eq", "value": 1}, {"kind": "changed"}])["ok"])

    def test_01a_physical_key(self):
        result = self.act({"key": "K"}, expect=[{"kind": "state", "key": "sample.physical", "op": "eq", "value": 1}])
        self.assertTrue(result["ok"], result)

    def test_01b_expectations_and_diff(self):
        conditions = [{"kind": "exists", "target": "Click"}, {"kind": "absent", "target": "Hidden"}, {"kind": "disabled", "target": "Disabled"}, {"kind": "enabled", "target": "Click"}, {"kind": "textAbsent", "value": "password-never-show"}]
        conditions += [{"kind": "state", "key": "sample.count", "op": operation, "value": value} for operation, value in (("ne", 0), ("lt", 2), ("le", 1), ("gt", 0), ("ge", 1))]
        conditions += [{"kind": "state", "key": "sample.name", "op": "contains", "value": "amp"}]
        self.assertTrue(self.call("wait", expect=conditions, timeoutMs=30)["ok"])
        self.assertTrue(self.call("wait", expect=[{"kind": "auditClean"}], timeoutMs=30)["ok"])
        self.call("observe")
        result = self.call("act", steps=[{"click": "Click"}, {"focus": "Input"}], expect=[{"kind": "unchecked", "target": "Click"}, {"kind": "focused", "target": "Input"}], settleMs=10)
        self.assertTrue(result["ok"], result)
        self.assertIn("+ ", self.call("observe", diffOnly=True)["text"])

    def test_02_validation_and_recovery(self):
        for op, arguments in (("unknown", {}), ("observe", {"scope": 4}), ("ping", {"unknown": 1}), ("act", {"action": {"click": "Click", "key": "Enter"}}), ("act", {"action": {"key": "UnknownKey"}}), ("act", {"action": {"drag": {"from": [1], "to": "Click"}}}), ("wait", {"expect": [{"kind": "unknown"}]})):
            with self.subTest(op=op, arguments=arguments):
                self.assertFalse(request(self.mailbox, op, arguments, 5)["ok"])
        (self.mailbox / "req-broken.json").write_text("{broken")
        deadline = time.monotonic() + 5
        while not (self.mailbox / "res-broken.json").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(json.loads((self.mailbox / "res-broken.json").read_text())["ok"])
        self.assertTrue(self.call("ping")["ok"])

    def test_03_other_actions_and_expectations(self):
        self.assertTrue(self.act({"text": "replacement", "target": "Input"})["ok"])
        self.assertTrue(self.act({"text": "!", "target": "Input", "append": True}, expect=[{"kind": "textVisible", "value": "replacement!"}])["ok"])
        self.assertTrue(self.act({"set": "Slider", "value": 40})["ok"])
        self.assertTrue(self.act({"select": "Choices", "item": "Second"})["ok"])
        self.assertTrue(self.act({"select": "Tabs", "item": "Two"})["ok"])
        self.assertTrue(self.act({"focus": "Input"}, expect=[{"kind": "focused", "target": "Input"}])["ok"])
        for action in ({"key": "Ctrl+A"}, {"hover": "Click"}, {"point": [900, 650]}, {"input": "ui_accept", "ms": 10}, {"scroll": "Scroll/Rows/Row0", "y": 1}, {"scrollTo": "Row9"}, {"drag": {"from": [850, 600], "to": [880, 650], "ms": 10}}):
            self.assertTrue(self.act(action)["ok"], action)
        self.assertIn("Slider", self.call("find", kind="HSlider")["text"])
        self.assertFalse(self.call("capture")["ok"])
        self.assertTrue(self.call("ops")["ok"])
        self.assertTrue(self.call("audit")["ok"])
        self.assertFalse(self.call("wait", timeoutMs=30, expect=[{"kind": "exists", "target": "Missing"}])["ok"])

    def test_04_pause_time_and_unsettled(self):
        self.assertTrue(self.act({"click": "Pause"})["ok"])
        self.assertTrue(self.act({"click": "Freeze"})["ok"])
        self.assertTrue(self.act({"click": "Click"})["ok"])
        self.assertTrue(self.act({"click": "Freeze"})["ok"])
        self.assertTrue(self.act({"click": "Pause"})["ok"])
        result = self.act({"click": "Animate"})
        self.assertTrue(result["ok"])
        self.assertFalse(result["settled"])
        self.act({"click": "Animate"})
        result = self.act({"click": "Error"}, expect=[{"kind": "noError"}])
        self.assertFalse(result["ok"])
        self.assertIn("sample intentional error", self.call("logs", level="error")["text"])

    def test_05_modal_and_scene_lifetime(self):
        self.assertTrue(self.act({"click": "DialogButton"})["ok"])
        self.assertFalse(self.act({"click": "Click"})["ok"])
        self.assertTrue(self.act({"key": "Escape"})["ok"])
        self.assertTrue(self.act({"click": "Switch"}, expect=[{"kind": "scene", "value": "Second"}, {"kind": "textVisible", "value": "Second scene"}])["ok"])
        self.assertNotIn("sample.count", self.call("observe")["text"])
        self.assertTrue(self.call("ping")["ok"])


class DisabledTest(unittest.TestCase):
    def test_disabled_does_not_create_files(self):
        with tempfile.TemporaryDirectory() as directory:
            mailbox = Path(directory) / "absent"
            completed = subprocess.run([GODOT, "--headless", "--log-file", str(Path(directory) / "game.log"), "--path", str(ROOT), "--quit-after", "5"], env=dict(os.environ, GODOTESTIFY_MAILBOX=str(mailbox)), capture_output=True, timeout=10)
            self.assertEqual(completed.returncode, 0)
            self.assertNotIn(b"SCRIPT ERROR:", completed.stderr)
            self.assertFalse(mailbox.exists())
            self.assertFalse((Path(directory) / ".gdignore").exists())


class ProcessTest(unittest.TestCase):
    def test_owned_start_attach_stop(self):
        from game_process import GameProcess
        with tempfile.TemporaryDirectory() as directory:
            mailbox = Path(directory) / "mailbox"
            owner = GameProcess(ROOT, GODOT, mailbox)
            observer = GameProcess(ROOT, GODOT, mailbox)
            try:
                result = owner.start({"headless": True})
                self.assertTrue(result["ok"], result)
                owned = owner.process
                result = observer.start({"headless": True})
                self.assertTrue(result["ok"], result)
                self.assertIn("既に", result["message"])
                self.assertIsNone(observer.process)
                observer.stop()
                self.assertIsNone(owned.poll())
                self.assertTrue((ROOT / "DebugOutput/game.log").exists())
            finally:
                owner.stop()
            self.assertIsNotNone(owned.poll())


class LifetimeTest(HeadlessGame):
    def test_target_disappears_between_steps(self):
        result = self.call("act", steps=[{"click": "Destroy"}, {"click": "Click"}], readyTimeoutMs=50)
        self.assertFalse(result["ok"])
        self.assertTrue(self.call("ping")["ok"])


class RegressionTest(unittest.TestCase):
    def test_godot_regressions(self):
        result = subprocess.run([GODOT, "--headless", "--path", str(ROOT), "--log-file", str(ROOT / "DebugOutput/regression.log"), "--script", "tests/regression.gd"], capture_output=True, text=True, timeout=20)
        self.assertIn("PASS state_error_recovery", result.stdout, result.stdout + result.stderr)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_timeout_removes_request(self):
        with tempfile.TemporaryDirectory() as directory:
            mailbox = Path(directory)
            (mailbox / ".enabled").touch()
            with self.assertRaises(TimeoutError):
                request(mailbox, "ping", {}, .02)
            self.assertEqual(list(mailbox.glob("req-*.json")), [])

    def test_blank_detection(self):
        result = subprocess.run([GODOT, "--headless", "--path", str(ROOT), "--log-file", str(ROOT / "DebugOutput/blank.log"), "--script", "tests/capture_probe.gd"], capture_output=True, text=True, timeout=10)
        self.assertIn("PASS blank_detection", result.stdout, result.stdout + result.stderr)


class StateFailureTest(HeadlessGame):
    scene_arguments = ["res://tests/state_failure.tscn"]

    def test_state_callable_error_does_not_stall_mailbox(self):
        self.assertTrue(self.call("observe")["ok"])
        self.assertTrue(self.call("ping")["ok"])
        self.assertTrue(self.call("observe")["ok"])
        self.assertIn("broken_state", self.call("logs", level="error")["text"])
