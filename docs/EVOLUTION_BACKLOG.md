# ContentFlow Workspace Evolution Log & Kaizen Backlog

本文档是 ContentFlow 工作室的持久化经验库与渐进式升级清单，用于沉淀实测数据结论，并驱动空闲时段与定时任务下的持续微进化（每次认领 1 项，验证后提交 Git）。

---

## 一、 实测流水与爆款对比沉淀结论（Verified Empirical Insights）

1. **历史分区榜样本的封面明度与暗部面积**
   * 当时采样的 `rid=129` 榜首（789 万播放）与 `rid=119` 榜首（632 万播放），封面平均明度为 172.3–195.1，近黑区域（RGB 最大值小于 45）占 0.2%–0.8%。不同梗的样本范围见下方按日期记录的实测。
   * **我方旧版黑底网格封面**（`010/011` 修复前）：平均明度仅 `74.1 ~ 81.6`，死黑暗部占比高达 **`44.3% ~ 57.7%`**，在 B 站亮色双列信息流中呈现明显“课件黑屏感”。
   * **升级实测结果**：切换 `CoverDesigner` 全新 `vivid_scene` 高明度模式后，`008/010/011/012/013` 封面平均明度跃升至 **`155.7 ~ 182.43`**，暗部占比降至 **`7.1% ~ 9.4%`**，客观门禁 `Cover` 维度维持 **`20.0 / 20`** 满分（待下一周期跟踪 `tm_stars` 与点击率变化）。
2. **冷启动赛道与完播留存差异（基于 `bilibili_latest.json` 线上统计）**
   * `007`（纯娱乐宅舞 `BV1Uy4j6hE1T`）：`98` 播放、`13` 点赞（**`13.3%` 点赞率**、`2` 收藏、`5.0` 满星封面）。
   * `002` / `004`（静态白板硬核科普）：3 秒划走率分别达 **`72.22%`** 与 **`63.63%`**，官方封标仅 `2.0 ~ 3.3` 星。
   * **结论**：冷启动期必须以「强情绪反差 + 流行热梗 + 真动态热舞/剧情」为主攻赛道；技术科普须配合真实工具演示或剧情包装，避免纯站桩 PPT。
3. **当前核心外部听感、内存与生成底座演进实况**
   * **真实爆款伴奏体系已打通**：新增 `core/bgm_hunter.py`（`cli.py fetch-bgm`），通过 B 站 WBI 搜索与 DASH 高码率音频抽取生成 `48kHz` 立体声伴奏切片及侧链闪避混音，完整附带 UP 主/BVID【借物表】致谢，彻底告别单薄正弦波蜂鸣器。
   * **镜头节奏与 `O(1)` 内存流式引擎**：`EpisodeAssembler` 已从整段帧数组预加载重构为两帧滑窗流式管道（`probe_video_frame_info` + `stream_interpolated_60fps`），峰值帧缓存 `< 45 MiB` 零 Swap 暴涨；`VideoQualityGate` 将 `release_pyiqa_models(); gc.collect()` 纳入外层 `try...finally` 防泄漏。
   * **旗舰模型标准**：可灵 CLI SSVIP 积分充足，文生图/图生图锚点一律用 `kling-image-v3_0_omni`（2K+），I2V/T2V 一律用旗舰 `kling-video-v4_0`（1080p）或 `kling-video-v3_0_omni`，`motion_control` 用 `kling-video-v3_0`（1080p）；火山方舟 `ARK_API_KEY` 当前已过期（`InvalidSubscription`）。

<a id="trend-case"></a>

### 2026-11-20 ·《非凡之爱》同梗对照与双角色短片

B 站稿件详情的播放快照取于北京时间 2026-11-20 16:48。第一条把梗用于 AI 角色，第二条采用“都是正常人”的改编角度。公开播放流取 480p，按约 4 fps 采样。表中“变化”包含硬切和显著推近或构图变化。

