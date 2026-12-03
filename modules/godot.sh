# ---- modules/godot.sh ----
# Godot の .NET 版を入れる。.NET 版は GDScript と C# の両方を扱えるため、混在・途中切り替えに対応できる。
# 変数: GODOT_VERSION (例 4.7.2)
# .NET SDK は 10.0 (LTS) だけを入れる。新規プロジェクトの既定の net8.0 も、これでビルド・実行できる (CI で確認)
# エクスポートテンプレート (約1GB) は書き出すときしか使わないため cloud-prepare godot-export-templates で入れる
APT_PACKAGES+=(unzip fontconfig libfontconfig1 dotnet-sdk-10.0)

module_godot() {
  local base="https://github.com/godotengine/godot/releases/download/${GODOT_VERSION}-stable"
  local name="Godot_v${GODOT_VERSION}-stable_mono_linux_x86_64"
  mkdir -p /opt/godot &&
  curl -fsSL -o /tmp/godot.zip "$base/$name.zip" &&
  unzip -qo /tmp/godot.zip -d /opt/godot &&
  rm -f /tmp/godot.zip || return 1

  # GodotSharp/ は実行ファイルと同じ場所に必要なため、シンボリックリンクではなく実体を exec する
  cat > /usr/local/bin/godot <<EOF
#!/bin/bash
exec "/opt/godot/$name/Godot_v${GODOT_VERSION}-stable_mono_linux.x86_64" "\$@"
EOF
  chmod +x /usr/local/bin/godot
}

check_godot() {
  local v
  if v=$(godot --headless --version 2> /dev/null); then check_ok "Godot $v"; else check_ng "godot が動かない"; fi
  if v=$(dotnet --version 2> /dev/null); then check_ok ".NET SDK $v"; else check_ng ".NET SDK が動かない (リポジトリの global.json が 10.0 以外の SDK に固定していないかも確認)"; fi
}
