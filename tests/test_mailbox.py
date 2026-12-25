"""実際の入力と拒否、寿命、停止中の応答を同じ接続で検査する。"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from godotestify_client import request, write_atomic

GODOT = os.environ.get("GODOT", "/Applications/Godot.app/Contents/MacOS/Godot")


def wait_for_game(mailbox):
    deadline = time.monotonic() + 10
    while True:
        try:
            request(mailbox, "ping", {}, .3)
            break
        except TimeoutError:
            if time.monotonic() >= deadline:
                raise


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
        wait_for_game(cls.mailbox)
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
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.mailbox = Path(temporary.name)

    def game(self, mailbox):
        from game_process import GameProcess
        game = GameProcess(ROOT, GODOT, mailbox)
        self.addCleanup(game.stop)
        return game

    def test_reused_pid_and_logs_in_separate_mailboxes(self):
        first = self.game(self.mailbox / "a")
        second = self.game(self.mailbox / "b")
        began = time.time() - 1
        result = first.start({})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["pid"], first.process.pid)
        with first.log_path.open("a") as stream:
            stream.write("only-first\n")
        second.mailbox.mkdir()
        # 同じ実行ファイルの生きている PID を、開始時刻より古い登録に割り当てる。
        stale = second.mailbox / f".game-{first.process.pid}-{'a' * 32}"
        stale.touch()
        os.utime(stale, (began, began))
        unrelated = second.mailbox / ".game-old-backup"
        unrelated.touch()
        result = second.start({})
        self.assertTrue(result["ok"], result)
        self.assertNotEqual(result["pid"], first.process.pid)
        self.assertTrue(unrelated.exists())
        self.assertNotEqual(first.log_path, second.log_path)
        self.assertNotIn("only-first", second.log_path.read_text())
        self.assertIn("only-first", first.log_path.read_text())
        second.stop()
        self.assertEqual(request(first.mailbox, "ping", {}, 2)["pid"], first.process.pid)
        first.process.terminate()
        first.process.wait(timeout=5)
        with self.assertRaisesRegex(RuntimeError, "only-first"):
            first.check_alive()

    def test_parallel_mailboxes_and_repeated_start_stop(self):
        games = [self.game(self.mailbox / name) for name in ("a", "b")]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda game: game.start({}), games))
            self.assertTrue(all(result["ok"] for result in results), results)
            first, second = games
            child = first.process
            results = list(pool.map(first.start, [{}, {}]))
            self.assertTrue(all(result["ok"] for result in results), results)
            self.assertIs(first.process, child)
            results = list(pool.map(lambda _: first.stop(), range(2)))
            self.assertTrue(all(result["ok"] for result in results), results)
            self.assertIsNotNone(child.poll())
            self.assertTrue(first.start({})["ok"])
            for game in games:
                self.assertEqual(request(game.mailbox, "ping", {}, 2)["pid"], game.process.pid)

    def test_foreign_ping_does_not_confirm_launch(self):
        manual = self.manual_game()
        game = self.game(self.mailbox / "other")
        response = request(self.mailbox, "ping", {}, 2)
        with patch("game_process.request", side_effect=[TimeoutError(), response]):
            result = game.start({})
        self.assertFalse(result["ok"], result)
        self.assertIsNone(game.process)
        self.assertEqual(request(self.mailbox, "ping", {}, 2)["pid"], manual.pid)

    def test_peer_retries_lock_during_owner_stop(self):
        from game_process import claim_launch
        owner, peer = self.game(self.mailbox), self.game(self.mailbox)
        self.assertTrue(owner.start({})["ok"])
        stopping = threading.Event()
        attempted = threading.Event()
        wait = owner.process.wait

        def finish_stop(timeout):
            code = wait(timeout=timeout)
            stopping.set()
            attempted.wait(timeout=3)
            return code

        def claim(*args):
            locked = claim_launch(*args)
            if locked is None:
                attempted.set()
            return locked

        with patch.object(owner.process, "wait", side_effect=finish_stop), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(owner.stop)
            self.assertTrue(stopping.wait(timeout=3))
            with patch("game_process.claim_launch", side_effect=claim):
                result = peer.start({})
            self.assertTrue(pending.result()["ok"])
            self.assertTrue(attempted.is_set())
            self.assertTrue(result["ok"], result)
        self.assertEqual(request(self.mailbox, "ping", {}, 2)["pid"], peer.process.pid)

    def test_simultaneous_start_has_one_owner(self):
        mailbox = self.mailbox
        games = [self.game(mailbox), self.game(mailbox)]
        barrier = threading.Barrier(2)

        def start(game):
            barrier.wait(timeout=5)
            return game.start({})

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(start, games))
        self.assertTrue(all(reply["ok"] for reply in replies), replies)
        owners = [game for game in games if game.process is not None]
        self.assertEqual(len(owners), 1, [game.process.pid for game in owners])
        other = self.game(mailbox / "other")
        self.assertTrue(other.start({})["ok"])
        owners[0].stop()
        self.assertFalse((mailbox / ".enabled").exists())
        self.assertIsNone(other.process.poll())
        self.assertTrue(request(other.mailbox, "ping", {}, 2)["ok"])

    def test_busy_game_is_not_started_twice(self):
        mailbox = self.mailbox
        owner, peer = self.game(mailbox), self.game(mailbox)
        self.assertTrue(owner.start({})["ok"])
        self.check_busy_game(mailbox, peer)
        self.assertIsNone(owner.process.poll())

    def manual_game(self, project=ROOT, wait=True):
        mailbox = self.mailbox
        (mailbox / ".enabled").touch()
        manual = subprocess.Popen(
            [GODOT, "--headless", "--path", str(project), "--log-file", str(mailbox / "manual.log")],
            env=dict(os.environ, GODOTESTIFY_MAILBOX=str(mailbox)), stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT)
        self.addCleanup(manual.wait, timeout=5)
        self.addCleanup(manual.terminate)
        if wait:
            wait_for_game(mailbox)
        return manual

    def test_manual_start_during_synchronous_load(self):
        from game_process import GameProcess
        project = self.mailbox / "project"
        shutil.copytree(ROOT / "addons", project / "addons")
        (project / "project.godot").write_text(
            'config_version=5\n[application]\nrun/main_scene="res://load.tscn"\n'
            '[autoload]\nGodoTestify="*res://addons/godotestify/godotestify.gd"\n')
        (project / "load.tscn").write_text(
            '[gd_scene format=3]\n[ext_resource type="Script" path="res://load.gd" id="1"]\n'
            '[node name="Load" type="Node"]\nscript = ExtResource("1")\n')
        (project / "load.gd").write_text(
            'extends Node\nfunc _ready() -> void:\n'
            '\tFileAccess.open("res://loading", FileAccess.WRITE).close()\n'
            '\tOS.delay_msec(1200)\n')
        manual = self.manual_game(project, wait=False)
        deadline = time.monotonic() + 5
        while not (project / "loading").exists() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue((project / "loading").exists())
        peer = GameProcess(project, GODOT, self.mailbox)
        self.addCleanup(peer.stop)
        result = peer.start({})
        self.assertTrue(result["ok"], result)
        self.assertIsNone(peer.process)
        peer.stop()
        self.assertEqual(request(self.mailbox, "ping", {}, 2)["pid"], manual.pid)

    def test_busy_manual_game_is_not_started_twice(self):
        mailbox = self.mailbox
        marker = mailbox / ".enabled"
        manual = self.manual_game()
        peer = self.game(mailbox)
        self.assertTrue(peer.start({})["ok"])
        self.assertIsNone(peer.process)
        peer.stop()
        self.assertTrue(marker.exists())
        self.check_busy_game(mailbox, peer)
        self.assertIsNone(manual.poll())
        marker.unlink()
        self.assertTrue(peer.start({})["ok"])
        self.assertIsNone(peer.process)
        self.assertTrue(request(mailbox, "ping", {}, 1)["ok"])
        self.check_busy_game(mailbox, peer, removed_on_stop=True)
        self.assertFalse(marker.exists())
        self.assertIsNone(manual.poll())

    def test_restart_after_manual_exit_with_recreated_marker(self):
        manual = self.manual_game()
        (self.mailbox / ".enabled").unlink()
        peer = self.game(self.mailbox)
        self.assertTrue(peer.start({})["ok"])
        self.assertIsNone(peer.process)
        manual.terminate()
        manual.wait(timeout=5)
        result = peer.start({})
        self.assertTrue(result["ok"], result)
        self.assertIsNotNone(peer.process)

    def test_peer_restarts_after_manual_exit_while_attached_server_idle(self):
        manual = self.manual_game()
        (self.mailbox / ".enabled").unlink()
        attached, peer = self.game(self.mailbox), self.game(self.mailbox)
        self.assertTrue(attached.start({})["ok"])
        self.assertTrue(attached.owns_enabled)
        manual.terminate()
        manual.wait(timeout=5)
        result = peer.start({})
        self.assertTrue(result["ok"], result)
        attached.stop()
        self.assertEqual(request(self.mailbox, "ping", {}, 2)["pid"], peer.process.pid)

    @unittest.skipUnless(os.name == "posix", "SIGSTOP が必要")
    def test_suspended_manual_game_without_request(self):
        manual = self.manual_game()
        peer = self.game(self.mailbox)
        manual.send_signal(signal.SIGSTOP)
        try:
            self.assertFalse(list(self.mailbox.glob("req-*.json")))
            result = peer.start({})
            self.assertIsNone(peer.process, result)
            self.assertFalse(result["ok"])
            peer.stop()
        finally:
            manual.send_signal(signal.SIGCONT)
        self.assertIsNone(manual.poll())
        self.assertTrue(request(self.mailbox, "ping", {}, 2)["ok"])

    def check_busy_game(self, mailbox, peer, removed_on_stop=False):
        wait = {"expect": [{"kind": "exists", "target": "Missing"}], "timeoutMs": 1300}
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(request, mailbox, "wait", wait, 4)
            deadline = time.monotonic() + 1
            while not list(mailbox.glob("req-*.json")) and time.monotonic() < deadline:
                time.sleep(.01)
            time.sleep(.1)
            self.assertFalse(pending.done())
            result = peer.start({})
            self.assertIsNone(peer.process)
            self.assertTrue(result["ok"], result)
            self.assertFalse(pending.result()["ok"])
        peer.stop()
        if not removed_on_stop:
            self.assertTrue(request(mailbox, "ping", {}, 1)["ok"])

    def test_restart_while_owner_idle(self):
        owner, peer = self.game(self.mailbox), self.game(self.mailbox)
        self.assertTrue(owner.start({})["ok"])
        child = owner.process
        child.terminate()
        child.wait(timeout=5)
        result = peer.start({})
        self.assertTrue(result["ok"], result)
        self.assertIsNotNone(peer.process)
        owner.stop()
        self.assertTrue(request(self.mailbox, "ping", {}, 2)["ok"])

    def test_restart_after_owner_detects_exit(self):
        mailbox = self.mailbox
        owner, peer = self.game(mailbox), self.game(mailbox)
        self.assertTrue(owner.start({})["ok"])
        owner.process.terminate()
        owner.process.wait(timeout=5)
        with self.assertRaises(RuntimeError):
            owner.check_alive()
        result = peer.start({})
        self.assertTrue(result["ok"], result)
        self.assertIsNotNone(peer.process)
        owner.stop()
        self.assertTrue(request(mailbox, "ping", {}, 2)["ok"])

    def test_replaced_marker_survives_owner_stop(self):
        mailbox = self.mailbox
        owner = self.game(mailbox)
        self.assertTrue(owner.start({})["ok"])
        marker = mailbox / ".enabled"
        marker.rename(mailbox / "previous")
        marker.write_text("manual")
        owner.stop()
        self.assertEqual(marker.read_text(), "manual")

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
                self.assertTrue(owner.log_path.is_file())
            finally:
                owner.stop()
            self.assertIsNotNone(owned.poll())


class InteractionTest(HeadlessGame):
    def test_inflight_timeout_drops_reply(self):
        wait = {"expect": [{"kind": "exists", "target": "Missing"}], "timeoutMs": 550}
        with self.assertRaises(TimeoutError):
            request(self.mailbox, "wait", wait, .25)
        self.assertTrue(self.call("ping")["ok"])
        self.assertEqual(list(self.mailbox.glob("res-*.json")), [])
        self.assertNotIn("要求を削除できません", self.call("logs", level="error")["text"])

    def test_invalid_drag_endpoint(self):
        for endpoint in ("from", "to"):
            drag = {"from": "Click", "to": "Click", "ms": 10, endpoint: ""}
            result = self.act({"drag": drag})
            self.assertFalse(result["ok"], result)

    def test_point_and_keyboard(self):
        for action, count in [({"point": [265, 80]}, 0), ({"point": [95, 80]}, 1),
                              ({"focus": "Click"}, 1), ({"key": "Enter"}, 2)]:
            result = self.act(action, expect=[
                {"kind": "state", "key": "sample.count", "op": "eq", "value": count}])
            self.assertTrue(result["ok"], result)


class LifetimeTest(HeadlessGame):
    def test_target_disappears_between_steps(self):
        result = self.call("act", steps=[{"click": "Destroy"}, {"click": "Click"}], readyTimeoutMs=50)
        self.assertFalse(result["ok"])
        self.assertTrue(self.call("ping")["ok"])


class RegressionTest(unittest.TestCase):
    def test_godot_regressions(self):
        result = subprocess.run([GODOT, "--headless", "--path", str(ROOT), "--log-file", str(ROOT / "DebugOutput/regression.log"), "--script", "tests/regression.gd"], capture_output=True, text=True, timeout=20)
        self.assertIn("PASS state_error_recovery", result.stdout, result.stdout + result.stderr)
        self.assertIn("PASS no_error_after_eviction", result.stdout, result.stdout + result.stderr)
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

    def test_no_error_includes_state_read(self):
        result = self.call("wait", timeoutMs=0, expect=[{"kind": "noError"}])
        self.assertFalse(result["ok"], result)
        self.assertIn("noError", str(result["expectFailures"]))
        self.assertTrue(self.call("ping")["ok"])

    def test_state_callable_error_does_not_stall_mailbox(self):
        self.assertTrue(self.call("observe")["ok"])
        self.assertTrue(self.call("ping")["ok"])
        self.assertTrue(self.call("observe")["ok"])
        self.assertIn("broken_state", self.call("logs", level="error")["text"])
