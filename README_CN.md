<div align="center">

# ContentFlow

**AI 视频 × 60FPS HTML5 Canvas 混合制片工作台与 B 站全自动增长运营工具链。**

[![Family: *Flow](https://img.shields.io/badge/Family-*Flow-6366f1?style=flat-square)](https://github.com/mcocdaa/ContentFlow)
[![CI](https://img.shields.io/github/actions/workflow/status/mcocdaa/ContentFlow/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/mcocdaa/ContentFlow/actions)
[![Release](https://img.shields.io/github/v/release/mcocdaa/ContentFlow?style=flat-square)](https://github.com/mcocdaa/ContentFlow/releases)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-10b981?style=flat-square)](LICENSE)

[English](README.md) · [简体中文](README_CN.md)

<img src="docs/assets/demo_contentflow.gif" alt="ContentFlow Demo" width="840">

</div>

---

## ✨ 核心特性

- **AI 视频 × 60FPS HTML5 Canvas 混合制片管线**：按镜头分层调度云端视觉引擎（智谱 BigModel `glm-image` / `cogvideox-3` / `cogvideox-flash`、可灵旗舰 `kling-image-v3_0_omni` 与 `kling-video-v4_0`、通义万相 DashScope/Yike），并与确定性 `1920×1080 @ 60fps` HTML5 Canvas 动效卡（`scripts/render_motion_cards.cjs`）无缝混插，兼顾低成本出片与零文字乱码。
- **`O(1)` 低内存 60FPS 流式装配与双比例封面引擎**：`core/episode_assembler.py` 通过两帧滑窗（峰值帧缓存 `<45 MiB`）与单幕精准截帧统一输出 `1080P 60fps bt709`、`-14 LUFS` 立体声 `48kHz AAC` 成片；`core/cover_designer.py` 自动生成高明度 `16:9`（`vivid_scene` / `tech_split`）与 `4:3` 安全区封面。
- **100 分制客观质量门禁与 9:16 竖屏导出**：`core/quality_gate.py` 自动验收成片时长（`>=60s`）、编码流规范、响度、封面暗部占比（`<20%`）、防重与 `GB 45438-2025` 合规声明；`core/vertical_exporter.py` 一键将横屏正片转制为 `1080×1920 @ 60fps` 站外引流竖屏切片。
- **B 站数据雷达与增长运营闭环**：内置小号黑马雷达（`breakout-radar`）、真实 `upper.top` 置顶核验（`sync-pins`）、空间视频列表/官方合集同步（`sync-collections`）、T+24h/72h 免费试播赛马评估（`evaluate-trials`）及默认安全只读的一键日常巡检（`daily-ops`）。
- **零 PII 与 AIGC 合规内建**：遵循 `GB 45438-2025` 生成合成标识与 B 站原生 AI 声明（`含AI生成内容`）、全开源字体 `Noto Sans CJK SC`、严禁群发 `@用户`；登录凭据隔离在仓库外 `~/.contentflow/accounts/`（`0700` 目录 / `0600` 文件），遥测快照与投稿回执自动脱敏账号标识。
- **可插拔 `StudioPack` 与零依赖 Canonical HTTP API**：通过 `core/studio_pack.py` 将开源核心与私有人设配置解耦，并提供纯 Python 标准库驱动的 Studio WebUI 与统一 HTTP JSON 接口（`cli.py serve`）。

---

## 🚀 快速开始

```bash
git clone https://github.com/mcocdaa/ContentFlow.git
cd ContentFlow
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
```

### 1. 选题调研、混合制片与质检 CLI

```bash
# 1. 扫描近 90 天 B 站动画短片小号黑马样本（零 PII）
./.venv/bin/python cli.py breakout-radar --preset anime_short --max-age-days 90 --save

# 2. 检索并提取 48kHz 立体声伴奏切片（自动附带借物表致谢）
./.venv/bin/python cli.py fetch-bgm --query "无版权 轻快 BGM" --limit 8

# 3. 调用智谱生成关键帧锚点并自动去除右下角 AI 角标（加 --dry-run 可先估价）
./.venv/bin/python cli.py generate-image --model glm-image --size 1728x960 \
  --prompt "阳光明亮的现代校园天台动画场景" --normalize-1080p --clean-badge --output anchor.png

# 4. 将 AI 镜头与 60FPS HTML5 Canvas 动效装配为 1080P60 bt709（-14 LUFS）母版
./.venv/bin/python cli.py assemble-episode --spec projects/<project_id>/episode_spec.json

# 5. 生成 16:9 / 4:3 高明度封面并跑 100 分制门禁（默认阈值 90，自动落盘 output/quality_check.json）
./.venv/bin/python cli.py design-cover --project <project_id> --style auto
./.venv/bin/python cli.py quality-check --project <project_id>

# 6. 一键导出 9:16（1080x1920 @ 60fps）站外引流竖屏切片
./.venv/bin/python cli.py export-vertical --project <project_id>
```

### 2. B 站投稿回读、合集与日常增长巡检

频道动态战报与活跃待办见 [docs/EVOLUTION_BACKLOG.md](docs/EVOLUTION_BACKLOG.md)，账号与受众实测见 [账号与观众研究](library/analytics/channel_audience.md)，HTML5 动效卡规范见 [HTML 动画卡片与可操作演示](library/motion_cards/README.md)。

```bash
# 查看脱敏后的登录状态与扫码登录选项
./.venv/bin/python cli.py auth status
./.venv/bin/python cli.py auth login --help

# 本地预演 B 站定时投稿（安全 --dry-run）
./.venv/bin/python cli.py publish --project <project_id> --platforms bilibili --mode schedule --schedule-at 2026-12-16T18:30:00+08:00 --dry-run

# 一键发布后巡检：遥测刷新 -> 置顶核验 -> 空间合集同步 -> 试播赛马评估
./.venv/bin/python cli.py daily-ops                 # 默认安全只读预演
./.venv/bin/python cli.py daily-ops --apply         # 执行线上置顶与合集同步

# 单项运营工具
./.venv/bin/python cli.py sync-pins --dry-run
./.venv/bin/python cli.py sync-collections --inspect
./.venv/bin/python cli.py evaluate-trials --tier charging_trial_free
```

创作中心官网表单投稿（`official_web_submit.cjs`，支持 `--topic` 活动话题绑定与投前门禁校验）及线上回读规范见 [定时投稿与回读](.agents/skills/bilibili-viral-studio/references/scheduled-release.md)。

---

## 🤖 Studio WebUI 与统一 HTTP API

启动零外部框架依赖的 Studio WebUI 与 `/api/v1/*` JSON 接口服务：

```bash
./.venv/bin/python cli.py serve --port 8090
```

| 接口路径 | 方法 | 功能说明 |
| :--- | :--- | :--- |
| `/api/v1/health` | `GET` | 服务存活与版本健康检查 |
| `/api/v1/status` | `GET` | 查询工作区就绪度与外部引擎配置状态 |
| `/api/v1/library/characters` | `GET` / `POST` | 查询或注册中央角色与姿态资产 |
| `/api/v1/projects` | `GET` / `POST` | 列出项目工作区或初始化新项目 |
| `/api/v1/projects/{name}/reuse-asset` | `POST` | 将 `library/` 中已登记资产复用到目标项目 |
| `/api/v1/format-html` | `POST` | 将 Markdown/脚本转换为防 XSS 的全内联 CSS HTML |

---

## 📁 目录结构

```text
ContentFlow/
├── AGENTS.md                        # 常驻工作区准则与知识指针链入口
├── cli.py                           # 统一命令行入口（fetch-bgm, generate-image, assemble-episode, quality-check, export-vertical, breakout-radar, sync-pins, sync-collections, evaluate-trials, daily-ops, publish, serve）
├── config/                          # 渠道规格、音色预设与全局路径配置
├── core/
│   ├── cheap_video_providers.py     # 智谱 BigModel（glm-image / cogvideox-3 / flash）、通义万相与 Vidu 适配器
│   ├── video_api_router.py          # 分层云端视频路由器（可灵旗舰 CLI 与多引擎后端）
│   ├── episode_assembler.py         # O(1) 两帧滑窗 60FPS 光流装配与 -14 LUFS 母带混音引擎
│   ├── cover_designer.py            # 16:9 高明度 vivid_scene / tech_split 与 4:3 安全区封面引擎
│   ├── quality_gate.py              # 100 分制客观质量门禁（技术、音频、视觉、封面、合规防重）
│   ├── vertical_exporter.py         # 数据驱动 9:16（1080x1920 @ 60fps）站外引流竖屏引擎
│   ├── bgm_hunter.py                # B 站 WBI 热门伴奏检索、48kHz 切片与保音高 WSOLA 混音器
│   ├── breakout_radar.py            # 零 PII 小号黑马雷达与移动端前 20 字标题钩子分析器
│   ├── trial_evaluator.py           # 零 PII 免费试播 T+24h/72h L1/L2 赛马评估器
│   ├── collection_manager.py        # 幂等 B 站官方合集与空间视频列表同步引擎
│   ├── daily_ops.py                 # 每日发布后一键运营巡检编排器
│   ├── publisher.py                 # B 站投稿器、原生 AI 声明、置顶同步与 PII 脱敏
│   ├── analytics.py                 # 自动翻页 B 站创作中心遥测与脱敏快照导出器
│   ├── auth_vault.py                # 0600 权限本地会话保险箱（~/.contentflow/）与扫码登录
│   ├── studio_pack.py               # 开源引擎与私有人设配置解耦加载器
│   └── server.py                    # 零依赖 Studio WebUI 与统一 HTTP JSON API 服务端
├── scripts/                         # HTML5 Canvas 导出器（render_motion_cards.cjs）与 flock 日巡封装
├── .agents/skills/                  # 领域 SOP 技能库（bilibili-viral-studio, viral-meme-innovation, bilibili-breakout-radar）
├── docs/EVOLUTION_BACKLOG.md        # 动态工作室战报、已核实基线与活跃待办队列
├── library/                         # 角色资产库、HTML5 动效卡、合集清单与观众研究
└── tests/                           # 离线 Pytest 单元与集成测试套件
```

## 📄 开源协议

本项目基于 [MIT License](LICENSE) 开源发布。
