"""メールボックスに登録されたゲームの生存確認。PID を停止操作には使わない。"""
import ctypes
import errno
import os
from pathlib import Path
import re
import struct
import sys
import time


def _mac_started(pid: int) -> float:
    # sys/proc_info.h の PROC_PIDTBSDINFO。proc_bsdinfo の末尾が開始秒とマイクロ秒。
    library = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    info = ctypes.create_string_buffer(136)
    size = library.proc_pidinfo(pid, 3, 0, info, len(info))
    if size != len(info):
        if ctypes.get_errno() == errno.ESRCH:
            raise ProcessLookupError
        raise OSError("プロセスの開始時刻を取得できません")
    seconds, micros = struct.unpack_from("QQ", info, 120)
    return seconds + micros / 1_000_000


def _linux_started(pid: int) -> float:
    # /proc の comm は空白や括弧を含み得る。末尾の ) 以降は第 3 フィールドから。
    fields = Path(f"/proc/{pid}/stat").read_text(errors="replace").rsplit(")", 1)[1].split()
    if fields[0] == "Z":
        raise ProcessLookupError
    ticks = int(fields[19])
    boot = time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)
    return boot + ticks / os.sysconf("SC_CLK_TCK")


def _windows_started(pid: int) -> float:
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    # PROCESS_QUERY_LIMITED_INFORMATION だけを要求し、停止権限は取得しない。
    handle = wintypes.HANDLE(kernel.OpenProcess(0x1000, False, pid))
    if not handle:
        if ctypes.get_last_error() == 87:
            raise ProcessLookupError
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        times = [ctypes.c_ulonglong() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
            raise ctypes.WinError(ctypes.get_last_error())
        if times[1].value:
            raise ProcessLookupError
        return times[0].value / 10_000_000 - 11644473600
    finally:
        kernel.CloseHandle(handle)


def is_active(record: Path) -> bool:
    """登録後に同じ PID で起動したプロセスは、同名でもこのゲームではない。"""
    try:
        published = record.stat().st_mtime_ns / 1_000_000_000
        pid = int(record.name.split("-")[1])
        if not 0 < pid <= 0x7fffffff:
            return True
        if sys.platform == "darwin":
            return _mac_started(pid) <= published
        if sys.platform == "linux":
            return _linux_started(pid) <= published
        if sys.platform == "win32":
            return _windows_started(pid) <= published
    except (FileNotFoundError, ProcessLookupError):
        return False
    except (OSError, ValueError, IndexError):
        pass
    # 権限不足などで生存を判定できないときは、二重起動を避ける。
    return True


def active_game(mailbox: Path, exclude=None):
    for record in mailbox.glob(".game-*-*"):
        if not re.fullmatch(r"\.game-[1-9][0-9]{0,9}-[0-9a-f]{32}", record.name):
            continue
        if record == exclude or record.is_symlink() or not record.is_file():
            continue
        if is_active(record):
            return record
        # 起動ごとに異なるファイルなので、古い PID が再利用されても新しい登録は消えない。
        record.unlink(missing_ok=True)
    return None
