# B 站定时投稿与创作中心回读

> 全局零 PII、零群发 `@` 与本地重进程串行纪律见 [AGENTS.md](../../../../AGENTS.md)；制片与封面验收见 [SKILL.md](../SKILL.md)。

## 1. 预览实际会进入简介的文字

在项目的 `delivery/bilibili.md` 中使用以下格式。两个方括号小标题都属于简介正文；`## ` 标题会结束当前简介段，投稿器随后可能补上通用致谢导致具体署名丢失。

```markdown
**主标题**：填写本片标题
**主选分区**：动画 → 短片·手书
**标签**：原创动画，脑洞，剧情，角色互动
**简介**：
填写本片简介。

【借物表 (Credits)】
角色与参考图｜分别填写一创、二设作者的公开署名、原始作品链接及使用条件（100% 原创亦须注明原创）。
音乐｜填写实际混入成片的曲名、作曲或演奏者、音源发布者、来源链接或 BVID 及使用条件。
梗或动作参考｜填写参考作品、作者与 BVID。如只借鉴动作或构思，说明采用了哪一部分。
配音与字体｜填写实际使用的音源及字体，如 Noto Sans CJK SC。

【AIGC 标识】
本片包含 AI 生成合成画面。按实际情况补充合成声音等内容，并注明 GB 45438-2025。

**置顶评论草稿**：填写供公开后使用的自然互动问题（严禁 `@用户名`）。
```

提交器会把标题截到 80 字符、无话题时标签取前 10 项（**绑定官方活动话题时自动将普通标签上限裁至 9 项，预留第 10 位给话题芯片**）、简介截到 2000 字符。在仓库根目录运行离线预览确认截取后仍含完整借物表与声明：

```bash
./.venv/bin/python - projects/007_deepseek_dafeiyu_phone_number/delivery/bilibili.md <<'PY'
import sys
from pathlib import Path
from core.publisher import MatrixPublisher

source = Path(sys.argv[1]).read_text(encoding="utf-8")
draft = MatrixPublisher.parse_bilibili_markdown(source)
description = draft["description"][:2000]
print("分区 tid", draft["tid"], "标题字数", len(draft["title"]), "提交标签数", len(draft["tags"][:10]))
print("简介字数", len(description), "借物表", "【借物表" in description, "AIGC", "【AIGC" in description)
PY
```

## 2. 查明队尾，分配北京时间档期

从已登录的创作中心翻页拉齐完整稿件列表（`BilibiliAnalytics.fetch_creator_archives`，含审核中、定时待发和公开稿），先按已有 BVID、再按完整标题查重；首屏和旧快照都可能缺稿。

续排档期须使用显式时区 `YYYY-MM-DDTHH:MM:SS+08:00`（单独的 `18:30` 会按主机时区解析），并与已有排期最晚日期或午间错峰位逐稿对账；投稿器对过近时间保留至少 4 小时 10 分钟提前量。

## 3. 质量门禁与预演提交

1. **K32 默认门禁落盘**：执行 `./.venv/bin/python cli.py quality-check --project "$project"`，默认采用 `--threshold 90.0` 并自动保存 `<project>/output/quality_check.json`（仅 `--no-save` 关闭；`schedule_after_queue.py` 与 `official_web_submit.cjs --submit` 均以此文件为准，并要求成片与双封面 `mtime <= evaluated_at`）。
2. **CLI 预演**：

```sh
./.venv/bin/python cli.py publish --project "$project" --platforms bilibili --mode schedule --schedule-at "$slot" --dry-run
```

