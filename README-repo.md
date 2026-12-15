# 嗨球直播源（自动更新）

把 [嗨球 hiqiu.app](https://hiqiu.app/#watch) 的赛事视频源转成 IPTV 播放列表，每 10 分钟由 GitHub Actions 自动刷新。

## 订阅地址

- M3U：`https://gan258456.github.io/hiqiu-live/hiqiu.m3u`
- TXT：`https://gan258456.github.io/hiqiu-live/hiqiu.txt`

导入 TVBox / 影视仓 / 电视 IPTV 客户端即可。

## 说明

- 源是**逐场比赛**的 HLS 流：比赛开始接口才下发地址，结束后作废，所以必须定时刷新（本仓库用 `schedule: */10`）。
- 每场比赛通常有多路信号（中文解说 / 直播N / 原声），各自是一个频道，卡了换下一路。
- 流程：`hiqiu2m3u.py` 拉 `https://hiqiu.app/api/matches?tab=fixtures&view=list` → 取每场的 `signals[].src` → 探测存活（200 且首行 `#EXTM3U`）→ 生成 `hiqiu.m3u` / `hiqiu.txt` → 提交到本仓库，GitHub Pages 直接对外提供。
- 手动刷新：Actions 里跑一次 `更新嗨球直播源`。本地跑：`python3 hiqiu2m3u.py`。

仅供个人自用，不要公开分发。
