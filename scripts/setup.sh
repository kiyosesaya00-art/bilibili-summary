#!/bin/bash
# 安装 bilibili-summary 所需依赖到 ~/.local/bin (幂等)。
#
# 踩过的坑(已规避):
#  - BBDown 即使 --sub-only 也会在启动时强制检查 ffmpeg，缺了直接退出，
#    所以 ffmpeg 是必装项。
#  - ffmpeg 静态包从 deolaha.ca / osxexperts.net 下载会被网络截断(只下到 ~1MB)，
#    改用 GitHub 上的 eugeneware/ffmpeg-static release，稳定。
#  - macOS 会给下载的二进制打 quarantine 标记导致无法执行，需 xattr 清除。

set -e
BIN="$HOME/.local/bin"
mkdir -p "$BIN"

case "$(uname -m)" in
  arm64|aarch64) ARCH_BB="arm64"; ARCH_FF="arm64" ;;
  x86_64|amd64)  ARCH_BB="x64";   ARCH_FF="x64" ;;
  *) echo "不支持的架构: $(uname -m)"; exit 1 ;;
esac

# ---- BBDown ----
if [ -x "$BIN/BBDown" ]; then
  echo "✅ BBDown 已安装"
else
  echo "⬇️  安装 BBDown..."
  TAG=$(curl -sI "https://github.com/nilaoda/BBDown/releases/latest" \
        | awk -F'/' '/^location:/{print $NF}' | tr -d '\r')
  [ -z "$TAG" ] && { echo "❌ 无法获取 BBDown 版本"; exit 1; }
  ASSET=$(curl -fsSL "https://github.com/nilaoda/BBDown/releases/expanded_assets/$TAG" \
        | grep -oE "BBDown_[^\"]*osx-${ARCH_BB}\.zip" | head -1)
  [ -z "$ASSET" ] && { echo "❌ 找不到 osx-${ARCH_BB} 资产"; exit 1; }
  TMP=$(mktemp -d)
  curl -fsSL -o "$TMP/bb.zip" \
       "https://github.com/nilaoda/BBDown/releases/download/$TAG/$ASSET"
  unzip -o -q "$TMP/bb.zip" -d "$TMP"
  cp "$TMP/BBDown" "$BIN/BBDown"
  chmod +x "$BIN/BBDown"
  xattr -d com.apple.quarantine "$BIN/BBDown" 2>/dev/null || true
  rm -rf "$TMP"
  echo "✅ BBDown ($TAG) 安装完成"
fi

# ---- ffmpeg ----
if [ -x "$BIN/ffmpeg" ] || command -v ffmpeg >/dev/null 2>&1; then
  echo "✅ ffmpeg 已就绪"
else
  echo "⬇️  安装 ffmpeg..."
  curl -fL --retry 3 -o "$BIN/ffmpeg" \
    "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.0/ffmpeg-darwin-${ARCH_FF}"
  chmod +x "$BIN/ffmpeg"
  xattr -d com.apple.quarantine "$BIN/ffmpeg" 2>/dev/null || true
  echo "✅ ffmpeg 安装完成"
fi

echo ""
echo "完成。确保 PATH 含 $BIN:"
echo "  export PATH=\"$BIN:\$PATH\""
