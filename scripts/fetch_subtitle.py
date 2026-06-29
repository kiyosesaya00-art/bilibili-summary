#!/usr/bin/env python3
"""
获取并校验 B 站视频字幕。

接口选择(关键经验):
  - 旧接口 /x/player/v2 在不同后端间会"串号"，经常返回别的视频的字幕 URL，
    导致下到不相干内容(实测投资视频拿到二手车收车字幕)。
  - 新接口 /x/player/wbi/v2 实测稳定，连续多次均返回本视频字幕。
  本脚本默认用 wbi/v2，并保留 aid+cid 前缀校验 + 少量重试做双保险:
  正确 AI 字幕 URL 路径形如 /bfs/ai_subtitle/prod/{aid}{cid}{hash}，
  前缀就是 aid 和 cid 拼接，匹配才采用。

支持: 普通链接、BV 号、av 号、b23.tv 短链、分 P(?p=N)。

用法:
    python3 fetch_subtitle.py <bilibili_url_or_bvid> <output_dir>

退出码:
    0  成功，已写出 .srt / .txt / .json，并把元信息打到 stdout(JSON)
    2  视频确实没有可用字幕(接口多次返回空字幕列表)
    3  有字幕但拿不到匹配本视频的版本，或内容残缺
    4  其它错误(网络/解析/未登录等)
"""
import json
import os
import re
import sys
import time
import urllib.request

API_VIEW = "https://api.bilibili.com/x/web-interface/view"
API_PLAYER = "https://api.bilibili.com/x/player/wbi/v2"   # wbi 版，稳定不串号
COOKIE_FILE = os.path.expanduser("~/.local/bin/BBDown.data")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
MAX_TRIES = 8           # wbi 稳定，少量重试兜底即可
RETRY_SLEEP = 0.3


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def read_cookie():
    if not os.path.exists(COOKIE_FILE):
        return ""
    return open(COOKIE_FILE, encoding="utf-8").read().strip()


def http_get(url, cookie="", as_json=True):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", "https://www.bilibili.com")
    if cookie:
        req.add_header("Cookie", cookie)
    with urllib.request.urlopen(req, timeout=20) as r:
        final_url = r.geturl()
        data = r.read().decode("utf-8")
    if as_json:
        return json.loads(data)
    return data, final_url


def resolve_short(url):
    """b23.tv 短链 → 真实链接。"""
    if "b23.tv" not in url:
        return url
    try:
        _, final = http_get(url, as_json=False)
        return final
    except Exception:
        return url


def parse_id(s):
    s = resolve_short(s)
    m = re.search(r"(BV[0-9A-Za-z]{10})", s)
    if m:
        return ("bvid", m.group(1)), extract_p(s)
    m = re.search(r"av(\d+)", s, re.IGNORECASE)
    if m:
        return ("aid", m.group(1)), extract_p(s)
    raise ValueError("URL 里找不到 BV 号或 av 号")


def extract_p(url):
    m = re.search(r"[?&]p=(\d+)", url)
    return int(m.group(1)) if m else None


def get_video_info(kind, vid, p, cookie):
    q = f"?{'bvid' if kind == 'bvid' else 'aid'}={vid}"
    d = http_get(API_VIEW + q, cookie)
    if d.get("code") != 0:
        raise RuntimeError(f"获取视频信息失败: {d.get('code')} {d.get('message')}")
    data = d["data"]
    pages = data.get("pages", [])
    cid = data["cid"]
    duration = data.get("duration", 0)
    if pages and p and 1 <= p <= len(pages):
        cid = pages[p - 1].get("cid", cid)
        duration = pages[p - 1].get("duration", duration)
        log(f"分P视频: 共{len(pages)}集，取第{p}集 cid={cid}")
    return {
        "aid": data["aid"],
        "cid": cid,
        "bvid": data["bvid"],
        "title": data["title"],
        "duration": duration,
        "p": p or 1,
    }


def list_subtitles(bvid, cid, cookie):
    """返回 (subtitles 列表, need_login 标志)。

    need_login_subtitle=True 且列表为空时，表示公开渠道拿不到字幕；
    既然我们已带登录 cookie 仍为空，就可判定该视频确实没有字幕，
    无需再傻等重试(比靠多次空响应判断更准更快)。
    """
    d = http_get(f"{API_PLAYER}?bvid={bvid}&cid={cid}", cookie)
    if d.get("code") != 0:
        return [], False
    sub = d.get("data", {}).get("subtitle", {})
    return (sub.get("subtitles", []) or []), bool(sub.get("need_login_subtitle"))


def normalize(url):
    return ("https:" + url) if url.startswith("//") else url


def is_verified(url, aid, cid):
    """AI 字幕 URL 前缀 = prod/{aid}{cid}，匹配则必属本视频。"""
    return bool(url) and f"/ai_subtitle/prod/{aid}{cid}" in normalize(url)


def pick_track(subs, aid, cid):
    """
    优先取前缀校验通过的 AI 字幕(最可靠)；
    其次人工字幕(type 非 ai)；再次任意中文；最后任意非空。
    返回 (track, verified_bool)。
    """
    for s in subs:
        if is_verified(s.get("subtitle_url", ""), aid, cid):
            return s, True
    for s in subs:
        lan = (s.get("lan") or "").lower()
        if (lan.startswith("zh") or lan == "ai-zh") and not s.get("ai_type") and s.get("subtitle_url"):
            return s, False
    for s in subs:
        if s.get("subtitle_url"):
            return s, False
    return None, False


