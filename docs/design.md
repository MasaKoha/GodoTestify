# GodoTestify 設計書

AI エージェントが Godot のゲームを実際に動かし、画面を文字で読み、操作し、期待どおりかを判定するための道具。
UniTestify（Unity）、Vertex（Web）の Godot 版。

## 決定事項（2026-12-19）

| 項目 | 決定 | 理由 |
|---|---|---|
| 形 | `addons/godotestify/` の GDScript アドオン | GDScript のゲームと C# のゲームの両方に、同じものを置くだけで使える |
| 対象 | Godot 4.7 以降。画面は `Control`（UI） | GDScript と .NET のゲームに対応する。2D / 3D のノードは最初の版では扱わない |
| 接続 | ファイルのメールボックス。要求と応答の形は UniTestify と同じ | 通信を制限されたサンドボックスからも使える。既にある使い方を覚え直さなくてよい |
| MCP サーバー | `tools/godotestify_mcp.py`（stdio、Python の標準ライブラリだけ） | 利用側でビルドもパッケージの導入も要らない |
| テスト | 見本のゲームを起動し、メールボックス経由で確かめる結合テスト（`unittest`） | 利用者と同じ経路を通る。テスト用ライブラリが要らない |

最初の版に入れないもの: 回帰シナリオの保存と再生、操作の記録、録画、例外時の自動保存、実機（Android / iOS）。必要になった時点で足す。

## 動く条件

次の両方を満たすときだけ動く。片方でも欠けたら、自動読み込みされたノードは何も監視しない。

1. デバッグビルドである（`OS.is_debug_build()`）
2. 起動時にメールボックスのフォルダに `.enabled` がある

窓を開かない起動では、画面の比率を `keep` にしてプロジェクトの基準の大きさに合わせる。窓が無いと解像度の指定が効かず、`expand` のままでは画面が正方形になるため。

メールボックスの場所は、環境変数 `GODOTESTIFY_MAILBOX`、無ければ `<プロジェクト>/DebugOutput/agent-mailbox/`。
メールボックスと `DebugOutput/` には `.gdignore` を置き、撮った画像を Godot が取り込まないようにする。

## 利用側での入れ方

1. `addons/godotestify/` を写す
2. プロジェクト設定でプラグインを有効にする。自動読み込み `GodoTestify` が登録される
3. `DebugOutput/` を `.gitignore` に足す

画面に出ていない値を観測に載せたいときは、ゲーム側で登録する。

```gdscript
GodoTestify.register_state("match.seed", func() -> int: return seed)
```

```csharp
GetNode("/root/GodoTestify").Call("register_state", "match.seed", Callable.From(() => seed));
```

同じ名前で登録し直すと置き換わる。登録元のオブジェクトが消えた値は、呼ばずに取り除く。Callable の実行時エラーが起きても応答し、次の要求を処理する。

## 観測テキスト

```
scene=MatchScreen size=1920x1080 focus=Controls/Toggle
[Label] Scoreboard/Inning 「1回表」
[Button] Controls/Toggle 「一時停止」 *focused
[Button] Controls/Back 「1打席戻す」 !disabled
[Button] Menu/Start 「開始」 blocked:Dialog/Panel
[HSlider] Options/Volume value=40 min=0 max=100
[Button] List/Row8 「詳細」 [clipped]
state: match.seed=1
```

- 1 要素 1 行。対象は、文字のある `Label` / `RichTextLabel`、`BaseButton`、`LineEdit` / `TextEdit`、`Range`（スライダーなど）、`ItemList` / `OptionButton` / `TabBar`、フォーカスを受ける `Control`、`accessibility_name` を持つもの。並べるだけの容器は出さない
- **要素の指定には、行に出ている経路をそのまま使える。** 経路は、現在のシーンからの相対。シーンの外（自動読み込みや別ウィンドウ）は `/root/` から始まる絶対。末尾の一部（`Toggle`、`Controls/Toggle`）だけでも、1 つに決まれば使える。`label:<文字>` は表示文字で探す（完全一致を優先し、無ければ部分一致）
- **複数に当たったら、どれかを選ばずに候補を並べて失敗する。** 違うものを押して成功と報告しないため
- `!disabled`: 無効。`*focused`: フォーカス中。`checked` / `unchecked`: 切り替えボタン。`blocked:<要素>`: 中心が別の要素に覆われている。`[clipped]`: 親の切り抜き範囲か画面の外にある
- 伏せ字の入力欄（`LineEdit.secret`）は中身を出さず、文字数だけを出す
- 非表示のものは出さない。`scope=all` のときだけ `hidden` を付けて出す
- 開いているウィンドウ（ダイアログ、ポップアップ）も出す。他の操作を止めるウィンドウが開いている間、その外の要素は `blocked` になる