`--dry-run` 对 `--execute-upload` 和 `--remote-schedule` 均有优先级，只在本地写 staging 清单和脱敏回执；含 AI 稿件默认启用 `--ai-declaration` 写入平台原生 `neutral_mark`（[B 站 AI 生成内容标识公告](https://www.bilibili.com/opus/1106496554576904197)）。若采用 API 定时提交，获准后去掉 `--dry-run` 执行一次；拿到 BVID 后立刻切为只读回查（回执内 `one_click_verify_cmd` 含上传参数，禁止用作只读核验）。

## 4. 官网网页表单投稿（`official_web_submit.cjs` · K20 / K23 / K32）

当 `/x/vu/web/add/v3` 附带 `human_type2` 与 `creation_statement: {id:1}` 返回通用 `21001` 时，统一使用参数化官网投递脚本 [official_web_submit.cjs](../scripts/official_web_submit.cjs)（零外部 scratch 胶水）：

```sh
# 1. 安全预演（默认 --dry，填写并做全字段 DOM 校验，不点击立即投稿）
node .agents/skills/bilibili-viral-studio/scripts/official_web_submit.cjs \
  --project projects/<project_id> --schedule-at YYYY-MM-DDTHH:MM:SS+08:00 --dry

# 2. 获准后单次正式投稿（自动校验 output/quality_check.json，支持 --topic / --topic-id / --category）
node .agents/skills/bilibili-viral-studio/scripts/official_web_submit.cjs \
  --project projects/<project_id> --schedule-at YYYY-MM-DDTHH:MM:SS+08:00 \
  --topic UP动画剧场 --topic-id 1186234 --submit
```

### 关键内置保障与避坑要点

1. **K32 投前质量门禁**：`--submit` + `--project` 时强制检查 `<project>/output/quality_check.json` 存在且通过（`passed === true` 或 `total_score >= 90`），缺失或未过线直接中止（仅显式 `--skip-quality-gate` 跳过）；`--dry` 缺失仅告警不中断。
2. **K23 活动话题与 9 标签上限**：支持 `--topic <name>` / `--topic-id <id>`（自动读取 `brief.json` 的 `bilibili_topic_name` / `bilibili_topic_id`，传 `--topic none` 关闭），绑定话题后自动为话题芯片预留第 10 位并将普通标签裁至 **9 个**，并把脱敏话题信息写入 `output/creator-reconciliation/official-form.json`（`0o600`）。
3. **验证码绝不绕过**：遇验证码或登录跳转立即以退出码 `3` 中止，交由有权限的操作者人工处理。
4. **页面交互坑点（已内置）**：SPA 首屏延迟自动重载、避开 `.v-popover` 浮层以精确「更换视频/上传完成」判据并清理「知道了」遮罩；双封面直传 `.ratio_4_3` / `.ratio_16_9`（动态卸载时切回 `.cover-upload`）并自动确认 `.videoup-confirm-modal`；系统话题专用词被吐司拦截时须替换为普通标签并回写 `delivery/bilibili.md`；跨月日历避开灰字日期并按 `.time-picker-panel-select-wrp` 左右双列选择北京时间（Playwright 固定 `Asia/Shanghai`）；若选片后停在拖拽区且确认无同名稿/草稿，可改拖入可见 `.upload-area` 并确认仅 1 个分 P。

## 5. 以创作中心回读确认排期与状态

| 看到的结果 | 可以确认的进度 |
| --- | --- |
| `scheduled_in_staging_queue` | 文件仅在本地排队，平台排期未确认 |
| `rejected`、`code=-412` | 平台拒绝本次提交；保留回执并停止脚本，转官方创作中心人工查重 |
| `scheduled_on_bilibili` 且返回 BVID | 平台已受理，审核与定时时刻仍须回读确认 |
| 创作中心显示「审核中」 | 已进审核，按页面实显状态报告 |
| `state=-40` 且显示「通过审核，等待发布」 | 已过审，按平台保存的 `dtime_cst` 确认待发时刻 |
| `state=0` 且显示「开放浏览」 | 稿件已公开，可运行 `cli.py daily-ops` 跟踪置顶、合集与数据 |

取得实际 BVID 后，在仓库根目录运行只读回验脚本 [schedule_after_queue.py](../scripts/schedule_after_queue.py)（保存脱敏回执与用于目检的 `online-cover.jpg` / `online-cover-4x3.jpg`）：

```sh
flock -x /tmp/cf-operations.lock ./.venv/bin/python .agents/skills/bilibili-viral-studio/scripts/schedule_after_queue.py \
  --project "$project" --bvid "$bvid" --schedule-at "$slot" --record-readback
```

### 回读核验规则（K23 + K32）

- **全字段与双封面像素对账**：逐字核对标题、归一空白后的简介、`human_type2` 一级分类与旧 `tid`、原生 AI 声明（新版 `creation_statement={id:1,content:"含AI生成内容"}`）及公开 CDN 双封面宽高比与 RGB MAE；打开 `output/creator-reconciliation/online-cover*.jpg` 目检后再交接。
- **K23 话题标签回读镜像**：当 `official-form.json` 记录了 `topic_name` 时，`schedule_after_queue.py` 自动按 `prepareTagsForTopic` 规则（至多 9 个基础标签 + 话题标签去重）比对平台返回的 `arc["tag"]`，消除有效话题投稿的标签误报。
- **K23 `open_elec` 差异化校验**：非商业同人（借物表含非商/BY-NC 或显式 `--noncommercial`）严格要求 `open_elec == 0`；**100% 原创稿件允许 `open_elec in {0, 1}`**，兼容已开启账号级基础自定义充电计划（且无付费墙）。
- **脱敏要求**：原始平台回包和自由文本可能含个人信息，对外汇报与落盘只提取 BVID、回读时刻、排期、状态与校验结论。

### 平台返回 `-412` 或 HTTP 412

保留原回执与提交时刻，立即停止脚本提交，到 [官方创作中心稿件管理](https://member.bilibili.com/platform/upload-manager/article) 按完整标题与已有 BVID 排查全部状态与草稿：已有同稿则只做只读回查，只有草稿则续用草稿，确认无重复且获授权后再通过官方网页提交一次，最后按新 BVID 走回读校验。遇明确参数错误且确认平台无同稿时，才可用 `--submit --retry-rejected`（不适用于 412）。

## 6. 编辑已排期稿件的双封面

先对新封面完成原画比例量比与 `16:9` / `4:3` 目检，再由发布负责人持有操作锁、通过 [official_cover_edit.cjs](../scripts/official_cover_edit.cjs) 进入 `/platform/upload/video/frame?type=edit&bvid=<BVID>`：

```js
const { installCoverEditGuard } = require(scriptPath);
const guard = await installCoverEditGuard(page, projectDirectory, bvid, { execute: true });
await page.goto(guard.editUrl);
```

仅提交一次「提交修改」，脚本自动核对原排期、分 P、标题、简介（同步改借物表单行时传 `revisedCredits: {from, to}`）、标签、分类、原生声明与双封面 CDN 像素对账；受理后执行 `await guard.verify()` 并保留 `output/creator-reconciliation/official-cover-edit.json`，最后重跑只读回验并目检双图。
