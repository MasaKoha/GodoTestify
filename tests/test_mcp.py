"""stdio へ JSON-RPC を流し、通知と失敗後の継続を検査する。"""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from game_process import run_import


class ImportTest(unittest.TestCase):
    def test_retry_after_incomplete_import(self):
        from unittest.mock import patch
        from game_process import GameProcess
        for csharp in (False, True):
            with self.subTest(csharp=csharp), tempfile.TemporaryDirectory() as directory:
                project = Path(directory)
                if csharp:
                    (project / "Game.csproj").touch()
                game = GameProcess(project, "unused", project / "box")
                self.addCleanup(game.stop)
                imports = []

                def prepare(command, **options):
                    if "--import" not in command:
                        return subprocess.CompletedProcess(command, 0)
                    imports.append(command)
                    (project / ".godot/imported").mkdir(parents=True, exist_ok=True)
                    if len(imports) == 2:
                        raise subprocess.TimeoutExpired(command, 180)
                    return subprocess.CompletedProcess(command, int(len(imports) == 1))

                pending = project / "DebugOutput/.import-pending"
                with patch("game_process.request", side_effect=TimeoutError), patch(
                    "game_process.subprocess.run", side_effect=prepare
                ), patch("game_process.subprocess.Popen", side_effect=OSError("起動前で検証終了")) as launch:
                    self.assertFalse(game.start({})["ok"])
                    self.assertFalse(game.start({})["ok"])
                    self.assertEqual(len(imports), 2)
                    self.assertTrue(pending.exists())
                    launch.assert_not_called()
                    game.start({})
                    self.assertFalse(pending.exists())
                    game.start({})
                self.assertEqual(len(imports), 3)
                self.assertEqual(launch.call_count, 2)

    def test_import_is_retried_once_only_after_crash(self):
        for first_exit, expected_runs in (("os.abort()", 2), ("sys.exit(1)", 1), ("sys.exit(0)", 1)):
            with self.subTest(first_exit), tempfile.TemporaryDirectory() as directory:
                record = Path(directory) / "runs"
                script = f"import os,sys; open({str(record)!r}, 'a').write('x'); {first_exit}"
                run_import([sys.executable, "-c", script], stderr=subprocess.DEVNULL)
                self.assertEqual(expected_runs, len(record.read_text()))


