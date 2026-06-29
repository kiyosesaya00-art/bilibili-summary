# bilibili-summary

一个 agent skill：给一个 B 站视频链接，自动扫码登录、**准确获取字幕**并总结视频内容。

## 它解决的核心问题

B 站字幕接口（`/x/player/v2`）在不同后端之间会"串号"——经常把**别的视频**的字幕 URL 返回给你，导致下到驴唇不对马嘴的内容（实测一个投资科普视频拿到的却是二手车收车的字幕）。

本 skill 用两层机制根治：

1. **默认使用 `/x/player/wbi/v2`**（wbi 签名版接口，实测稳定不串号）；
2. **aid+cid 前缀校验兜底**——正确的 AI 字幕 URL 路径形如 `/bfs/ai_subtitle/prod/{aid}{cid}{hash}`，只有前缀匹配本视频才采用，否则继续重试。拿不到匹配版本就明确报错，**宁可报错也不喂错字幕**。

## 特性

- 扫码登录（QR），登录态自动持久化，无需手动注入 cookie
- 字幕准确性校验：保证字幕属于目标视频
- 无字幕判断：用 `need_login_subtitle` 字段快速、准确地判定视频是否真的没有字幕
- 字幕密度提醒：长视频字幕过稀疏时提示"可能依赖画面/PPT"，避免把残缺字幕写成完整笔记
- 支持普通链接、BV 号、av 号、b23.tv 短链、分 P（`?p=N`）
- 产出 `.srt` / `.txt` / `.json` + 结构化 Markdown 总结

## 安装

```sh
# 通过 npx skills（推荐）
npx -y skills add kiyosesaya00-art/<仓库名>

# 或克隆后放进 skill 目录
git clone https://github.com/kiyosesaya00-art/<仓库名>.git
cp -r <仓库名> ~/.claude/skills/bilibili-summary
```

## 使用

直接对 agent 说：

```
帮我总结这个 B 站视频 https://www.bilibili.com/video/BVxxxxxxxxxx/
```

首次运行会自动安装依赖（BBDown + ffmpeg 到 `~/.local/bin`）并引导你扫码登录。

## 依赖

- macOS（脚本针对 macOS，使用 `open` 展示二维码、`xattr` 解除 quarantine）
- Python 3
- 自动安装：[BBDown](https://github.com/nilaoda/BBDown)（扫码登录 + cookie 管理）、ffmpeg

## 工作流程

1. `scripts/setup.sh` — 安装 BBDown + ffmpeg（幂等）
2. `scripts/login.sh` — 前台同步扫码登录，cookie 存到 `~/.local/bin/BBDown.data`
3. `scripts/fetch_subtitle.py` — wbi 接口 + 前缀校验取字幕，输出 srt/txt/json
4. agent 读取字幕生成结构化 Markdown 总结

## License

MIT
