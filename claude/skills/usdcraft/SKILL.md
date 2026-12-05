---
name: usdcraft
description: 扉・引き出し・蓋・つまみなど、可動部品つきの 3D モデルを USDCraft (Python の SDK) で書き、Godot で使える .glb にする。動かない形だけなら forma で足りる。
---

# USDCraft で可動部品つきのモデルを作る

USDCraft の生成エージェント (OpenAI の API か Codex が必要) と動作テスト (NVIDIA GPU が必要) は使わず、model.py を自分で書く。

## 準備

`/opt/usdcraft` が無ければ `cloud-prepare usdcraft` を実行する (約10秒、2.2GB)。
このディレクトリの `usdcraft_kit.py` は、導入時に venv へ置いた .pth で `import usdcraft_kit` として読める。

## 手順

1. `/opt/usdcraft/sdk/_docs/common/00_quickstart.md` を読む。必要に応じて同じ `_docs/` と、似た例を `/opt/usdcraft/sdk/_examples/` から読む
2. model.py を書く (ひな形は `/opt/usdcraft/scaffold.py`)。下の「書き方の決まり」に従う
3. 検査と変換をまとめて行う。複数のモデルを1つのプロセスで続けて処理し、1つが失敗しても残りは続ける
   ```bash
   /opt/usdcraft/.venv/bin/python ~/.claude/skills/usdcraft/build.py door.py drawer.py -o out
   ```
   `out/<名前>.glb` が Godot 用。`out/<名前>/` に USD と URDF、検査の警告 (warnings.txt) が出る
4. Godot のプロジェクトに `usdcraft_import.gd` を置き、.glb の Import の「Import Script」に指定して再インポートする。
   .import ファイルに書くなら `[params]` に `import_script/path="res://usdcraft_import.gd"`

## 書き方の決まり

- **CadQuery の形は `game_mesh(shape, name, assets=part.assets)` でメッシュにする。** `mesh_from_cadquery` と同じ引数で、
  - 形が正しいかを `isValid()` で確かめ、壊れていれば例外で止める (OCC は例外を出さずに不正な形を返すことがある)
  - 分割の細かさを `game` にする (全辺を丸めた箱で SDK の既定の約1/5)。細部が見える物だけ `quality="fine"`、遠くの物は `"coarse"` (丸みがほぼ面取りになる)
- **丸めた箱や引き出しの本体は `rounded_tray(length, width, height, wall=, radius=)` で作る。** 丸めた箱を `shell()` でくり抜くと無警告で壊れることがある。
  外形は全部の辺が丸まる。口の縁に平らな面を残したいとき (扉が当たる棚など) は `radius < wall` にする。
  自分で形を組んだときは `checked(shape, "名前")` で確かめる
- **ボルト・ラベル・模様など見た目だけの部品は `collidable=False` にする。** 衝突の形の計算が省け、書き出しが速くなる
- 材質の `clearcoat`・`clearcoat_roughness`・`transmission`・`ior` は .glb に残る。ガラスは `transmission`、塗装の光沢は `clearcoat` で表す

## Godot での .glb

- 部品の親子関係を保つ。可動部品はノードの原点が軸の位置にあり、ノードを回す・動かすだけで開閉できる
- 関節は `node.get_meta("extras")` で読める: `joint`・`type` (`revolute` / `prismatic`)・`axis` (ノードのローカル軸)・`lower` / `upper` (rad または m。無制限なら無い)
- `usdcraft_import.gd` が clearcoat を当て、transmission の分だけ不透明度を下げる。ior による屈折は当てない
- 布・柔らかい物・液体は初期形状のメッシュだけになる (シミュレーションの設定は Godot に移せない)
