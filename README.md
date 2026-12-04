<div align="center">

# ContentFlow

**Hybrid AI video + 60FPS HTML5 Canvas production studio and Bilibili growth-ops toolkit.**

[![Family: *Flow](https://img.shields.io/badge/Family-*Flow-6366f1?style=flat-square)](https://github.com/mcocdaa/ContentFlow)
[![CI](https://img.shields.io/github/actions/workflow/status/mcocdaa/ContentFlow/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/mcocdaa/ContentFlow/actions)
[![Release](https://img.shields.io/github/v/release/mcocdaa/ContentFlow?style=flat-square)](https://github.com/mcocdaa/ContentFlow/releases)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-10b981?style=flat-square)](LICENSE)

[English](README.md) · [简体中文](README_CN.md)

<img src="docs/assets/demo_contentflow.gif" alt="ContentFlow Demo" width="840">

</div>

---

## ✨ Highlights

- **Hybrid AI Video × 60FPS HTML5 Canvas Pipeline**: Combines tiered cloud video/image generation (Zhipu BigModel `glm-image` / `cogvideox-3` / `cogvideox-flash`, Kling flagship `kling-image-v3_0_omni` & `kling-video-v4_0`, DashScope/Yike Wanx) with deterministic `1920×1080 @ 60fps` HTML5 Canvas motion cards (`scripts/render_motion_cards.cjs`)—eliminating AI text garbling while keeping episode production low-cost.
- **O(1) Memory 60FPS Stream Assembly & Cover Engine**: `core/episode_assembler.py` stitches multi-act AI clips and 60FPS Canvas renders through a bounded two-frame sliding window (`<45 MiB` peak frame buffer) with per-act duration clamping and `-14 LUFS` stereo `48kHz AAC` mastering; `core/cover_designer.py` builds high-luminance `16:9` (`vivid_scene` / `tech_split`) and `4:3` safe-crop covers.
- **100-Point Objective Quality Gate & 9:16 Vertical Exporter**: `core/quality_gate.py` enforces duration (`>=60s`), `1080p60 bt709` spec, loudness, cover luminance (`dark <20%`), novelty, and `GB 45438-2025` compliance; `core/vertical_exporter.py` converts mastered episodes into `1080×1920 @ 60fps` vertical promo clips.
- **End-to-End Bilibili Growth Ops & Trial Evaluation**: Built-in small-account dark-horse radar (`breakout-radar`), `upper.top` pin verifier (`sync-pins`), Space Series / Official Season sync (`sync-collections`), T+24h/72h free-trial evaluator (`evaluate-trials`), and unified safe-by-default daily ops (`daily-ops`).
- **Compliance & Zero-PII by Design**: Enforces `GB 45438-2025` AIGC declarations, Bilibili native AI disclosure (`含AI生成内容`), open-source CJK typography (`Noto Sans CJK SC`), zero `@user` spam, and `0700`/`0600` credential isolation under `~/.contentflow/accounts/` with redacted telemetry snapshots and submission receipts.
- **Pluggable `StudioPack` & Canonical HTTP API**: Keeps the open-source engine cleanly decoupled from channel-specific persona packs (`core/studio_pack.py`), alongside a zero-dependency standard-library Studio WebUI & HTTP JSON API (`cli.py serve`).

---

## 🚀 Quick Start

```bash
git clone https://github.com/mcocdaa/ContentFlow.git
cd ContentFlow
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
```

### 1. Research, Asset & Episode Production CLI

```bash
# 1. Scan recent small-account dark-horse videos on Bilibili (Zero-PII)
./.venv/bin/python cli.py breakout-radar --preset anime_short --max-age-days 90 --save

# 2. Fetch a 48kHz stereo BGM slice with auto-generated Credits attribution
./.venv/bin/python cli.py fetch-bgm --query "无版权 轻快 BGM" --limit 8

# 3. Generate a Zhipu keyframe anchor and strip the corner AI badge (use --dry-run to estimate CNY cost)
./.venv/bin/python cli.py generate-image --model glm-image --size 1728x960 \
  --prompt "阳光明亮的现代校园天台动画场景" --normalize-1080p --clean-badge --output anchor.png

# 4. Assemble multi-act AI clips + 60FPS HTML5 Canvas renders into 1080p60 bt709 (-14 LUFS)
./.venv/bin/python cli.py assemble-episode --spec projects/<project_id>/episode_spec.json

# 5. Render 16:9 + 4:3 high-CTR covers and run the 100-point Quality Gate (default threshold: 90, saves output/quality_check.json)
./.venv/bin/python cli.py design-cover --project <project_id> --style auto
./.venv/bin/python cli.py quality-check --project <project_id>

# 6. Export a 9:16 (1080x1920 @ 60fps) vertical promo video
./.venv/bin/python cli.py export-vertical --project <project_id>
```

### 2. Bilibili Publishing, Verification & Daily Growth Ops

Credentials live outside the repository in `~/.contentflow/accounts/` (`0700` dir / `0600` files). All telemetry snapshots (`~/.contentflow/accounts/analytics/bilibili_latest.json`) and reconciliation receipts strip raw account identifiers (`uid`/`mid`/`uname`/cookies).

```bash
# Inspect redacted login status & QR login options
./.venv/bin/python cli.py auth status
./.venv/bin/python cli.py auth login --help

# Stage or preview a Bilibili release (safe dry-run)
./.venv/bin/python cli.py publish --project <project_id> --platforms bilibili --mode schedule --schedule-at 2026-12-16T18:30:00+08:00 --dry-run

# Unified post-publish ops: analytics -> pin check -> Space Series / Season sync -> free-trial evaluation
./.venv/bin/python cli.py daily-ops                 # safe read-only dry-run
./.venv/bin/python cli.py daily-ops --apply         # execute live pin & collection sync

# Individual operations commands
./.venv/bin/python cli.py sync-pins --dry-run
./.venv/bin/python cli.py sync-collections --inspect
./.venv/bin/python cli.py evaluate-trials --tier charging_trial_free
```

For official Creator Center scheduled submission (`official_web_submit.cjs`), topic binding (`--topic`), and online readback verification (`schedule_after_queue.py`), see [Scheduled Releases & Creator Center Verification (Chinese)](.agents/skills/bilibili-viral-studio/references/scheduled-release.md). For interactive HTML5 Canvas card specs, see [HTML5 Motion Cards](library/motion_cards/README.md).

---

## 🤖 Studio WebUI & Canonical HTTP API

Launch the zero-dependency standard-library WebUI and `/api/v1/*` JSON server:

```bash
./.venv/bin/python cli.py serve --port 8090
```

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/api/v1/health` | `GET` | Service liveness & version check |
| `/api/v1/status` | `GET` | Workspace readiness & configured provider status |
| `/api/v1/library/characters` | `GET` / `POST` | List or register reusable character assets & poses |
| `/api/v1/projects` | `GET` / `POST` | List project workspaces or initialize a new project |
| `/api/v1/projects/{name}/reuse-asset` | `POST` | Copy a registered character asset from `library/` into a project |
| `/api/v1/format-html` | `POST` | Render Markdown/script notes into XSS-safe inline-CSS HTML |

---

## 📁 Project Structure

```text
ContentFlow/
├── AGENTS.md                        # Always-loaded workspace rules & attention chain
├── cli.py                           # Unified CLI (fetch-bgm, generate-image, assemble-episode, quality-check, export-vertical, breakout-radar, sync-pins, sync-collections, evaluate-trials, daily-ops, publish, serve)
├── config/                          # Channel specs, voice presets, and global paths
├── core/
│   ├── cheap_video_providers.py     # Zhipu BigModel (glm-image / cogvideox-3 / flash), DashScope Wanx & Vidu adapters
│   ├── video_api_router.py          # Tiered cloud video routing (Kling flagship CLI & multi-provider backends)
│   ├── episode_assembler.py         # O(1) two-frame sliding-window 60FPS optical-flow assembler & -14 LUFS mastering
│   ├── cover_designer.py            # High-luminance 16:9 vivid_scene / tech_split & 4:3 safe-crop cover engine
│   ├── quality_gate.py              # 100-point objective VideoQualityGate (tech, audio, visual, cover, compliance)
│   ├── vertical_exporter.py         # Data-driven 9:16 (1080x1920 @ 60fps) vertical promo exporter
│   ├── bgm_hunter.py                # Bilibili WBI BGM hunter, 48kHz slice extractor & pitch-safe WSOLA mixer
│   ├── breakout_radar.py            # Zero-PII small-account dark-horse radar & 20-char mobile title analyzer
│   ├── trial_evaluator.py           # Zero-PII T+24h/T+72h L1/L2 free-trial series evaluator
│   ├── collection_manager.py        # Idempotent Bilibili Official Season & Space Series manager
│   ├── daily_ops.py                 # Unified daily post-publish ops orchestrator
│   ├── publisher.py                 # Bilibili publisher, native AI disclosure, pin sync & PII redaction
│   ├── analytics.py                 # Paginated Bilibili creator telemetry & redacted snapshot exporter
│   ├── auth_vault.py                # 0600-permissioned local session vault (~/.contentflow/) & QR login
│   ├── studio_pack.py               # Pluggable open-source / private channel persona & config loader
│   └── server.py                    # Zero-dependency Studio WebUI & Canonical HTTP JSON API
├── scripts/                         # HTML5 Canvas exporter (render_motion_cards.cjs) & flock daily-ops wrapper
├── .agents/skills/                  # Domain SOPs (bilibili-viral-studio, viral-meme-innovation, bilibili-breakout-radar)
├── docs/EVOLUTION_BACKLOG.md        # Living studio report, verified baseline & prioritized active queue
├── library/                         # Reusable characters, HTML5 motion_cards, collections manifest & audience notes
└── tests/                           # Offline Pytest unit & integration test suite
```

## 📄 License

Released under the [MIT License](LICENSE).
