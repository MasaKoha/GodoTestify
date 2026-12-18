"""このサーバーが起動したゲームの寿命だけを管理する。"""
import os
from pathlib import Path
import subprocess
import time

from godotestify_client import request


def run_import(command: list, **options) -> subprocess.CompletedProcess:
    """Godot 4.8 は取り込みの途中でまれに強制終了する。その場合だけ 1 回やり直す。"""
    result = subprocess.run(command, **options)
    crashed = result.returncode < 0
    return subprocess.run(command, **options) if crashed else result


class GameProcess:
    def __init__(self, project: Path, godot: str, mailbox: Path):
        self.project = project
        self.godot = godot
        self.mailbox = mailbox
        self.process = None
        self.owns_enabled = False

    def _tail(self) -> str:
        path = self.project / "DebugOutput/game.log"
        return path.read_text(encoding="utf-8", errors="replace")[-8000:] if path.exists() else ""

    def start(self, arguments: dict) -> dict:
        try:
            return self._start(arguments)
        except (OSError, subprocess.TimeoutExpired, ValueError) as error:
            self.stop()
            return {"ok": False, "message": str(error), "log": self._tail()}

    def _start(self, arguments: dict) -> dict:
        allowed = {"headless": bool, "scene": str, "resolution": str}
        for key, value in arguments.items():
            if key not in allowed or type(value) is not allowed[key]:
                return {"ok": False, "message": "候補: headless(bool), scene(str), resolution(str)"}
        self.mailbox.mkdir(parents=True, exist_ok=True)
        marker = self.mailbox / ".enabled"
        if not marker.exists():
            marker.touch()
            self.owns_enabled = True
        try:
            response = request(self.mailbox, "ping", {}, 0.5)
            if response["ok"]:
                return {"ok": True, "message": "このメールボックスのゲームは既に動いています"}
        except TimeoutError:
            pass
        if self.process is not None and self.process.poll() is None:
            return {"ok": False, "message": "起動済みプロセスが応答しません", "log": self._tail()}
        output = self.project / "DebugOutput"
        output.mkdir(exist_ok=True)
        (output / ".gdignore").touch()
        environment = dict(os.environ, GODOTESTIFY_MAILBOX=str(self.mailbox))
        with (output / "game.log").open("w", encoding="utf-8") as stream:
            preparations = []
            for project_file in sorted(self.project.glob("*.csproj")):
                preparations.append(["dotnet", "build", str(project_file)])
            if not (self.project / ".godot").is_dir():
                preparations.append([self.godot, "--headless", "--path", str(self.project), "--import"])
            for command in preparations:
                run = run_import if "--import" in command else subprocess.run
                result = run(command, cwd=self.project, env=environment,
                             stdout=stream, stderr=subprocess.STDOUT, timeout=180)
                stream.flush()
                if result.returncode:
                    return {"ok": False, "message": "起動の準備に失敗しました", "log": self._tail()}
            command = [self.godot, "--path", str(self.project)]
            if arguments.get("headless", True):
                command.append("--headless")
            if "resolution" in arguments:
                command.extend(["--resolution", arguments["resolution"]])
            if "scene" in arguments:
                command.append(arguments["scene"])
            self.process = subprocess.Popen(command, cwd=self.project, env=environment,
                                            stdout=stream, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 30
        while self.process.poll() is None and time.monotonic() < deadline:
            try:
                response = request(self.mailbox, "ping", {}, 0.3)
                if response["ok"]:
                    return response
            except TimeoutError:
                pass
        self.stop()
        return {"ok": False, "message": "ゲームが起動しませんでした", "log": self._tail()}

    def check_alive(self):
        if self.process is not None and self.process.poll() is not None:
            raise RuntimeError("ゲームが終了しました。game_start で起動してください。\n" + self._tail())

    def stop(self) -> dict:
        if self.owns_enabled:
            (self.mailbox / ".enabled").unlink(missing_ok=True)
            self.owns_enabled = False
        if self.process is None:
            return {"ok": True, "message": "このサーバーが起動したゲームはありません"}
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.process = None
        return {"ok": True, "message": "ゲームを停止しました"}
