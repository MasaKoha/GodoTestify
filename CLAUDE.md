# CLAUDE.md — GodoTestify

Godot 4.7 以降で動くアドオン（GDScript）と、標準ライブラリだけの Python ツール。規約の正本は `~/.claude/rules/godot-gdscript.md`。ここには固有のことだけを書く。

- 設計の正本は `docs/design.md`。op や引数を変えたら同じ変更で直す
- **利用側のゲーム、Indigo、GUT などのライブラリに依存しない。** 依存は Godot 本体と Python の標準ライブラリだけ
- 4.7 と 4.8 の両方、GDScript と C# の両方のゲームで動かす。C# の型やビルドを前提にしない
- 利用側のコードを読み取る都合上、`get` / `call` を使ってよいのは、利用側が登録した Callable を呼ぶところだけ
- `.enabled` が無いとき、またはデバッグビルドでないときは何もしない。この条件を緩めない
- 検証: `python3 tools/check.py`（構文・書式・4.7 と 4.8 での結合テスト）
