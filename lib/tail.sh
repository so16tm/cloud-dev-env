# ---- lib/tail.sh ----
# apt は並列実行するとロックで衝突するため、一括で入れてから、それを使うモジュールを並列実行する。
# apt は数分かかることがあるため、NO_APT のモジュールはその間に進める
declare -A pids
# モジュールのログは /var/log に直接書く (setup が途中で打ち切られても、どこまで進んだか残るように)
start_module() {
  "module_${1//-/_}" > "/var/log/cloud-setup-$1.log" 2>&1 &
  pids[$1]=$!
}

for m in $MODULES; do
  case " ${NO_APT[*]} " in *" $m "*) start_module "$m" ;; esac
done

if [ ${#APT_PACKAGES[@]} -gt 0 ]; then
  if apt-get update -qq && apt-get install -y -qq --no-install-recommends "${APT_PACKAGES[@]}"; then
    echo "[setup] apt: done $(date -Is)"
  else
    echo "[setup] apt: FAILED $(date -Is) (続行します)"
    failed+=(apt)
  fi
fi

for m in $MODULES; do
  [ -n "${pids[$m]:-}" ] || start_module "$m"
done

for m in $MODULES; do
  if wait "${pids[$m]}"; then
    echo "[setup] $m: done $(date -Is)"
  else
    echo "[setup] $m: FAILED $(date -Is) (続行します)"
    failed+=("$m")
  fi
  cat "/var/log/cloud-setup-$m.log"
done

# setup の時点では環境の Environment variables が未設定で、出力もセッションに表示されないため、
# 確認はセッション内で cloud-env-check を実行して行う (クラウド用 CLAUDE.md で最初に実行するよう指示している)
{
  echo '#!/bin/bash'
  echo '# 生成物: cloud-dev-env の setup が書き出す。セッション内の状態を確認し、NG があれば終了コード 1'
  echo "SETUP_FAILED=\"${failed[*]}\""
  declare -f check_ok check_ng
  for m in $MODULES; do declare -f "check_${m//-/_}"; done
  cat <<'EOF'
NG=0
if [ -n "$SETUP_FAILED" ]; then check_ng "setup で失敗: $SETUP_FAILED (/var/log/cloud-setup.log を確認)"; else check_ok "setup"; fi
EOF
  for m in $MODULES; do
    if declare -F "check_${m//-/_}" > /dev/null; then echo "check_${m//-/_}"; fi
  done
  cat <<'EOF'
exit "$NG"
EOF
} > /usr/local/bin/cloud-env-check
chmod +x /usr/local/bin/cloud-env-check

# 毎回は使わないツールは setup に入れず (リポジトリごとの初回の待ち時間を短くするため)、
# セッション内で必要になったときに cloud-prepare <名前> で入れる。ON_DEMAND のモジュールは
# APT_PACKAGES と環境の変数を使わず、module_<name>() だけで完結させる (setup の外で動くため)
{
  echo '#!/bin/bash'
  echo '# 生成物: cloud-dev-env の setup が書き出す。毎回は使わないツールを必要なときに入れる'
  echo "ON_DEMAND=\"${ON_DEMAND:-}\""
  # 取得元はこのリポジトリの main。CI では検証中のコミットを指すよう上書きする
  echo "RAW_BASE=\"\${RAW_BASE:-$RAW_BASE}\""
  for m in ${ON_DEMAND:-}; do declare -f "about_${m//-/_}" "module_${m//-/_}"; done
  cat <<'EOF'
if [ $# -eq 0 ]; then
  echo "使い方: cloud-prepare <名前>... (時間がかかるものはバックグラウンドで実行する)"
  for m in $ON_DEMAND; do echo "  $m: $("about_${m//-/_}")"; done
  exit 0
fi
rc=0
for m in "$@"; do
  case " $ON_DEMAND " in
    *" $m "*) ;;
    *) echo "$m: 不明 (使えるもの: ${ON_DEMAND:-なし})"; rc=1; continue ;;
  esac
  if "module_${m//-/_}"; then echo "$m: done"; else echo "$m: FAILED"; rc=1; fi
done
exit "$rc"
EOF
} > /usr/local/bin/cloud-prepare
chmod +x /usr/local/bin/cloud-prepare

echo "[setup] end $(date -Is)"
exit 0
