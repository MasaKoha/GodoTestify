#!/usr/bin/env python3
"""GodoTestify の stdio MCP サーバー。標準出力は JSON-RPC 専用。"""
import argparse
import base64
import json
import os
import signal
from pathlib import Path
import sys

from game_process import GameProcess
from godotestify_client import request

PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
OPERATIONS = ("ping", "ops", "observe", "find", "act", "wait", "capture", "logs", "audit")
SCHEMAS = {
    "observe": {"scope": {"enum": ["visible", "all"]}, "diffOnly": {"type": "boolean"}, "capture": {"type": "boolean"}},
    "find": {"label": {"type": "string"}, "kind": {"type": "string"}, "scope": {"enum": ["visible", "all"]}},
    "act": {"action": {"type": "object"}, "steps": {"type": "array", "items": {"type": "object"}}, "expect": {"type": "array", "items": {"type": "object"}}, **{key: {"type": "number", "minimum": 0} for key in ("settleMs", "settleTimeoutMs", "readyTimeoutMs")}, "capture": {"type": "boolean"}},
    "wait": {"expect": {"type": "array", "items": {"type": "object"}}, "timeoutMs": {"type": "number", "minimum": 0}},
    "capture": {"name": {"type": "string"}},
    "logs": {"count": {"type": "integer", "minimum": 0}, "level": {"enum": ["all", "error"]}},
    "game_start": {"headless": {"type": "boolean", "default": True}, "scene": {"type": "string"}, "resolution": {"type": "string"}},
}


ACTION_HELP = 'action または steps の各要素には操作を1つ書く。click:"経路" (button:left/right/middle, double:bool)、point:[x,y]、hover:"経路"、drag:{from:"経路"または[x,y],to:同様,ms:200}、text:"文字" + target:"経路" (append:bool)、key:"Ctrl+A"、input:"アクション名" (ms:0)、focus:"経路"、scroll:"経路" + y:符号付き回数(正=下、負=上)、scrollTo:"経路"、select:"経路" + item:"表示文字"、set:"経路" + value:数値。経路は observe の行、末尾の一部、label:表示文字を使える。複数候補は操作せず失敗。'
EXPECT_HELP = 'expect は {kind:種類,...} の配列。textVisible/textAbsent は value:文字、exists/absent/enabled/disabled/focused/checked/unchecked は target:経路、scene は value:シーン名、state は key:登録名,op:eq/ne/lt/le/gt/ge/contains,value:比較値。changed/noError/auditClean は kind だけ。全条件の成立で成功。'
DESCRIPTIONS = {
    "ping": "ゲームの接続を確かめ、PID・プロジェクト名・シーン名・Godot とプロトコルの版・headless を返す。未起動なら game_start を使う。",
    "ops": "ゲームで使える op の名前を一覧する。",
    "observe": "現在の UI を1要素1行で返す。[型] 経路 「文字」 の後に !disabled=無効、*focused=フォーカス中、checked/unchecked=切り替え状態、blocked:経路=前の要素で中心が覆われている、[clipped]=中心が表示範囲外、hidden=非表示(scope:allのみ)。secretLength は伏せ字欄の文字数。state:登録名=値はゲーム側の登録値。経路を act の対象に使える。",
    "find": "表示文字の部分一致(label)と Godot の型名(kind)で UI を絞り込む。両方を指定すると両条件に合う要素を返す。",
    "act": "UI を操作し、準備待ち→入力→落ち着き待ち→判定→観測を返す。" + ACTION_HELP + EXPECT_HELP + '例: {"action":{"click":"Play"},"expect":[{"kind":"textVisible","value":"Started"},{"kind":"noError"}]}。画面が変わり続ける場合は settled:false。判定失敗は ok:false と expectFailures。',
    "wait": "条件が成立するまで実時間で待つ。" + EXPECT_HELP,
    "capture": "窓あり起動の画面を2フレーム描画後、メールボックス内 shots/ に PNG 保存する。path,width,height,blank と画像を返す。blank はほぼ1色。ヘッドレスでは失敗する。",
    "logs": "ゲームの print・WARNING:・ERROR: の末尾を返す。level:error はエラーだけ。警告は noError の失敗に数えない。",
    "audit": "見えている UI の文字のはみ出し、画面外、同じウィンドウの文字の重なりを返す。スクロール内の見えていない行は対象外。",
    "game_start": "対象プロジェクトを起動し ping を待つ。headless:true(既定)は窓なしで入力と観測を検査するときに使う。撮影する場合は headless:false で窓を開く。C# は対象 csproj を先に dotnet build し、必要なら import する。既に応答するゲームがあれば接続する。ログは DebugOutput/game.log。別のメールボックスを指定すると game-<識別子>.log。",
    "game_stop": "このサーバーが起動したゲームを止め、自分で作った .enabled を削除する。接続しただけのゲームは止めない。",
}
FIELD_HELP = {
    "scope": "visible(既定)は表示中、all は非表示も hidden 付きで返す。",
    "diffOnly": "true は前回の observe から追加した行を +、消えた行を - で返す。既定 false。",
    "capture": "true は観測と同時に PNG を保存して画像も返す。既定 false。窓あり起動が必要。",
    "label": "表示文字に含まれる部分文字列。",
    "kind": "Button、Label など Godot のクラス名。",
    "action": ACTION_HELP,
    "steps": "順に実行する操作の配列。action と片方だけ指定する。" + ACTION_HELP,
    "expect": EXPECT_HELP,
    "settleMs": "観測と位置が変わらない時間(ms)。既定150。",
    "settleTimeoutMs": "落ち着き待ちの上限(ms)。既定2000。超過は settled:false。",
    "readyTimeoutMs": "各操作の対象が表示・有効・中心が範囲内で覆われていない状態になるまでの上限(ms)。既定5000。",
    "timeoutMs": "条件待ちの上限(ms)。既定5000。",
    "name": "拡張子とフォルダを含めない撮影名。既定 capture。shots/<name>.png に保存。",
    "count": "返すログ行数。既定40。",
    "level": "all(既定)は全ログ、error はエラーだけ。",
    "headless": "true(既定)は窓なし。撮影時は false を指定して窓を開く。",
    "scene": "起動するシーンの経路。省略時はプロジェクトの main_scene。",
    "resolution": "起動時の解像度。例: 960x720。",
}
for properties in SCHEMAS.values():
    for field, schema in properties.items():
        schema["description"] = FIELD_HELP[field]
        if "items" in schema:
            schema["items"]["description"] = EXPECT_HELP if field == "expect" else ACTION_HELP


