# ContentFlow Studio Workspace Rules (Always-Loaded Entry Point)

本文件仅保留**每轮会话都必须成立的真相、红线与知识指针**（遵循「稀释即删除」原则）。
当前频道基线、排期状态与活跃待办维护于 [docs/EVOLUTION_BACKLOG.md](docs/EVOLUTION_BACKLOG.md)——完成重要演进后在同一次提交中原地更新该动态战报。

## 1. 北极星：精品内容与账号成长优先（Craft & Validation First）

- **业务北极星**：用真正让路人停下来看完、发弹幕、点关注的精品视频拉升 B 站账号等级与权重——当前 **主站 Lv.5→Lv.6 差 `950 EXP`**（创作积分 `670`），**创作权益 Lv.3 需 `>=1,000` 粉**解锁官方合集与版权监测。
- **第一创作铁律（尽心设计，严禁流水线量产）**：工程分（`98.0 S` / `60FPS`）只是底线，**绝不等于好视频**。宁可 2–3 天精磨 **1 条**让人笑出声、爽到或忍不住吐槽的精品，严禁为了日更凑数批量制造“四平八稳像交作业”的 AI 短片。**每条新片在花钱生图/生视频前，必须先与用户对齐「一句话爆点 + 前 3 秒直接进冲突分镜 + 真人口语台词（去 AI 作文/播音腔）+ 观众为什么会发弹幕」并获确认后再动工。**
- **核心攻关漏斗与垂直收口**：主攻 **前 3 秒划走率 `<=28%`**（当前中位 `42.09%`）与 **自然评论/弹幕拉升**（自然评论与播放呈最强正相关 `r=+0.788`）；`12-13` 赛马剪枝后砍光杂线，频道收口专注 **1 个唯一胜出主线** 持续连更，不再分散标签。
- **先验证 Ep1 再写续集（防盲目囤积）**：禁止在首集上线并收回 T+24h/T+72h 真实遥测与观众投票反馈前批量预制多集续作——否则片尾互动投票会沦为假戏，且未验证的钩子缺陷会被复制到整季。
- **立项必经前检**：构思前先读脱敏遥测 `~/.contentflow/accounts/analytics/bilibili_latest.json` 并运行 `cli.py breakout-radar --preset anime_short --max-age-days 90`；立项须写入 `brief.json.creative_spec` 并在 `library/creative_ledger.json` 登记防重，娱乐向严禁回退为静态立绘 PPT。

## 2. 分层视觉引擎与提示词红线（Tiered Visual Engines）

- **低成本主力工兵（已验证 `¥1.40/集` 五连 `98.0 S`）**：智谱 BigModel（`glm-image 1728x960` 关键帧 + `cogvideox-3` 5s 主镜 + `cogvideox-flash` 动态空镜）× `60FPS` HTML5 Canvas 动效卡。
  - **`glm-image` 禁画幅词（硬红线）**：提示词中**严禁**出现 `十六比九`、`四比三`、`16:9`、`4:3` 等比例字眼，因为模型会把这些字直接渲染进天空或背景造成废图。
  - **智谱防 `1301`（硬红线）**：所有生图与生视频提示词必须采用**纯净明亮阳光的中文视觉描述**，避开暗黑/暴力/敏感映射词，防止触发 `1301` 内容审核拦截并浪费额度。
- **旗舰与多引擎补充**：
  - **可灵 AI**（`./vendor/kling_cli/node_modules/.bin/kling`）：仅用旗舰档——生图 `kling-image-v3_0_omni`（`2k`/`4k`），视频 `kling-video-v4_0` / `kling-video-v3_0_omni`（`1080p` Pro），动作控制 `kling-video-v3_0`（`1080p` Pro）；**严禁降级**至 `v2.x`/`v3_0_turbo`/`v4_0_flash`/`720p`。一律无 `--poll` 异步提交（`KLING_NONINTERACTIVE=1 ... -q` 秒退释放内存），用 `schedule` + `query_tasks` 回收。
  - **阿里通义万相（DashScope / Yike）**：按镜头需要补充；调用 `yike generate` 前**必须**先跑 `--dry-run --format json` 展示费用并获用户确认，余额不足明确告知平台与费用。
  - **角色锁与过期资源**：复用 `library/characters/` 定型角色须用 `image_to_image` 参考锁，替换锚点图后必清旧抠图缓存防轮廓串位；火山方舟 `ARK_API_KEY` 已过期，勿调用 Seedream / Seedance。

## 3. 共性自动化 CLI（一律走 `core/`，禁止每期手写重复胶水）