## op

要求は `req-<id>.json` = `{"op": "...", "args": "<JSON の文字列>"}`、応答は `res-<id>.json`。どちらも同じフォルダの一時ファイルから名前を変えて置く。要求は 1 件ずつ処理する。起動時には前回の `req-*.json` / `res-*.json` / `*.tmp` を削除する。

時間切れや中断時にクライアントは自分の ID の要求と応答を削除する。処理中に要求が消えた場合はゲーム側も遅れた応答を破棄する。実行済みの入力は取り消せない。

応答の共通項目: `ok`、`op`、`message`（失敗の理由と次の手）、`elapsedMs`。観測を返すものは `text`、撮影を伴うものは `path` / `width` / `height` / `blank`。

| op | 引数 | 内容 |
|---|---|---|
| `ping` | | ゲームの PID（`pid`）、プロジェクト名、シーン、Godot の版、プロトコルの版、ヘッドレスか |
| `ops` | | 使える op の一覧 |
| `observe` | `scope`（visible / all）、`diffOnly`、`capture`（bool） | 観測テキスト。`diffOnly` は前回の観測から増えた行と消えた行だけ |
| `find` | `label`、`kind`、`scope` | 表示文字の部分一致と型名で探す |
| `act` | `action` か `steps[]`、`expect[]`、`settleMs`（150）、`settleTimeoutMs`（2000）、`readyTimeoutMs`（5000）、`capture` | 操作する。準備待ち → 操作 → 落ち着き待ち → 判定 → 観測 |
| `wait` | `expect[]`、`timeoutMs`（5000） | 条件がそろうまで待つ |
| `capture` | `name` | 2 フレームの描画を待ち、メールボックス内の `shots/` に PNG で保存する。縮小画像がほぼ 1 色なら `blank=true`。ヘッドレスでは失敗を返す |
| `logs` | `count`（40）、`level`（all / error） | `print` とエラーの末尾。`Logger` で受け取る |
| `audit` | | 文字のはみ出し、画面外、文字どうしの重なり（ラベルの枠ではなく、文字が描かれる範囲で比べる） |

知らない op、知らない引数のキー、型の違う値は、黙って無視せずに失敗を返す。

`capture` 引数は bool。撮影名を指定する場合は `capture` op の `name` を使う。

### 操作（`action`）

1 つの `action` には操作を 1 つだけ書く。

| 書き方 | 内容 |
|---|---|
| `{"click": "Controls/Toggle"}` | 要素の中心を押す。`button`（left / right / middle）、`double` を足せる |
| `{"point": [x, y]}` | 画面の座標を押す |
| `{"hover": "..."}` | ポインターを乗せる |
| `{"drag": {"from": ..., "to": ..., "ms": 200}}` | 要素か座標の間を引く。空の経路は拒否する |
| `{"text": "文字", "target": "..."}` | 入力欄の中身を入れ替える。`append` で末尾に足す |
| `{"key": "Enter"}` | キーを押して離す。`Ctrl+S` の形も受ける。`physical_keycode` も設定する |
| `{"input": "ui_accept", "ms": 0}` | 入力アクションを押して離す。`ms` の間は押し続ける |
| `{"focus": "..."}` | 指定した要素自身がフォーカスを受け取った場合だけ成功する。親の設定で禁止された場合や `focus_entered` で子に渡した場合は後続のキー入力を止める |
| `{"scroll": "...", "y": 3}` | ホイールを回す。`y` は符号付きで正数が下、負数が上 |
| `{"scrollTo": "..."}` | 要素が見える位置まで親を動かす |
| `{"select": "...", "item": "..."}` | 選択肢を表示文字で選ぶ |
| `{"set": "...", "value": 40}` | `Range` の値を変える |