| 样本 | 投稿时间（北京） | 快照播放量 | 实测时长 | 前约 18 秒变化/10 秒 | 全片变化/10 秒 | 封面平均明度 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [大肥鱼 × Claude 版](https://www.bilibili.com/video/BV1JrWJ6JERj/) | 11-08 19:42 | 1,062,523 | 63.48 秒 | 6.61 | 6.30 | 157.57 |
| [都是正常人版](https://www.bilibili.com/video/BV1wLs465EWe/) | 11-19 12:40 | 2,080,028 | 76.10 秒 | 3.87 | 4.60 | 158.42 |
| 本次双角色短片（交付母版） | — | — | 18.00 秒 | 6.11 | 6.11 | 180.44 |

两条样本在相隔 11 天的投稿里用了同一梗，支持尝试双人剧情。母版的节奏落在两条样本等长开头之间。样本经过热门筛选，本片的点击和留存仍需在公开后用账号数据验证。

母版实际采用三个 `kling-video-v4_0` 1080p 档图生视频镜头。下载的三段源片均为 1916×1080、24 fps，经 DIS 光流装配成 1920×1080、60 fps。全片 1080 帧，相邻显示时间戳间隔 16.666–16.667 毫秒。`freezedetect`（−50 dB、0.30 秒）检出 0 段近静止。最终音频为 −14.01 LUFS、−1.67 dBTP，质量门禁为 100/100。人工复看时曾发现台词指向的食物部位在画里看不清，重做末镜并同步调整配音与字幕后，才对这版母版复测。

### 2026-11-21 · 线上遥测与分群归因复盘（冷启动破圈策略转向）

* **账号与库存快照（`2026-11-21 09:15 CST`，零 PII 脱敏）**：粉丝 **`15`**、累计播放 **`558`**、点赞 **`31`**、收藏 **`3`**、评论 **`18`**；已公开 **`10`** 篇（含新完成置顶同步的 `014` `BV117sM6FEVL`）、定时过审待发 **`3`** 篇（`015` `BV12Fs36uECr` 11/21、`016` `BV1AWsh6sEQF` 11/22、`BV1PyyWzqE38` 11/23，均 `state=-40`，`0` 退回）。
* **分群归因实测（`cli.py benchmark --attribution`）**：新娱乐高明度热舞/整活赛道（`n=7`）vs 旧静态白板硬核科普赛道（`n=3`）— 平均播放 **`64.29` vs `36.00`**（**`1.79x`** / `+28.29`）、点赞率 **`6.67%` vs `0.93%`**（`+5.74%`）、平均封标星级 **`3.46★` vs `2.43★`**（`+1.03★`）、平均 3 秒划走率 **`29.91%` vs `51.51%`**（`-21.60%`）、平均完播率 **`41.40%` vs `47.17%`**；头部标杆 `011`（`BV198sw6oEHN`，`129` 播放 / `4.6★`）与 `010`（`BV121sw62EGg`，`129` 播放 / `3.7★`）。
* **冷启动瓶颈观察**：`013`（`BV18AWC6YE3M`）封标达 **`4.9★`**（`tm_pass_rate_pct=97.72%`）但初始推荐曝光极低（`10` 播放 / `2` 点赞 / 完播 `35.71%`）；`014`（`BV117sM6FEVL`）刚转公开处于冷启动初期（`1` 播放 / `1` 点赞，当前诊断 `2.0★`）。单纯 15–20 秒单人短舞缺乏角色羁绊与弹幕讨论议题，难以在 15 粉基数下突破次级推荐池与转粉瓶颈（同类转粉率中位数 `0.09%`）。
* **下阶段策略转向**：切向 **40–60 秒多 AI 角色群像喜剧短剧**（首推 `017` 大肥鱼 × Gemini娘合租运营系列，强化角色反差、剧情反转与弹幕/评论区投票互动），并同步推进 **双 AI 实时互动直播间（`K7`）** 作为实时留存与切片反哺短视频的引流漏斗。

### 2026-11-23 · 根除「小黄人变调/碎切镜」隐患、抢救 017 排期与交付 019 超 1 分钟赛博法庭长片

* **根因诊断与永久工程修复**：
  * **零小黄人保音高保护 (`core/bgm_hunter.py`)**：彻底移除 `concat_or_duck_segments` 中直接以 `np.interp` 线性抽样压扁超时配音导致音高飙升的逻辑；新增 `_time_stretch_preserve_pitch`（FFmpeg WSOLA `atempo` 保音高微调），并对超过 `max_tempo_ratio=1.18` 的台词抛出 `ValueError` 硬拦（已补 `test_concat_or_duck_segments_preserves_pitch_no_chipmunk` 校验 440Hz FFT 音高偏移 `<= ±20Hz`）。
  * **`>= 60.0s` 时长硬门槛与舒展切镜预警 (`core/quality_gate.py`)**：对第 `018+` 期及 `target_duration_sec >= 60` 企划实施 `duration_too_short` 阻断红线，严禁再生产超短视频；在 `_eval_visual_dynamics` 增加 `median_cut_gap_sec < 1.8s` 密切换告警（同步固化至 `AGENTS.md`）。
* **巡检恢复与 017 抢救实况**：
  * 恢复因重启中断的日巡：`cli.py sync-pins` 同步置顶 `015`（`BV12Fs36uECr`）与 `016`（`BV1AWsh6sEQF`），为 `015`/`014` 补齐 B 站原生 `neutral_mark` AI 声明（`ai_declaration_verified=True`），重新挂载每日 `17:00 / 19:00 CST` 常驻定时巡检。
  * **发布前热抢救 `017`（`BV1VaytzcEp9`，原定 `11/24 18:30 CST`）**：下调 `017` 全部 `beat_punch_bpm=None`、调整自然语速至 `1.06/1.08` 并精简 10 句对白使其自然落窗（经 `/tmp/ep017_rescued_sample.wav` 人工听审无变调），重跑门禁 **`100.0 / 100 [S / VIRAL_READY]`** 并完成 `edit_archive` 视频热替换与 `verify_archive_submission` 回读确认。
* **019 旗舰剧场版 2D 交付（`019_cyber_variety_court_server_busy_trial`，`BV1hsyHzrEzW`）**：
  * **全片 `70.12s`（严格 `>= 60s`） · 舒展中位切镜 `4.00s` · `-14.0 LUFS`**：复用云端 3 主角 Element 与可灵 4.0 原生中文演戏配音（7 幕 WAV + 7 张抽帧联系表全人工核听核看零瑕疵）、`O(1)` OpenCV DIS 60FPS 装配与 `vivid_scene` 高明度封面（`dark<45=12.50%`），通过 `cli.py quality-check --threshold 90`（**`94.0 / 100 [S / VIRAL_READY]`**、`0` 阻断）并成功排期 **`2026-11-26 18:30:00 CST`**（`ai_declaration_verified=True`）。

### 2026-11-23 17:00 CST · 发布前巡检与 Kaizen 切片 K6（多角色情感声线路由器）交付

* **17:00 CST 日巡核验（零 PII）**：
  * **库存与合规回读**：账号粉丝 `15`、累计播放 `695`、点赞 `35`、收藏 `3`、评论 `21`；已公开 `12` 篇置顶全部同步（`already_pinned`），未来 4 天定时排期（`11/23 BV1PyyWzqE38`、`11/24 BV1VaytzcEp9`、`11/25 BV1CqyhzWEhR`、`11/26 BV1hsyHzrEzW`）**`4/4` 均已过审 (`state=-40`) 且原生 AI 声明回读 Verified (`creation_statement_id=101`)**、`0` 退回；评论区无新增高危反馈。
  * **分群归因（`cli.py benchmark --attribution`）**：新娱乐高明度赛道（`n=9`）平均播放 `65.11` vs 旧静态白板（`n=3`）`36.33`（**`1.79x` / `+28.78`**），点赞率 `5.80% vs 0.92%`（`+4.88%`），封标星级 `3.43★ vs 2.43★`（`+1.00★`）。
* **Kaizen 切片 K6 完工**：由于排期存货充足（`4 >= 2` 天），认领并完成 `K6` 多角色情感配音配置档与批量对话合成引擎（详见下方 `K6` 记录）。

### 2026-11-23 19:00 CST · 发布后巡检（BV1PyyWzqE38 公开置顶与流水归因）与 Kaizen 切片 K9 交付

* **19:00 CST 日巡核验（零 PII）**：
  * **库存、置顶与合规回读**：账号粉丝 `15`、累计播放 `695`、点赞 `35`、收藏 `3`、评论 `22`；已公开 `13` 篇（原有 `12` 篇置顶全部 `already_pinned`，今晚 `18:30 CST` 新公开 `BV1PyyWzqE38` 已补发并置顶零 `@` 互动评论 `rpid=321095682417`，原生 AI 声明回读 `Verified` `creation_statement_id=101`）；未来 3 天定时排期（`11/24 017 BV1VaytzcEp9`、`11/25 018 BV1CqyhzWEhR`、`11/26 019 BV1hsyHzrEzW`）**`3/3` 过审 (`state=-40`) 且 AI 声明全部回读 `Verified`**、`0` 退回，无新增紧急观众反馈。
  * **分群归因（`cli.py benchmark --attribution`）**：新娱乐高明度赛道（`n=10`，含刚转公开的 `BV1PyyWzqE38`）均播 `58.60` vs 旧白板（`n=3`）`36.33`（**`1.61x` / `+22.27`**），点赞率 `5.80% vs 0.92%`（`+4.88%`），封标星级 `3.09★ vs 2.43★`（`+0.66★`），头部标杆 `BV198sw6oEHN`（`131` 播放 / `4.5★`）。
* **Kaizen 切片 K9 完工**：排期存货充足（`3 >= 2` 天），完成免费声线纠错（弱音 Edge-TTS 合法化与音调参数透传）及 B 站回读抗限流重试机制（详见下方 `K9` 记录）。

### 2026-11-24 · Swarm 双轨并行：020 打歌棚长片排期交付 + K10 三人铁三角主题直播企划与舞台升级

* **第 020 期旗舰交付（`020_trio_ai_karaoke_cat_fish_battle_mv`，`BV196yRzzELs`）**：
  * **全片 `70.12s`（严格 `>= 60s`） · 60FPS · `-14 LUFS`**：7 幕可灵 4.0 原生中文配音与说唱＋动态闪避 CC0/Free BGM（`BV1254y1V7cJ` / `BV1o4KwzPERi`），亮色 `vivid_scene` 双比例封面（`V_mean=178.04`、`dark<45=11.84%`），门禁 **`91.0 / 100 [S / VIRAL_READY]`**（`0` 阻断，Technical `20/20`、Audio `20/20`、Compliance `20/20`）；已成功定时 **`2026-11-27 18:30:00 CST`**（`aid=117669185526485`、`ai_declaration_verified=True`、`creation_statement_id=101`、`credits_present=True`、`aigc_present=True`），并登记至 `library/creative_ledger.json`；可灵账户剩余 `908` 积分（钻石会员）。至此未来定时排期已延展至 **`11/24–11/27` 共 4 天**（`017`–`020`）。
* **直播企划与舞台升级（K10）**：完成 `docs/LIVE_PROGRAM_TRIO_SHOW.md` 三人 60 分钟主题节目单与 `core/live_studio/` 三主角同台、实时弹幕公投进度条与涨粉庆祝横幅升级（详见下方 `K10` 记录），全仓串行门禁 **`105 passed in 188.71s`**，并已恢复每日 `17:00 / 19:00 CST` 常驻日巡任务。

### 2026-11-24 · Swarm 三方向并行破圈实验交付（021 AI博弈 / 022 科幻微电影 / 023 AI开源监工工具）与原创借物表门禁加固

* **历史审计结论与破圈策略**：对比过去 13 条投稿流水与 B 站实时破圈标杆（如 `BV1Poyaz8Ep4`、`BV1k9ut6GESG`、`BV1fJ3M6DELF`）后，确认旧系列 `015–020` 过度复用自嗨内梗、固定三人角色与同类双胶囊三行封面。经 Swarm 三工兵协同并严格通过 `LOCAL-HEAVY-LOCK` 串行重资源后，一次性交付并排期 3 条零旧梗差异化赛道试水稿件（排期已覆盖至 `2026-11-30`，可灵账号余额 `150` 积分，零 PII）：
  * **方向一 · Ep `021`（`021_ai_game_theory_betrayal_experiment`，`BV1nuyZztEfY`）**：5 个独立隔离 AI 零剧本争夺 1000 万真实博弈实验纪录片（终局鸽鹰双向发毒誓后双双按下 `STEAL` 清零）；`175.33s` 1080P 60FPS，`98.5 / 100 [S / VIRAL_READY]`，`tid=231`（计算机技术），定时 `2026-11-28 18:30:00 CST`（`state=-40`，`ai_declaration_verified=True`）。
  * **方向二 · Ep `022`（`022_ai_auto_reply_day7_scifi_film`，`BV1JGyZzxE2F`）**：100% 原创科幻悬疑微电影《假如你的AI学会替你回微信：7天后竟没人发现你失踪了》（可灵 4.0 电影感长镜头 + 60FPS 深夜手机交互UI + 极简电影海报封面，无竞赛后缀）；`89.000s` 1080P 60FPS，`90.5 / 100 [S / VIRAL_READY]`，`tid=47`（短片·手书），定时 `2026-11-29 18:30:00 CST`（`state=-1` 复核中，`ai_declaration_verified=True`）。
  * **方向三 · Ep `023`（`023_cyber_focus_warden_tool`，`BV1zVyZzREEC`）**：可真实本地运行的纯 Python 标准库 MIT 开源小工具《赛博防摸鱼毒舌监工》（`projects/023_cyber_focus_warden_tool/app/`，支持切屏 3 秒三级警报与罪证小票，端到端冒烟实测通过）；`121.70s` 1080P 60FPS 产品实测片，`95.5 / 100 [S / VIRAL_READY]`，`tid=230`（软件应用），定时 `2026-11-30 18:30:00 CST`（`state=-40`，`ai_declaration_verified=True`）。
* **门禁共性升级（`K11`）**：完善 `core/quality_gate.py` 原创作品借物表署名识别规则并补齐回归单测（详见下方 `K11` 记录）。

### 2026-11-25 17:00 CST · 发布前巡检、直播冷启动分区对标与 K13 零中断热切换交付

* **17:00 CST 日巡核验（零 PII）**：
  * 账号粉丝 `15`、累计播放 `896`、点赞 `37`、收藏 `3`、评论 `24`；已公开 `14` 篇（匹配项目 `13` 篇置顶全部 `already_pinned`），未来 6 天定时排期（`11/25 018 BV1CqyhzWEhR`、`11/26 019 BV1hsyHzrEzW`、`11/27 020 BV196yRzzELs`、`11/28 021 BV1nuyZztEfY`、`11/29 022 BV1JGyZzxE2F`、`11/30 023 BV1zVyZzREEC`）**全部 `state=-40` 过审且连同 `017` `7/7` 回读 `ai_declaration_verified=True`（`creation_statement_id=101`）**、`0` 退回。
  * **分群归因（`cli.py benchmark --attribution`）**：新娱乐高明度赛道（`n=11`）均播 `71.55` vs 旧白板（`n=3`）`36.33`（**`1.97x` / `+35.22`**），点赞率 `4.57% vs 0.92%`（`+3.65%`），封标星级 `3.34★ vs 2.43★`（`+0.91★`），头部单篇 `BV1VaytzcEp9`（`133` 播放 / `3.8★`）。
* **直播冷启动分区对标与晚间档期衔接（`output/live_world_03` → `live_world_04`）**：
  * 下午 `90` 分钟 2D 工坊实播（`430` 句播报、`0` Paid DeepSeek API 调用）结合实时榜单验证：`371` 分区在播房间超 `700` 间、冷启动极易沉底；`1062`（`AI应用·机器人`）当前全区仅 `36` 间在播（`top10_online_floor=626`、首页直达全部房间）且同赛道「大肥鱼」题材活跃。已预上传全新 `1062` 专属 `4:3` 亮色封面 `output/live_world_04/live_cover_1062_v3_4x3.jpg`（`800×600`、`mean_luma=192.9`、`dark<45=8.08%`），与今晚 `18:30 CST` `018` 期发布精准错峰 `2` 分钟（`18:28 CST`）开播承接视频头像在播导流。

---

### 2026-12-02 · Swarm 四工兵零现金并行交付 Ep035–036（连续短剧第 2–3 集）与 K20 官网自动投稿工具

* **连续短剧第 2–3 集全链路 `¥0` 现金并行交付（排期延展至 `2026-12-12 18:30 CST`，共 `11` 天缓冲存货）**：
  * **Ep035《零元修仙第2集！早八迟到怎么办？我用凉白开御剑，把氪金宗门全看傻了！》（`projects/035_modern_cultivation_ep2`，`BV1eK1kzMEMM`，`aid=117714467164519`）**：全片 `70.50s`（`4230` 帧 `1920×1080 @ 60.00fps bt709`），`3` 张可灵 `kling-image-v3_0_omni` 2K 锚点一致锁定 Ep034 主角、`5` 镜 `¥0` 智谱 `cogvideox-flash`（均已等比去角标，`shot_03/05/07` 经免费重抽修去偏青过曝）、`4` 幕 `60FPS` HTML5 Canvas 早八调度与竞速 HUD、免版权阳光 BGM（`BV1NB4y1s7zN`，Roa-《Refresh》）与三角色 Edge-TTS `-14.0 LUFS` 混音；双封面明度 `183.44 / 184.20`（暗部 `4.20% / 3.66%`）；`VideoQualityGate` **`98.0 / 100 [S / VIRAL_READY]`**（`0` 阻断）；经官网表单一次提交排期 **`2026-12-11 18:30:00 CST`**，`schedule_after_queue.py --record-readback` 回读确认 **`state=-40`（通过审核，等待发布）**、`含AI生成内容`（`id=1`）、`1005 动画` 及线上双封面（`rgb_mae=1.0314 / 1.0876`）均 `verified=True`（详见 [035 投递文案](../projects/035_modern_cultivation_ep2/delivery/bilibili.md)，本地回执按 `.gitignore` 隔离）。
  * **Ep036《零元修仙第3集！氪金长老带队踢馆？我用食堂隐身省钱诀，反手把他破防了！》（`projects/036_modern_cultivation_ep3`，`BV1dF1kzGEe6`，`aid=117714534341986`）**：全片 `70.50s`（`4230` 帧 `1920×1080 @ 60.00fps bt709`），`3` 张可灵 2K 锚点、`5` 镜 `¥0` 智谱 `cogvideox-flash`（`shot_03/07` 免费重抽优化质感）、`4` 幕 `60FPS` HTML5 Canvas 食堂隐身雷达与配料表打假审计庭面板、免版权 BGM（`BV1Lg411X7Ce`，LiQWYD-《Feel me》）与三角色 Edge-TTS `-14.0 LUFS` 混音；双封面明度 `184.20 / 186.36`（暗部 `5.08% / 5.51%`）；`VideoQualityGate` **`92.0 / 100 [S / VIRAL_READY]`**（`0` 阻断）；经官网表单提交排期 **`2026-12-12 18:30:00 CST`**，`schedule_after_queue.py --record-readback` 回读确认受理、`state=-1`（复核中）、`含AI生成内容`（`id=1`）、`1005 动画` 及线上双封面（`rgb_mae=0.8202 / 0.8203`）均 `verified=True`（详见 [036 投递文案](../projects/036_modern_cultivation_ep3/delivery/bilibili.md)，本地回执按 `.gitignore` 隔离）。
  * 两期均实现 **`¥0` 现金且 `0` Yike 积分消耗**（原有 `20` 体验积分完整保留），并将可复用共性官网投稿能力沉淀为下方 `K20`。

### 2026-12-02 · Ep034《没钱怎么现代修仙？》高流量破圈混合制片交付

* **面向官方年轻男性受众的破圈验证首作（`projects/034_modern_cultivation_discipline_ep1`，`BV1i21vzoEe4`）**：
  * **9 镜 `¥0` 现金混合架构**：可灵 `kling-image-v3_0_omni`（2K）锁定白T男主 `anchor_01`、`anchor_03` 亮封面底图及重抽去双胞胎后的单人突破锚点 `anchor_02_solo_breakthrough` → **`1` 镜 Yike `wan3.0-video` `720P 5s`**（`shot_01` 实扣 `22.5` 免费试用积分，余 **`20`** 积分）+ **`4` 镜智谱 `cogvideox-flash` `¥0` 空镜/高潮**（`shot_03`/`shot_05` 因初抽偏青过曝，免费重抽 `shot_03_v2`/`shot_05_v2` 修正，全数 `scale=2268:-2,crop=1920:1080` 等比去角标）+ **`4` 幕原生 `60FPS` HTML5 Canvas 系统动效**（`shot_02`/`04`/`06`/`09` 共 `45.0s`，底部 `y=900..1080` 全留白放字幕，详参 [分镜定义](../projects/034_modern_cultivation_discipline_ep1/storyboard.json)）。
  * **音画质检与官网排期**：致谢并切片免版权阳光配乐 `BV1US4y1v7x4`（无版权音乐口袋），`13` 句 Edge-TTS 复听修齐 `c05`/`c06` 重叠与 `c13` 停顿后实现零重叠 `-14 LUFS` 混音；全片 **`70.383s`**（`4223` 帧 `1920×1080 @ 60fps bt709`），`16:9` 与 `4:3` 亮封面暗部仅 `5.85% / 5.04%`；`VideoQualityGate` **`90.0 / 100 [S / VIRAL_READY]`**（音频 `20/20`）；经官网 `official_web`（`.ratio_4_3` / `.ratio_16_9` 精确双封面上载）提交获 **`BV1i21vzoEe4`**（`aid=117711900253683`），回读确认 **`2026-12-10 18:30:00 CST`**、`含AI生成内容`（`id=1`）、`1005 动画` 及双封面（`rgb_mae=0.7921 / 0.8346`）全部 `verified=True`（投递设定见 [034 投递文案](../projects/034_modern_cultivation_discipline_ep1/delivery/bilibili.md)，本地回执按 `.gitignore` 隔离）。

### 2026-12-01 · 第 033 期合租拟音棚

北京时间 18:02 创作中心有 21 稿公开，合计 2,080 播、4 币、10 藏。便利店三人局有 419 播、2 币、3 藏，法庭有 144 播、2 币。队尾为第 032 期，排在 12 月 8 日 18:30。第 033 期延续三位室友，让观众凭声音猜道具。选题参考了先听后看表演的形式。[拟音表演参考](https://www.bilibili.com/video/BV1vqHGzwEMS/)

90 秒的盲猜依次呈现米粒滚铁盘、甩伞布和晃薄铁皮。盲听与揭晓用同一份原创合成声音，结尾叠在一起给智谱生成的五秒雨窗镜头配音。成片注明声音制作方式。公开满 24 小时后，用本期的完播率和真实观众留言检查是否有人猜完三轮。[分镜与声音制作](../projects/033_trio_foley_rain/design/README.md)

首次门禁 88.5 分，暗底波形开场不易看出在猜什么。换成带问题的雨窗开场后，最终门禁 93 分。创作中心已通过审核（`BV1gi1ez1E23`），排在北京时间 12 月 9 日 18:30，线上两版封面、原生 AI 声明和随稿动态均已核实（本地回执已按 `.gitignore` 隔离）。[033 投递文案](../projects/033_trio_foley_rain/delivery/bilibili.md)

### 2026-12-01 · 洗衣房与补帧跟练的选题和交付

北京时间 15:20，创作中心有 21 条公开稿件，合计 2,057 播，比 11 月 27 日 09:17 增加 499 播，粉丝仍为 15。五条三人情景剧（017、018、019、020、024）合计 982 播、3 币、5 藏。便利店有 419 播、2 币、3 藏，前三秒划走 33.48%，完播 30.97%。法庭有 140 播、1 币，完播 65.02%。作为对照，密室实验 118 播，科幻短片 124 播，监工工具 59 播。每个对照方向目前只有一条，工具将在当日 18:30 满 24 小时。[便利店正片](https://www.bilibili.com/video/BV1CqyhzWEhR/) · [法庭正片](https://www.bilibili.com/video/BV1hsyHzrEzW/)

建议下一空档试一集 90 秒的合租洗衣房喜剧。大肥鱼拿泡面跟洗衣机的“最后一分钟”打赌，猫娘掐表，弱音抱着从隔壁取出的衣服经过。结尾拉远，洗衣篮上写着 03，大肥鱼和猫娘蹲在 04 号机前。播后记录首日播放、三秒划走和完播，检验能否同时留住开头和结尾。便利店评论有人问跨镜头的角色一致性和补帧节奏，可以挑一个动作做原速对照花絮。征台词动态本次回读为零评论、零赞、零转发，76 秒配音间已有可独立播放的完整节目。[征台词动态](https://www.bilibili.com/opus/1275226376314552323) · [配音间](../library/motion_cards/convenience_dub/README.md)

031 洗衣房保留了 9 幕、25 句对白。核对最终第一镜和揭晓镜头时，洗衣篮的 03 与滚筒的 04 可在同一帧读到，机器显示“剩余 01:00”。成片 90 秒，96.5 分。[镜头与实配台词](../projects/031_trio_laundry_last_minute/timeline.json) · [片内人物与封面原画署名](../projects/031_trio_laundry_last_minute/delivery/bilibili.md)

032 补帧跟练把 018 期的原始 24 帧镜头与已交付的 60 帧成片并排。观众先看右轨延后半秒的示范，再自行判断右轨提前四分之一秒时该往哪边移。两个动作点等量错开时平移整轨，最后用原速回放验证。成片 180 秒，93 分。两期制作均复用已有角色或镜头，新增可灵积分消耗为零。[跟练章节与素材来源](../projects/032_glasses_frame_workshop/delivery/bilibili.md)

创作中心已确认两稿通过审核，031（`BV1Ca1vzTED9`）于北京时间 12 月 7 日 18:30 发布，找机号的动态随稿发送；032（`BV1no1ezwEU2`）接在 12 月 8 日 18:30。两稿的线上横版、4:3 封面、原生 AI 声明和排期均已回读（本地回执已按 `.gitignore` 隔离）。[031 投递文案](../projects/031_trio_laundry_last_minute/delivery/bilibili.md) · [032 投递文案](../projects/032_glasses_frame_workshop/delivery/bilibili.md)

### 2026-12-01 · Ep030《凌晨2点合租守则》AI 视频 × 60FPS HTML Canvas 混合制片交付

* **高杠杆混合制片首作交付（`projects/030_rules_horror_roommate_ep1`，`BV1y21azcEeq`）**：
  * **10 镜零现金混合架构**：`3` 张可灵 `kling-image-v3_0_omni`（2K `2720×1536`，含图生图主角一致性锁定）→ **`2` 镜 Yike `wan3.0-video` `720P 5s`**（`shot_01`/`shot_08` 先 `--dry-run` 报价 `60`、实扣 **`45.0`** 赠送积分，余额 **`42.5`** 至 `2026-12-06 10:30 CST`，`yike media doctor` 零告警）+ **`4` 镜智谱 `cogvideox-flash` `¥0` 空镜**（`shot_07` 曾见电梯上方乱码牌照，已免费重抽 `shot_07_v2` 消除，全数 `2268×1296 → 1920×1080` 等比去角标）+ **`4` 幕原生 `60FPS` HTML5 Canvas 动效 UI**（手机 5 条规则备忘录、智能门铃监控 HUD、室友林夏聊天反转、片尾 1/2/3 投票卡，共 `45.0s` / `¥0`，全部预留 `y=900..1080` 底部字幕净空区）。
  * **音画质检与官网排期**：配乐采用免版权 `BV1Sf15BuE87`（音梦随行），`14` 句 Edge-TTS 经 `read_file` 试听抓回 `c14` 数字连读（`"123"` → `"一二三"`）与 `c11` 措辞，全员 `natural_ratio < 1.0` 零加速零变调；全片 **`75.367s`**（`4522` 帧 `1920×1080 @ 60fps bt709` `48kHz AAC`），双封面 `mean_luma=187.27/196.56`、暗部 `3.73%/4.83%`；`VideoQualityGate` **`90.5 / 100 [S / VIRAL_READY]`**（封面 `20/20`、音频 `20/20`）；经官网网页表单 `official_web` 提交获 **`BV1y21azcEeq`**（`aid=117709920672217`），`schedule_after_queue.py --record-readback` 回读确认 **`state=-40`（通过审核，等待发布）**、定时 **`2026-12-06 18:30:00 CST`**、`含AI生成内容`（`id=1`）、`1005 动画`（旧 `tid=47`）及线上双封面均 `verified=True`（`rgb_mae=0.698 / 0.7437`）。

### 2026-12-01 · Ep029《毛绒甜品屋》零现金多引擎交付与高流量黑马雷达复盘

* **零现金多引擎组合实测交付（`projects/029_moe_cat_bakery_ep1`，`BV1yb1YzhEud`）**：
  * **引擎协同与成本**：3 张 `kling-image-v3_0_omni`（2K）锚点锁定女主糯米与橘猫主厨造型 -> 5 镜 Yike `wan3.0-video` 720P 5s 实扣 **`112.5`** 赠送积分（单镜 `22.5`、余 **`87.5`**，体验期至 `2026-12-06 10:30 CST`；`touch` 刷新 `mtimeMs` 解决中断上传 `403` 断点）+ 6 镜智谱 `cogvideox-flash`（`¥0`，固定输出 `5.11s @ 1792×1024 37fps`，经精确等比 `scale=2268:1296:flags=lanczos,crop=1920:1080:(iw-1920)/2:(ih-1080)/2,setsar=1,setdar=16/9` 100% 无拉伸切除右下角角标）+ 1 镜交互投票卡（`10.0s`）。
  * **成片、声音与双封面质量**：全片 **`65.500s`**（`1920×1080` `SAR=1:1` `DAR=16:9` `60.00fps` `bt709` `48kHz AAC`），免版权 BGM（`BV1ap4y1s7cg`）配 `edge_tts` 12 句（显式传 `proxy="http://127.0.0.1:7890"`，自然比 `0.747–0.983 <= 1.0` 零变调，并通过 `read_file` 试听抓回 `shot_09` 截尾瑕疵）；双主角未裁切亮色封面 `16:9`（`mean_luma=135.58`, `dark<45=10.59%`）与 `4:3`（`mean_luma=148.30`, `dark<45=10.68%`）；`VideoQualityGate` **`99.0 / 100 [S / VIRAL_READY]`**，`0` 阻断；经官网创作中心网页表单（`official_web`）一次受理过审（`state=-40`，`2026-12-05 18:30:00 CST`），`schedule_after_queue.py --record-readback` 全项通过。
* **高流量小号黑马雷达扫描（`2026-12-01` 线上实测，`<=5万粉`，零 PII）**：
  * 扫描 `32` 条命中 `11` 条黑马：第一人称规则怪谈/伪人悬疑（`BV1GeTi63EHd`，`132s`，`5k-20k` 粉桶 → **`1,169,783` 播 / `64.84×` 杠杆 / `20,297` 收藏**）、末世系统（`BV1fUopBME5R`，`105s`，`1k-5k` 粉桶 → **`245,108` 播 / `144.61×` 杠杆**）、职场/AI 讽刺短剧（`BV1PHad6EESz`，`73s` → **`206,360` 播**）。
  * **战略沉淀**：纯满屏 AI 生成既贵又易在文本/UI 镜产生畸变，转向 **「20–30% AI 主镜 + 25–35% 免费智谱空镜 + 35–50% 60FPS HTML Canvas UI 动效混插」** 作为 Ep030 起的核心高杠杆制片范式。

### 2026-11-27 · 028 两期弱音的原镜回放

018 的第 4 幕从母版第 1803 帧开始（帧号从零计）。原片 0.50 秒与成片 30.55 秒对齐，分别取 2.5 秒，得到 60 个原片帧和 150 个交付帧。把原片的 1.00、2.00 秒与成片的 31.05、32.05 秒并排暂停，可从眼镜桥和指尖核对动作位置。便利店推镜和法庭举槌的封面分别取自各自原片，各自等比取景后再裁出 4:3。

本期旁白用已有的 `scripts.narrate_motion_cards` 生成，时长参数为 90 秒。[镜头编排](../projects/028_haku_same_character/scripts/picture.py)读取 018、019 原始素材和 018 交付母版，把幕内时刻换算为整片时刻。[装配清单](../projects/028_haku_same_character/episode_spec.json)保留已编排的视频流并归一化新旁白。[双比例封面](../projects/028_haku_same_character/scripts/cover.py)直接从两幕原片重新抽图。

交付文件为 1920 × 1080、60 fps、5400 帧，音画均为 90 秒。最终质量检查 91/100，零阻断。自动分析提示局部画面运动和形变，定格帧保留原镜头的眼镜与指尖细节，便于观众自行对比。

11 月 27 日北京时间 10:47 回读，[Ep028](https://www.bilibili.com/video/BV1fJ1pzoEK1/) 已通过审核，定于 12 月 4 日 18:30 发布，接在 027 之后。官网提交前确认两版封面，提交后回读了动画分区、九个标签、借物表、原生 AI 声明和两张线上封面。

### 2026-11-26 · 025–027 的真实操作演示、等比输出与投稿回执

| 项目 | 本次已有证据 | 可复用做法 |
| --- | --- | --- |
| 025 透明 PNG 动画课 | 180 秒，10800 帧。更换封面并更新借物表后，本地质量门禁 92.5/100，零阻断。旧方形图标相对 368 × 420 原画纵向多拉长 42.2%。 | 课程与独立实验室共用像素取样和脚底支点。两版封面改用[原画封面生成器](../projects/025_whale_png_motion_lab/design/cover_base.py)，以双眼中心距除以双眼中点到嘴的距离，原画为 2.171，新本地及线上双封面约 2.173。 |
| 026 双比例封面裁切 | 80 秒，4800 帧，本地质量门禁 96/100，零阻断。2720 × 1536 原画上下各裁 3 像素，以 12/17 的统一倍率生成母图。 | 从同一母图裁出 4:3。用方图、竖图、超宽图等测试开发页和独立 HTML 的两种 PNG 导出，测量同一圆的水平、垂直直径。 |
| 027 鲸鱼专注钟 | 原画头像版成片 600 秒、36000 帧、−14.10 LUFS，本地质量门禁 90/100，零阻断。离线单文件可启动、暂停、继续、重置并保存本地速记。 | 按真实时间完成十分钟跟练。四个阶段分成 20 个 30 秒片段，以全片帧号计算秒数。检查首帧 10:00、倒数第二帧 00:01、最后一帧 00:00。 |

三稿创作中心回读如下，时间均为北京时间。各稿标题、标签、简介、两版线上封面和原生「含AI生成内容」声明（本次 ID 为 1）均已核对。充电关闭，允许转载。

| 期号 / BVID | 平台分区 | 平台保存的档期 | 11 月 26 日回读状态 |
| --- | --- | --- | --- |
| 025 / `BV11NyUzuEAj` | 知识（1010） | 12 月 1 日 18:30 | 17:44:56，通过审核，等待发布（−40）。封面及借物表在原稿号下更新。 |
| 026 / `BV1Pc1EzsEUj` | 科技数码（1012） | 12 月 2 日 18:30 | 17:50:08，通过审核，等待发布（−40）。 |
| 027 / `BV1Cw1EzXEF7` | 科技数码（1012） | 12 月 3 日 18:30 | 18:05:15，通过审核，等待发布（−40）。 |

025 首次接口提交返回 `-412`，026 首次接口提交返回通用参数错误 `21001`。分别查清队列后，通过官方编辑器提交并按新 BVID 回读。系统测试 157 项通过，Ruff 格式、静态检查及 mypy（52 个文件）通过。网页演示和查稿入口见[演示库](../library/motion_cards/README.md)及[定时投稿与回读](../.agents/skills/bilibili-viral-studio/references/scheduled-release.md)。

## 二、 已完成进化记录（Completed Slices）

* ✅ **E1 — 礼仪与比例双重护栏**：清空所有预设及线上简介中的群发 `@股东`；在 `core/quality_gate.py` 中新增 `DAR` vs 分辨率拉伸一票否决项、`@` 群发扣分校验，以及基于 `library/creative_ledger.json` 的近 3 期题材防重校验。
* ✅ **E2 — 008 热替换重制 & 010/011 新梗实景交付**：告别站桩拉伸旧版，上线 `008` 机房伪监控偷跳宅舞（`BV18AWC6YEPa`）、`010` 司凤战损吐蓝血×邦吧星奇摇（`BV121sw62EGg` 兑现「白的黑板」点单并单点礼貌回复）、`011` 社畜弱音《回答我》18:30 街头潮舞（`BV198sw6oEHN`，11/18 18:30 定时发布）。
* ✅ **E3 — 共性工程代码化**：落地 `core/competitor_benchmark.py`（`cli.py benchmark` 对标爆款客观指标）、`core/episode_assembler.py`（`cli.py assemble-episode` 统一 60FPS 光流 + `Beat Punch-In` 鼓点切镜 + `-14 LUFS`）、`core/analytics.py` 去硬编码重构，以及 `core/cover_designer.py` 的 `vivid_scene` 高明度封面引擎并完成 `008/010/011` 线上封面热更新。
* ✅ **E4 — 真实爆款伴奏引擎 (`core/bgm_hunter.py`) + O(1) 流式低内存管线 + 可灵 4.0 旗舰升级 + 全线稿件热升级 (`008/010/011/012`)**：
  * 全线热升级 `008`（真《Telepathy》原曲踩点）、`010`（986万爆款《司凤版雨爱》邦吧原声 + 138 BPM 切镜）与定时稿 `011`（真 Phonk + 街头潮舞原声，11/18 18:30）；
  * 采用旗舰 `kling-video-v4_0` + `kling-video-v3_0` + 真《大展鸿图》二创原声交付 `012_dafeiyu_dazhanhongtu_villa`（`98.0 / 100 [S / VIRAL_READY]`，封面明度 `161.89`、暗部 `7.7%`），热替换原旧白板排期 `009`（`BV1hwWC6PEYu`，已过审 `state=-40`，11/17 18:30 发布），并将 `003`（`BV18AWC6YE3M`）延后至 11/19 18:30。
* ✅ **E5 — `014/015` 排期交付、定型角色参考锁、`CoverDesigner` 满画幅 Rim 辉光修复与遥测自动脱敏**：
  * **定型角色参考锁**：沉淀官方定型立绘至 `library/characters/gemini_neko/`（`fisharchive.cc` NO.004 Gemini娘），确立主力角色一律通过 `kling image_to_image`（`kling-image-v3_0_omni`）锁定锚点并清理旧版抠图缓存的硬规范。
  * **`CoverDesigner` 满画幅辉光修复**：修复 `core/cover_designer.py` 中 `rim_alpha` 局部裁剪模糊边缘问题，升级为满画幅 `rim_alpha` 模糊 + `hero_top_ratio=0.97` 构图，消除高明度实景封面描边切边瑕疵。
  * **遥测 PII 自动脱敏加固**：在 `core/analytics.py`（`BilibiliAnalytics.generate_report`）中先使用原始账号名运行 `build_optimization_directives` 过滤自评论，再将 `account.uid` / `account.uname` / `account.mid` 及评论区 UP 主本人 `uname` 统一脱敏为 `"<REDACTED>"` 后写入 `bilibili_latest.json` 与 `bilibili_growth_report.md`（已补全 `tests/test_publisher.py` 单测并完成线上实测验证）。
  * **排期交付与线上热替换**：
    * `014`（`BV117sM6FEVL`，排期 `2026-11-20 18:30 CST`，线上状态 `[通过审核，等待发布]`）；
    * `015`（`015_gemini_neko_cyber_worker_vlog`，`BV12Fs36uECr`，排期 `2026-11-21 18:30 CST`，线上热替换重制版已过审 `[通过审核，等待发布]`；质检 **`100.0 / 100 [S / VIRAL_READY]`**，封面平均明度 **`160.05`**、暗部 `<45` **`8.0%`**、切镜节奏 **`5.48 cuts/10s`**）。

---

## 三、 待推进微改进队列（Prioritized Kaizen Queue）

每次空闲唤醒或空闲收尾时，按顺序认领 **1 项**实现、验证并更新此处状态：

* ✅ **K0 — 2026-11-19 18:30 CST 前用全新 013（可灵 4.0 + 真伴奏 60FPS）热替换旧白板存货 003**
  * 已交付全新 `013_yowane_rooftop_lixicheng_march`（早八弱音晴空樱花天台×《李羲承进行曲》`BV1bsXQYAEn4` 真原声 60FPS 多景别切镜，门禁 **`94.0 / 100 [S / VIRAL_READY]`**、`0` 阻断，`vivid_scene` 封面平均明度 **`182.43`**、暗部 **`7.55%`**），热替换原 `003` 定时稿 **`BV18AWC6YE3M`**（`aid=117612847570833`，`dtime=1795084200` -> `2026-11-19 18:30 CST`，已过审 `state=-40`）；线上 11/17 (`012` `BV1hwWC6PEYu`)、11/18 (`011` `BV198sw6oEHN`)、11/19 (`013` `BV18AWC6YE3M`) 三支定时排期已 100% 清零老旧静态白板 PPT。
* ✅ **K1 — 真实爆款伴奏提取与多轨侧链闪避混音增强**
  * 已由 `core/bgm_hunter.py`（`cli.py fetch-bgm` + `concat_or_duck_segments`）及双侧链闪避/冲击低音合成落地并应用于 `008/010/011/012/013`。
* ✅ **K2 — 黄金前 2 秒综艺花字与动态贴纸开场钩子**
  * 已在 `core/episode_assembler.py` 落地 `EpisodeSpec.hook_banner_text` / `hook_banner_sec`（流式合成前单次预渲染 `< 1 MiB` `O(1)` 撞色胶囊花字 RGBA 图块 + 前 `0.18s` 弹出缓动，`t >= hook_banner_sec` 零拷贝透传），补充单测 `test_episode_assembler_hook_banner_overlay`（全仓 **`49 passed`** Pytest 100% 通过），并已在 `013` 成片前 `1.6s` 实装验证。
* ✅ **K3 — 发布后 24h/72h 流水自动归因与对比回顾脚本**
  * 已落地 `cli.py benchmark --attribution`（commit `24d41e6`），自动读取脱敏遥测快照统计不同分群的播放量、点赞率、`tm_stars`、`crash_rate_pct` 与 `full_play_ratio_pct`。
  * **线上实测归因结果（`2026-11-19 18:50 CST` 快照，已发布 `9` 篇 + 定时待发 `2` 篇，零 PII）**：
    * **新娱乐高明度热舞/整活赛道（`n=6`）** vs **旧静态白板硬核科普赛道（`n=3`）**：平均播放 **`71.33` vs `35.00`**（**`+36.33` / `2.04x`**）、点赞率 **`6.31%` vs `0.95%`**（**`+5.36%`**）、平均封标星级 **`2.87★` vs `2.43★`**（**`+0.44★`**）、平均 3 秒划走率 **`34.49%` vs `51.51%`**（**`-17.02%`**）、平均完播率 **`51.89%` vs `47.17%`**（**`+4.72%`**；其中已沉淀数据的 `010/011/012` 完播率达 **`82.87% ~ 88.33%`**）。
    * **头部标杆**：`BV121sw62EGg`（`010`，`128` 播放 / `4.69%` 点赞率 / `3.7★` / `82.87%` 完播）与 `BV198sw6oEHN`（`011`，`120` 播放 / `5.00%` 点赞率 / `4.5★` / `87.50%` 完播）。
* ✅ **K4 — 外部真音乐（MiniMax Music / Suno）与情绪语音（MiniMax Speech / Fish-Audio）路由器插件位**
  * 已落地 `core/audio_router.py`（`AudioGenerationRouter`、`SpeechRequest`/`SpeechResult`、`MusicRequest`/`MusicResult`、`ProviderStatus`），支持语音路由优先级 `minimax_speech -> fish_audio -> local_kokoro`（惰性加载 `LocalNeuralTTS` 且 `finally` 必调 `tts.close()`）与音乐路由优先级 `minimax_music -> suno -> bilibili_bgm_hunter`（惰性加载 `BilibiliBgmHunter`），零 Key 或上游 HTTP 异常时自动平滑降级，`get_status()` 与错误日志严格脱敏零密钥泄露；
  * 已同步更新 `config/settings.py`、`.env.example`、`cli.py audio-router-status [--json]` 与 `tests/test_audio_router.py`（9 项全 Mock 离线单测，零 PyTorch/网络依赖）；全仓串行门禁通过（`ruff format --check .` / `ruff check .` / `mypy core cli.py` / `pytest -q` **`60 passed`**）。
* ✅ **K5 — B 站原生 AIGC 声明（`neutral_mark`）投稿/回读校验（`verify_archive_submission`）与投稿回执 PII 自动脱敏（`--dry-run` 安全加固）**
  * 已落地 `core/publisher.py`（`BILIBILI_AI_NEUTRAL_MARK = "作者声明：该视频使用人工智能合成技术"`、`BilibiliUploader.submit_archive` / `upload_to_bilibili_api` / `edit_archive` 的向后兼容 `ai_declaration` 与 `neutral_mark` 透传及两阶段 `21001` 降级、`verify_archive_submission(aid)` 14 项零 PII 只读回验、`redact_auth_status` 统一将 `publish_manifest.json` 与 `advisor_receipt.md` 中的 `mid`/`uid`/`uname`/`dede_userid` 脱敏为 `<REDACTED>`）与 `cli.py publish`（`--ai-declaration`/`--no-ai-declaration`、`--neutral-mark`，且 `--dry-run` 强制锁定 `execute_upload=False` 与 `remote_schedule=False` 杜绝误传）；
  * 已补全 `tests/test_publisher.py`（`20 passed` 覆盖原生声明、回验、PII 脱敏与 `--dry-run --remote-schedule` 零上传安全）；全仓串行门禁通过（`ruff format --check .` `62 files` / `ruff check .` / `mypy core cli.py` `29 source files` / `pytest -q` **`65 passed`**）。
* ✅ **K6 — 多角色高表现力情感配音接入（通过 `core/audio_router.py` 激活 MiniMax Speech / Fish-Audio，打造大肥鱼/Gemini娘/弱音专属声线）**
  * 已落地 `CharacterVoiceProfile`（`dafeiyu` / `gemini_neko` / `yowane_haku` 三角色完整配置档与中英别名解析 `resolve_character_profile`）、`EmotionSpec` + `resolve_emotion_spec`（覆盖 `hype`/`deadpan`/`破防`/`吐槽` 等中英直播情绪映射至 MiniMax 合法标签与 Fish-Audio 表现力标签，并强制自然语速包络 `[0.80, 1.18]` 绝无“小黄人”变调）、`DialogueLine`/`DialogueResult` 串行多角色批量合成及零密钥/零 Fish Reference ID 泄露的 `dialogue_manifest.json` 导出；
  * 已同步扩展 `config/settings.py`（`AUDIO_ROUTER_ENV_VARS` 环境变量映射）、`.env.example`、`cli.py synthesize-speech` 子命令、`cli.py audio-router-status`（展示角色声线表且严格脱敏）及 `tests/test_audio_router.py`（新增 5 项全 Mock 离线单测）；全仓串行门禁通过（`ruff format --check .` `76 files` / `ruff check .` / `mypy` `38 source files` / `pytest -q` **`96 passed in 265.72s`**）。
* ✅ **K7 — 双 AI 实时互动直播间 MVP（`core/live_studio/` 弹幕监听 + 双重合规风控 + OBS 透明舞台 + 高光自动打点切片）**
  * 已落地纯轻量异步包 `core/live_studio/`（仅依赖标准库 + `aiohttp` + `httpx` + `pydantic`，零 PyTorch / GPU 占用）：`safety.py`（`LiveComplianceGuard` 双向输入/输出风控，拦截 PII/Cookie/UID/手机号/邮箱/开盒、中英 Prompt Injection、NSFW/政治/网暴与 `@` 提及，内置强制 `GB 45438-2025` 标识与角色内兜底台词）、`danmaku.py`（16 字节大端 B 站直播二进制帧编解码与受限 `proto_ver=2` zlib 解压、无 UID `DANMU_MSG`/`SEND_GIFT`/`INTERACT_WORD` 解析、匿名访客 `BilibiliDanmakuClient` 与离线 `MockDanmakuSource`）、`director.py`（`DualAILiveDirector` `gift > danmaku > enter > idle` 优先级抢占、可插拔 `OpenAICompatibleResponder` + 零 Key 喜剧对话库兜底、`HighlightTracker` 脱敏 JSONL 与 60–90 秒 `ffmpeg` 切片清单生成）及 `stage_server.py` + `stage.html`（`1920x1080` 高明度 OBS Browser Source 透明舞台、白名单立绘路由防穿越、纯 `textContent` 防 XSS）；
  * 已配套 `scripts/launch_live_mvp.py`（支持 `--mode mock|live`、`--record-highlights`、`--duration-sec` 与低内存巡检）、`docs/LIVE_PLAN_DUAL_AI.md` 运营手册及 `tests/test_live_studio.py`（`12 passed` 离线+WebSocket 单测）；全仓串行门禁通过（`ruff format --check .` `70 files` / `ruff check .` / `mypy core cli.py scripts/launch_live_mvp.py` `35 source files` / `pytest -q` **`77 passed`**）。
* ✅ **K8 — 100% 无头零麦克风全自动 B 站直播引擎 + 非特权 Docker 沙箱（`core/live_studio/bilibili_live_api.py` + `headless_streamer.py` + `Dockerfile.live`）**
  * 已落地全自动无头直播链路：`core/live_studio/bilibili_live_api.py`（`BilibiliLiveController` 封装 `GetInfo` / `Room/update` / 非致命封面上传 / `startLive` / 幂等 `stopLive`，遇到 `code=60024` 自动生成官方人脸认证二维码 `output/live_face_auth_qr.png` 绝不绕过；`RoomStatus`/`StartLiveResult`/`scrub_rtmp_secrets()` 全链路将 RTMP 推流地址、串流码、`room_id`、`uid` 与 Cookie 脱敏为 `<REDACTED_RTMP_URL>` / `<REDACTED>`）、`core/live_studio/headless_streamer.py`（`HeadlessStageRenderer` 1920x1080@30FPS 定型大肥鱼×Gemini娘透明抠图舞台 + 活跃发言光环 + 音频波形 + `15 / 1,000 粉` 进度条 + 右上角永久 `本直播间由 AI 实时驱动互动 · GB 45438-2025` + 脱敏弹幕墙与高对比字幕；`SyntheticAudioMixer` 100% 合成 `s16le` 48kHz 立体声双角色 `edge-tts` + 离线纯 NumPy 旋律回退 + Lo-Fi 自动闪避 BGM，每视频帧精确对齐 `1600` 样本 = `6400` 字节；`HeadlessLiveStreamer` 单 `ffmpeg` 双 OS 管道直推、自动检测 `h264_nvenc` CBR `4500k` 并回退 `libx264`，全程 `try...finally: stop_live` 与高光切片清单导出）、`scripts/launch_headless_live.py`、`Dockerfile.live`（`python:3.12-slim` + `ffmpeg` + `fonts-noto-cjk` 非 root `UID 10001` 零音频设备镜像）及 `docs/LIVE_PLAN_DUAL_AI.md` 升级；
  * **安全与实测验收**：强制零麦克风审计（`grep -rnE "/dev/snd|alsa|pulse|pyaudio|sounddevice" core/live_studio/ scripts/launch_headless_live.py Dockerfile.live` -> **`0` 命中**）；20 秒无头干跑实测达标（`h264_nvenc` `1920x1080` `30/1fps` `yuv420p` `4594 kbps`，`aac` `48000Hz` 立体声，精确 `20.000s`，`mean_volume=-19.5 dB` / `max_volume=-3.1 dB`，抽帧视觉与高光切片清单均人工核验通过）；补全 `tests/test_headless_live.py`（`11 passed`，含 `K7+K8` 共 `23 passed`），全仓串行门禁通过（`ruff format --check .` `74 files` / `ruff check .` / `mypy core cli.py scripts/launch_live_mvp.py scripts/launch_headless_live.py` `38 source files` / `pytest -q` **`88 passed`**）。
* ✅ **K9 — 免费声线纠错（弱音 Edge-TTS 合法化与音调参数透传）与 B 站回读抗限流重试机制**
  * 已在 `core/audio_router.py` 新增 `VERIFIED_FREE_EDGE_TTS_VOICES` 实测免费声线集合与 `CharacterVoiceProfile.edge_tts_pitch`，将 `yowane_haku` 的无效 Azure 专属声线 `"zh-CN-XiaohanNeural"` 修正为已验证免费 `"zh-TW-HsiaoYuNeural"`（`-4Hz`），并为 `dafeiyu`（`-2Hz`）与 `gemini_neko`（`+4Hz`）配置独立音高区分；在 `core/local_tts.py`（`_synth_edge_tts`、`synthesize_text`、`_synthesize_scenes_inprocess`、`synthesize_scenes`、`_cli_main`）与 `cli.py audio-router-status` 全链路向后兼容透传 `edge_pitch`（保留 `inspect.signature` 检测兼容旧版 3/4 参测试替身）；
  * 已在 `core/publisher.py` 为 `BilibiliUploader.verify_archive_submission` 增加瞬时限流/空响应（`-509`/`JSONDecodeError`/`ConnectionError`）指数退避重试，并新增 `verify_archives_batch` 串行批量节奏控制与脱敏兜底返回；
  * 已在 `tests/test_audio_router.py` 与 `tests/test_publisher.py` 补齐离线全 Mock 单测；全仓串行门禁通过（`ruff format --check .` `76 files` / `ruff check .` / `mypy core cli.py scripts/launch_live_mvp.py scripts/launch_headless_live.py` `38 source files` / `pytest -q` **`98 passed in 189.48s`**）。
* ✅ **K10 — 三人铁三角全自动直播企划与舞台/实时投票/涨粉庆祝升级（`docs/LIVE_PROGRAM_TRIO_SHOW.md` + `core/live_studio/` + `scripts/launch_headless_live.py`）**
  * **节目企划文档**：新增 [LIVE_PROGRAM_TRIO_SHOW.md](LIVE_PROGRAM_TRIO_SHOW.md) 并在 [LIVE_PLAN_DUAL_AI.md](LIVE_PLAN_DUAL_AI.md) 建立交叉引用，明确「18:30 投新片 + 19:00–20:00 铁三角直播接力 + 下播高光切片反哺」60 分钟四段式节目单、可选大模型 API 接入指南与 24 GiB 内存错峰规约；
  * **三人舞台与互动引擎**：在 `director.py`、`safety.py`、`headless_streamer.py`、`stage_server.py`、`__init__.py` 与 `scripts/launch_headless_live.py` 落地第三位主角 `yowane`（弱音ハク，`zh-TW-HsiaoYuNeural -4Hz` + 专属中低音离线声部）、`LivePollState` 实时弹幕公投进度条（按昵称去重改投 + 飙升标星）、`notify_follower_count` 涨粉金色横幅与优先台词、默认 `--cast trio` 与自定义 `--poll-topic` / `--poll-options`；
  * **严格门禁与预览验收**：零麦克风词法审计 `0` 命中；15 秒 `--cast trio` 本地无头预览（`h264_nvenc` `1920x1080 @ 30fps` + `48kHz` 立体声）及抽帧视觉均人工核验通过；补齐 `tests/test_live_studio.py` 与 `tests/test_headless_live.py` 单测后全仓串行门禁 **`ruff format/check`（`77 files`）+ `mypy`（`38 files`）+ `pytest -q`（`105 passed in 188.71s`）** 100% 通过。
* ✅ **K11 — 原创非二创作品借物表署名门禁兼容（`core/quality_gate.py`）与三方向并行 A/B/C 破圈实验闭环**
  * 扩展 `VideoQualityGate._eval_compliance` 中 `has_author_attr` 关键词识别集合（新增 `"原创"`、`"CC0"`、`"MIT"`、`"Noto Sans"`、`"Free BGM"`、`"无版权BGM"`），使 100% 原创短片与 MIT 开源工具实测视频在不强制出现同人「作者 / 模型提供」措辞时也能正确取得借物表满分 `6/6`，并在 `tests/test_quality_and_cover.py` 新增 `test_quality_gate_original_work_credits_full_score` 回归单测。
  * Swarm 三工兵完成 `021`（`BV1nuyZztEfY`，`98.5/100`）/ `022`（`BV1JGyZzxE2F`，`90.5/100`）/ `023`（`BV1zVyZzREEC`，`95.5/100`）全部 1080P 60FPS 交付与定时排期登记至 `library/creative_ledger.json`；后续由每日日巡追踪 48h 播放/3s划走/点赞评论流水进行三方向归因决策。
* ✅ **K12 — `4:3` 直播封面自动裁剪修复 + 实时流量/StopLiveData 观测 + 2D 活世界弹幕共建工坊与零 Key Agent 控制桥（`core/live_studio/world_engine.py` + `scripts/live_agent_ctl.py`）**
  * **同业直播对标与冷启动实测结论**：`2026-11-25 09:55 CST` 抓取 B 站 `AI应用·机器人` 分区头部在播样本后确认，小体量冷启动破圈房间（`52` 粉→`449` 在线、`1116` 粉→`2435` 在线、`742` 粉→`2442` 在线）共性在于「持续运转的 2D 活世界 + 巨型倒计时/生存数值锚点 + 3 秒弹幕即时反馈 + Agent 实时工作台明示不是录像 + 观众记忆归属感」。
  * **工程升级**：`BilibiliLiveController.upload_live_cover` 自动将任意比例封面裁剪编码为 B 站合规 `4:3 (800×600)` JPEG 并通过 `platform=web` 提交（实测 `code=0 / cover_updated=True`，彻底消除 `42603`）；`start_live` 安全捕获 `live_key`，新增 `get_live_telemetry` 与 `get_stop_live_data`（以及 `danmaku.parse_room_stats_command` 处理 `WATCHED_CHANGE`/`ONLINE_RANK_COUNT`）；新增 `ViewerMemoryStore`（零 UID 持久化熟人体系）、`LiveAgentWorld` + `WorldStageRenderer`（1080P 30FPS 稳态 `< 33ms/帧`）、`Director.enqueue_agent_speech`、`HeadlessLiveStreamer` `--stage-mode world` 控制桥（`danmaku_inbox.jsonl` / `agent_commands.jsonl` / `world_state.json` / `live_session_report.json`）与 `scripts/live_agent_ctl.py`（无需外部大模型 API Key 即可由 AI Coding Agent 亲手接管操作）；全仓串行门禁通过（`ruff` + `mypy` `40 files` + `pytest -q` `111 passed`）。
* ✅ **K13 — 2D 活世界留存/寻路优化（`b94a9c2`）+ 直播间不断流热更新与分区榜单零 PII 遥测（`core/live_studio/bilibili_live_api.py` + `scripts/live_agent_ctl.py`）**
  * **世界留存与视觉秩序加固（`b94a9c2`）**：落地危机冷却 `CRISIS_COOLDOWN_SEC=300s`、水平主走廊 `CORRIDOR_Y=278` 绕障寻路、2 名明示 AI 标识的工坊助手（`AmbientBotActor` 不虚增真实观众数）、`1`/`打卡` 零门槛入列、真实进房 `45` 秒冷却大肥鱼女声破冰欢迎、`ENTRY_EFFECT` 解析及无上限 `DualAILiveDirector.total_turns_emitted`。
  * **不断流热更新与分区榜单遥测（本次提交）**：新增 `BilibiliLiveController.update_room_info`（同一接口不断流热更新 `title` 与 `area_id`，兼容重构 `update_room_title` 5 键返回）与 `get_partition_room_list`（零 `roomid`/`uid`/`uname` PII 抓取 `room/v3/area/getRoomList` 实时在播总数、`top10_online_floor` 与 `my_rank`）；`core/live_studio/__init__.py` 导出 `BILIBILI_LIVE_AREA_ROOM_LIST_URL`；`scripts/live_agent_ctl.py` 新增 `update-room`（支持 `--notify-stage`）与 `partition-rank` 子命令；在 `tests/test_live_world.py` 补全离线单测并经线上只读冒烟确认 `partition-rank --area-id 1062` 零 PII 泄露（`total_rooms=36`）；全仓串行门禁通过（`ruff format/check` `80 files`、`mypy` `40 source files`、`pytest -q` **`117 passed in 271.33s`**）。
* ✅ **K14 — 直播弹幕防断线升级（`INTERACT_WORD_V2` / WS 重连 / 180s 危机自愈）+ v3「AI 现场制片厂」（4 栋制片建筑 / LIVE 制片大屏 / A·B·C 共创投票 / DeepSeek 幕后解说）& `Ep024` 实况前端制片交付**
  * **v2.1 稳定性与赛博演播台加固**：在 `core/live_studio/danmaku.py` 新增 `INTERACT_WORD_V2` 解析、`reconnect=True` 指数退避自动重连与 `_disconnect_ws(reset_auth=False)` 状态保留；在 `core/live_studio/headless_streamer.py` 开启 `reconnect=True` 并为 `>30s` 场次补充 `t=5s` 首帧自动抽图（`live_frame_check.png`）；在 `core/live_studio/world_engine.py` 上线暗黑玻璃态赛博演播间、`LIVE CAM · 铁三角演播席` 独立肖像区、Lv.2+ 全息鲸鱼夜景底图与 `180s` 危机自愈（`AI巡检小鱼`）根治每 10 秒闹钟刷屏。
  * **v3「AI 现场制片厂」上线**：在 `world_engine.py`（左半区 `互联网热点海 / 角色抓捕屋 / 可灵炼丹房 / 剪辑放映厅` 零碰撞建筑走位 + 右半区 `518×446` LIVE 制片大屏支持 `poll` 投票态与 `preview` 4.5s 等比轮播/闪烁 CLI 终端态，20 帧均值 **`19.03ms/帧`**）、`director.py`（`idle_call_interval_sec=75s` 节流与 `stage_change_seq` 切阶段秒打破冷却解说）、`scripts/launch_headless_live.py` 与 `scripts/live_agent_ctl.py`（`studio-stage` 指令，支持 `A/B/C` 改票去重重算与真实制片进度实时同步）；在 `tests/test_live_world.py` 补齐 4 组单测，全仓串行门禁通过（`ruff format/check` `80 files`、`mypy` `39 source files`、`pytest -q` **`122 passed in 206.64s`**）。
  * **实播复盘与下一步（K15 优先级 P0）**：`live_world_06`（`2680s`）与 `live_world_07`（`1144s`）先后实测观测到 B 站 RTMP 断流后 `ffmpeg tee [f=flv:onfail=ignore]` 仅记 `Slave muxer #0 failed: Broken pipe` 并继续写入本地 `.mkv` 导致房态归零后进程仍在后台空转（`edge-tts` 超时触发 `Thread message queue blocking` 亦放大管道阻塞风险），由下方 `K15` 正式根治；同期完成 `Ep018 (BV1CqyhzWEhR)` 409 播零 `@` 单点技术回复 4 条，与 `Ep024 (024_ai_reverse_interview_human_boss)` 70s 分镜、3 张 `2720×1536` `kling-image-v3_0_omni` 关键帧（`V=191–199`）及无水印高明度 16:9/4:3 封面（`V=203.9 / 212.4`），待可灵视频积分补充后即可补拍 7 幕正文。
* ✅ **K15 — 直播推流断线熔断、有限次自动重连与 Edge-TTS 非阻塞熔断器（`core/live_studio/headless_streamer.py` + `scripts/launch_headless_live.py`）**
  * **FFmpeg `tee` 与队列加固**：将双管道 `-thread_queue_size` 从 `512` 提升至 `2048`，并将 `go-live` 的 `tee` 容错从 `[f=flv:onfail=ignore]...|...` 反转修正为 `[f=flv]{rtmp_url}|[f={fmt}:onfail=ignore]{record_path}`，确保 RTMP 推流断线立刻触发失败而非无限空转写本地 `.mkv`，同时局部落盘故障不影响推流主链路。
  * **双重断流看门狗与有限次自愈重连**：新增 `RtmpStreamDisconnectedError`（已由 `core/live_studio/__init__.py` 导出并全程通过 `scrub_rtmp_secrets()` 脱敏）；在 `_spawn_stderr_reader` 捕获 `Broken pipe` / `Slave muxer #0 failed` 等致命推流错误，同时在 `_world_control_and_telemetry_loop` 接入 `45s` 宽限期后的 `live_status != 1` 连续 `2` 次离线心跳熔断；`run_go_live` 支持有上限的 `max_rtmp_reconnects=2` 指数退避重启（分段轮转 `live_recording_part{N}.mkv`、遇到 `code=60024` 绝不绕过、`finally` 必调 `ctrl.stop_live`），并在 CLI 暴露 `--max-rtmp-reconnects`。
  * **TTS 超时隔离与熔断器**：为 `SyntheticAudioMixer` 接入 `edge_tts_timeout_sec=5.0`、连续 `2` 次失败打开 `60s` 冷却熔断开关（记录 `tts_stats["edge_skipped_cooldown"]`）及 `_prepare_next_turn` / `_produce_one_audio_frame` `12.0s` `wait_for` 离线兜底，防止上游 TTS 超时阻塞 FFmpeg 音视频管道；在 `tests/test_headless_live.py` 补全断流、心跳离线、重连与熔断器全套离线单测并通过零麦克风词法审计（`0` 命中）。
* ✅ **K16 — 仓库 18 GiB 瘦身清理、过时 Skill/文档裁剪与 CI 现代化（`skills-lock.json` + `.gitignore` + `.github/workflows/{ci,release}.yml`）**
  * **安全瘦身实测**：清理废弃 `vendor/{ComfyUI,blender,ebsynth}`、`vendor/MoneyPrinterTurbo/{.venv,storage}` 及历次直播测试 `.mkv` 录像（保留全部分析 JSON、高光清单、抽帧表、封面与 `vendor/kling_cli`、`vendor/bin`），`vendor/` 由 `14G` 降至 `1.8G`、`output/` 由 `6.1G` 降至 `21M`，根分区实测释放 **`18 GiB`**（`262G -> 244G`）。
  * **技能与工作流减负**：移除过期火山方舟 `byted-ark-seedance-skill` / `byted-ark-seedream-skill` 与废弃静态白板 `figure-tutorial-video` 技能目录及 `docs/{FIGURE_VIDEO_ROADMAP,FUTURE_VIDEO_SLATE_018_020,product_research_and_plan}.md`，重置 `skills-lock.json`，补充 `.gitignore` 屏蔽 `projects/*/assets/` 与 `bilibili_verify_receipt.json` 噪音，统一将 `bilibili-viral-studio` / `viral-meme-innovation` 更新至 `>= 60.0s` 与 `>= 2.5s` 叙事节奏基线，并同步精简 `.github/workflows/{ci,release}.yml`、`Makefile`、`pyproject.toml` 与关联单测（移除已删除的 Node 技能检查并重新挂载 `17:00 / 19:00 CST` 常驻巡检）。
* ✅ **K17 — B 站小号黑马选题雷达（`core/breakout_radar.py` + `cli.py breakout-radar` + `.agents/skills/bilibili-breakout-radar/`）**
  * **核心能力（严格零 PII）**：新增 `BreakoutRadarEngine`（WBI 搜索 + `/x/web-interface/view` + 按 `vmid` 去重查询 `/x/relation/stat` 粉丝数）、`analyze_title_structure`（剖析移动端前 20 字钩子 `first_20_chars`、对话引号/数字反差/悬念词及公式化前后缀）、`score_breakout_candidate`（按 `views_per_follower` 倍率与投币/收藏/分享/弹幕强意愿权重评分）与 `evaluate_channel_horse_race`（对照 `trio_sitcom / ai_experiment / scifi_microfilm / oss_tool_demo` 四赛道与 `12/01` 收口门禁），全程匿名化为粉丝量级分档并写入 `library/benchmarks/breakout_radar_latest.{json,md}`。
  * **首轮线上实测雷达（`2026-11-26`，`followers <= 80000`, `views >= 20000`, `duration >= 45s`）**：扫描 `40` 条 BVID 零失败零 PII 命中 **`12`** 条黑马——头部桶 `ai_tool_demo` 占 `7/12`（如 `BV1p3raB8EMh` `3,119` 粉→`203,723` 播/`65.3x`/`10.25%` 收藏率，`BV1ZZAFzWEPJ` `16.5k` 粉→`280,690` 播/`1.11%` 分享率），强反差模型整活 `BV1nJHK6gEtd`（`28.7k` 粉→`3,643,198` 播/`126.8x`）；全部黑马中仅 `8.3%` 带赛事后缀、`33.3%` 带【前缀】标签。同步完成 `tests/test_breakout_radar.py` 离线单测。
* ✅ **K18 — 低价视频 API 统一路由器（智谱/阿里云百炼/Vidu 错峰）与全题材工业化制片底座（`core/cheap_video_providers.py` + `core/production_studio.py` + `core/video_api_router.py`）**
  * **多模型低成本 API 适配（异步无阻塞）**：新增 `core/cheap_video_providers.py` 与 `VideoApiRouter` 阶梯分流（`free` / `economy` / `balanced` / `flagship`），落地 **智谱 BigModel**（`cogvideox-flash` `¥0` 限免体验与 `cogvideox-3` `¥1.00/次` 首尾帧控制）、**阿里云百炼 DashScope**（`wan2.2-i2v-flash` / `wan2.2-kf2v-flash` 480P `¥0.10/s`、`wan2.6-i2v-flash` 1080P 无声 `¥0.25/s` 失败 0 扣费）与 **Vidu 开放平台**（`viduq3-turbo` / `viduq3` `off_peak=True` 夜间错峰 5 折、`start-end2video` 与 `reference2video`）的 `submit_video_task` / `query_video_task` 无阻塞适配器及 `cli.py video-router-status`（`.env.example` 已同步）。
  * **全题材制片引擎与单镜缓存**：新增 `core/production_studio.py`，支持 `photoreal_drama` / `anime_series` / `motion_tool_demo` / `documentary` / `music_variety` / `hybrid` 六大制片模式、`SeriesBible` 固定片场与角色三视图资产锁、`ShotCache`（SHA-256 单镜内容寻址缓存，修改单镜台词不作废整集）及 `estimate_storyboard_budget` / `cli.py plan-production` 事前人民币预算估算；同时升级 `VideoQualityGate._eval_compliance`，允许同 `series_id` 连载作品合理沿用固定场景与剧集模板而不误触发雷同扣分，并补全 `tests/test_cheap_video_and_production.py` 离线全 Mock 单测。
* ✅ **K19 — Ep024–029 复盘沉淀：AI 视频 × 60FPS HTML Canvas 混合制片法、多引擎零现金管线、官网投稿避坑升级至 Skills 与路由单测环境隔离修复**
  * **四份 Skill 与仓库 ignore 加固**：升级 `.agents/skills/{viral-meme-innovation,bilibili-viral-studio,bilibili-breakout-radar}/SKILL.md` 及 `.agents/skills/bilibili-viral-studio/references/scheduled-release.md`，正式落地「`20–30%` AI 主镜 + `25–35%` 智谱免费空镜 + `35–50%` 60FPS HTML Canvas UI 动效混插」工业范式、双主角 `4:3` 安全框（`x=240..1680`）与高明度悬疑（Liminal Bright）封面规范、HTML 卡片底部字幕避让区（`y=900..1080`）、官网网页表单 `official_web` 6 项实测避坑清单与黑马母题乘数表；同步在 `.gitignore` 屏蔽 `yike_*.json` / `zhipu_*.json` / `raw_clips_probe.json` / `timeline_60fps.json` 易变云端缓存。
  * **单测环境隔离修复与全量门禁**：修复 `tests/test_core.py::test_video_api_router_does_not_autoselect_stubs` 未清理宿主 Shell 中 `ZHIPU_API_KEY` 等新版环境变量导致的跨测试泄露；全仓严格串行门禁通过（`ruff check cli.py core/ config/ tests/` 全过、`ruff format --check .` `75 files`、`mypy cli.py core/ config/ tests/` `55 source files`、`pytest -v` **`162 passed in 289.45s`**）。
* ✅ **K20 — 参数化 B 站创作中心官网自动投稿工具（`.agents/skills/bilibili-viral-studio/scripts/official_web_submit.cjs` + 离线单测）**
  * **共性脚本沉淀**：彻底淘汰逐期手写临时 `scratch/submit_*.cjs` 胶水脚本，在 [official_web_submit.cjs](../.agents/skills/bilibili-viral-studio/scripts/official_web_submit.cjs) 落地 `--project <dir>` / `--meta <json>`、`--schedule-at`、`--category`、默认 `--dry` DOM 全检与 `--submit` 单次投稿；集成 SPA 延迟重载、100% 上传判据（避开 `.v-popover` 浮层误判）、「知道了」遮罩清理、`.ratio_4_3`/`.ratio_16_9`＋「上传封面」切页与 `.cover-upload` 激活态双封面兜底、`.videoup-confirm-modal` 自动确认、跨月日历/双列时间选择、重复提交拦截、`exit 3` 验证码/登录绝不绕过中止、以及 `0o600` 原子写入零 PII `output/creator-reconciliation/official-form.json`；同步更新 [scheduled-release.md](../.agents/skills/bilibili-viral-studio/references/scheduled-release.md)。
  * **离线单测与真机双验证**：新增 `tests/test_official_web_submit.py`（10 项全离线 Node+Python 联动单测，覆盖 CLI 参数解析、`bilibili.md` 与 Python 解析器一致性、CST 排期换算、表单校验、零 PII `0o600` 回执与验证码 `exit 3` 桩阻断），并在 `Ep035 (BV1eK1kzMEMM)` 与 `Ep036 (BV1dF1kzGEe6)` 真机官网定时排期中实测一次验证通过。
* ✅ **K21 — 开源引擎与私有人设/期数配置解耦（可插拔 `StudioPack` 与声明式工程规范）**
  * **配置外置层与通用默认抽象**：新增 `core/studio_pack.py`（支持 `~/.contentflow/studio/studio_pack.json`、`CONTENTFLOW_STUDIO_PACK` 与 `"none"` 隔离哨兵）并同步更新 `config/settings.py` 与 `.env.example`（统一通用主持槽位 `HOST_A/B/C` 与 `NARRATOR`）；全面清理 `cli.py`、`core/{cover_designer,studio_renderer,audio_router,asset_library,quality_gate,breakout_radar,competitor_benchmark,server}.py`、`core/live_studio/{__init__,safety,danmaku,director,stage_server,stage.html,headless_streamer,world_engine}` 与 `scripts/{launch_headless_live,launch_live_mvp,live_agent_ctl}.py` 内嵌的特定角色、分集号及硬编码日期，改为声明式 `brief.json`（已为 `002/003/008/009` 补齐 `cover_spec`）+ `library/registry.json` 数据驱动 + `StudioPack` 可选注入。
  * **测试隔离与端到端回归**：在 `tests/conftest.py` 固定测试隔离默认关闭宿主局部 Pack，升级受影响单元/集成测试并新增 `tests/test_studio_pack.py` 完整验证 `StudioPack` 在音视频配音、署名规则、封面 preset、黑马雷达与多人交互直播导演/舞台服务中的可插拔注入；保持零私有剧情/配置混入公共代码库。
* ✅ **K22 — 在线鉴权抗抖动重试与创作中心全量分页采集修复（`core/auth_vault.py` + `core/analytics.py` + `cli.py`）**
  * **Root Cause 修复 1（`AuthVault.verify_bilibili_session` / `get_platform_status`）**：将单次易超时请求升级为最多 `3` 次退避重试（仅对 `RequestException` / `429` / `5xx` / `-509` / `ValueError` 重试，对确定性 `-101` 失效或非瞬态 4xx 零重试直接返回），并向状态字典与 `cli.py auth-status` 透传 `verified_online`、`api_code` 与 `verify_error`，彻底消除网络瞬时抖动误报Cookie过期。
  * **Root Cause 修复 2（`BilibiliAnalytics.fetch_creator_archives`）**：接入按 `pn` 自动全量翻页、瞬态网络/限流重试与按 `bvid`/`aid` 跨页去重，根治 `ps=30` 单页截断早期公开稿件并导致 `totals` 少算的问题（实测全量拉齐 **`33`** 稿：`22` 已公开 + **`11/11`** 已过审 `state=-40` 待发至 `12-12`，合计 `2,109` 播 / `50` 赞 / `4` 币 / `10` 藏 / `61` 评）。
  * **门禁与单测**：新增 2 项全离线单测（覆盖瞬态重试、`-101` 不重试、`verify_error` 透传、跨页去重与 `fetch_all_pages=False`），全仓 `ruff format/check`（`80` 文件）、`mypy`（`59` 文件）与 `pytest -v`（**`178 passed in 309.67s`**）全部通过。
* ✅ **Ep037（`037_anti_imposter_captcha_sitcom`）零现金混合交付与频道增长基建升级（`BV1MZ1kzYE3t` @ `2026-12-06 18:30 CST`）**
  * **新作全流程闭环**：沿用「2K 可灵图生图主角锚点 + 4 段免费智谱 `CogVideoX-flash` 去角标 1080P 动态片段 + 5 幕确定性 60fps HTML5 Canvas 反伪人验证码审计场景 + Edge-TTS `-14 LUFS` 混音」零现金管线产出 `68.967s` 满帧成片，通过 `cli.py quality-check` **`98.0 / 100 [S / VIRAL_READY]`**，经官方网页表单完成提交并回读 `BV1MZ1kzYE3t`（`含AI生成内容`、`16:9` `mae=1.14` / `4:3` `mae=1.24` 双封面一致）。
  * **排期优化与个人空间转化**：完成 `027 / 029 / 030 / 031` 定时档期调优，使 `12-02..12-13` 保持 12 日零断档；同步升级空间个性签名、精选置顶（`BV1CqyhzWEhR`）及新建系列「AI合租搞笑日常」（`series_id=5200233` 已收录 5 部公开合租喜剧，`cli.py analytics` 全量零 PII 回读 `34` 稿 / `0` 退回）。
* ✅ **Ep038（`038_trio_2026_year_end_audit_sitcom`）周末午间错峰高质加餐、基础充电计划开通与置顶同步（`BV1Btk6zeEu3` @ `2026-12-05 12:00 CST`）**
  * **运营即时动作**：执行 `cli.py sync-pins` 补齐 `BV1Pc1EzsEUj` 公开置顶评论；在创作中心开启基础「自定义充电计划」（保留 100% 公域免费推流、未设包月充电专属付费墙）。
  * **周末错峰免费加餐与官方活动绑定**：采用「可灵 `kling-image-v3_0_omni` 2K 定型立绘参考锁 + 可灵旗舰 `kling-video-v4_0` 1080p Pro 开场 5s 主镜 + 智谱 `CogVideoX-Flash` 去角标动态镜头 + 3 幕 60FPS HTML5 Canvas 2026 年终奖账单/同框反杀核验/投票卡 + 侧链无版权欢快 BGM (`BV1mL411478S`)」交付 `67.0s` 1080P 60FPS 成片，通过 `cli.py quality-check` **`98.0 / 100 [S / VIRAL_READY]`**，官网投稿直达 **`BV1Btk6zeEu3`** 并秒过审（`state=-40`，`2026-12-05 12:00 CST`，`16:9 mae=1.30 / 4:3 mae=1.49`，`含AI生成内容`），同时绑定官方活动话题 **`UP动画剧场`**（`topic_id=1186234`）。
  * **待沉淀共性切片（K23 候选）**：在 `official_web_submit.cjs` 增加可选 `--topic` 参数以在首次提交时原生绑定活动话题，并在 `schedule_after_queue.py` 细化账号级基础充电开启后对同人/原创稿件 `open_elec` 的差异化校验。
* ✅ **Ep039（`039_modern_cultivation_ep4`）100% 原创季终大结局 + `Ep037–039` 全套 9:16 站外竖屏引流包（`BV1WekzzrEzg` @ `2026-12-13 12:00 CST`）**
  * **100% 原创连载季终闭环**：严格沿用第 1–3 集主角林渊 2K 可灵锚点与储蓄线（`¥1,260 -> ¥1,334 -> ¥1,380 -> ¥1,400`），采用 4 张可灵 2K 锚点（剩 9 积分）+ 6 段零现金智谱 `CogVideoX-Flash` 去角标动态镜头 + 3 幕 60FPS HTML5 Canvas 雷劫蓄能/零元结丹面板 + 可商用无版权 BGM（`BV1254y1V7cJ`）产出 `67.0s` 1080P 60FPS 成片，通过 `cli.py quality-check` **`92.0 / 100 [S / VIRAL_READY]`**，经官网表单直达 **`BV1WekzzrEzg`** 并完成 `schedule_after_queue.py` 全量回读 **`status="verified"`**（`2026-12-13 12:00 CST`、`16:9 mae=0.99 / 4:3 mae=1.07`、`含AI生成内容`），实现 `12-10..12-13` 四连更无缝收官。
  * **多平台站外引流竖屏库补齐**：完成 `Ep037`、`Ep038`、`Ep039` 三支 `1080x1920 @ 60fps bt709` 竖屏版导出（连同 `Ep034–036` 共 6 支齐备于 `output/vertical_9x16/`），并同步补全跨平台发布话术至 `~/.contentflow/studio/exports/growth_ops_kit.md`。
* ✅ **Ep040（`040_battery_lifespan_system_ep1`）全新 100% 原创新系列首发 + Orchestrator (Neon) Swarm 3 轨并行预制 `Ep041`/`Ep042`（`BV1rskkz5EhH` @ `2026-12-06 12:00 CST`）**
  * **全新 100% 原创 IP 首播闭环**：开篇试播全新都市脑洞系列《手机电量=我的寿命》第 1 集（`“你就剩1%电？”全球电量变寿命，我靠超级省电反杀满电富少！`，30 字命中全部 4 项黑马雷达钩子），采用 4 张可灵 2K 锚点（剩 1 积分）+ 6 段零现金智谱 `CogVideoX-Flash` 去角标 60fps 镜头 + 3 幕确定性 60FPS HTML5 Canvas 功耗对照/三绝技核验/电量报数投票卡 + 无版权欢快 BGM（`BV1Cq4y1K7Ww`）产出 `67.0s` 1080P 60FPS 成片，通过 `cli.py quality-check` **`96.0 / 100 [S / VIRAL_READY]`**，官网表单直达 **`BV1rskkz5EhH`** 且 3 分钟内自动过审（`state=-40`，`2026-12-06 12:00 CST`，`schedule_after_queue.py` 全量回读 **`status="verified"`**，`16:9 mae=0.96 / 4:3 mae=1.04`、`含AI生成内容`），与 `Ep038` 形成周六/周日双午间 12:00 错峰高质矩阵；同步完成第 7 支 9:16 竖屏切片（`output/vertical_9x16/Ep040_电量寿命第1集_9x16.mp4`，`14.11 MB`）及四平台导流话术入库。
  * **Orchestrator (Neon) Swarm 多轨并行预生产**：严格守护 24 GiB RAM 单本地重进程红线，通过 3 个零重内存 `Orchestrator (Neon)` Swarm Worker 并行完成：(1) **`Ep041`**（`041_battery_lifespan_system_ep2` 图书馆抢插座反杀 120W 校霸，全套 9 份剧本/Canvas/配音/提示词文件通过语法与字库验证并提取新无版权 BGM `BV1NB4y1s7zN`）；(2) **`Ep042`**（`042_wifi_networth_system_ep1` 全新第 3 大原创 IP《网速变身价》第 1 集，全套 9 份文件通过新颖度与语法验证并提取新无版权 BGM `BV1Zq4y1T7TN`）；(3) **全渠道空档日历 + 实时黑马雷达 + 23/23 置顶巡检**。
* ✅ **K23 — 官网自动投稿原生 `--topic` 话题绑定与原创/同人 `open_elec` 差异化回读校验（Swarm `kaizen-k23` 独立 worktree 交付）**
  * **核心升级**：在 `.agents/skills/bilibili-viral-studio/scripts/official_web_submit.cjs` 新增 `--topic <name>` / `--topic-id <id>`（支持自动读取 `brief.json` 的 `bilibili_topic_name`/`bilibili_topic_id`、`--topic none` 关闭、自动为话题预留 1 个标签位将 10 个普通标签裁剪至 9 个、参与话题行 DOM 芯片绑定与优雅降级，以及零 PII 写入 `official-form.json`）；在 `.agents/skills/bilibili-viral-studio/scripts/schedule_after_queue.py` 新增 `is_valid_open_elec(open_elec, noncommercial)`，对非商业同人严格校验 `open_elec == 0`，对 100% 原创稿允许 `open_elec in {0, 1}` 兼容账号级基础自定义充电计划。
  * **全量串行门禁通过**：补全 `tests/test_official_web_submit.py`（+5 项）与 `tests/test_schedule_after_queue.py`（+2 项参数化）全离线单测，实测 `ruff check` 全过、`ruff format --check .`（`80` 文件）、`mypy`（`59` 文件）、`node --check` 与 `pytest -q`（**`210 passed in 284.06s`**）全绿通过。
* ✅ **Ep041（`041_battery_lifespan_system_ep2`）全流程交付 + `K24` / `K25` 工程升级与 `Ep043–045` Swarm 并行预制（`BV1L5krzAEnz` @ `2026-12-07 12:00 CST`）**
  * **Ep041 实战首跑通 K23 + K25**：采用 Yike `Wonder-Image-2` 4 张角色一致性锚点（20 积分，1:1 锁定 Ep040 主角陆明）+ 6 段零现金智谱 `CogVideoX-Flash` 去角标镜头 + 3 幕 60FPS HTML5 Canvas 插座限流雷达/跳闸结算/投票卡 + 无版权 BGM（`BV1NB4y1s7zN`）产出 `67.0s` 1080P 60FPS 成片，通过 `cli.py quality-check` **`98.0 / 100 [S / VIRAL_READY]`**（封面与音画均满分 20/20）；实机修正 K23 独立话题槽位校验后经官网表单原生绑定 **`UP动画剧场` (`topic_id=1186234`)** 直达 **`BV1L5krzAEnz`** 并秒过审（`state=-40`，`2026-12-07 12:00 CST`，`schedule_after_queue.py` 回读 **`status="verified"`**、`open_elec_verified=true`、`16:9 mae=1.11 / 4:3 mae=1.21`），随后以 K25 `cli.py export-vertical` 一键产出第 8 支 9:16 竖屏切片（`output/vertical_9x16/Ep041_电量寿命第2集_9x16.mp4`）；频道现已囤 **`15` 稿全部过审 `state=-40` 待发至 `12-13`（0 退回）**。
  * **`K24`（Swarm 独立 worktree 落地）**：在 `core/analytics.py` 与 `core/publisher.py` 新增零 PII 的 `fetch_archive_pin_state` 与 `cli.py sync-pins --dry-run` 真实 `upper.top` 置顶核验（线上实测 `22/22` 公开项目稿 `already_pinned`）；在 `core/breakout_radar.py` 与 `cli.py breakout-radar` 新增 `--max-age-days` 新鲜度过滤与 `--preset anime_short` 动画短片黑马预设。
  * **`K25`（Swarm 独立 worktree 落地）**：新增通用数据驱动 9:16 竖屏引擎 `core/vertical_exporter.py` 与 `cli.py export-vertical`（零私有硬编码、自动解析 `brief.json`/`bilibili.md` 与 `Noto Sans CJK SC` 亮色排版 + `--dry-run`），彻底消除逐期手写竖屏导出脚本。
  * **Swarm 并行预生产与全量门禁**：同步通过 `Orchestrator (Neon)` Swarm 完成 `Ep043`（《零元修仙》S2 Ep1）、`Ep044`（《手机电量=寿命》Ep3）、`Ep045`（《手机电量=寿命》Ep4 季终大结局）三集完整剧本/Canvas/配音/封面脚本预生产及 `Ep042–045` 四平台推广与充电专属番外规划；全仓串行门禁通过（`ruff check` 全过、`ruff format --check .` `83` 文件、`mypy` `62` 文件、`node --check` 与 `pytest -q` **`227 passed in 282.79s`**）。
* ✅ **`K26` / `K27` 智谱生图底座与竖屏排版加固 + `12-03` 晚间开播运营 & `Ep046` Swarm 预制**
  * **`K26`（`core/cheap_video_providers.py` + `cli.py generate-image`）**：新增 `ImagePricingSpec` / `ZHIPU_IMAGE_PRICING`（`glm-image` `¥0.10`、`cogview-4-250304` `¥0.06`、`cogview-3-flash` `¥0`）、`generate_zhipu_image`（支持 `--dry-run` 零请求估价、`normalize_1080p` 精确 16:9 居中裁切与零密钥泄露清洗）及 `cli.py generate-image` 入口，并在 `Ep042` 实测跑通 `glm-image` `1728x960`（`anchor_01`/`anchor_02`）与 `cogvideox-flash`（`shot_01b`）。
  * **`K27`（生产边界加固）**：在 `core/vertical_exporter.py` 修复带中文括号置顶文案的 `cta_body` 括号配对安全切分；在 `core/cheap_video_providers.py` 为智谱 CDN 图片下载加入 3 次指数退避重试（失败保留已付费 CDN URL）并落地 `clean_corner_badge` / `--clean-badge`（OpenCV inpaint + 纯 Pillow 兜底去除右下角 `AI生成` 角标）。
  * **运营与续集预制**：Swarm `live-ops-1203` 于 `12-03` 晚间开播后完成 `Ep031 (BV1Ca1vzTED9)` 置顶首评（`23/23` 公开稿全覆盖）并收录入合集 `《AI合租搞笑日常》`（`series_id=5200233`，共 `6` 集）；Swarm `ep046-author` 完成 `Ep046`（《全球网速=身价》第 2 集）全套剧本/Canvas/配音/封面预生产；全仓串行门禁通过（`ruff` `83` 文件、`mypy` `62` 文件、`node --check` 与 `pytest -q` **`234 passed in 346.89s`**）。
* ✅ **Ep042（`042_wifi_networth_system_ep1`）纯智谱旗舰低成本出片（`¥1.40/集`）+ 95 秒充电免费试播双企划 `Ep047`/`Ep048` 落地（`BV1YPkHzMEoY` @ `2026-12-14 18:30 CST`）**
  * **第 3 大原创 IP 旗舰低成本首跑通**：全程采用智谱 `glm-image`（4 张 `1728x960` + K27 `--clean-badge` 去角标，共 `¥0.40`）+ 智谱旗舰 `cogvideox-3` 黄金 5s 开场（`¥1.00`）+ 5 段免费 `cogvideox-flash` + 3 幕 60FPS HTML5 Canvas + 无版权 BGM（`BV1Zq4y1T7TN`），整集仅耗 **`¥1.40`** 产出 `67.0s` 1080P 60FPS 成片，通过 `cli.py quality-check` **`98.0 / 100 [S / VIRAL_READY]`**（封面与音画均满分 20/20）；经 K23 原生绑定 **`UP动画剧场` (`1186234`)** 直达 **`BV1YPkHzMEoY`**（`2026-12-14 18:30 CST`，`schedule_after_queue.py` 首次回读即 **`status="verified"`**、`16:9 mae=0.88 / 4:3 mae=0.95`、`open_elec_verified=true`），并以 K25/K27 `cli.py export-vertical` 一键导出第 9 支 9:16 竖屏切片。
  * **「免费试播→择优转充电专属」95 秒双轨企划落地（Swarm 并行）**：建立 `95.0s` 10 幕深度世界观高密度试播范式（午间 `12:00 CST` 错峰公域 100% 免费试播，跑出 T+72h 胜出 IP 后再开可选充电专属番外且永不倒逼主线付费），同步完稿并校验双赛马企划 **`Ep047`**（`047_vip_trial_time_bank_ep1` 《时间银行纪事》，排期目标 `12-08 12:00`）、**`Ep048`**（`048_vip_trial_price_collapse_ep1` 《全球物价贬值1万倍》，排期目标 `12-09 12:00`）及全套四平台/动态宣发包（全部采用智谱 `1301` 零风险清新中文视觉提示词）。
* ✅ **Ep047（`047_vip_trial_time_bank_ep1`）95 秒充电系列免费试播 A 轨交付过审 + `K28` 试播赛马自动评估器 + `Ep048` 精审/`Ep049` C 轨预制（`BV1U5kHzhEAE` @ `2026-12-08 12:00 CST`）**
  * **首支 95 秒深度免费试播正片一次过审**：以 **`¥1.40`** 纯智谱低成本公式（4×`glm-image` `1728x960` + K27 `--clean-badge`、`1× cogvideox-3` 旗舰开场 + `5× cogvideox-flash`、4 幕 `60FPS` HTML5 Canvas 复利演算/三条款铁证/机密档案01/分支投票、无版权 BGM `BV1PT411E7EN`、18 句全 `atempo=1.000` 自然配音，6 镜精确截齐 `5.000s` 达成 `5700` 帧毫秒零漂移）交付 `95.000s` 1080P 60FPS 母版，通过 `cli.py quality-check` **`98.0 / 100 [S / VIRAL_READY]`**（音画/封面均满分 `20/20`）；经 K23 官网表单原生绑定 **`UP动画剧场` (`1186234`)** 直达 **`BV1U5kHzhEAE`** 并在 6 分钟内自动过审 **`state=-40`（`通过审核，等待发布`，`2026-12-08 12:00:00 CST`）**，`schedule_after_queue.py --record-readback` 全量 **`status="verified"`**（`16:9 mae=0.94 / 4:3 mae=1.04`、`open_elec_verified=true`、`含AI生成内容`）；同步以 K25 `cli.py export-vertical` 导出第 10 支 9:16 竖屏引流切片（`output/vertical_9x16/Ep047_时间银行第1集_9x16.mp4`）。至此频道已累计囤积 **`16` 篇全部过审 `state=-40` 定时稿（`0` 退回）**，智谱 ¥10 余额仍余约 **`¥6.80`**。
  * **`K28`（Swarm `kaizen-k28-trial-eval` 交付）**：新增纯标准库、零 PII、K21 数据驱动免费试播赛马评估器 `core/trial_evaluator.py`、`cli.py evaluate-trials`（支持 `--tier`/`--json`/`--save`）与 `tests/test_trial_evaluator.py`（11 项全离线单测），自动将 `projects/*/brief.json` 的 `charging_trial_free` 试播稿件与 `library/creative_ledger.json` 和脱敏遥测快照对齐，按 T+24h/T+72h 阶梯判定 L1（免费连载绿灯）与 L2（可选充电番外达标）。
  * **Swarm `ep048-audit-ep049` 预制交付**：彻底清零 `Ep048` 提示词中 `9/10` 潜在智谱 `1301` 风险词并校准 K23 第 10 标签位与 Canvas 徽章边距；同步完稿备选 C 轨 95 秒免费试播企划 **`Ep049`**（`049_vip_trial_memory_pawnshop_ep1` 《记忆当铺纪事》第 1 集，排期目标 `12-10 12:00 CST`，0 缺字、0 `1301` 触发词）。
* ✅ **K29 全号 B 站合集/视频列表实机归整（24/24 全公开可见）+ `Ep048` 免费试播 B 轨交付过审 + `Ep043–046` 智谱防拦截加固（`BV1KiknztE13` @ `2026-12-09 12:00 CST`）**
  * **`K29`（Swarm `collection-architect-k29` 交付 + 实机验证）**：新增零 PII、K21 数据驱动 B 站合集/视频列表管理引擎 `core/collection_manager.py`、`cli.py sync-collections`（支持 `--inspect`/`--dry-run`/`--apply`/`--mode auto|season|series`/`--repair-drafts`）、声明式清单 `library/collections_manifest.json` 及 7 项离线单测 `tests/test_collection_manager.py`。线上核实当前账号电磁力尚未解锁官方创作中心合集（`season: false`）、空间视频列表已开放（`is_can_create_series: true`），并根治旧草稿列表 `5200233` 卡 `state=1` 导致主页不可见的缺陷（改走官方 `/x/series/series/createAndAddArchives` 立即发布 `state=2` 公开可见）；现已将全部 **`24/24`（`100%`）公开稿件零重复、零遗漏归入 4 大主页可见公开列表**（`AI合租搞笑日常` `5200807` 7/7、`AI热舞与整活剧场` `5200804` 9/9、`AI脑洞实验与科幻短片` `5200805` 3/3、`AI制片与硬核技术科普` `5200806` 5/5），并预注册 4 个原创连载未来桶随后续公开自动一键入列。
  * **`Ep048` 免费试播 B 轨（`048_vip_trial_price_collapse_ep1`）一次过审**：沿用 `¥1.40` 纯智谱低成本公式（4×`glm-image` + 1×`cogvideox-3` + 5×`cogvideox-flash`，零 `1301`）+ 4 幕 60FPS 翡翠金海景 Canvas + 海滨放克无版权 BGM（`BV1KCGZzpEHM`）+ 18 句全 `atempo=1.000` 自然配音，产出 `95.000s`（`5700` 帧）1080P 60FPS 母版，通过 `cli.py quality-check` **`98.0 / 100 [S / VIRAL_READY]`**（音画/封面均满分 `20/20`）；经 K23 官网表单原生绑定 **`UP动画剧场` (`1186234`)** 直达 **`BV1KiknztE13`** 并在 40 秒内秒过审 **`state=-40`**（`2026-12-09 12:00:00 CST`，`status="verified"`，`16:9 mae=0.97 / 4:3 mae=1.07`、`open_elec_verified=true`），同步以 K25 导出第 11 支 9:16 竖屏切片（`output/vertical_9x16/Ep048_物价贬值第1集_9x16.mp4`）。至此充电系列免费试播 A/B 双轨（`Ep047` `12-08` vs `Ep048` `12-09`）全部就位，全号累计囤积 **`17` 篇全部过审 `state=-40` 定时稿（`0` 退回）**，智谱余约 `¥5.40`。
  * **`Ep043–046` 预制防拦截加固（Swarm `ep043-046-zhipu-audit`）**：全部 4 集共 `40/40` 条提示词改写为纯净阳光中文（`0` `1301` 风险词）、统一 `¥1.40/集` 智谱配额、校准 K23 第 10 标签位 `UP动画剧场`、修复 `12/12` K25 竖屏投票项解析并通过 `36/36` 文件 `fontTools` 零缺字验证。
* ✅ **`Ep049` 免费试播 C 轨交付收官三连试播祭 + `K30` 每日一键运营巡检（`cli.py daily-ops`）+ `official_web_submit.cjs` 异常作用域修复（`BV1t7kWzTEmS` @ `2026-12-10 12:00 CST`）**
  * **免费试播 C 轨 `Ep049`《云端记忆典当行》（`049_vip_trial_memory_pawnshop_ep1`）四连 `98.0` 交付**：沿用 `¥1.40` 纯智谱公式（4×`glm-image` + 封面天空杂字无损修复 + 1×`cogvideox-3` + 5×`cogvideox-flash`，零 `1301`）+ 4 幕 60FPS 琥珀青蓝记忆估值 Canvas + 可商用钢琴无版权 BGM（`BV13r4y1T7ka`）+ 18 句全 `atempo=1.000` 配音，产出 `95.000s`（`5700` 帧）1080P 60FPS 母版，通过 `cli.py quality-check` **`98.0 / 100 [S / VIRAL_READY]`**（音画/封面均满分 `20/20`）；经官网表单原生绑定 **`UP动画剧场` (`1186234`)** 直达 **`BV1t7kWzTEmS`**（`2026-12-10 12:00:00 CST`，`status="verified"`，`16:9 mae=0.97 / 4:3 mae=1.05`、`open_elec_verified=true`），并由 K25 导出第 12 支 9:16 竖屏切片（`output/vertical_9x16/Ep049_记忆典当行第1集_9x16.mp4`）。至此 `12-08`/`12-09`/`12-10` 午间 `12:00 CST` 95 秒深度免费试播 A/B/C 三轨全部锁档（全号累计 **`18`** 篇待发、`0` 退回，智谱余额仍余约 `¥4.00`）；同步修复 `official_web_submit.cjs` `catch` 块中 `page` 作用域隐患。
  * **`K30`（Swarm `kaizen-k30-daily-ops` 交付）**：新增零 PII、K21 数据驱动每日一键发布后巡检编排器 `core/daily_ops.py`、`cli.py daily-ops`（默认安全只读，支持 `--apply`/`--offline`/`--json`/`--save`，单步异常隔离串联「遥测刷新 → 置顶核验 → 合集同步 → 试播赛马评估」四大环节）与 9 项离线单测 `tests/test_daily_ops.py`；同步由 Swarm `growth-ops-ep047-049` 补齐 `Ep047–049` 三日试播祭全平台宣发与 `12-04..12-14` 运营日历。
* ✅ **`Ep043`《零元修仙》第 2 季开篇五连 `98.0` 交付 + `K31` 内存态遥测透传与管道退出修复 + `Ep050` 第 2 季第 2 集 Swarm 预制（`BV1MqkpzvELE` @ `2026-12-15 18:30 CST`）**
  * **主线续作 `Ep043`（`043_modern_cultivation_s2_ep1`）五连 `98.0 / 100 S`**：沿用 `¥1.40` 纯智谱低成本公式（4×`glm-image` 剔除画幅字词防天空杂字 + 1×`cogvideox-3` + 5×`cogvideox-flash`，零 `1301`、6 镜精确 `-t 5.0` 裁切）+ 3 幕 60FPS 校医院医保审计 Canvas + 无版权欢快 BGM（`BV12j411k7JG`，`Roa -《Lollipop》`）+ 14 句自然语速配音（`atempo<=1.090`），产出 `67.000s`（`4020` 帧）1080P 60FPS 成片，通过 `cli.py quality-check` **`98.0 / 100 [S / VIRAL_READY]`**（音画/封面均满分 `20/20`）；经 K23 官网表单原生绑定 **`UP动画剧场` (`1186234`)** 直达 **`BV1MqkpzvELE`**（`2026-12-15 18:30:00 CST`，`status="verified"`，`16:9 mae=0.96 / 4:3 mae=1.05`、`open_elec_verified=true`、`含AI生成内容`），并由 K25 导出第 13 支 9:16 竖屏切片（`output/vertical_9x16/Ep043_零元修仙第2季第1集_9x16.mp4`）。至此全号定时存货延展至 **`2026-12-15`（共 `19` 篇待发、`0` 退回）**，智谱 ¥10 充值余额仍余约 **`¥2.60`**（足够再出 `Ep044` 1 整集）。
  * **`K31`（Swarm `kaizen-k31-daily-ops-fix` 交付）**：在 `core/trial_evaluator.py` 新增可选 `analytics_data` 入参并在 `core/daily_ops.py` 透传 Step 1 实时抓取的内存态遥测快照，彻底消除 `daily-ops` 只读预演时 Step 4 误读磁盘旧快照的偏差；在 `cli.py` 补充 `BrokenPipeError` 静默零退出保护（管道截断不喷 traceback），并补齐回归单测。
  * **`Ep050`（Swarm `ep050-s2-ep2-author` 预制交付）**：完成《零元修仙》第 2 季第 2 集（`050_modern_cultivation_s2_ep2`，目标 `2026-12-19 18:30 CST`，`67.0s`，储蓄 `¥1,435 → ¥1,485`）全套 9 份剧本/Canvas/配音/封面脚本预生产（4/4 钩子、0 `1301` 风险词、0 画幅天空词、402 汉字零缺字、3/3 K25 投票行解析通过）。




