# 嗨球直播源（自动更新）

把 [嗨球 hiqiu.app](https://hiqiu.app/#watch) 的赛事视频源转成 IPTV 播放列表，由 GitHub Actions **每 10 分钟**自动刷新一次。

## 订阅地址

| 格式 | 地址 |
| --- | --- |
| M3U（推荐） | `https://gan258456.github.io/hiqiu-live/hiqiu.m3u` |
| TXT | `https://gan258456.github.io/hiqiu-live/hiqiu.txt` |

导入 TVBox / 影视仓 / 电视 IPTV 客户端即可；手机先用浏览器打开确认能下载。

## 原理

1. `GET https://hiqiu.app/api/matches?tab=fixtures&view=list` 拿到全部赛程；
2. 每场比赛对象里的 `signals[].src` 就是现成的 m3u8（前端不做二次换取，也没有 DRM）；
3. 探测每路是否可用：**只有 404/410 才剔除**；403、超时一律保留（GitHub 的服务器在海外，部分线路对境外 IP 不友好，但对国内播放器是通的）；
4. 生成 `hiqiu.m3u` / `hiqiu.txt` 提交回本仓库，GitHub Pages 直接对外提供。

## 重要限制

- 源是**逐场比赛**的流：开赛后接口才下发地址，比赛结束 `signals` 直接清空。所以列表里只会有"此刻正在直播"的几场，没有固定 24 小时频道。
- 每条流地址都带防盗链参数（腾讯云 `txSecret/txTime`），约 24 小时过期；本仓库每 10 分钟换一次，正常不用管。
- GitHub 的 cron 是**尽力而为**，实际触发可能比整点晚 5~15 分钟；比赛刚开赛那几分钟可能还没抓到，等下一轮即可。
- 每场比赛常有多路信号（中文解说 / 直播N / 原声），各自是一个频道，卡了换下一路。

## 本地跑

```bash
python3 hiqiu2m3u.py                 # 生成一次
python3 hiqiu2m3u.py --loop 300      # 每 5 分钟刷新
python3 hiqiu2m3u.py --serve 8099    # 起 HTTP 服务给电视用
```

仅供个人自用，不要公开分发。

## JRKAN 直播（m.jrs33.com）源

仓库里多了 `jrs2m3u.py`，会把 [JRKAN 直播](https://m.jrs33.com/) 的比赛线路解析成 m3u8 并追加到 `hiqiu.m3u`，`group-title` 以 `JRS·` 开头，可和嗨球的分开。

**当前实测状态：0 条可用。** 2026-12-15 检测：

| 站点线路 | 实际落点 | 结果 |
| --- | --- | --- |
| 比赛 直播①/②/③（三套镜像 play.sportsteam368.com / play.jgdhds.com / play.sportsteam7777.com） | `hdl3.hwshb.com` | 域名已注销（NXDOMAIN），播放 100% 失败 |
| 纬来体育（常驻频道） | `hlsz.yjjcfw.com` | 域名已注销（NXDOMAIN） |

所以脚本的规则是**严格体检**：域名解析不了、404/410、拿不到 `#EXTM3U` 的一律丢弃，宁可一条不写也不往订阅里塞死链。
等站点换回可用 CDN 之后，下一轮运行会自动把这些频道并进来 —— 手动点一次 `Run workflow` 即可验证。

另外 GitHub 的海外 runner 打开 m.jrs33.com 列表会超时（站点对境外 IP 不友好），这也是它经常输出「抓到比赛 0 场」的原因，属于正常现象，不会影响嗨球那部分。