- **準備待ち**: 要素が 1 つに決まり、見えていて、有効で、切り抜かれず、覆われていない状態まで待つ。時間切れのときは操作せず、どの条件が欠けたかを返す
- `click` / `hover` / `scroll` は、中心へポインターを動かし、実際のホバー対象が対象自身か子孫であることを確かめる。違う場合は押さず、実際の経路を理由に返す
- 順序は `CanvasLayer.layer` を優先し、同じ層では木の後ろを前とする。`z_index` は使わない。位置には CanvasLayer や Camera2D の変換も含める
- **押す操作は実際の入力を送る。** `pressed` シグナルを直接発火しない。覆われているボタンや、入力を受けない要素を押せたことにしないため
- 合成した入力は `Viewport.push_input` で渡す。窓が無くても届き、実物のマウスが動いても取り消されない。押すと離すは同じフレームで送る
- `input` だけは `Input.action_press` も使い、`Input.is_action_pressed` を読むゲームにも届くようにする
- **落ち着き待ち**: 観測の中身と要素の位置が `settleMs` の間変わらなければ落ち着いたとみなす。自動で動き続ける画面では `settleTimeoutMs` で切り上げ、`settled: false` を返す。これは失敗にしない
- ゲームが `get_tree().paused` で止まっていても動く。`Engine.time_scale` に影響されない実時間で待つ

### 判定（`expect`）

`{"kind": "...", ...}` の配列。どれかが外れたら `ok: false` とし、外れた条件と実際の値を `expectFailures` に入れる。

| kind | 項目 | 内容 |
|---|---|---|
| `textVisible` / `textAbsent` | `value` | 見えている要素の文字に含まれる / 含まれない |
| `exists` / `absent` | `target` | 見えている要素がある / ない |
| `enabled` / `disabled` / `focused` / `checked` / `unchecked` | `target` | 要素の状態 |
| `scene` | `value` | 現在のシーンの名前 |
| `state` | `key`、`op`（eq / ne / lt / le / gt / ge / contains）、`value` | 登録された値 |
| `changed` | | 操作の前後で観測が変わった |
| `noError` | | 操作前の観測から判定に使う state の取得までにエラーが出ていない |
| `auditClean` | | 監査の指摘が 0 件 |

ログの保持上限は 1,000 行。`noError` は操作前と判定時の累計エラー数を比較する。古い行を捨てても累計は減らない。警告は数えない。

## MCP サーバーとクライアント

```
tools/
  godotestify_client.py   メールボックスの読み書き。コマンドとしても使う
  godotestify_mcp.py      stdio の MCP サーバー。クライアントの関数を使う
  game_process.py         起動準備、接続、終了の監視と停止
  game_session.py         メールボックスの起動記録と OS のプロセス開始時刻の照合
```

MCP のツールは op と 1 対 1。加えて、ゲームの起動と終了を受け持つ。

| ツール | 内容 |
|---|---|
| `game_start` | `.enabled` を置き、C# のプロジェクトならビルドし、Godot を起動して `ping` が通るまで待つ。`headless`、`scene`、`resolution` を選べる |
| `game_stop` | このサーバーが起動したゲームだけを止める。人が起動したゲームには触らない |

- `capture` と、`capture` を付けた `observe` / `act` は、保存先の経路に加えて画像そのものを返す
- プロジェクトの場所は `--project`、Godot の場所は `--godot` か環境変数 `GODOT`
- `game_start.headless` の既定値は true。窓を開く場合は false を明示する。撮影には窓あり起動が必要
- ビルドと起動には同じ実体パスを渡す。各 `.csproj` の `dotnet build` 後に、初回は `--headless --path <project> --import` を実行する。成否は終了コードで判断する
- 初回は `.godot` がない場合と、C# で `.godot/imported` がない場合に取り込む。取り込み直前に `DebugOutput/.import-pending` を作り、終了コード 0 のときだけ消す。残っていれば次の起動で取り込みをやり直す
- 同じプロジェクトのビルドと取り込みは `DebugOutput/.prepare.lock` で直列化する。ログは既定のメールボックスなら `DebugOutput/game.log`、それ以外は同じフォルダの `game-<識別子>.log`。識別子はメールボックスの実体パスの SHA-256 の先頭 16 桁
- op の前に 3 秒の ping で確認し、応答がなければ `game_start` を促す。自分が起動したゲームが終了したらログの末尾を付けて失敗する。待ち時間の上限は引数の待ち時間の合計に余裕を加える
- MCP の対応版は 2024-11-05、2025-03-26、2025-06-18、2025-11-25
- `game_stop` とサーバー終了時は自分が起動した子プロセスだけを止める。起動失敗時と停止時には `.enabled` のファイル識別子と変更時刻が作成時と一致する場合だけ削除する
- 標準出力には MCP の応答以外を書かない

