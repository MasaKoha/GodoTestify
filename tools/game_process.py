"""このサーバーが起動したゲームの寿命だけを管理する。"""
import errno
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


def claim_launch(mailbox: Path):
    """起動準備から停止まで同じファイルをロックする。ファイル自体は削除しない。"""
    stream = (mailbox / ".launch.lock").open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        stream.close()
        if error.errno in (errno.EACCES, errno.EAGAIN):
            return None
        raise
    return stream


class GameProcess:
    def __init__(self, project: Path, godot: str, mailbox: Path):
        # C# のソース生成と Godot の読み込みで同じ実体パスを使う。
        self.project = project.resolve()
        self.godot = godot
        self.mailbox = mailbox.resolve()
        self.process = None
        self._launch_lock = None
        self._marker = None

    @property
    def owns_enabled(self) -> bool:
        return self._marker is not None

    def _tail(self) -> str:
        path = self.project / "DebugOutput/game.log"
        return path.read_text(encoding="utf-8", errors="replace")[-8000:] if path.exists() else ""

    def start(self, arguments: dict) -> dict:
        allowed = {"headless": bool, "scene": str, "resolution": str}
        for key, value in arguments.items():
            if key not in allowed or type(value) is not allowed[key]:
                return {"ok": False, "message": "候補: headless(bool), scene(str), resolution(str)"}
        try:
            if self.process is not None and self.process.poll() is not None:
                self.stop()
            if self._launch_lock is not None:
                return self._attach()
            self.mailbox.mkdir(parents=True, exist_ok=True)
            self._launch_lock = claim_launch(self.mailbox)
            if self._launch_lock is None:
                return self._attach()
            return self._start_or_attach(arguments)
        except (OSError, subprocess.TimeoutExpired, ValueError) as error:
            return {"ok": False, "message": str(error), "log": self._tail()}

    def _start_or_attach(self, arguments: dict) -> dict:
        attached = False
        try:
            self._enable()
            # 手動起動でも、別の要求が処理中なら短い ping だけで停止と判断しない。
            if not self.owns_enabled and any(self.mailbox.glob("req-*.json")):
                return self._attach()
            if self._ping(0.5):
                attached = True
                return self._connected()
            return self._launch(arguments)
        finally:
            if self.process is None and not (attached and self.owns_enabled):
                self._release()

    def _enable(self):
        marker = self.mailbox / ".enabled"
        try:
            with marker.open("xb"):
                self._marker = marker.lstat()
        except FileExistsError:
            pass

    def _ping(self, timeout: float):
        try:
            response = request(self.mailbox, "ping", {}, timeout)
            return response if response["ok"] else None
        except (TimeoutError, FileNotFoundError):
            # 起動直後の古い要求の掃除と重なる場合もある。
            return None

    def _connected(self) -> dict:
        return {"ok": True, "message": "このメールボックスのゲームは既に動いています"}

    def _attach(self) -> dict:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if not (self.mailbox / ".enabled").is_file():
                time.sleep(.05)
            elif self._ping(.3):
                return self._connected()
        return {"ok": False, "message": "起動中または起動済みのゲームが応答しません。game_start を再試行してください"}

    def _launch(self, arguments: dict) -> dict:
        output = self.project / "DebugOutput"
        output.mkdir(exist_ok=True)
        (output / ".gdignore").touch()
        environment = dict(os.environ, GODOTESTIFY_MAILBOX=str(self.mailbox))
        with (output / "game.log").open("w", encoding="utf-8") as stream:
            projects = sorted(self.project.glob("*.csproj"))
            preparations = [["dotnet", "build", str(path)] for path in projects]
            # ビルドだけで .godot/mono ができる。初回の失敗後も取り込みを省かない。
            cache = self.project / ".godot"
            if not cache.is_dir() or (projects and not (cache / "imported").is_dir()):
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
        try:
            while self.process.poll() is None and time.monotonic() < deadline:
                response = self._ping(0.3)
                if response:
                    return response
        except (OSError, ValueError):
            self.stop()
            raise
        self.stop()
        return {"ok": False, "message": "ゲームが起動しませんでした", "log": self._tail()}

    def check_alive(self):
        if self.process is not None and self.process.poll() is not None:
            self._release()
            raise RuntimeError("ゲームが終了しました。game_start で起動してください。\n" + self._tail())

    def _release(self):
        created = self._marker
        self._marker = None
        try:
            if created is not None:
                marker = self.mailbox / ".enabled"
                current = marker.lstat()
                if os.path.samestat(created, current) and created.st_ctime_ns == current.st_ctime_ns:
                    marker.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        finally:
            if self._launch_lock is not None:
                self._launch_lock.close()
                self._launch_lock = None

    def stop(self) -> dict:
        if self.process is None:
            self._release()
            return {"ok": True, "message": "このサーバーが起動したゲームはありません"}
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.process = None
        self._release()
        return {"ok": True, "message": "ゲームを停止しました"}
