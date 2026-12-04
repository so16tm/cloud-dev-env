# ---- modules/usdcraft.sh ----
# ON_DEMAND (cloud-prepare usdcraft)。可動部品つきの 3D モデルを Python で書く SDK (https://github.com/NVlabs/USDCraft)。
# 依存が約1.2GB あり PyPI からの取得が多いため setup には入れない。USDCraft の生成エージェント (OpenAI の API か Codex が必要) と
# 動作テスト (NVIDIA GPU が必要) は使わず、Claude が model.py を書く。出力は USD / URDF だけなので、Godot 用の .glb への変換を足す
about_usdcraft() { echo "扉・引き出しなど可動部品つきの 3D モデルを作る USDCraft (約1.3GB)。使い方は usdcraft-glb --help。動かない形は forma で足りる"; }

module_usdcraft() {
  local dir=/opt/usdcraft rev=8522224eb333df7752bd7b8fe291720e3e54e467
  # 証明書の指定は game-voice と同じ理由
  export PATH="$HOME/.local/bin:$PATH" UV_PYTHON=/usr/bin/python3.12 UV_PYTHON_DOWNLOADS=never
  export UV_SYSTEM_CERTS=1 UV_NATIVE_TLS=1
  rm -rf "$dir" &&
  git init -q "$dir" &&
  git -C "$dir" fetch -q --depth 1 https://github.com/NVlabs/USDCraft "$rev" &&
  git -C "$dir" checkout -q FETCH_HEAD &&
  # USDCraft は uv 0.9.17 以降を要求するため、既定イメージの uv が古くても動くよう uvx で新しい uv を使う
  uvx --from "uv>=0.9.17" uv --directory "$dir" sync --frozen --no-dev --no-progress || return 1
  # CadQuery は libGL を使う。既定イメージにあれば apt (遅いことがある) を避ける
  if ! "$dir/.venv/bin/python" -c 'import cadquery' 2> /dev/null; then
    apt-get update -qq && apt-get install -y -qq --no-install-recommends libgl1 libxrender1 libxext6 || return 1
    "$dir/.venv/bin/python" -c 'import cadquery' || return 1
  fi
  curl -fsSL --retry 3 -o "$dir/usdcraft_glb.py" "$RAW_BASE/tools/usdcraft/usdcraft_glb.py" &&
  ln -sf "$dir/.venv/bin/usdcraft" /usr/local/bin/usdcraft &&
  printf '#!/bin/sh\nexec %s/.venv/bin/python %s/usdcraft_glb.py "$@"\n' "$dir" "$dir" > /usr/local/bin/usdcraft-glb &&
  chmod +x /usr/local/bin/usdcraft-glb
}
