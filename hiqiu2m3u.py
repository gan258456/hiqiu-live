#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
嗨球(haiqiu.app) 视频源 -> IPTV 直播源(m3u/txt) 生成器

原理：站点前端调用 /api/matches?tab=fixtures&view=list 拿赛程，
每场比赛的 signals[] 里就是可播的 HLS 地址（m3u8）。比赛结束后 signals 会被清空，
所以本脚本要定时重跑 —— 建议用 --loop 或 --serve 常驻。

用法：
  python3 hiqiu2m3u.py                     生成 hiqiu.m3u / hiqiu.txt（一次性）
  python3 hiqiu2m3u.py --loop 300          每 5 分钟重跑一次（前台窗口别关）
  python3 hiqiu2m3u.py --serve 8099        起本地服务 http://IP:8099/hiqiu.m3u 并自动刷新
  python3 hiqiu2m3u.py --serve 8099 --interval 180
  可选：--no-check 跳过存活检测（更快，但会混进失效源）
        --with-upcoming 把未开赛的比赛也列出来（此时无流，播放器会报错，一般不要）
        --out 目录
"""
import argparse, json, os, re, socket, sys, threading, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

BASE = "https://hiqiu.app"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": BASE + "/",
}
TIMEOUT = 20


def http_get(url, limit=200000):
    req = urllib.request.Request(url, headers={**HEADERS, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.status, r.read(limit)


def fetch_matches():
    """取赛程（fixtures 含直播中+未开赛）"""
    out = []
    for tab in ("fixtures", "results"):
        url = f"{BASE}/api/matches?tab={tab}&view=list"
        try:
            st, body = http_get(url)
            data = json.loads(body.decode("utf-8", "ignore"))
            if isinstance(data, list):
                out.extend(data)
        except Exception as e:
            print(f"  [!] 拉取 {tab} 失败: {e}", file=sys.stderr)
    # 去重（同一场可能两个 tab 都有）
    seen, uniq = set(), []
    for m in out:
        if m.get("id") in seen:
            continue
        seen.add(m.get("id"))
        uniq.append(m)
    return uniq


DEAD_CODES = (404, 410)   # 只有明确“没有这一路”才剔除


def check_hls(url):
    """探测 m3u8。返回 (可播, 状态码)
    404/410 -> 该线路确实没上线，剔除
    403/超时/连接失败 -> 可能是地域封锁或防盗链参数过期，保留（换网络/换时间可能就通）
    """
    try:
        st, data = http_get(url, limit=4000)
        head = data[:400].decode("utf-8", "ignore")
        return (st == 200 and "#EXTM3U" in head), st
    except urllib.error.HTTPError as e:
        return False, e.code
    except Exception:
        return False, 0


def build(matches, do_check=True, with_upcoming=False):
    jobs = []  # (priority, sortkey, chan)
    for m in matches:
        signals = m.get("signals") or []
        if not signals and not with_upcoming:
            continue
        league = (m.get("league") or m.get("sport") or "赛事").strip()
        home = (m.get("home") or {}).get("name", "").strip()
        away = (m.get("away") or {}).get("name", "").strip()
        status = m.get("status") or ""
        logo = (m.get("home") or {}).get("logo") or ""
        heat = m.get("heat") or 0
        for s in signals:
            src = (s.get("src") or "").strip()
            if not src:
                continue
            tag = (s.get("name") or "源").strip()
            # 频道名：嗨球·NBA 火箭vs尼克斯 中文解说27
            name = f"嗨球·{league} {home}vs{away} {tag}".replace("  ", " ")
            jobs.append({
                "name": name,
                "url": src,
                "group": f"嗨球·{league}",
                "logo": logo,
                "heat": heat,
                "live": status == "live",
            })
    # 去重 URL（不同信号偶尔指向同一路）
    uniq, seen = [], set()
    for j in jobs:
        if j["url"] in seen:
            continue
        seen.add(j["url"])
        uniq.append(j)

    if do_check and uniq:
        with ThreadPoolExecutor(max_workers=8) as ex:
            res = list(ex.map(lambda j: check_hls(j["url"]), uniq))
        kept, dropped = [], []
        for j, (ok, code) in zip(uniq, res):
            (kept if (ok or code not in DEAD_CODES) else dropped).append(j if (ok or code not in DEAD_CODES) else (j, code))
        okn = sum(1 for ok, _ in res if ok)
        print(f"  探测 {len(uniq)} 路：可播 {okn} 路，疑似地域/防盗链 {len(kept)-okn} 路，确认失效剔除 {len(dropped)} 路")
        uniq = kept
    uniq.sort(key=lambda j: (not j["live"], -j["heat"], j["name"]))
    return uniq


def write_outputs(chans, outdir):
    os.makedirs(outdir, exist_ok=True)
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    m3u = ["#EXTM3U"]
    for i, c in enumerate(chans, 1):
        m3u.append(
            f'#EXTINF:-1 tvg-id="hiqiu{i}" tvg-name="{c["name"]}" '
            f'tvg-logo="{c["logo"]}" group-title="{c["group"]}",{c["name"]}'
        )
        m3u.append(c["url"])
    m3u_path = os.path.join(outdir, "hiqiu.m3u")
    with open(m3u_path, "w", encoding="utf-8") as f:
        f.write("\n".join(m3u) + "\n")
    txt_path = os.path.join(outdir, "hiqiu.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        for c in chans:
            f.write(f'{c["name"]},{c["url"]}\n')
    print(f"  [{ts}] 写出 {len(chans)} 个频道 -> {m3u_path}")
    return m3u_path, txt_path


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def serve(port, outdir, interval):
    from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

    def refresh_loop():
        while True:
            try:
                do_once(outdir, True, False)
            except Exception as e:
                print("  [!] 刷新失败:", e, file=sys.stderr)
            time.sleep(interval)

    threading.Thread(target=refresh_loop, daemon=True).start()

    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=outdir, **kw)

        def log_message(self, *a):
            pass

    print(f"\n电视/播放器填这个地址：")
    print(f"   http://{lan_ip()}:{port}/hiqiu.m3u")
    print(f"   http://{lan_ip()}:{port}/hiqiu.txt")
    print("（Ctrl+C 停止）\n")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()


def do_once(outdir, do_check=True, with_upcoming=False, quiet=False):
    if not quiet:
        print("拉取赛程...")
    ms = fetch_matches()
    chans = build(ms, do_check=do_check, with_upcoming=with_upcoming)
    write_outputs(chans, outdir)
    if not quiet:
        for c in chans:
            print(f"  + {c['name']}\n      {c['url']}")
        if not chans:
            print("  （当前没有直播中的比赛，站点 signals 为空；等有比赛再跑）")
    return chans


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--loop", type=int, default=0, help="每 N 秒重跑一次")
    ap.add_argument("--serve", type=int, default=0, help="起 HTTP 服务端口")
    ap.add_argument("--interval", type=int, default=300, help="serve 模式下刷新间隔秒")
    ap.add_argument("--no-check", action="store_true", help="跳过可用性探测")
    ap.add_argument("--with-upcoming", action="store_true")
    a = ap.parse_args()

    if a.serve:
        serve(a.serve, a.out, a.interval)
        return
    if a.loop:
        while True:
            try:
                do_once(a.out, not a.no_check, a.with_upcoming)
            except Exception as e:
                print("  [!] 出错:", e, file=sys.stderr)
            print(f"  {a.loop}s 后刷新...\n")
            time.sleep(a.loop)
    do_once(a.out, not a.no_check, a.with_upcoming)


if __name__ == "__main__":
    main()