- **素材与制片**：
  - `cli.py fetch-bgm`（48kHz 立体声伴奏与借物表行）、`cli.py generate-image`（K26/K27 智谱生图 + `--clean-badge` 去角标）；
  - `cli.py lint-manifest` / `cli.py render-manifest`（Wave 2 声明式智谱关键帧/批量 I2V/画幅词与 `1301` 预检/等比去角标一条龙）、`cli.py render-voice`（声明式分镜窗口配音 + 保音高 WSOLA + `-14 LUFS` 混音与 SRT）；
  - `cli.py assemble-episode`（`O(1)` 两帧滑窗 60FPS 流式装配 + K32 单幕 `max_duration_sec` 精准截帧 + `-14 LUFS`）；
  - `cli.py design-cover`（高明度 `daylight_anchor` / `vivid_scene` / `tech_split` 声明式双比例封面）、`cli.py quality-check`（K32 默认阈值 `90.0` 并自动落盘 `output/quality_check.json`）；
  - `cli.py export-vertical`（K25/K27/K32 一键输出 9:16 `1080×1920 @ 60fps` 站外引流竖屏切片）；共享 Canvas 动效库 `library/motion_cards/canvas_kit.js`。
- **调研、运营与投递**：
  - `cli.py breakout-radar`（K24 `--preset anime_short --max-age-days`）、`cli.py benchmark`、`cli.py evaluate-trials`（K28 T+24h/T+72h L1/L2 试播判分）；
  - `cli.py sync-pins`（K24 真实 `upper.top` 置顶核验）、`cli.py sync-collections`（K29 空间视频列表/官方合集同步）、`cli.py daily-ops`（K30/K31 一键日巡，定时经 K32 `scripts/run_daily_ops_cron.sh`）；
  - 官网自动投稿 `official_web_submit.cjs`（K20/K23 `--topic` + K32 投前 `quality_check.json` 门禁）与 `schedule_after_queue.py` 回读。

## 4. 不可逾越的硬性红线（Hard Constraints）

1. **24 GiB RAM / 8 GiB VRAM 严格串行**：
   - 禁止并发运行重内存进程（PyTorch/FFmpeg/rembg/pyiqa/TTS/pytest），重任务前先执行 `free -m` 确认 `available >= 5000 MiB`。
   - 补帧须走 `O(1)` 两帧滑窗（`<45 MiB`），`VideoQualityGate` 在 `finally:` 释放 `pyiqa`，本地 TTS 用毕立即 `close()`。
   - Swarm 多轨协同固定 **Orchestrator (Neon)**（禁用旧代 Carbon/Flash），本地重负载仍须严格串行。
2. **成片音画规格与肉眼抽检**：
   - 新片硬红线 `>= 60.0s`，叙事切镜中位 `>= 2.5s`（默认关闭 `beat_punch_bpm`，仅 `>8s` 无原生切镜纯热舞可选用）；流参数锁定 `1920x1080`、`SAR=1:1`、`DAR=16:9`、`60.00fps`、`yuv420p`、`bt709`、`-14 LUFS`。
   - 严禁 `np.interp` 线性变速造成“小黄人”变调（外置配音仅允保音高 WSOLA `atempo <= 1.18x` 并调用 `read_file` 试听 `.wav`）。
   - 每次产出关键帧、抽帧表与双封面（暗部 `<20%`、人物等比不拉伸）后须调用 `read_file` 目检。
3. **零 PII、零群发 `@` 与开源合规**：
   - 任何文档、代码、遥测（`~/.contentflow/accounts/analytics/bilibili_latest.json`）、回执或日志严禁泄露真实 `uid`/`mid`/`uname`/Cookie/密钥或宿主 `/home/<user>/` 路径。
   - 简介、标签与置顶严禁 `@用户名`（仅允许在观众点单原评论下单点礼貌回复一次）；使用 `Noto Sans CJK SC` 开源字体，严禁未授权克隆声优，写清【借物表】与 `GB 45438-2025` AIGC 声明 + B 站原生 AI 标识。

## 5. 持续演进与领域知识链（Attention Chain）

- **微进化纪律**：从 [docs/EVOLUTION_BACKLOG.md](docs/EVOLUTION_BACKLOG.md) 认领 1 个最高优先级未完成切片，改完代码与单测后串行跑通 CI 门禁（`ruff check cli.py core/ config/ tests/`、`ruff format --check .`、`mypy cli.py core/ config/ tests/`、`pytest`），并原地刷新该动态战报再提交。
- **按需加载的领域指南（细则只维护在各自文件，不在此复写）**：
  - 制片配方（`¥1.40/集` / `95s` 试播）、封面比例验收、可灵流畅度核查与官网投递回读：[bilibili-viral-studio](.agents/skills/bilibili-viral-studio/SKILL.md) · [定时投稿与回读](.agents/skills/bilibili-viral-studio/references/scheduled-release.md)
  - 创意构思、前 3 秒钩子、自然评论/弹幕闭环与 Ep1 验证纪律：[viral-meme-innovation](.agents/skills/viral-meme-innovation/SKILL.md)
  - K24 黑马雷达、移动端前 20 字标题公式与 K28 试播赛马 L1/L2 判分：[bilibili-breakout-radar](.agents/skills/bilibili-breakout-radar/SKILL.md)
  - 60FPS HTML5 Canvas 动效卡规范、人物等比取景与交互演示：[library/motion_cards/README.md](library/motion_cards/README.md)
  - 账号受众画像与单稿实测读数方法：[library/analytics/channel_audience.md](library/analytics/channel_audience.md)
