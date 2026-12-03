# ---- modules/forma.sh ----
# 3D モデルをスクリプトから作る CLI (https://github.com/wrong-nebula/forma)。.glb を出力し、既存モデルの読み込み・軽量化もできる。
# 配布バイナリは無く、npm 版 (forma-3d) は既存モデルを読み込めない (load() が動かない) ため、ソースからビルドする。
# cargo はクラウドの既定イメージのものを使う
# 変数: FORMA_REV (ビルドするコミット。新しいツールで変更が多いため固定する)
NO_APT+=(forma)

module_forma() {
  # git はクラウドの GitHub プロキシの設定を使うよう、cargo 内蔵ではなく git コマンドで取得させる。
  # 止まっても setup を使い切らないよう打ち切る
  PATH="$HOME/.cargo/bin:$PATH" CARGO_NET_GIT_FETCH_WITH_CLI=true \
    timeout 150 cargo install --locked --root /usr/local \
    --git https://github.com/wrong-nebula/forma --rev "$FORMA_REV" forma-cli
}

check_forma() {
  local v
  if v=$(forma --version 2> /dev/null); then
    check_ok "$v (3D モデルの生成・軽量化。書き方は forma spec)"
  else
    check_ng "forma が動かない (/var/log/cloud-setup-forma.log を確認)"
  fi
}
