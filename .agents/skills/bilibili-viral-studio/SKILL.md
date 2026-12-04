---
name: bilibili-viral-studio
description: >-
  B站爆款视频制片配方（¥1.40/集 智谱+60FPS Canvas 混插、95s 免费试播范式、可灵旗舰流畅度核查）、
  16:9/4:3 高CTR封面与人物等比验收、K23 活动话题与 open_elec 校验、K32 默认 quality_check.json 门禁
  以及社区礼仪/AIGC合规规范。用于制片验收、设计封面、导出竖屏及执行官网定时投稿与回读。
---

# Bilibili Viral Studio Skill (B 站制片验收与合规投递规范)

> 全局硬红线（24 GiB 串行内存、分层视觉引擎、零 PII、零群发 `@`、时长 `>=60s` 与通用 CLI 总览）见 [AGENTS.md](../../../AGENTS.md)。本技能专注**制片配方、视觉比例验收、流畅度核查与官网投递回读细则**。

---

## 一、已验证主力制片配方

### 1. `¥1.40/集` 智谱 BigModel × 60FPS HTML5 Canvas 混插范式

经多集实测连续产出 **`98.0 / 100 S`** 门禁成片，适合高密度剧情短片与 95 秒免费试播：

1. **关键帧锚点（`¥0.40`）**：`4× glm-image`（`1728x960`，通过 `cli.py generate-image --normalize-1080p --clean-badge` 去右下角 `AI生成` 角标）。提示词须严格遵守 `AGENTS.md` 两条红线：**零画幅字词**（禁 `十六比九`/`四比三`/`16:9`/`4:3`，防天空废字）与**纯净明亮阳光中文**（零智谱 `1301` 拦截）。
2. **动态 AI 镜头（`¥1.00`）**：
   - `1× cogvideox-3`（`¥1.00`，5s 黄金开场或高潮主镜）；
   - `5× cogvideox-flash`（`¥0` 氛围与衔接镜头，源片约 `5.11s`、`1792×1024 @ 37fps` 带角标），统一执行精确等比裁标滤镜：
     `scale=2268:1296:flags=lanczos,crop=1920:1080:(iw-1920)/2:(ih-1080)/2,setsar=1,setdar=16/9`
3. **确定性 60FPS HTML5 Canvas 动效卡（`¥0`）**：3–4 幕用于规则面板、数值对账、聊天记录与片尾投票，通过 `node scripts/render_motion_cards.cjs` 导出原生 `1920×1080 @ 60fps bt709`（规范见 [library/motion_cards/README.md](../../../library/motion_cards/README.md)）。若后续外挂烧录 `.srt`（`MarginV=40`），画布底部 `y=900..1080` 须留白；已在 Canvas 内绘制同步字幕时在装配清单省略 `subtitle_srt_path`。
4. **精准帧长与装配**：在 `episode_spec.json` 中为每幕设置 `max_duration_sec`（K32 落地），避免 `5.11s` 原始片段累积造成音画漂移或 `-shortest` 截断；经 `cli.py assemble-episode` 以 `O(1)` 滑窗统一输出 `1920×1080 @ 60.00fps bt709`、`-14 LUFS` `48kHz AAC`。代理环境下调用 `edge_tts` 须显式传入 `proxy="http://127.0.0.1:7890"`，避免激进反向 `silenceremove` 截断句尾，全轨与单句重配后用 `read_file` 试听 `.wav`。
5. **9:16 站外引流竖屏**：成片过门禁后运行 `cli.py export-vertical --project <id>`（K25/K27/K32 已保护数字千分位逗号不被误切）生成 `1080×1920 @ 60fps` 竖屏切片。

### 2. `95s` 免费试播格式（Free-Trial Pilot）

- 面向新世界观或潜在充电番外企划：**10 幕高密度叙事（`95.0s` / `5700` 帧）**，午间 `12:00 CST` 100% 公域免费试播（不设付费墙），前 3 秒直接切入核心设定冲突，片尾留真实可兑现的分支投票，随后按 [bilibili-breakout-radar](../bilibili-breakout-radar/SKILL.md) 跑 T+24h/T+72h `cli.py evaluate-trials` 判分，通过 L1 线后再扩写续集。

---

## 二、封面明度、双比例安全区与人物比例验收

