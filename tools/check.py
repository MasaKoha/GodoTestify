#!/usr/bin/env python3
"""両版の Godot と書式、lint、結合テストをまとめて実行する。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys

from game_process import run_import

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    failures = []

    def run(command, label, environment=None):
        try:
            execute = run_import if "--import" in command else subprocess.run
            completed = execute(command, cwd=ROOT, env=environment, capture_output=True, text=True, timeout=240)
            output = completed.stdout + completed.stderr
            failed = completed.returncode != 0 or "ERROR:" in output
        except (OSError, subprocess.TimeoutExpired) as error:
            output, failed = str(error), True
        print(("FAIL " if failed else "OK ") + label, flush=True)
        if failed:
            failures.append(label)
        if failed or "unittest" in command or "tests/check_dotnet.py" in command:
            print(output, flush=True)

    scripts = sorted(str(path.relative_to(ROOT)) for folder in ("addons", "sample", "tests") for path in (ROOT / folder).rglob("*.gd"))
    for name in ("gdformat", "gdlint"):
        executable = shutil.which(name) or str(Path.home() / "Library/Python/3.9/bin" / name)
        run([executable] + (["--check"] if name == "gdformat" else []) + scripts, name)
    for suffix, default in (("47", "/Applications/Godot.app/Contents/MacOS/Godot"), ("48", "/Applications/Godot-4.8.app/Contents/MacOS/Godot")):
        version = ".".join(suffix)
        dotnet = os.environ.get("GODOT_DOTNET_" + suffix)
        if not dotnet:
            print(f"SKIP {version} .NET (GODOT_DOTNET_{suffix} 未指定)", flush=True)
        godot = os.environ.get("GODOT_" + suffix, default)
        if not Path(godot).is_file():
            failures.append(godot)
            print("FAIL 見つかりません: " + godot)
            continue
        common = [godot, "--headless", "--log-file", str(ROOT / "DebugOutput/check.log"), "--path", str(ROOT)]
        (ROOT / "DebugOutput").mkdir(exist_ok=True)
        run(common + ["--import"], suffix + " import")
        for script in scripts:
            run(common + ["--check-only", "--script", script], suffix + " " + script)
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], suffix + " unittest", dict(os.environ, GODOT=godot))
        if dotnet:
            run([sys.executable, "tests/check_dotnet.py", version, dotnet], version + " .NET")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
