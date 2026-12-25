# GodoTestify

Godot の UI を AI から操作し、表示とゲームの値を確かめるためのアドオンです。
スクリーンショットだけでは分からない無効なボタン、画面外の項目、入力のフォーカスを文字で読み取ります。
対象が複数ある場合や、別の要素に覆われている場合は、操作を止めて理由を返します。

Godot 4.7 以降の `Control` が対象です。Python は 3.9 以降の標準ライブラリだけで動きます。

## 入れ方

1. `addons/godotestify/` をゲームのプロジェクトへコピーします。
2. Godot の「プロジェクト設定 → プラグイン」で GodoTestify を有効にします。自動読み込みが登録されます。
3. ゲームの `.gitignore` に `DebugOutput/` を加えます。

デバッグビルドで、起動時にメールボックスの `.enabled` がある場合だけ動きます。
通常の起動や配布用ビルドでは、アドオンは要求を監視せず、ファイルも作りません。

## MCP に登録する

このリポジトリのツールを使い、`--project` に操作するゲームを指定します。
パスは環境に合わせて置き換えてください。

```sh
claude mcp add --scope user godotestify -- python3 /path/to/GodoTestify/tools/godotestify_mcp.py --project /path/to/game --godot /Applications/Godot.app/Contents/MacOS/Godot
```

`--godot` を省く場合は環境変数 `GODOT`、なければ上記の実行ファイルを使います。
C# のゲームには .NET 版の Godot を指定します。

AI にはたとえば次のように依頼できます。

> game_start でヘッドレス起動し、observe で画面を読んでください。
> Disabled が操作できないことを確認してから、Click を押して sample.count が増えることを確かめてください。

`game_start` は `.enabled` を置き、同じメールボックスで応答するゲームがあれば再接続します。
同じメールボックスに複数のサーバーが同時に接続しても、ゲームの起動は1回だけです。
手動起動したゲームが読み込み中やデバッガで停止中なら、応答できるようになってから `game_start` を再実行してください。
ゲームを閉じた後はどのサーバーからでも `game_start` で起動できます。

新規起動では各 `*.csproj` を `dotnet build` でビルドし、初回は `--headless --path <project> --import` でリソースを取り込みます。
初回のビルドや取り込みに失敗した場合は次回の起動時に取り込みます。
起動成功時の応答はゲームの PID を含む `ping` の結果です。
ログは `DebugOutput/game.log` に出力します。別のメールボックスを指定した場合は同じフォルダに `game-<識別子>.log` を作ります。

`game_stop` とサーバー終了時に止めるのは、そのサーバーが起動したゲームだけです。
再接続側を止めてもゲームは動き続けます。
起動失敗時と停止時にはサーバーが作った `.enabled` を削除し、元からあったファイルや差し替えたファイルは残します。

## 観測の実例

この見本を Godot 4.7.2 のヘッドレス起動で観測した実際の出力です。

```text
scene=Main size=960x720 focus=
[Label] Status 「Ready」
[Button] Click 「Count」 unchecked
[Button] Disabled 「Disabled」 !disabled
[Button] Covered 「Covered」 blocked:Cover
[Button] DuplicateOne 「Duplicate」
[Button] DuplicateTwo 「Duplicate」
[Button] Pause 「Pause」
[Button] Freeze 「Freeze」
[Button] Animate 「Animate」
[Button] Error 「Error」
[Button] DialogButton 「Dialog」
[Button] Switch 「Switch」
[Button] Destroy 「Destroy」
[LineEdit] Input 「hello」
[LineEdit] Secret secretLength=19
[HSlider] Slider value=20.0 min=0.0 max=100.0
[OptionButton] Choices 「First」
[TabBar] Tabs 「One | Two」
[Label] Moving 「Stopped」
[Button] Scroll/Rows/Row0 「Row 0」
[Button] Scroll/Rows/Row1 「Row 1」
[Button] Scroll/Rows/Row2 「Row 2」
[Button] Scroll/Rows/Row3 「Row 3」
[Button] Scroll/Rows/Row4 「Row 4」 [clipped]
[Button] Scroll/Rows/Row5 「Row 5」 [clipped]
[Button] Scroll/Rows/Row6 「Row 6」 [clipped]
[Button] Scroll/Rows/Row7 「Row 7」 [clipped]
[Button] Scroll/Rows/Row8 「Row 8」 [clipped]
[Button] Scroll/Rows/Row9 「Row 9」 [clipped]
state: sample.count=0
state: sample.name="sample"
state: sample.physical=0
```

