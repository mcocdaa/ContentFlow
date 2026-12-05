---
name: viral-meme-innovation
description: >-
  每期创意构思、前 3 秒钩子（3s 划走<=28%）与自然评论/弹幕留存设计、先验证 Ep1 再写续集纪律、
  95 秒免费试播企划范式与空闲周期 Kaizen 微进化流程。立项新企划、打磨前 3 秒留存或复盘选题前激活使用。
---

# Per-Episode Creative Innovation & Retention Loop

> 硬件红线、引擎分级（智谱 `¥1.40/集` / 可灵旗舰 / 万相）、零 PII 与完整 CLI 列表见 [AGENTS.md](../../../AGENTS.md)；制片参数与投递回读见 [bilibili-viral-studio](../bilibili-viral-studio/SKILL.md)；黑马扫描与试播判分见 [bilibili-breakout-radar](../bilibili-breakout-radar/SKILL.md)。本技能专注**创意构思、前 3 秒留存钩子与自然互动设计**。

---

## 一、核心创作纪律：先验证 Ep1 再写续集（Validate Ep1 First）

- **禁止盲目预产续集**：在任意新 IP 首集（Ep1）尚未公开并收回 **T+24h / T+72h 真实遥测与观众自然评论/投票** 之前，**严禁**预制或锁档第 2/3/4 集。
  - **原因**：(1) 提前锁死续集剧情会把片尾「扣 A/B/C 决定下集」变成假互动，若观众投票分叉将直接穿帮；(2) 未验证的前 3 秒钩子缺陷会被批量复制到整季，浪费预算与日更档期。
- **95 秒免费试播范式（Free-Trial Pilot）**：测试新世界观或潜在充电番外方向时，先只做 **1 集 `95.0s`（10 幕高密度叙事）100% 公域免费试播**，采用 `¥1.40/集` 智谱 + 60FPS HTML5 Canvas 混插控制试错成本；用 `cli.py evaluate-trials` 跑过 T+72h L1 门槛后，再按观众真实评论票选开写 Ep2（保持续集滞后 1 集于真实反馈）。

---

## 二、5 步创意与留存闭环

### 第 1 步：线上痛点诊断（先看真卡点，再选题）

1. 读取脱敏遥测 `~/.contentflow/accounts/analytics/bilibili_latest.json`（或运行 `cli.py daily-ops --offline`），重点盯两项瓶颈：
   - **前 3 秒划走率 `crash_rate_pct`**（基线中位 `42.09%`，目标压至 **`<= 28%`**）；
   - **自然评论与弹幕数**（去除作者自评后的真实观众提问/吐槽——本号实测自然评论与播放呈最强正相关 `r=+0.788`）。
2. 检查观众评论区是否有可兑现的具体点单或提问；兑现后仅在原评论下单点礼貌回复一次（严禁群发 `@`）。
3. 若配合 B 站动态做互动预热，发送后必回读公开动态核对末段署名、配图与原生 AI 声明（网页图文发布器曾截断多段文案，缺段须原位编辑补齐）；小场互动节目正篇必须按“零观众留言也能一口气播完”排演，有合适来稿再做返场并署名（便利店配音间历史复盘归档见 `git show archive/pre-wave2-cleanup:docs/LIVE_PROGRAM_TRIO_SHOW.md`）。

### 第 2 步：时效黑马扫描与横向对标