def operation_timeout(name, arguments):
    margin = 5
    if name == "wait":
        return arguments.get("timeoutMs", 5000) / 1000 + margin
    if name == "act":
        steps = arguments.get("steps", [arguments.get("action", {})])
        duration = sum(step.get("ms", 0) + step.get("drag", {}).get("ms", 200) if "drag" in step else step.get("ms", 0) for step in steps)
        return (len(steps) * arguments.get("readyTimeoutMs", 5000) + duration + arguments.get("settleTimeoutMs", 2000)) / 1000 + margin
    return margin + 3


class Server:
    def __init__(self, project: Path, godot: str, mailbox: Path):
        self.mailbox = mailbox
        self.game = GameProcess(project, godot, mailbox)

    def call(self, name: str, arguments: dict) -> dict:
        try:
            if not isinstance(arguments, dict):
                raise ValueError("arguments の候補型: object")
            if name == "game_start":
                result = self.game.start(arguments)
            elif name == "game_stop":
                if arguments:
                    raise ValueError("game_stop は引数を受け取りません")
                result = self.game.stop()
            elif name in OPERATIONS:
                self.game.check_alive()
                try:
                    ready = request(self.mailbox, "ping", {}, 3, check_alive=self.game.check_alive)
                except (TimeoutError, ValueError) as error:
                    raise ValueError("ゲームが応答しません。game_start で起動してください。" ) from error
                if not ready.get("ok"):
                    raise ValueError("ゲームが応答しません。game_start で起動してください。")
                result = request(self.mailbox, name, arguments, operation_timeout(name, arguments), check_alive=self.game.check_alive)
            else:
                raise ValueError("tool の候補: " + ", ".join((*OPERATIONS, "game_start", "game_stop")))
            content = [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]
            if result.get("path") and Path(result["path"]).is_file():
                content.append({"type": "image", "mimeType": "image/png", "data": base64.b64encode(Path(result["path"]).read_bytes()).decode("ascii")})
            return {"content": content, "isError": not result.get("ok", False)}
        except Exception as error:
            return {"content": [{"type": "text", "text": str(error)}], "isError": True}

    def handle(self, message: dict):
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return {"jsonrpc": "2.0", "id": message.get("id") if isinstance(message, dict) else None, "error": {"code": -32600, "message": "Invalid Request"}}
        if "id" not in message:
            return None
        response = {"jsonrpc": "2.0", "id": message["id"]}
        method = message["method"]
        params = message.get("params", {})
        try:
            if not isinstance(params, dict):
                raise ValueError("params must be an object")
            if method == "initialize":
                protocol = params.get("protocolVersion")
                result = {"protocolVersion": protocol if protocol in PROTOCOLS else PROTOCOLS[-1], "capabilities": {"tools": {}}, "serverInfo": {"name": "godotestify", "version": "0.1.0"}}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": [{"name": name, "description": DESCRIPTIONS[name], "inputSchema": {"type": "object", "properties": SCHEMAS.get(name, {}), "additionalProperties": False}} for name in (*OPERATIONS, "game_start", "game_stop")]}
            elif method == "tools/call":
                result = self.call(params.get("name", ""), params.get("arguments", {}))
            else:
                response["error"] = {"code": -32601, "message": "Method not found"}
                return response
            response["result"] = result
        except Exception as error:
            response["error"] = {"code": -32602, "message": str(error)}
        return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--godot", default=os.environ.get("GODOT", "/Applications/Godot.app/Contents/MacOS/Godot"))
    parser.add_argument("--mailbox", type=Path)
    options = parser.parse_args()
    project = options.project.resolve()
    mailbox = (options.mailbox or Path(os.environ.get("GODOTESTIFY_MAILBOX", str(project / "DebugOutput/agent-mailbox")))).resolve()
    server = Server(project, options.godot, mailbox)
    def terminate(_signal, _frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, terminate)
    try:
        for line in sys.stdin:
            try:
                response = server.handle(json.loads(line))
            except (ValueError, TypeError):
                response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            if response is not None:
                print(json.dumps(response, ensure_ascii=False), flush=True)
    finally:
        server.game.stop()


if __name__ == "__main__":
    main()
