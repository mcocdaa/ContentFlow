---
name: viral-meme-innovation
description: >-
  Guides the 5-step per-episode creative innovation loop (telemetry audit, live Bilibili
  competitor benchmarking, creative_ledger novelty check, beat-synced 60FPS assembly with
  vivid_scene covers, and post-publish retention review) plus idle-cycle workspace Kaizen upgrades.
  Use when designing any brand-new episode or continuously improving the studio workspace.
---

# Per-Episode Viral Innovation & Continuous Kaizen Runbook

本技能规范 ContentFlow「共性工程全自动、每期创意必创新、空闲周期微进化」的完整操作闭环。

## 一、 每期新视频 5 步创新闭环（严禁走老路）

### 第 1 步：线上流水与痛点诊断

* 小场互动节目先用工作室自编内容做出能一口气播完的正篇，按零留言排演。动态可同步收作品，有合适来稿就用于返场并标明来源。复盘时单独数实际投稿的观众，再与同题材视频的回复及各场下播回执 `stop_live_data.danmu_num`、`add_fans` 对照。[便利店配音间节目单与实测](../../../docs/LIVE_PROGRAM_TRIO_SHOW.md#小场试验--便利店配音间)
* B 站网页图文发布器曾只提交多段文案的第一段。发送后从公开动态回读正文，核对末段的素材署名和许可、单张配图及原生 AI 声明。缺段时在同一条动态原位编辑，再核对公开正文与原图。
* 检查脱敏遥测文件 `/home/mcocdaa/.contentflow/accounts/analytics/bilibili_latest.json`：
  * 识别 `crash_rate_pct`（3秒划走率）、`tm_stars`（封标星级）与 `full_play_ratio_pct`（完播率）的真实瓶颈。
  * 检查是否有未兑现的观众高赞点单评论；兑现后仅在原评论下礼貌单点回复一次，严禁群发 `@股东`。

### 第 2 步：黑马雷达扫描与爆款横向对标（Breakout Radar & Benchmarking）

* **先扫黑马赛道**：立项前先按 [bilibili-breakout-radar](../bilibili-breakout-radar/SKILL.md) 执行 `./.venv/bin/python cli.py breakout-radar`，识别近期 B 站低粉高播的黑马切口与可迁移结构，避免闭门造车。
* 再用 `./.venv/bin/python cli.py benchmark --project "$PROJECT_ID" --online` 找分区与题材线索。到 B 站稿件详情（`/x/web-interface/view`）核对每条的 BVID、投稿时间和播放量，记下带时区的观测时间。分区榜出现旧稿时，按梗名搜索近期投稿。优先找同角色或同梗作品，再找不同作者把该梗带到其他圈层的作品。判断普遍热度时，也看同期普通投稿的表现。
* 用允许本地分析的竞品 MP4 和封面，实测节奏与明暗。逐条执行下列命令。记录样本清晰度、时长、前 3 秒的动作或声音钩子。片长差异大时，另取与本片等长的开头按同一方法测量。

  ```bash
  ./.venv/bin/python cli.py benchmark --project "$PROJECT_ID" \
    --competitor-video "$PEER_MP4" --competitor-cover "$PEER_COVER" --no-save --json
  ```

* `competitor_metrics.video.cuts_per_10s` 以约 4 fps 采样，大幅推近和构图变化也会计数。`1.8` 是本仓对时长至少 8 秒纯舞蹈片段的低节奏告警参考；对 2D 叙事/剧场动画，遵循舒展表演节奏，保持全片切镜间隔中位数 **`>= 2.5s`**（每镜 `3.0–4.0s` 完整表演），避免为了堆砌切换频率而强行跳切。选题时写下本期沿用哪个钩子、改动什么，实际点击和留存等发布后验证。[同梗样本实测](../../../docs/EVOLUTION_BACKLOG.md#trend-case)

### 第 3 步：独立构思全新剧场概念与防重检查
* **时长硬红线 `>= 60.0s`**：所有新企划必须按 **至少 1 分钟（`>= 60.0s`）** 设计完整起承转合剧本与分镜，严禁再立项 15–45 秒超短视频（`VideoQualityGate` 自动拦截 `< 60.0s` 稿件）。
* 结合当前全网/B站/抖音最新热梗与黑马切口，确立**全新的角色舞台、反差剧情与音乐节拍**，优选拥有明确非商业同人授权的角色（如 `DeepSeek 蓝色大肥鱼`、`弱音ハク`、`Gemini猫猫 / Gemini娘`）或 100% 原创设定。
* 在 `projects/<new_id>/brief.json` 中填写 `creative_spec`（`archetype` / `setting` / `meme_source`），并同步追加到 `library/creative_ledger.json`，确保与近 3 期零重复。
* 双角色合做一篇时，让两人围绕同一件事互动。已定型的角色从 `library/characters/` 取参考图，新角色先找作者发布的立绘或三视图，分别记下一创、二设署名和使用条件。用两人的参考图生成同一张关键帧，逐镜核对左右站位、发色配饰和关键道具，尤其是换手、遮挡与反打之后。
* 检索可灵参考舞步时，必须生成 `1fps` 抽帧联系表并经 `read_file` 确认：单人全身入镜、无镜头跳切、无行人遮挡，且转 16:9 参考时必须等比填充（`force_original_aspect_ratio=decrease`）防止拉伸。

### 第 4 步：共性自动化装配与视觉质检
* **旗舰模型与纯视觉提示词**：通过可灵 AI 旗舰模型生成素材（锚点 `kling-image-v3_0_omni` 2k、I2V/T2V `kling-video-v4_0` 1080p、`motion_control` `kling-video-v3_0` 1080p；**严禁降级使用 `v2_6`/`v3_0_turbo`/`v4_0_flash`/`720p`**；提示词纯视觉描述，不带商业 IP 名；调用前检查 `free -m`，严禁并发重负载）。
* 选用热门音轨前，核对原曲和实际录音的使用条件，确认允许本次剪辑与投稿。用 `./.venv/bin/python cli.py fetch-bgm` 提取获准使用的片段（48 kHz 立体声 WAV），侧链混音后，在借物表中填入最终使用的曲名、署名和音源链接。只借鉴剧情的热门视频写入梗来源。
* **O(1) 低内存 60FPS 装配与舒展切镜节奏**：配置 `episode_spec.json` 并调用 `./.venv/bin/python cli.py assemble-episode --spec ...`（流式两帧滑窗 `< 45 MiB` 内存，成片时长 **`>= 60.0s`**）。2D 叙事/剧场动画以可灵 4.0 原生多镜头（`prefer_multi_shots=true`）为主，**默认关闭 `beat_punch_bpm`**，保持全片切镜间隔中位数 **`>= 2.5s`**；仅在超过 8 秒且无原生切镜的纯舞蹈段落中选择性开启 `beat_punch_bpm`。
* **高明度封面生成**：运行 `./.venv/bin/python cli.py design-cover --project <new_id> --style vivid_scene`。
* **双保险验收**：先跑 `./.venv/bin/python cli.py quality-check --project <new_id> --threshold 90`（`0` Blocker 且 `>= 90` 分，自动释放 PyTorch 显存与内存），再用 `read_file` 亲自审阅 `diagnostic_contact_sheet.jpg` 与 `*_cover.jpg` / `*_cover_4x3.jpg`。

#### 混合制片法：AI 视频 × 60FPS HTML Canvas 动效混插（Hybrid Interleaving）

无需整片全部依赖昂贵云端视频模型，将有限视频额度刀刃化、搭配原生确定性 60FPS HTML5 Canvas 动效可大幅降本并提升文本清晰度与节奏张力：

* **按分镜选引擎**。第 029–030 期使用过万相和智谱，后续可根据剧情调整以下参考配比。
  * `20–30%` 的角色主镜可用于开场动作和高潮反转。可灵可用 `kling-video-v4_0`，阿里通义万相可走 Yike 的 `wan3.0-video`。调用 `yike generate` 前**必须**先执行 `--dry-run --format json` 展示精确积分并获得用户明确确认（确认前禁止加 `--yes` 提交）；若 `rulesSource=offline` 按离线估价记录，若 `balance=null` 则余额记为未知。
  * `25–35%` 的氛围空镜可用智谱 `cogvideox-flash`。既有素材约 `5.11s`、`1792×1024 @ 37fps` 且右下角带「AI生成」标识；统一使用精确等比 `scale=2268:1296:flags=lanczos,crop=1920:1080:(iw-1920)/2:(ih-1080)/2,setsar=1,setdar=16/9` 无拉伸切除右下角生成角标，并抽帧核验成片画面。
  * `35–50%` **60FPS 确定性 HTML5 Canvas 交互/UI 动效卡**（手机规则备忘录、监控门铃 HUD、系统数值面板、聊天记录、片尾互动投票卡，通过 [library/motion_cards/](../../../library/motion_cards/README.md) 规范与 `scripts/render_motion_cards.cjs` 导出原生 `1920×1080 @ 60fps bt709`，成本 `¥0` 且彻底杜绝 AI 生成文字乱码）。
* **多引擎与配音避坑细则**：
  * 关键帧锚点优先用可灵 `kling-image-v3_0_omni`（`2k`）锁定主角五官与服装一致性。
  * Yike 上传若因中断触发 `403` 过期分片断点，先 `touch <file>` 刷新 `mtimeMs` 再重新 `yike media upload`。
  * 代理环境下调用 `edge_tts` 必须显式向 `edge_tts.Communicate(..., proxy="http://127.0.0.1:7890")` 传参；避免激进反向 `silenceremove` 截断句尾，全轨混音与单句重配后务必用 `read_file` 人工试听 `.wav` / `.mp3`。
  * HTML 卡片与外挂 `.srt` 字幕混排时（`MarginV=40`），画布底部 `y=900..1080` 须留白防遮挡文字，或在 Canvas 内部直接绘制同步字幕并省略 `subtitle_srt_path`。
  * 道具读数要跟台词使用同一单位，角色说“还剩一分钟”时，分秒屏显示“剩余 01:00”。字幕以每句合成语音实际入点和结束时间为准。揭晓时把两件道具的号码放进同一镜头，为演员的头、手和字幕留出空间，从最终导出的视频截取揭晓前后几帧，确认两处号码同时清晰可读。

### 第 5 步：合规投递与下一轮数据回收
* 声音盲猜片在提问和揭晓之间留一段无旁白试听。揭晓时重放对应盲听段的同一份样本，最后再合轨。字幕可提示“细响滚过”等可听特征，把道具名留到揭晓镜头。在片内文案或简介写明声音的实际制作方式。[第 033 期时间表和混录方法](../../../projects/033_trio_foley_rain/design/README.md)
* 定时投稿前解析 `delivery/bilibili.md`，核对实际采用的 BGM、角色署名与 AIGC 声明。提交后按创作中心回读的状态和时间记录排期。[定时投稿与回读](../bilibili-viral-studio/references/scheduled-release.md)
* 公开后用脱敏的 `bilibili_latest.json` 回看 3 秒划走率、完播率和封标星级，将与本期选题假设相关的结果写回 `docs/EVOLUTION_BACKLOG.md`。

---

## 二、 空闲时段微进化协议（Idle Kaizen Loop）

当定时排期队列已有 `>= 2` 天未来稿件（或处于空闲巡检窗口）时：
1. 读取 `docs/EVOLUTION_BACKLOG.md`，认领待办队列中的 **1 个小而聚焦的切片**（如 `K1`、`K2`、`K3`）。
2. 在 `core/` 与 `tests/` 中实现该改进，不破坏现有公共 API。
3. 严格串行验证：`ruff format --check .` -> `ruff check .` -> `mypy core cli.py` -> `pytest -q`。
4. 将已完成的改进与实测数据写回 `docs/EVOLUTION_BACKLOG.md`，提交并推送至 `origin main`，确保下一次任意会话自动继承这份进步。
