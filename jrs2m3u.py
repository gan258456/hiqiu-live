#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""JRKAN 直播（m.jrs33.com）直播源抓取

干什么：
  1. 用无头浏览器渲染 m.jrs33.com，拿到比赛的联赛/主客队/线路入口（页面是 JS 渲染的，纯请求拿不到）；
  2. 顺着播放页链（steamXX.html → sm.html?id= → /play/{id}.html → iframe 参数）解析出真正的 m3u8；
  3. 顺便抓「纬来体育」这个常驻频道的流；
  4. 只写入【实测能播】的线路：域名解析失败、404/410、拿不到 #EXTM3U 的一律丢弃。
     该站换过 CDN，历史线路大量指向已注销域名（如 hdl3.hwshb.com），必须严格过滤。

用法：
  python jrs2m3u.py --append hiqiu.m3u   # 把可用线路追加进现有订阅
  python jrs2m3u.py --out jrs.m3u        # 单独生成一份
  python jrs2m3u.py --dry-run            # 只体检、打印结果，不写文件
"""
import argparse
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
BASE = "https://m.jrs33.com/"
LIST_SEL = "#loc-data-list .sub_list ul.item[data-lid]"
ROW_JS = """() => [...document.querySelectorAll('%s')].map(r => ({
  lid: r.dataset.lid || '',
  lea: (r.querySelector('.lab_events .name') || {}).innerText || '',
  home: (r.querySelector('.lab_team_home .name') || {}).innerText || '',
  away: (r.querySelector('.lab_team_away .name') || {}).innerText || '',
  logo: (r.querySelector('.lab_team_home img') || {}).src || '',
  st: (r.querySelector('.lab_vs .sub_status') || {}).innerText || '',
  ch: [...r.querySelectorAll('.lab_channel a.item.me')].map(a => ({
        name: (a.innerText || '').trim() || '直播', href: a.href || ''}))
})).filter(r => r.home && r.away)""" % LIST_SEL


def fetch(url, referer=BASE, timeout=15, limit=None):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Referer": referer, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit).decode("utf-8", "ignore") if limit else r.read().decode("utf-8", "ignore")


def _launch(p):
    """优先用 playwright 自带浏览器；版本对不上时退回本机缓存里的 chrome"""
    try:
        return p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
    except Exception:
        import glob
        pats = ["~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome",
                "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"]
        cands = []
        for pat in pats:
            cands += glob.glob(os.path.expanduser(pat))
        for c in sorted(cands, reverse=True):
            try:
                return p.chromium.launch(executable_path=c,
                                         args=["--no-sandbox", "--disable-dev-shm-usage"])
            except Exception:
                continue
        raise


def scrape():
    """返回 (比赛行, 纬来体育流地址)"""
    from playwright.sync_api import sync_playwright
    rows, wlty = [], ""
    with sync_playwright() as p:
        br = _launch(p)
        ctx = br.new_context(user_agent=UA, viewport={"width": 390, "height": 844},
                             ignore_https_errors=True)
        page = ctx.new_page()
        try:
            page.goto(BASE, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector(LIST_SEL, timeout=45000)
            page.wait_for_timeout(2500)
            rows = page.evaluate(ROW_JS)
        except Exception as e:
            print("列表抓取失败:", e, file=sys.stderr)

        # 纬来体育（常驻频道，24 小时）
        try:
            got = []
            pg = ctx.new_page()
            pg.on("request", lambda r: got.append(r.url) if ".m3u8" in r.url else None)
            pg.goto(BASE + "wlty.html", wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(9000)
            if got:
                wlty = got[0]
            pg.close()
        except Exception as e:
            print("纬来体育抓取失败:", e, file=sys.stderr)
        br.close()
    return rows, wlty


def resolve(play_url):
    """播放页 → 真实 m3u8"""
    try:
        b1 = fetch(play_url)
        m = re.search(r'<iframe[^>]*src=["\']([^"\']+)', b1)
        if not m:
            return None
        iframe = urllib.parse.urljoin(play_url, m.group(1))
        b2 = fetch(iframe, play_url)
        idv = re.search(r'sm\.html\?id=([^&"\']+)', iframe)
        if not idv:
            m3 = re.search(r'id=([^"\'&>]+\.m3u8[^"\'&>]*)', b2)
            return urllib.parse.unquote(m3.group(1)) if m3 else None
        page3 = urllib.parse.urljoin(play_url, "/play/%s.html" % idv.group(1))
        b3 = fetch(page3, iframe)
        m3 = re.search(r'id=([^"\'>]+)', b3)
        if not m3:
            return None
        u = urllib.parse.unquote(m3.group(1))
        if u.startswith("//"):
            u = "https:" + u
        return u
    except Exception:
        return None


def check(url):
    """(能不能播, 原因)。严格：必须看到 #EXTM3U 才算活。"""
    host = urllib.parse.urlparse(url).netloc
    try:
        socket.gethostbyname(host)
    except Exception:
        return False, "域名已失效"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": BASE})
        with urllib.request.urlopen(req, timeout=12) as r:
            head = r.read(2048).decode("utf-8", "ignore")
        return ("#EXTM3U" in head), ("可播" if "#EXTM3U" in head else "不是 HLS")
    except urllib.error.HTTPError as e:
        return False, "HTTP %d" % e.code
    except Exception as e:
        return False, "请求失败：%s" % str(e)[:40]