### 二重起動の防止と終了の監視

サーバーは起動準備から停止または終了検知までメールボックスの `.launch.lock` を排他ロックする。競合したサーバーは約 3 秒間、接続とロック取得を再試行する。ファイル自体は残す。

ゲーム側は自動読み込みの `_enter_tree` で `.game-<PID>-<起動ID>` を作り、`_exit_tree` で消す。手動起動でも最初のフレームを待たずに登録する。OS のプロセス開始時刻が記録の更新時刻より新しければ、同名でも PID が再利用されたと判断する。プロセスが終了した場合と PID が再利用された場合だけ古い記録を除く。生存を確認する権限がない場合や、デバッガで停止して応答がない場合は新規起動を見送る。

すでに `.enabled` と `req-*.json` があるときも再接続だけを試す。異常終了で両方が残った場合も同じ扱いになる。手動ゲームが起動記録を作る前の段階では、既存の `.enabled` を手掛かりに約 3 秒間応答を待つ。登録前にそれ以上停止したゲームは識別できない。

起動確認では `ping` の PID を子プロセスと照合する。ラッパー経由で PID が違う場合は、子に渡した `GODOTESTIFY_LAUNCH_ID` と応答元の起動記録が一致することを確認する。別のゲームの生きた記録があれば起動失敗とする。停止先は常にサーバーが起動した `Popen` だけで、記録や応答の PID にシグナルを送らない。

監視スレッドはサーバーが待機中でも子の終了を検知し、ロックと自分が作った `.enabled` を解放する。手動ゲームに再接続するために `.enabled` を作った場合も、そのゲームの終了まで起動記録を監視する。起動・停止・終了確認は同じ `RLock` で直列化し、監視対象が入れ替わったら古い監視を終える。

## 構成

```
addons/godotestify/
  plugin.cfg / plugin.gd        自動読み込みの登録と解除だけ
  godotestify.gd                自動読み込みされる入口。動く条件の判定、register_state、組み立て
  mailbox/                      要求の検出、応答の公開
  commands/                     op ごとのクラスと振り分け、引数の検査
  observation/                  要素の列挙、行の組み立て、指定の解決、覆われているかの判定
  actions/                      準備待ち、入力の送信、落ち着き待ち
  expectations/                 判定
  diagnostics/                  ログの受け取り、撮影、監査
sample/                         結合テストで使う見本のゲーム
tests/                          unittest の結合テスト
tools/                          クライアント、MCP サーバー、検査
project.godot                   見本を動かすためのプロジェクト
```

- `class_name` は利用側の全体の名前に混ざるので、使うときは `GodoTestify` を頭に付ける。付けずに済むものは `preload` で参照する
- JSON の要求・応答と登録 state の値は境界で Dictionary / Variant として扱う。検証済みの action と expect は型付きの値へ変換してから実行層へ渡す
- 利用側の警告設定が厳しくても通るように、型の警告をすべてエラーにした状態で書く

## 検証

`tools/check.py` が次をまとめて行い、1 つでも失敗したら 0 以外で終わる。

1. 4.7 と 4.8 での構文検査、`gdformat --check`、`gdlint`
2. 見本のゲームを 4.7 と 4.8 で起動した結合テスト（ヘッドレス）
3. MCP サーバーへ実際に JSON-RPC を流すテスト
4. `GODOT_DOTNET_47` / `GODOT_DOTNET_48` で指定した版の C# 結合テスト。未指定なら対象の版と `SKIP` を表示する。通常版や異なる版を指定した場合は失敗する


### 生存判定の確認事項

macOS で終了済みゲームの PID が別ユーザーのプロセスに再利用され、生存を確認する権限がない場合は、安全側に起動を見送る。Linux では壁時計が進むと開始時刻の推定がずれる可能性がある。いずれも静的査読で見つかった条件で、実機での再現は未確認。今後、所有権確認を壊さずに記録を見直し、Linux では起動時刻の単調な識別子を検討する。Windows・Linux 実機と Godot 4.7 .NET の検証も未実施。
