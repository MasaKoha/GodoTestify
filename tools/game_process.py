"""このサーバーが起動したゲームの寿命だけを管理する。"""
import errno
import hashlib
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid

from game_session import active_game, is_active
from godotestify_client import MAILBOX_RELATIVE_PATH, request


def run_import(command: list, **options) -> subprocess.CompletedProcess:
    """Godot 4.8 は取り込みの途中でまれに強制終了する。その場合だけ 1 回やり直す。"""
    result = subprocess.run(command, **options)
    crashed = result.returncode < 0
    return subprocess.run(command, **options) if crashed else result


def claim_launch(mailbox: Path, name=".launch.lock"):
    """起動準備から停止まで同じファイルをロックする。ファイル自体は削除しない。"""
    stream = (mailbox / name).open("a+b")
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


def claim_preparation(output: Path):
    """別のメールボックスとも共有するビルド成果物と取り込み状態を保護する。"""
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        lock = claim_launch(output, ".prepare.lock")
        if lock is not None:
            return lock
        time.sleep(.1)
    raise TimeoutError("別のサーバーがこのプロジェクトを準備中です")


class GameProcess:
    def __init__(self, project: Path, godot: str, mailbox: Path):
        # C# のソース生成と Godot の読み込みで同じ実体パスを使う。
        self.project = project.resolve()
        self.godot = godot
        self.mailbox = mailbox.resolve()
        self.process = None
        self._mutex = threading.RLock()
        self._launch_lock = None
        self._marker = None
        self._watching = None
        self._exit_log = None
        output = self.project / "DebugOutput"
        if self.mailbox == self.project / MAILBOX_RELATIVE_PATH:
            self.log_path = output / "game.log"
        else:
            suffix = hashlib.sha256(os.fsencode(self.mailbox)).hexdigest()[:16]
            self.log_path = output / f"game-{suffix}.log"

    @property
    def owns_enabled(self) -> bool:
        with self._mutex:
            return self._marker is not None

    def _tail(self) -> str:
        try:
            with self.log_path.open("rb") as stream:
                stream.seek(max(0, self.log_path.stat().st_size - 32000))
                return stream.read().decode("utf-8", errors="replace")[-8000:]
        except OSError:
            return ""

    def start(self, arguments: dict) -> dict:
        allowed = {"headless": bool, "scene": str, "resolution": str}
        for key, value in arguments.items():
            if key not in allowed or type(value) is not allowed[key]:
                return {"ok": False, "message": "候補: headless(bool), scene(str), resolution(str)"}
        with self._mutex:
            try:
                self.mailbox.mkdir(parents=True, exist_ok=True)
                return self._attach(arguments)
            except (OSError, subprocess.TimeoutExpired, ValueError) as error:
                return {"ok": False, "message": str(error), "log": self._tail()}

    def _attach(self, arguments: dict) -> dict:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.process is not None and self.process.poll() is not None:
                self.stop()
            if self._launch_lock is None:
                self._launch_lock = claim_launch(self.mailbox)
            if self._launch_lock is not None and self.process is None:
                return self._start_or_attach(arguments)
            if not (self.mailbox / ".enabled").is_file():
                time.sleep(.05)
            elif self._ping(.3):
                return self._connected()
        return self._unresponsive()

    def _start_or_attach(self, arguments: dict) -> dict:
        keep_marker = False
        try:
            existed = self._enable()
            busy = existed and any(self.mailbox.glob("req-*.json"))
            # 手動起動で Autoload が登録されるまでの時間も待つ。
            if self._probe(existed):
                if self.owns_enabled:
                    record = active_game(self.mailbox)
                    if record is not None:
                        self._watch(record)
                        keep_marker = True
                return self._connected()
            if busy or active_game(self.mailbox) is not None:
                keep_marker = self._watching is not None
                return self._unresponsive()
            return self._launch(arguments)
        finally:
            if self.process is None and not keep_marker:
                self._release()

    def _enable(self) -> bool:
        marker = self.mailbox / ".enabled"
        try:
            with marker.open("xb"):
                self._marker = marker.lstat()
            return False
        except FileExistsError:
            return True

    def _probe(self, existed: bool) -> bool:
        if not existed:
            return bool(self._ping(.5))
        for _ in range(10):
            if self._ping(.3):
                return True
        return False

    def _ping(self, timeout: float):
        try:
            response = request(self.mailbox, "ping", {}, timeout)
            return response if response["ok"] else None
        except (TimeoutError, FileNotFoundError):
            # 起動直後の古い要求の掃除と重なる場合もある。
            return None
        except ValueError:
            if not (self.mailbox / ".enabled").is_file():
                return None
            raise

    def _connected(self) -> dict:
        return {"ok": True, "message": "このメールボックスのゲームは既に動いています"}

    def _unresponsive(self) -> dict:
        return {"ok": False, "message": "起動中または起動済みのゲームが応答しません。game_start を再試行してください"}

    def _prepare(self, output: Path, stream, environment: dict) -> bool:
        projects = sorted(self.project.glob("*.csproj"))
        cache = self.project / ".godot"
        pending = output / ".import-pending"
        options = dict(cwd=self.project, env=environment, stdout=stream,
                       stderr=subprocess.STDOUT, timeout=180)
        for project in projects:
            if subprocess.run(["dotnet", "build", str(project)], **options).returncode:
                return False
        if pending.exists() or not cache.is_dir() or (projects and not (cache / "imported").is_dir()):
            # imported は取り込みの途中でできる。中断や異常終了後は必ずやり直す。
            pending.touch()
            command = [self.godot, "--headless", "--path", str(self.project), "--import"]
            if run_import(command, **options).returncode:
                return False
            pending.unlink()
        return True

    def _launch(self, arguments: dict) -> dict:
        output = self.log_path.parent
        output.mkdir(exist_ok=True)
        (output / ".gdignore").touch()
        environment = dict(os.environ, GODOTESTIFY_MAILBOX=str(self.mailbox))
        with self.log_path.open("w", encoding="utf-8") as stream:
            with claim_preparation(output):
                if not self._prepare(output, stream, environment):
                    stream.flush()
                    return {"ok": False, "message": "起動の準備に失敗しました", "log": self._tail()}
            if active_game(self.mailbox) is not None:
                return self._unresponsive()
            command = [self.godot, "--path", str(self.project)]
            if arguments.get("headless", True):
                command.append("--headless")
            if "resolution" in arguments:
                command.extend(["--resolution", arguments["resolution"]])
            if "scene" in arguments:
                command.append(arguments["scene"])
            launch_id = uuid.uuid4().hex
            environment["GODOTESTIFY_LAUNCH_ID"] = launch_id
            self.process = subprocess.Popen(command, cwd=self.project, env=environment,
                                            stdout=stream, stderr=subprocess.STDOUT)
        return self._confirm_launch(launch_id)

    def _confirm_launch(self, launch_id: str) -> dict:
        deadline = time.monotonic() + 30
        try:
            while self.process.poll() is None and time.monotonic() < deadline:
                response = self._ping(.3)
                if not response:
                    continue
                if not self._matches_launch(response.get("pid"), launch_id):
                    self.stop()
                    return {"ok": False, "message": "別のゲームが起動確認に応答しました"}
                self._watch(self.process)
                return response
        except BaseException:
            self.stop()
            raise
        self.stop()
        return {"ok": False, "message": "ゲームが起動しませんでした", "log": self._tail()}

    def _matches_launch(self, pid, launch_id: str) -> bool:
        if type(pid) is not int or pid <= 0:
            return False
        # ラッパーを介したときも、今回の子にだけ渡した識別子で照合する。
        record = self.mailbox / f".game-{pid}-{launch_id}"
        if pid != self.process.pid and not record.is_file():
            return False
        return active_game(self.mailbox, exclude=record) is None

    def _watch(self, target):
        if target == self._watching:
            return
        self._watching = target
        threading.Thread(target=self._monitor, args=(target,), daemon=True).start()

    def _monitor(self, target):
        # 子の回収と停止を直列化し、PID が再利用される隙間でシグナルを送らない。
        while True:
            time.sleep(.1)
            with self._mutex:
                if self._watching is not target:
                    return
                if self.process is target:
                    if target.poll() is None:
                        continue
                    self._exit_log = self._tail()
                elif self.process is not None:
                    return
                elif is_active(target):
                    continue
                self._release()
                return

    def check_alive(self):
        with self._mutex:
            if self.process is not None and self.process.poll() is not None:
                if self._exit_log is None:
                    self._exit_log = self._tail()
                self._release()
                raise RuntimeError("ゲームが終了しました。game_start で起動してください。\n" + self._exit_log)

    def _release(self):
        self._watching = None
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
        with self._mutex:
            process = self.process
            if process is None:
                self._release()
                return {"ok": True, "message": "このサーバーが起動したゲームはありません"}
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            self.process = None
            self._exit_log = None
            self._release()
            return {"ok": True, "message": "ゲームを停止しました"}