各行の経路を操作対象に指定できます。
末尾の経路や `label:Count` も、対象が一つに決まる場合に使えます。
`!disabled` は無効、`blocked:` は前の要素が中心を覆っていること、`[clipped]` は中心が表示範囲の外にあることを示します。
伏せ字の入力欄は文字数だけを返します。

## 操作と判定

MCP の `act` にはたとえば次の引数を渡します。

```json
{
  "action": {"click": "Click"},
  "expect": [
    {"kind": "textVisible", "value": "Count: 1"},
    {"kind": "state", "key": "sample.count", "op": "eq", "value": 1},
    {"kind": "noError"}
  ]
}
```

複数の操作には `action` の代わりに `steps` 配列を使います。
操作前には表示されているか、有効か、中心が表示範囲内か、前の要素に覆われていないかを確かめ、準備ができるまで待ちます。
操作後に画面が変わり続ける場合は `ok: true, settled: false` で返します。
判定が外れた場合は `ok: false` と `expectFailures` を返します。

ゲーム側の値は次のように登録できます。登録元が消えた Callable は呼びません。

```gdscript
GodoTestify.register_state("match.seed", func() -> int: return seed)
```

```csharp
GetNode("/root/GodoTestify").Call("register_state", "match.seed", Callable.From(() => seed));
```

`ping / ops / observe / find / act / wait / capture / logs / audit` が使えます。
全操作と引数、判定の一覧は [設計書](docs/design.md) にあります。

## コマンドで使う

手動起動の場合は起動前に `.enabled` を置きます。

```sh
mkdir -p /path/to/game/DebugOutput/agent-mailbox
touch /path/to/game/DebugOutput/agent-mailbox/.enabled
# この後にゲームを起動する
python3 tools/godotestify_client.py --mailbox /path/to/game/DebugOutput/agent-mailbox observe
python3 tools/godotestify_client.py --mailbox /path/to/game/DebugOutput/agent-mailbox act '{"action":{"click":"Click"}}'
```

メールボックスは `GODOTESTIFY_MAILBOX` でも変更できます。
応答が来ない場合は起動前の `.enabled`、接続先、ゲームのログを確認してください。

## 制限と検証

- 2D / 3D のゲームオブジェクト、実機は対象外です。
- ヘッドレスでは PNG を撮れません。窓がある場合は `capture` や `capture: true` で保存し、MCP には画像データも返します。
- 監査は文字の幅・矩形・重なりを調べます。文字の読みやすさや意図したレイアウトは画面で確認してください。
- 座標の操作には対象名による準備待ちがありません。できるだけ経路を指定してください。

```sh
python3 tools/check.py
```

4.7 と 4.8 の構文、gdformat、gdlint、メールボックスと MCP の unittest を実行します。
実行ファイルは `GODOT_47` と `GODOT_48` で変更できます。存在しない版は失敗にします。
gdformat / gdlint は PATH、次に `~/Library/Python/3.9/bin` を探します。
Godot が終了コード 0 を返しても、出力に `ERROR:` があれば失敗にします。

C# の結合テストを加える場合は、検証する版の .NET 版 Godot を指定してください。

```sh
GODOT_DOTNET_47=/path/to/4.7-mono/Godot GODOT_DOTNET_48=/path/to/4.8-mono/Godot python3 tools/check.py
```

指定した版ごとに一時フォルダで C# プロジェクトを作り、初回ビルド、操作、別の MCP サーバーからの再接続と停止、ビルド失敗後の再試行を確認します。
指定しなかった .NET 版は `SKIP` と表示します。
対応する .NET SDK が必要です。NuGet の参照先は Godot 同梱のパッケージだけです。

