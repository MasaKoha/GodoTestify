"""指定した Godot .NET 同梱の SDK だけで新規プロジェクトを起動する。"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from godotestify_mcp import Server


def make_project(project, godot):
    resources = godot.parent.parent / "Resources" if sys.platform == "darwin" else godot.parent
    sharp = resources / "GodotSharp"
    packages = sharp / "Tools/nupkgs"
    sdk, = packages.glob("Godot.NET.Sdk.*.nupkg")
    version = sdk.stem[len("Godot.NET.Sdk."):]
    runtime = sharp / "Api/Debug/GodotPlugins.runtimeconfig.json"
    framework = json.loads(runtime.read_text())["runtimeOptions"]["tfm"]
    shutil.copytree(ROOT / "addons/godotestify", project / "addons/godotestify")
    for name in ("main.tscn", "Counter.cs"):
        shutil.copy(ROOT / "tests/dotnet" / name, project)
    (project / "project.godot").write_text('''config_version=5
[application]
config/name="Counter"
run/main_scene="res://main.tscn"
config/features=PackedStringArray("4.7", "C#", "GL Compatibility")
[autoload]
GodoTestify="*res://addons/godotestify/godotestify.gd"
[display]
window/size/viewport_width=960
window/size/viewport_height=720
window/stretch/mode="canvas_items"
[dotnet]
project/assembly_name="Counter"
[rendering]
renderer/rendering_method="gl_compatibility"
''')
    (project / "Counter.csproj").write_text(f'''<Project Sdk="Godot.NET.Sdk/{version}">
  <PropertyGroup>
    <TargetFramework>{framework}</TargetFramework>
    <EnableDynamicLoading>true</EnableDynamicLoading>
    <Nullable>enable</Nullable>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
  </PropertyGroup>
</Project>
''')
    (project / "NuGet.Config").write_text(f'''<configuration>
  <packageSources><clear/><add key="Godot" value={quoteattr(str(packages))}/></packageSources>
</configuration>
''')
    print(f"SDK={version} framework={framework} project={project}", flush=True)


class DotnetTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="godotestify-dotnet-")
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name).resolve()
        environment = patch.dict(
            os.environ, HOME=str(home), CFFIXED_USER_HOME=str(home), DOTNET_CLI_HOME=str(home),
            DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="true",
            NUGET_PACKAGES=str(home / "packages"), NUGET_HTTP_CACHE_PATH=str(home / "http-cache"),
            UseSharedCompilation="false", MSBUILDDISABLENODEREUSE="1")
        environment.start()
        self.addCleanup(environment.stop)

        self.godot = options.godot.resolve()
        self.version = subprocess.check_output([self.godot, "--version"], text=True, timeout=10).strip()
        self.assertTrue(self.version.startswith(options.version + ".") and ".mono." in self.version,
                        f"Godot .NET {options.version} が必要です。検出した版は {self.version} です")
        project = home / "game"
        project.mkdir()
        if os.name == "posix":
            # macOS の /tmp と同様、シンボリックリンク越しの初回ビルドも検査する。
            (home / "link").symlink_to(project, target_is_directory=True)
            project = home / "link"
        make_project(project, self.godot)
        self.project = project
        self.mailbox = project / "DebugOutput/agent-mailbox"
        self.owner = Server(project, str(self.godot), self.mailbox)
        self.addCleanup(self.show_log)
        self.addCleanup(self.owner.game.stop)
        self.assertFalse((project / ".godot").exists())

    def show_log(self):
        log = self.project / "DebugOutput/game.log"
        if log.exists():
            output = log.read_text(errors="replace")
            print(output, flush=True)
            self.assertNotIn("ERROR:", output)

    def test_retry_after_failed_build_imports_resources(self):
        broken = self.project / "Broken.cs"
        broken.write_text("#error intentional\n")
        (self.project / "fixture.csv").write_text("keys,en,ja\nTEST,example,example\n")
        failure = self.call("game_start", success=False)
        self.assertIn("CS1029", failure["log"])
        self.assertIsNone(self.owner.game.process)
        self.assertFalse((self.mailbox / ".enabled").exists())
        broken.unlink()
        self.call("game_start")
        self.assertTrue((self.project / "fixture.en.translation").is_file())
        self.assertIn("sample.count=0", self.call("observe")["text"])
        self.call("game_stop")

    def test_cold_start_and_reconnect(self):
        self.call("game_start", headless=True)
        process = self.owner.game.process
        self.assertIsNotNone(process)
        print(f"Godot={self.version} PID={process.pid}", flush=True)
        self.assertTrue((self.project / ".godot/mono/temp/bin/Debug/Counter.dll").is_file())
        self.assertTrue((self.project / ".godot/global_script_class_cache.cfg").is_file())
        ping = self.call("ping")
        self.assertTrue(ping["headless"])
        self.assertEqual(ping["project"], "Counter")
        self.assertIn("sample.count=0", self.call("observe")["text"])
        refused = self.call("act", success=False, action={"click": "Disabled"}, readyTimeoutMs=50)
        self.assertIn("disabled", refused["message"])
        self.assertIn("sample.count=0", refused["text"])
        self.call("act", action={"click": "Click"}, expect=[
            {"kind": "state", "key": "sample.count", "op": "eq", "value": 1},
            {"kind": "textVisible", "value": "Count: 1"}, {"kind": "noError"}])
        self.reconnect()
        self.assertIsNone(process.poll())
        self.assertIn("sample.count=1", self.call("observe")["text"])
        self.call("game_stop")
        self.assertIsNotNone(process.poll())
        self.assertFalse((self.mailbox / ".enabled").exists())
        print(f"PID={process.pid} exit={process.returncode} marker=removed", flush=True)

    def call(self, name, success=True, **arguments):
        response = self.owner.call(name, arguments)
        text = response["content"][0]["text"]
        self.assertEqual(not response["isError"], success, text)
        result = json.loads(text)
        print("owner", name, result, flush=True)
        return result

    def reconnect(self):
        calls = ("game_start", "observe", "game_stop")
        messages = [json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                                "params": {"name": name}}) for i, name in enumerate(calls)]
        command = [sys.executable, str(ROOT / "tools/godotestify_mcp.py"), "--project", str(self.project),
                   "--godot", str(self.godot), "--mailbox", str(self.mailbox)]
        completed = subprocess.run(command, input="\n".join(messages) + "\n", capture_output=True,
                                   text=True, timeout=30, check=True)
        replies = [json.loads(line) for line in completed.stdout.splitlines()]
        self.assertEqual([item["id"] for item in replies], [0, 1, 2], completed.stderr)
        for reply in replies:
            self.assertFalse(reply["result"]["isError"], reply)
        texts = [item["result"]["content"][0]["text"] for item in replies]
        print("peer", texts, flush=True)
        self.assertIn("既に", texts[0])
        self.assertIn("sample.count=1", texts[1])
        self.assertIn("ありません", texts[2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=("4.7", "4.8"))
    parser.add_argument("godot", type=Path)
    options = parser.parse_args()
    unittest.main(argv=[sys.argv[0], "-v"])
