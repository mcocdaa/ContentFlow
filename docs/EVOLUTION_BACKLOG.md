# ContentFlow Living Studio Report & Active Queue

> **更新约定（Snapshot, Not Archive）**：本页是仓库唯一的**动态战报与活跃待办清单**，每次重要演进原地刷新而非追加流水账（严格控制在 150 行内）。历史 `E1–E5` 与 `K1–K31` 详细变更日志全部保存在 Git 历史中，可随时运行 `git log -- docs/EVOLUTION_BACKLOG.md` 或 `git log -p -n 5 -- docs/EVOLUTION_BACKLOG.md` 回溯。

---

## 一、北极星目标（North Star）

一切制片与工程改动服从单一业务目标——**拉升 B 站账号等级、成长任务与内容权重**：

1. **主站等级冲刺**：当前 **Lv.5 → Lv.6 仅差 `965 EXP`**，须稳定完成主站日常经验任务并提升投币/互动回报。
2. **创作权益破局**：**创作权益 Lv.3 需 `>= 1,000` 粉**，解锁官方创作中心合集（`season`）与版权监测，打破冷启动流量天花板。
3. **核心漏斗卡点（2026-12-04 零 PII 遥测归因）**：瓶颈**不是**封面星级单独不足，而是 **前 3 秒划走率中位数 `42.09%`（目标 `<= 28%`，同业 P50 `27.35%`）** 与 **自然互动稀缺（自然评论与播放呈最强正相关 `r=+0.788`；前 24 篇旧稿累计 `0` 弹幕/`0` 分享、仅 `21` 条自然评论）**，将 23/24 稿件困在首轮流量池（`~100–150` 播）。

---

## 二、当前已核实基线（Verified Baseline · 2026-12-04）

| 维度 | 已核实现状 | 证据 / 决策含义 |
| :--- | :--- | :--- |
| **线上库存与排期** | **`25`** 篇公开 + **`18`** 篇已过审 `state=-40` 定时稿排至 **`2026-12-15`**（`0` 退回） | 含 `Ep043` 排至 `12-15 18:30 CST`，短期 11 日无断更风险 |
| **主页合集/列表** | **`4`** 个主页可见空间视频列表（`5200804–5200807`）覆盖全部历史公开稿 | 官方 Lv.3 `season` 待千粉解锁；4 个连载新桶随公开自动入列 |
| **低成本制片配方** | 纯智谱 BigModel + 60FPS HTML5 Canvas = **`¥1.40/集`**（`4× glm-image 1728x960` + `1× cogvideox-3` + `5× cogvideox-flash`） | 创下连续 **`5` 集 `98.0 / 100 S`** 门禁纪录（零 `1301`、音画/封面满分） |
| **95s 免费试播赛马** | `Ep047`《时间银行纪事》（`12-08 12:00`）、`Ep048`《物价贬值》（`12-09 12:00`）、`Ep049`《记忆典当行》（`12-10 12:00`） | 3 轨均 `95.0s` / `98.0 S` / `state=-40` 过审，100% 公域免费试播测水 |
| **站外引流素材** | `output/vertical_9x16/` 已备齐 **`13`** 支 `1080×1920 @ 60fps` 竖屏 MP4 | 尚缺实际分发与追踪；需配合 `12-05..10` 发稿节奏同步投出 |
| **硬性冻结决定** | **冻结 `Ep044–046`、`Ep050` 及任何 `Ep051+` 的渲染与新立项，直至 `2026-12-13`** | 新格式尚未收回首轮 T+24h/72h 数据，禁止在反馈前继续囤积未验证续集 |

<a id="trend-case"></a>
> **经验校准锚点（封面与节奏基线）**：高明度 `vivid_scene` 严格控近黑像素（`RGB max < 45`）`< 20%`；2026-11-20 同梗百万播放样本（`BV1JrWJ6JERj` / `BV1wLs465EWe`）实测封面均明 `157.57 / 158.42`、前 18 秒镜头变化 `6.61 / 3.87` 次/10s；2D 叙事成片坚持舒展中位切镜 `>= 2.5s`（完整实测表见 `git log -p -S "trend-case" -- docs/EVOLUTION_BACKLOG.md` 及 [channel_audience.md](../library/analytics/channel_audience.md)）。

---

## 三、活跃优先级队列（Active Prioritized Queue）

### P0 · 账号任务与 Lv.3（1,000 粉）增长闭环（立即执行）