1. **高明度 `vivid_scene` 与明亮诡异（Liminal Bright）**：娱乐/短剧封面近黑像素（`RGB max < 45`）须 `< 20%`；规则怪谈或悬疑类采用「冷白荧光走廊 / 浅米纸条 + 朱红批注 `#D92027`」保明度与 CTR。历史同梗样本均明见 [封面与节奏实测](../../../docs/EVOLUTION_BACKLOG.md#trend-case)。
2. **`16:9` 与 `4:3` 双图目检**：主封面 `1920×1080`，核心人物面部、大字标题与关键道具必须落在 `4:3` 中心安全区（`x=240..1680`）；双人或人宠同框必要时右移锚点而非默认居中。三行模板优先亮金 `#FFD700` / 纯白 `#FFFFFF` / 赛博青 `#00F0FF` 配 8–10 px 黑描边，挡脸时先缩字再验收。上传后必看平台回读的双版线上图。
3. **人物零拉伸硬核验**：封面和动效必须从画师未变形原稿取景，横纵使用同一缩放倍率（换画幅只裁切或留白）。验收时在原稿、本地双封面和平台回读图上比对「眼距 ÷ 两眼中点到嘴部距离」并同尺度并排目检。[源图与实测方法](../../../library/motion_cards/README.md#换画幅时保留人物比例)

---

## 三、可灵旗舰与成片流畅度核查清单

回答观众或内部复盘“是否使用可灵 4 / 画面是否流畅”时，按可验证证据作答：

- **任务溯源**：将装配清单每一幕映射到具体云端任务（可灵省略 `--poll` 提交后保留 `generationId`、模型、操作类型、分辨率与 `COMPLETED` 回执；返工只记最终采用版），区分原生生成镜头、润色与 60FPS 补帧来源。
- **技术流与静止段筛查**：用 `ffprobe` 分别核对源素材与交付 MP4 的分辨率、帧率与显示比例；检查帧显示时间戳间隔，并用 `ffmpeg` 的 `freezedetect=n=-50dB:d=0.30` 筛查 `>=0.30s` 近静止段（结合剧情区分有意停顿与卡顿）。
- **逐帧同步抽检**：24fps 原片转 60fps 时偶数帧落在成片整帧上，适合按同一动作细节核对同步（参考 [028 取样脚本](../../../projects/028_haku_same_character/scripts/picture.py)）。原速通看全片，并逐帧复看切镜、手部遮挡、道具交接与字幕/口播一致性；任何返工后须对同一交付文件重跑响度、门禁及双封面目检。

---

## 四、合规底线与官网投递门禁（K23 + K32）

1. **版权、声优与 AIGC 红线**：依据《民法典》第1023条及《人工智能生成合成内容标识办法》，**严禁未经授权克隆真人或动漫声优原声**，严禁商用闭源字体（统一 `Noto Sans CJK SC`）。简介须用纯文本写清【借物表 (Credits)】（角色一创/二设、实际混入的 BGM 曲名/署名/BVID、梗或动作参考、配音与字体）及 `GB 45438-2025` AIGC 声明；优先用 `cli.py fetch-bgm` 提取可商用/获准伴奏，严禁纯正弦波蜂鸣充当主 BGM。
2. **K32 默认门禁持久化与投前拦截**：运行 `./.venv/bin/python cli.py quality-check --project <id>` 默认即采用 **`--threshold 90.0`** 并自动写入 **`<project>/output/quality_check.json`**（仅显式 `--no-save` 不落盘）。`official_web_submit.cjs --submit` 投前会自动校验该文件存在且达标（`passed === true` 或 `total_score >= 90`，仅显式传 `--skip-quality-gate` 才允许跳过）。
3. **K23 活动话题 `--topic` 与 `open_elec` 差异化校验**：
   - 使用 `official_web_submit.cjs` 绑定官方活动话题（如 `--topic UP动画剧场 --topic-id 1186234`，或由 `brief.json` 的 `bilibili_topic_name` / `bilibili_topic_id` 自动读取，`--topic none` 关闭）时，工具会自动将普通标签上限裁为 **9 个**（预留第 10 位给官方话题芯片），`schedule_after_queue.py` 回读亦自动镜像该规则。
   - **充电字段 `open_elec`**：非商业同人（借物表含非商/BY-NC 或显式 `--noncommercial`）严格校验 `open_elec == 0`；**100% 原创稿件允许 `open_elec in {0, 1}`**，兼容已开启账号级基础自定义充电计划（保持 100% 公域免费推流）。
4. **排期、`-412` 与回读**：完整操作流程、避坑清单与只读回验命令见 [references/scheduled-release.md](references/scheduled-release.md)。