def extinf(i, ch):
    name = ch["name"].replace('"', "'")
    grp = ch["grp"].replace('"', "'")
    logo = ch.get("logo") or ""
    return ('#EXTINF:-1 tvg-id="jrs%d" tvg-name="%s" tvg-logo="%s" group-title="%s",%s'
            % (i, name, logo, grp, name)), ch["url"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--append", metavar="FILE", help="追加到已有 m3u")
    ap.add_argument("--out", metavar="FILE", help="单独输出 m3u")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    rows, wlty = scrape()
    print("抓到比赛 %d 场" % len(rows))

    cand = []
    if wlty:
        cand.append({"name": "JRS·纬来体育", "grp": "JRS·常驻频道", "logo": "", "url": wlty})
    for r in rows:
        if "完" in (r.get("st") or ""):
            continue                      # 已结束的比赛没有信号
        mk = "JRS·%s %svs%s" % (r["lea"] or "赛事", r["home"], r["away"])
        seen = set()
        for c in r["ch"][:2]:
            u = resolve(c["href"])
            if not u or u in seen:
                continue
            seen.add(u)
            cand.append({"name": "%s %s" % (mk, c["name"]),
                         "grp": "JRS·" + (r["lea"] or "赛事"),
                         "logo": r.get("logo", ""), "url": u})

    alive, dead = [], {}
    for ch in cand:
        ok, why = check(ch["url"])
        if ok:
            alive.append(ch)
        else:
            dead[why] = dead.get(why, 0) + 1

    print("候选线路 %d 条，可用 %d 条" % (len(cand), len(alive)))
    for why, n in sorted(dead.items(), key=lambda kv: -kv[1]):
        print("  丢弃 %-16s %d 条" % (why, n))

    if args.dry_run:
        for ch in alive:
            print("  [活] %s  %s" % (ch["name"], ch["url"][:80]))
        return 0

    if not alive:
        print("没有可用线路，订阅保持不变。")
        return 0

    lines = []
    for i, ch in enumerate(alive, 1):
        a, b = extinf(i, ch)
        lines += [a, b]

    if args.append:
        body = ""
        if os.path.exists(args.append):
            body = open(args.append, encoding="utf-8").read().rstrip("\n")
        if not body.startswith("#EXTM3U"):
            body = "#EXTM3U\n" + body.lstrip()
        body = body.rstrip("\n") + "\n" + "\n".join(lines) + "\n"
        open(args.append, "w", encoding="utf-8").write(body)
        print("已追加 %d 条到 %s" % (len(alive), args.append))
    if args.out:
        open(args.out, "w", encoding="utf-8").write("#EXTM3U\n" + "\n".join(lines) + "\n")
        print("已写出 %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