- [ ] **主站经验与账号任务闭环**：推进 Lv.5 → Lv.6 剩余 `965 EXP` 的每日合规经验任务；上线后及时单点礼貌回复真实观众提问（严禁群发 `@`），拉升自然评论与弹幕密度。
- [ ] **自动化日常巡检与合集同步**：启用 K32 `scripts/run_daily_ops_cron.sh`（`flock` + `cli.py daily-ops --apply`），在 `12:00 / 18:30 CST` 公开后自动完成置顶核验、空间视频列表入列（激活 4 个新连载桶）与试播仪表盘落盘。
- [ ] **激活 `13` 支 9:16 竖屏引流与 B 站动态**：将 `output/vertical_9x16/` 现有 13 支切片随主站排期同步分发至站外短视频平台，并配合 B 站动态与高悬念首评引导互动，停止只产不发。

### P0 · `2026-12-06..13` T+24h / T+72h 遥测复盘与胜出 IP 剪枝

- [ ] **按里程碑逐点读数（目标：3s 划走 `<= 28%`、自然评论 `>= 5`、收藏率 `>= 2.0%`）**：
  - `12-06 18:30`：`Ep030`（首个智谱+Canvas 混合范式）T+24h 首检；
  - `12-07 12:00` / `12-09 12:00`：`Ep040`《手机电量=寿命》T+24h / T+72h；
  - `12-09..13 12:00`：`Ep047 / 048 / 049`（95s 免费试播 A/B/C 三轨）T+24h / T+72h 终审；
  - `12-11 / 12-13 18:30`：`Ep034`《零元修仙》T+24h / T+72h。
- [ ] **12-13 统一判分与残酷剪枝**：运行 `cli.py evaluate-trials --tier all` 与 `cli.py daily-ops`，淘汰未达 L1 线且无自然评论起色的 IP；仅保留 **1–2 个胜出系列**回归 **`1` 集/日** 专注节奏，并强制执行 **“续集滞后于 Ep1 观众投票”** 机制（解冻前禁止生产 `Ep044–046 / 050`）。

### P1 · Wave 1 & Wave 2 架构减法与声明式基建（已全部完工归档 `archive/pre-wave2-cleanup`）

- [x] **Wave 1（`K32` + `K33`）**：回收 `~4.4 GiB` 死体积、结构化 `.gitignore`、6 项机器防呆（`EpisodeAssembler` 单幕截断与 `-shortest` 断管保护、`quality-check` 默认 `90.0` 落盘与投前门禁、移除 `【】` 假阳性扣分、`vertical_exporter` 千分位保护、`auth status` PII 脱敏、`scripts/run_daily_ops_cron.sh`）及活文档/Skills 收口。
- [x] **Wave 2A 存量减法**：打安全归档 tag `archive/pre-wave2-cleanup` 后净删 **`22,633` 行**休眠/死代码（`core/live_studio/`、`server.py`、`studio_renderer.py`、`seed_tts.py`、v1 残余模块与 10 个废弃 CLI 命令，并移除 `MoneyPrinterTurbo` / `blender_mmd_tools` 死子模块）。
- [x] **Wave 2B/2C 声明式积木**：落地 `core/manifest_runner.py`（`cli.py lint-manifest` / `render-manifest`）、`core/voice_compiler.py`（`cli.py render-voice`）、`library/motion_cards/canvas_kit.js` 与 `CoverDesigner` 声明式 `daylight_anchor` 样式（`cli.py design-cover --style daylight_anchor`），终结今后每集复制 `500+` 行胶水脚本。

### P2 · 后续增量微调（12-13 实盘验证之后按需推进）

- [ ] **收敛 `core/` 重复底层工具**：将分散的 PII 清洗、`.env` 读取与 WBI 签名收束为单一共享工具模块，并统一剩余 CLI 命令的 `--json` / `--analytics` / `--save` 参数风格。

---

## 四、快速核查命令（Try It Yourself）

```bash
# 1. 零副作用日巡预演（遥测 + 置顶 + 空间合集 + 试播赛马，默认只读零 PII）
./.venv/bin/python cli.py daily-ops --offline

# 2. 单独评估免费试播 A/B/C 赛马进度（T+24h 诊断 / T+72h L1/L2 终审）
./.venv/bin/python cli.py evaluate-trials --tier charging_trial_free

# 3. 扫描近 90 天动画短片小号黑马样本（K24 新鲜度过滤）
./.venv/bin/python cli.py breakout-radar --preset anime_short --max-age-days 90 --save

# 4. 查阅已归档的 E1–E5 / K1–K31 完整工程历史
git log --oneline -n 15 -- docs/EVOLUTION_BACKLOG.md
```