1. 先按 [bilibili-breakout-radar](../bilibili-breakout-radar/SKILL.md) 扫描近 90 天动画短片黑马（`cli.py breakout-radar --preset anime_short --max-age-days 90 --save`），提炼前 20 字强钩子与可迁移母题。
2. 对同题材标杆用 `cli.py benchmark --project <id> --online`（及本地许可样本 `--competitor-video` / `--competitor-cover`）核查前 3 秒动作/声音钩子与封面明度；叙事动画遵循舒展表演节奏（全片切镜中位 **`>= 2.5s`**，每镜 `3.0–4.0s` 完整表演），不盲目堆砌高频跳切（同梗实测参考 [EVOLUTION_BACKLOG.md#trend-case](../../../docs/EVOLUTION_BACKLOG.md#trend-case)）。选题文档中须明确写下“本期沿用哪个钩子、改动哪个变量”，等上线后验证。

### 第 3 步：围绕「3 秒钩子 × 自然评论」写分镜

每期立项须满足 `>= 60.0s` 硬红线，并在 `brief.json` 写入 `creative_spec`（`archetype` / `setting` / `meme_source`）及登记 `library/creative_ledger.json`（近 3 期防重；同 `series_id` 经 Ep1 验证通过后允许延续固定片场）：

1. **0–3 秒双爆点（专治 `42.09%` 划走）**：首帧直接给出强反差画面或极端数值面板 + 第一句带冲突/悬念/数字反差的口播台词，**零慢热开场白、零黑屏淡入、零静态站桩**。
2. **中段弹幕/评论触发点**：每集至少埋 1 个低门槛互动点——例如明显可吐槽的账单细节、阵营二选一，或如 033 拟音盲猜在提问与揭晓间留一段无旁白试听（揭晓时重放同一份样本，并在片内/简介写明真实拟音方式，见 [033 混录说明](../../../projects/033_trio_foley_rain/design/README.md)）。
3. **双角色与道具细节一致性**：
   - 双人同框围绕同一件事互动，共用同一张双人参考关键帧，逐镜核对左右站位、发色配饰与换手/反打后的道具归属；
   - 道具画面读数必须与台词使用**同一单位**（台词说“还剩一分钟”，屏幕上即显示 `剩余 01:00`），揭晓时把关键两处证据放进同一镜头并留足头/手/字幕空间，导出后抽帧确认清晰可读。
4. **片尾真实互动钩子**：提出具体、两难或可代入的开放问题（配合置顶评论草稿），把选择权真正留给下一集兑现。

### 第 4 步：走标准混合管线制片与验收

- 制片、混插参数、封面与门禁严格按 [bilibili-viral-studio](../bilibili-viral-studio/SKILL.md) 执行（优先 `¥1.40/集` 智谱 + 60FPS HTML5 Canvas；调用可灵或万相遵循 `AGENTS.md` 旗舰与报费规则）。
- 若使用参考舞步，先出 `1fps` 抽帧联系表并经 `read_file` 确认单人全身无跳切、无遮挡，转 16:9 须等比填充不拉伸。

### 第 5 步：投递、站外竖屏同步与 T+24h/72h 回收

- 按 [scheduled-release.md](../bilibili-viral-studio/references/scheduled-release.md) 完成官网投稿与只读回读，并同步导出 9:16 竖屏切片（`cli.py export-vertical`）随主站发布节奏分发。
- 上线满 T+24h 与 T+72h 后运行 `cli.py daily-ops` 与 `cli.py evaluate-trials`，把真实 3 秒划走、自然评论与判分结论原地更新至 [docs/EVOLUTION_BACKLOG.md](../../../docs/EVOLUTION_BACKLOG.md)，决定该 IP 续更或止损。

---

## 三、空闲时段微进化协议（Idle Kaizen Loop）

当存货缓冲充足（`>= 2` 天待发）或处于验证冻结期时，不盲目囤片，转而做高杠杆工程减法与基建升级：

1. 读取 [docs/EVOLUTION_BACKLOG.md](../../../docs/EVOLUTION_BACKLOG.md) 活跃队列，认领 **1 个最高优先级切片**（优先减少重复代码、用机械门禁替代人工规则）。
2. 在 `core/` / `tests/` 落地改动并保持公共契约清晰。
3. 严格串行跑通 CI 门禁（`ruff format --check .` → `ruff check` → `mypy` → `pytest`）。
4. 在同一次提交中原地刷新 `docs/EVOLUTION_BACKLOG.md` 动态战报，确保知识与能力永久沉淀。
