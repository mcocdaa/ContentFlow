# 合租拟音棚画面

从仓库根目录运行。封面文件写入本期 `delivery/`。通用视频渲染器要求新输出路径。机器上的 Playwright 若不在默认 Node 搜索路径，可像下面这样指定。

```bash
export PLAYWRIGHT_MODULE=/home/mcocdaa/AI_CODE/TermFlow/node_modules/playwright
free -m
node projects/033_trio_foley_rain/design/cover.cjs
free -m
node scripts/render_motion_cards.cjs projects/033_trio_foley_rain/design/index.html projects/033_trio_foley_rain/output/foley_picture.mp4
```

无声画面长 90 秒。三次盲听从第 14、32、50 秒开始，揭晓时间分别为 22、40、58 秒。第 69–81 秒进行三轨复演，大放映幕内景在 1920×1080 成片中的位置为左上角 `(186,80)`，宽高 `1520×606`。如插入横向实拍或生成的替代素材，按片源等比缩放并只裁取幕内景，保留幕外道具。最后九秒同时展示米盘、伞布与铁皮。

正片复用第 031 期的三人透明角色美术。两种封面复用第 025 期的桌宠正视原图。米盘、雨中街景、伞布和弯曲的铁片均为本期 Canvas 路径。1920×1080 与 1440×1080 的封面分别构图，绘制角色时按原尺寸比计算宽度。

成片开场先给三秒带声音的雨窗，随后切回盲听。01:13–01:18 再次回到这扇窗，观众此时已听过独立的三轨。画面按源宽高比放大，从上缘裁出 16:9，保留底部模型标识。中文对白的时间来自本次 Kokoro 合成；交付字幕还给无对白的盲听窗口加了括号声音描述。

从仓库根目录依次运行以下步骤混录和装配。原创合成拟音只用本期的米粒碰撞、伞布抖动和薄板衰减三个声源。三次揭晓分别重放了对应盲听段落的同一段样本。

```bash
proj=projects/033_trio_foley_rain
free -m
./.venv/bin/python -m scripts.narrate_motion_cards "$proj" 90
free -m
./.venv/bin/python "$proj/scripts/foley.py"
bash "$proj/scripts/mix.sh"
free -m
./.venv/bin/python cli.py assemble-episode --spec "$proj/episode_spec.json"
free -m
./.venv/bin/python cli.py quality-check --project "$proj" --threshold 90 --output-json "$proj/output/quality_check.json"
```