def fetch_subtitle(info, cookie):
    aid, cid, bvid = info["aid"], info["cid"], info["bvid"]
    saw_any = False
    fallback = None
    for i in range(1, MAX_TRIES + 1):
        subs, need_login = list_subtitles(bvid, cid, cookie)
        if subs:
            saw_any = True
        # 已带 cookie 仍为空且接口标记 need_login_subtitle → 该视频确无字幕，提前结束
        elif need_login:
            log(f"[try {i}] 接口标记 need_login_subtitle 且字幕为空 → 判定无字幕")
            return None, None, False
        track, verified = pick_track(subs, aid, cid)
        if track and verified:
            url = normalize(track["subtitle_url"])
            log(f"[try {i}] 命中本视频字幕(前缀校验通过): {track.get('lan')}")
            return http_get(url, cookie)["body"], track.get("lan", "zh"), saw_any
        if track and fallback is None:
            fallback = track   # 记一个非校验候选(可能是人工字幕，wbi 下通常也是对的)
        log(f"[try {i}] 未命中校验版({len(subs)}条)，重试...")
        time.sleep(RETRY_SLEEP)
    # wbi 稳定，若始终有非空轨但前缀格式特殊(如人工字幕)，用 fallback 兜底
    if fallback:
        url = normalize(fallback["subtitle_url"])
        log(f"[fallback] 用非校验候选: {fallback.get('lan')}")
        try:
            return http_get(url, cookie)["body"], fallback.get("lan", "zh"), saw_any
        except Exception:
            pass
    return None, None, saw_any


def to_ts(sec):
    sec = float(sec)
    h, m, s = int(sec // 3600), int(sec % 3600 // 60), sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")


def sanity_ok(body, duration):
    if not body:
        return False
    if duration and duration > 120 and len(body) < max(20, duration // 60):
        log(f"[warn] 字幕仅 {len(body)} 条，时长 {duration}s，疑似残缺")
        return False
    return len(body) >= 3


def write_outputs(info, body, lan, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", info["title"])
    srt = os.path.join(out_dir, f"{safe}.{lan}.srt")
    txt = os.path.join(out_dir, f"{safe}.全文.txt")
    jsn = os.path.join(out_dir, f"{safe}.字幕.json")
    with open(srt, "w", encoding="utf-8") as f:
        for i, x in enumerate(body, 1):
            f.write(f"{i}\n{to_ts(x['from'])} --> {to_ts(x['to'])}\n{x['content']}\n\n")
    open(txt, "w", encoding="utf-8").write(" ".join(x["content"] for x in body))
    json.dump(body, open(jsn, "w", encoding="utf-8"), ensure_ascii=False)
    return srt, txt, jsn


def main():
    if len(sys.argv) < 3:
        log("用法: python3 fetch_subtitle.py <url_or_bvid> <output_dir>")
        sys.exit(4)
    target, out_dir = sys.argv[1], sys.argv[2]

    cookie = read_cookie()
    if "SESSDATA" not in cookie:
        log("错误: 未检测到登录 cookie(~/.local/bin/BBDown.data 无 SESSDATA)，请先运行 login.sh。")
        sys.exit(4)

    try:
        (kind, vid), p = parse_id(target)
        info = get_video_info(kind, vid, p, cookie)
    except Exception as e:
        log(f"错误: {e}")
        sys.exit(4)

    log(f"视频: {info['title']} (BV{info['bvid'][2:]} aid={info['aid']} "
        f"cid={info['cid']} p={info['p']} 时长{info['duration']}s)")

    body, lan, saw_any = fetch_subtitle(info, cookie)

    if body is None:
        status = "no_subtitle" if not saw_any else "unverifiable"
        msg = ("该视频没有可用字幕(接口多次返回空)。" if not saw_any
               else "有字幕但拿不到匹配本视频的版本。")
        log("结论: " + msg)
        print(json.dumps({"status": status, "title": info["title"], "bvid": info["bvid"]},
                         ensure_ascii=False))
        sys.exit(2 if not saw_any else 3)

    if not sanity_ok(body, info["duration"]):
        log("结论: 字幕未通过合理性校验(疑似残缺)。")
        print(json.dumps({"status": "unverifiable", "title": info["title"], "bvid": info["bvid"]},
                         ensure_ascii=False))
        sys.exit(3)

    srt, txt, jsn = write_outputs(info, body, lan, out_dir)

    # 字幕密度检测：字幕≠完整视频理解。长视频若字幕过稀疏，往往靠 PPT/代码/
    # 画面演示等视觉内容，此时只凭字幕写"完整笔记"会失真，需提醒补关键帧/OCR。
    chars = sum(len(x["content"]) for x in body)
    dur = info["duration"] or 0
    cpm = round(chars / (dur / 60), 1) if dur >= 60 else None
    sparse = bool(cpm is not None and dur > 300 and cpm < 100)
    if sparse:
        log(f"[warn] 字幕密度仅 {cpm} 字/分钟(时长{dur}s)，疑似依赖画面/PPT，"
            f"字幕不足以覆盖全部内容。")

    log(f"成功: {len(body)} 条字幕已写出。")
    print(json.dumps({
        "status": "ok", "title": info["title"], "bvid": info["bvid"],
        "duration": info["duration"], "lines": len(body), "lang": lan,
        "chars": chars, "chars_per_minute": cpm, "sparse": sparse,
        "srt": srt, "txt": txt, "json": jsn,
    }, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
