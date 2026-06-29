#!/bin/bash
# B 站扫码登录。登录态(cookie)由 BBDown 存到 ~/.local/bin/BBDown.data。
#
# 踩过的坑(已规避):
#  - 用 `nohup BBDown login &` 后台跑，会在当前 shell 结束时被杀掉，
#    轮询还没等到你扫码就死了，cookie 永远写不进去。
#  - 而且后台重定向到文件时 .NET 输出被缓冲，"登录成功"日志也丢了。
#  正确做法: 前台同步运行 BBDown login，用一个子 shell 延迟打开二维码图片，
#  主进程阻塞等待你扫码确认，成功后才返回并写入 BBDown.data。

set -e
BIN="$HOME/.local/bin"
export PATH="$BIN:$PATH"
DATA="$BIN/BBDown.data"

# 已登录则跳过(校验 cookie 里确有 SESSDATA)。
if [ -f "$DATA" ] && grep -q "SESSDATA" "$DATA" 2>/dev/null; then
  echo "✅ 已登录(检测到 BBDown.data)，跳过扫码。"
  echo "   如需重新登录，删除 $DATA 后重跑。"
  exit 0
fi

command -v BBDown >/dev/null 2>&1 || { echo "❌ 未找到 BBDown，请先跑 setup.sh"; exit 1; }

# BBDown login 会把工作目录下的 qrcode.png 生成出来，并在前台阻塞轮询。
# 子 shell 在二维码生成后(约4秒)自动打开图片，方便扫码。
cd "$BIN"
rm -f qrcode.png
echo "📱 即将弹出二维码，请用手机 B 站 App 扫码并确认登录..."
( sleep 4; [ -f qrcode.png ] && open qrcode.png 2>/dev/null ) &

# 前台运行，过滤掉终端里反色渲染的二维码方块行。
OUT=$(BBDown login 2>&1 | grep -av "█")
echo "$OUT"

if echo "$OUT" | grep -q "登录成功"; then
  echo "✅ 登录成功，cookie 已写入 $DATA"
  exit 0
fi
echo "❌ 登录未成功(可能二维码超时或未确认)，请重试。"
exit 1