class McpTest(unittest.TestCase):
    def test_stdio(self):
        with tempfile.TemporaryDirectory() as directory:
            process = subprocess.Popen([sys.executable, str(ROOT / "tools/godotestify_mcp.py"), "--project", str(ROOT), "--mailbox", directory], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            messages = [
                {"method": "initialize", "params": {"protocolVersion": "2025-03-26"}, "id": 1},
                {"method": "notifications/initialized"},
                {"method": "initialize", "params": {"protocolVersion": "future"}, "id": 2},
                {"method": "unknown", "id": 3},
                {"method": "tools/list", "id": 4},
                {"method": "tools/call", "params": {"name": "unknown"}, "id": 5},
                {"method": "tools/call", "params": {"name": "game_stop"}, "id": 6},
                {"method": "ping", "id": 7},
            ]
            data = "{broken\n" + "\n".join(json.dumps(dict(message, jsonrpc="2.0")) for message in messages) + "\n"
            output, errors = process.communicate(data, timeout=10)
            self.assertEqual(process.returncode, 0, errors)
            results = [json.loads(line) for line in output.splitlines()]
            self.assertEqual(len(results), 8)
            self.assertEqual(results[0]["error"]["code"], -32700)
            by_id = {result["id"]: result for result in results[1:]}
            self.assertEqual(by_id[1]["result"]["protocolVersion"], "2025-03-26")
            self.assertEqual(by_id[2]["result"]["protocolVersion"], "2025-11-25")
            self.assertEqual(by_id[3]["error"]["code"], -32601)
            self.assertEqual(len(by_id[4]["result"]["tools"]), 11)
            self.assertTrue(by_id[5]["result"]["isError"])
            self.assertEqual(by_id[7]["result"], {})

    def test_image_content(self):
        sys.path.insert(0, str(ROOT / "tools"))
        from godotestify_mcp import Server
        with tempfile.TemporaryDirectory() as directory:
            mailbox = Path(directory)
            (mailbox / ".enabled").touch()
            image = mailbox / "image.png"
            image.write_bytes(b"image-content")
            def respond():
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    for path in mailbox.glob("req-*.json"):
                        response = path.with_name(path.name.replace("req-", "res-"))
                        payload = json.loads(path.read_text())
                        path.unlink()
                        response.write_text(json.dumps({"ok": True, **({"path": str(image)} if payload["op"] == "capture" else {})}))
                        if payload["op"] == "capture":
                            return
                    time.sleep(0.01)
            thread = threading.Thread(target=respond)
            thread.start()
            result = Server(ROOT, "unused", mailbox).call("capture", {})
            thread.join(timeout=4)
            self.assertEqual(result["content"][1]["type"], "image")
            self.assertEqual(base64.b64decode(result["content"][1]["data"]), b"image-content")


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "tools"))

    def test_failed_build_releases_only_own_marker(self):
        from unittest.mock import patch
        from game_process import GameProcess
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "Broken.csproj").touch()
            marker = project / ".enabled"
            game = GameProcess(project, "unused", project)
            self.addCleanup(game.stop)
            with patch("game_process.request", side_effect=TimeoutError), patch(
                "game_process.subprocess.run", return_value=subprocess.CompletedProcess([], 1)
            ):
                self.assertFalse(game.start({})["ok"])
                self.assertFalse(marker.exists())
                marker.write_text("manual")
                self.assertFalse(game.start({})["ok"])
                game.stop()
                self.assertEqual(marker.read_text(), "manual")

    def test_interrupted_call_does_not_leave_queued_click(self):
        from godotestify_client import request
        with tempfile.TemporaryDirectory() as directory:
            mailbox = Path(directory)
            (mailbox / ".enabled").touch()

            def terminate():
                raise SystemExit()

            with self.assertRaises(SystemExit):
                request(mailbox, "act", {"action": {"click": "Click"}}, 10, check_alive=terminate)
            self.assertEqual(list(mailbox.glob("req-*.json")), [])

    def test_short_ping_and_budget(self):
        from unittest.mock import patch
        from godotestify_mcp import Server
        with tempfile.TemporaryDirectory() as directory:
            server = Server(ROOT, "unused", Path(directory))
            calls = []
            def respond(mailbox, op, args, timeout, **kwargs):
                calls.append((op, timeout))
                return {"ok": True}
            with patch("godotestify_mcp.request", side_effect=respond):
                server.call("act", {"steps": [{"input": "x", "ms": 10000}, {"key": "A"}], "readyTimeoutMs": 20000, "settleTimeoutMs": 30000})
            self.assertEqual(calls[0], ("ping", 3))
            self.assertGreaterEqual(calls[1][1], 80)
            self.assertLess(calls[1][1], 100)

    def test_dead_game_fails_immediately(self):
        from unittest.mock import Mock, patch
        from godotestify_mcp import Server
        with tempfile.TemporaryDirectory() as directory:
            server = Server(ROOT, "unused", Path(directory))
            server.game.process = Mock()
            server.game.process.poll.return_value = 11
            with patch("godotestify_mcp.request", side_effect=AssertionError("dead process requested")):
                result = server.call("observe", {})
            self.assertTrue(result["isError"])
            self.assertIn("終了", result["content"][0]["text"])

    def test_prepare_build_before_import_and_owned_marker(self):
        from unittest.mock import Mock, patch
        from game_process import GameProcess
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "Game.csproj").touch()
            mailbox = project / "mailbox"
            game = GameProcess(project, "godot", mailbox)
            commands = []
            def prepare(command, **kwargs):
                commands.append(command)
                kwargs["stdout"].write("ERROR: text is not an exit status\n")
                kwargs["stdout"].flush()
                return Mock(returncode=0)
            process = Mock(pid=123)
            process.poll.return_value = None
            with patch("game_process.request", side_effect=[TimeoutError(), {"ok": True, "pid": process.pid}]), patch("game_process.subprocess.run", side_effect=prepare), patch("game_process.subprocess.Popen", return_value=process):
                self.assertTrue(game.start({"headless": True})["ok"])
                self.assertEqual(commands[0], ["dotnet", "build", str(project.resolve() / "Game.csproj")])
                self.assertEqual(commands[1], ["godot", "--headless", "--path", str(project.resolve()), "--import"])
                self.assertFalse((project / "DebugOutput/.import-pending").exists())
                game.stop()
                self.assertFalse((mailbox / ".enabled").exists())


    def test_crash_during_request_cancels_wait(self):
        from unittest.mock import Mock
        from game_process import GameProcess
        from godotestify_client import request
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            mailbox = project / "mailbox"
            mailbox.mkdir()
            (mailbox / ".enabled").touch()
            (project / "DebugOutput").mkdir()
            game = GameProcess(project, "unused", mailbox)
            game.log_path.write_text("crash-tail")
            game.process = Mock()
            game.process.poll.side_effect = [None, -11]
            began = time.monotonic()
            with self.assertRaisesRegex(RuntimeError, "crash-tail"):
                request(mailbox, "observe", {}, 60, check_alive=game.check_alive)
            self.assertLess(time.monotonic() - began, .5)
            self.assertEqual(list(mailbox.glob("req-*.json")), [])
            game.process.poll.side_effect = None
            game.process.poll.return_value = -11
            game.stop()
            self.assertTrue((mailbox / ".enabled").exists())
