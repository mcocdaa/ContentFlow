"""Unit tests for the parameterized Bilibili official web submission script (K20).

All tests execute offline via Node.js without performing any live Bilibili network
requests or real uploads.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest

from core.publisher import MatrixPublisher

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / ".agents/skills/bilibili-viral-studio/scripts/official_web_submit.cjs"

EP034_STYLE_MD = """# 没钱怎么现代修仙？我绑定自律系统，喝白开水硬生生筑基了！

* **主选分区**：动画 → 短片·手书 (tid=47)
* **主标题**：没钱怎么现代修仙？我绑定自律系统，喝白开水硬生生筑基了！
* **简介**：
  仙界入门灵石一颗十万块，兜里只剩 38 块 5 的打工人还怎么修仙？
  好在主角林渊意外绑定了【零元极简自律修仙系统】：0 点断网早睡 +150 灵气、忍住不喝凌晨全糖奶茶 +280 灵气、每天 100 个标准俯卧撑配合凉白开洗髓提纯！坚持打卡 30 天，钱包倒攒 1200 多，丹田纯度飙到 99.8%，一分钱没充当场金色筑基！

  这是原创现代修仙喜剧短番《零元极简自律修仙》第 1 集。全片 9 镜 60 帧混合制片呈现，片尾还有第 2 集神通解锁投票，欢迎在评论区打出你最想看的下一招！

  【借物表 (Credits)】
  原创设定｜《没钱怎么现代修仙》（主角林渊）全剧本、分镜设计、60FPS HTML5 Canvas 自律系统界面及片尾投票卡均由 ContentFlow 原创制作。
  视觉生成｜主角关键帧与封面锚点使用可灵 kling-image-v3_0_omni (2K) 生成；开场灵气觉醒主镜使用万镜一刻 wan3.0-video (720P) 生成。
  背景音乐｜致谢 B 站 UP 主「无版权音乐口袋」分享的无版权音乐（BV1US4y1v7x4）。
  配音与字体｜中文配音使用 Microsoft Edge TTS 合成；字幕与面板字体使用 Noto Sans CJK SC（SIL OFL 1.1）。

  【AIGC 标识】依据 GB 45438-2025 声明，本片含人工智能生成的动画画面与合成配音，剧情与角色均为原创虚构，作非商业原创及创作交流展示。
* **标签**：原创动画,现代修仙,自律,系统流,爽番,搞笑动画,AI动画,60帧,国产动画,日常
* **置顶评论**：
  零元筑基成功！第 2 集你想先解锁哪门神通？评论区扣数字投票！

## 随稿动态

这段动态文本不应混入置顶评论。
"""


def run_node_eval(js_body: str, payload: Any = None) -> Any:
    """Loads official_web_submit.cjs in Node, runs js_body, and parses JSON stdout."""
    wrapper = (
        f"const mod = require({json.dumps(str(SCRIPT_PATH))});\n"
        f"const payload = {json.dumps(payload, ensure_ascii=False)};\n"
        "const out = (() => {\n"
        f"{js_body}\n"
        "})();\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    proc = subprocess.run(
        ["node", "-e", wrapper],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node eval failed (rc={proc.returncode}): stderr={proc.stderr!r}"
    return json.loads(proc.stdout)


def run_node_eval_async(js_body: str, payload: Any = None) -> Any:
    """Loads official_web_submit.cjs in Node, awaits an async js_body, and parses JSON stdout."""
    wrapper = (
        f"const mod = require({json.dumps(str(SCRIPT_PATH))});\n"
        f"const payload = {json.dumps(payload, ensure_ascii=False)};\n"
        "(async () => {\n"
        f"{js_body}\n"
        "})().then(out => {\n"
        "  process.stdout.write(JSON.stringify(out));\n"
        "}).catch(err => {\n"
        "  process.stderr.write(String(err && err.stack ? err.stack : err));\n"
        "  process.exit(1);\n"
        "});\n"
    )
    proc = subprocess.run(
        ["node", "-e", wrapper],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"Node async eval failed (rc={proc.returncode}): stderr={proc.stderr!r}"
    return json.loads(proc.stdout)


def test_node_syntax_check() -> None:
    proc = subprocess.run(
        ["node", "--check", str(SCRIPT_PATH)],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_cli_help_output(flag: str) -> None:
    proc = subprocess.run(
        ["node", str(SCRIPT_PATH), flag],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    for expected in (
        "--meta",
        "--project",
        "--schedule-at",
        "--category",
        "--topic",
        "--topic-id",
        "--dry",
        "--submit",
        "--artifacts-dir",
        "--proxy",
        "--storage-state",
        "--playwright-module",
        "--chromium-path",
        "CAPTCHA",
    ):
        assert expected in proc.stdout


def test_cli_usage_errors_exit_2() -> None:
    for argv in ([], ["--dry", "--submit", "--meta", "foo.json"], ["--project", "projects/demo"]):
        proc = subprocess.run(
            ["node", str(SCRIPT_PATH), *argv],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        assert proc.returncode == 2, f"Expected exit 2 for {argv}, got {proc.returncode}: {proc.stderr}"


def test_parse_args_modes_defaults_and_env_overrides() -> None:
    result = run_node_eval(
        """
        const dryProject = mod.parseArgs(
          ['--project', 'projects/034_demo', '--schedule-at', '2026-12-10T18:30:00+08:00'],
          { HOME: '/tmp/fakehome' }
        );
        const submitMeta = mod.parseArgs(
          [
            '--meta=meta.json',
            '--submit',
            '--category', '科技数码',
            '--artifacts-dir', '/tmp/shots',
            '--proxy', 'none',
            '--storage-state', '/tmp/state.json',
            '--playwright-module', '/tmp/pw.cjs',
            '--chromium-path', '/tmp/chrome',
            '--min-desc-len', '350',
          ],
          { HOME: '/tmp/fakehome' }
        );
        const envOverridden = mod.parseArgs(
          ['--meta', 'meta.json'],
          {
            HOME: '/tmp/fakehome',
            BILIBILI_PROXY: 'http://127.0.0.1:9999',
            BILIBILI_STORAGE_STATE: '/env/state.json',
            PLAYWRIGHT_MODULE: '/env/playwright',
            CHROMIUM_PATH: '/env/chromium',
          }
        );
        const errors = [];
        for (const bad of [
          [],
          ['--meta', 'a.json', '--project', 'p'],
          ['--project', 'p'],
          ['--meta', 'a.json', '--dry', '--submit'],
          ['--meta', 'a.json', '--unknown-flag'],
        ]) {
          try {
            mod.parseArgs(bad, { HOME: '/tmp/fakehome' });
            errors.push(null);
          } catch (err) {
            errors.push({ message: err.message, exitCode: err.exitCode });
          }
        }
        return { dryProject, submitMeta, envOverridden, errors };
        """
    )

    dry_proj = result["dryProject"]
    assert dry_proj["mode"] == "dry"
    assert dry_proj["dry"] is True
    assert dry_proj["submit"] is False
    assert dry_proj["projectDir"] == "projects/034_demo"
    assert dry_proj["scheduleAt"] == "2026-12-10T18:30:00+08:00"
    assert dry_proj["proxy"] == "http://127.0.0.1:7890"
    assert dry_proj["storageState"] == "/tmp/fakehome/.contentflow/accounts/bilibili/storage_state.json"

    sub_meta = result["submitMeta"]
    assert sub_meta["mode"] == "submit"
    assert sub_meta["submit"] is True
    assert sub_meta["dry"] is False
    assert sub_meta["metaPath"] == "meta.json"
    assert sub_meta["category"] == "科技数码"
    assert sub_meta["artifactsDir"] == "/tmp/shots"
    assert sub_meta["proxy"] is None
    assert sub_meta["storageState"] == "/tmp/state.json"
    assert sub_meta["playwrightModule"] == "/tmp/pw.cjs"
    assert sub_meta["chromiumPath"] == "/tmp/chrome"
    assert sub_meta["minDescLen"] == 350

    env_ovr = result["envOverridden"]
    assert env_ovr["proxy"] == "http://127.0.0.1:9999"
    assert env_ovr["storageState"] == "/env/state.json"
    assert env_ovr["playwrightModule"] == "/env/playwright"
    assert env_ovr["chromiumPath"] == "/env/chromium"

    assert all(item is not None and item["exitCode"] == 2 for item in result["errors"])


def test_parse_bilibili_markdown_ep034_style_matches_python_parser(tmp_path: Path) -> None:
    py_parsed = MatrixPublisher.parse_bilibili_markdown(EP034_STYLE_MD)
    js_parsed = run_node_eval("return mod.parseBilibiliMarkdown(payload);", EP034_STYLE_MD)

    assert js_parsed == py_parsed
    assert js_parsed["tid"] == 47
    assert js_parsed["title"] == "没钱怎么现代修仙？我绑定自律系统，喝白开水硬生生筑基了！"
    assert len(js_parsed["tags"]) == 10
    assert "【借物表 (Credits)】" in js_parsed["description"]
    assert "GB 45438-2025" in js_parsed["description"]
    assert "不应混入" not in js_parsed["pinned_comment"]

    # Verify --project mode loads brief.json deliverables + delivery/bilibili.md with zero scratch dependency
    proj_dir = tmp_path / "034_demo"
    (proj_dir / "delivery").mkdir(parents=True)
    (proj_dir / "delivery/bilibili.md").write_text(EP034_STYLE_MD, encoding="utf-8")
    (proj_dir / "brief.json").write_text(
        json.dumps(
            {
                "project_id": "034_demo",
                "bilibili_web_category": "动画",
                "deliverables": {
                    "final_video": "delivery/demo_final.mp4",
                    "cover_16x9": "delivery/demo_cover.jpg",
                    "cover_4x3": "delivery/demo_cover_4x3.jpg",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    loaded = run_node_eval(
        """
        const opts = mod.parseArgs([
          '--project', payload.projectDir,
          '--schedule-at', '2026-12-10T18:30:00+08:00',
        ]);
        const overridden = mod.parseArgs([
          '--project', payload.projectDir,
          '--schedule-at', '2026-12-10T18:30:00+08:00',
          '--category', '知识',
        ]);
        return {
          defaultMeta: mod.loadMeta(opts),
          overrideMeta: mod.loadMeta(overridden),
        };
        """,
        {"projectDir": str(proj_dir)},
    )

    default_meta = loaded["defaultMeta"]
    assert default_meta["title"] == py_parsed["title"]
    assert default_meta["tid"] == 47
    assert default_meta["web_category"] == "动画"
    assert default_meta["date"] == "2026-12-10"
    assert default_meta["time"] == "18:30"
    assert default_meta["requested_dtime"] == 1796898600
    assert default_meta["video_path"] == str(proj_dir / "delivery/demo_final.mp4")
    assert default_meta["cover_16x9_path"] == str(proj_dir / "delivery/demo_cover.jpg")
    assert default_meta["cover_4x3_path"] == str(proj_dir / "delivery/demo_cover_4x3.jpg")
    assert loaded["overrideMeta"]["web_category"] == "知识"


def test_parse_schedule_at_cst_conversion_and_calendar_helpers() -> None:
    result = run_node_eval(
        """
        const cst = mod.parseScheduleAt('2026-12-10T18:30:00+08:00');
        const utcRollover = mod.parseScheduleAt('2026-12-31T20:15:00Z');
        const estConverted = mod.parseScheduleAt('2026-12-10T05:30:00-05:00');
        const invalidErrors = [];
        for (const bad of [
          '2026-12-10T18:30:00',
          '2026-02-30T18:30:00+08:00',
          '2026-13-01T18:30:00+08:00',
          '2026-12-10T25:00:00+08:00',
          'not-a-timestamp',
        ]) {
          try {
            mod.parseScheduleAt(bad);
            invalidErrors.push(null);
          } catch (err) {
            invalidErrors.push(err.message);
          }
        }
        return {
          cst,
          utcRollover,
          estConverted,
          invalidErrors,
          hdrDec: mod.parseCalendarHeader('2026年12月'),
          hdrJan: mod.parseCalendarHeader('2027年1月'),
          deltaSame: mod.computeMonthDelta(2026, 12, 2026, 12),
          deltaYearCross: mod.computeMonthDelta(2026, 12, 2027, 2),
          deltaBack: mod.computeMonthDelta(2027, 1, 2026, 12),
        };
        """
    )

    assert result["cst"] == {
        "requested_dtime": 1796898600,
        "date": "2026-12-10",
        "time": "18:30",
        "year": 2026,
        "month": 12,
        "day": 10,
        "hour": 18,
        "minute": 30,
        "second": 0,
        "iso_cst": "2026-12-10T18:30:00+08:00",
    }
    assert result["utcRollover"]["date"] == "2027-01-01"
    assert result["utcRollover"]["time"] == "04:15"
    assert result["utcRollover"]["iso_cst"] == "2027-01-01T04:15:00+08:00"
    assert result["estConverted"]["requested_dtime"] == 1796898600
    assert result["estConverted"]["date"] == "2026-12-10"
    assert result["estConverted"]["time"] == "18:30"
    assert all(isinstance(msg, str) and len(msg) > 0 for msg in result["invalidErrors"])
    assert result["hdrDec"] == {"year": 2026, "month": 12}
    assert result["hdrJan"] == {"year": 2027, "month": 1}
    assert result["deltaSame"] == 0
    assert result["deltaYearCross"] == 2
    assert result["deltaBack"] == -1


def test_validate_form_dump_pass_and_fail_cases() -> None:
    meta = {
        "title": "测试原创动画标题",
        "web_category": "动画",
        "tags": ["原创动画", "现代修仙", "自律"],
        "date": "2026-12-10",
        "time": "18:30",
    }
    valid_dump = {
        "title": "测试原创动画标题",
        "aiDecl": "含AI生成内容",
        "category": "动画",
        "tagsText": ["自律", "原创动画", "现代修仙"],
        "dateVal": ["2026-12-10"],
        "timeVal": ["18:30"],
        "descLen": 300,
    }

    result = run_node_eval(
        """
        const { meta, validDump } = payload;
        const cases = {
          pass: mod.validateFormDump(validDump, meta),
          badTitle: mod.validateFormDump({ ...validDump, title: '错误标题' }, meta),
          badAi: mod.validateFormDump({ ...validDump, aiDecl: '' }, meta),
          badCategory: mod.validateFormDump({ ...validDump, category: '生活' }, meta),
          missingTag: mod.validateFormDump({ ...validDump, tagsText: ['原创动画', '现代修仙'] }, meta),
          extraTag: mod.validateFormDump({ ...validDump, tagsText: ['原创动画', '现代修仙', '自律', '多余'] }, meta),
          badDate: mod.validateFormDump({ ...validDump, dateVal: ['2026-12-11'] }, meta),
          badTime: mod.validateFormDump({ ...validDump, timeVal: ['19:00'] }, meta),
          shortDesc: mod.validateFormDump({ ...validDump, descLen: 299 }, meta),
        };
        return cases;
        """,
        {"meta": meta, "validDump": valid_dump},
    )

    assert result["pass"] == {"ok": True, "errors": []}
    for key in ("badTitle", "badAi", "badCategory", "missingTag", "extraTag", "badDate", "badTime", "shortDesc"):
        assert result[key]["ok"] is False, f"{key} unexpectedly passed"
        assert len(result[key]["errors"]) == 1, f"{key} errors={result[key]['errors']}"


def test_build_sanitized_receipt_zero_pii_and_atomic_mode_0600(tmp_path: Path) -> None:
    receipt_path = tmp_path / "output/creator-reconciliation/official-form.json"
    result = run_node_eval(
        """
        const meta = {
          title: '原创修仙测试',
          tid: 47,
          requested_dtime: 1796898600,
        };
        const reqPayload = {
          title: '原创修仙测试',
          desc: '简介内容 【AIGC 标识】依据 GB 45438-2025 声明 @private_handle',
          tag: '原创动画,现代修仙',
          tid: 47,
          human_type2: { id: 1005, name: '动画' },
          dtime: 1796898600,
          creation_statement: { id: 1 },
          no_reprint: 0,
          open_elec: 0,
          videos: [{ filename: 'f12345', title: 'P1' }],
          cover: 'https://i0.hdslb.com/bfs/archive/c169.jpg?auth_key=SIGNED_SECRET_169',
          cover43: 'https://i0.hdslb.com/bfs/archive/c43.jpg?auth_key=SIGNED_SECRET_43',
          csrf: 'SECRET_BILI_JCT',
          cookie: 'SESSDATA=SECRET_SESS; DedeUserID=99887766',
          uid: 99887766,
          uname: 'private_creator_name',
        };
        const respResult = {
          http: 200,
          json: {
            code: 0,
            message: 'ok for private_creator_name',
            data: { aid: 1122334455, bvid: 'BV1i21vzoEe4', mid: 99887766 },
          },
        };
        const receipt = mod.buildSanitizedReceipt(meta, reqPayload, respResult);
        mod.writeReceiptAtomic(payload.receiptPath, receipt);

        let rejectedThrew = false;
        try {
          mod.buildSanitizedReceipt(meta, reqPayload, { http: 200, json: { code: 21001, data: {} } });
        } catch {
          rejectedThrew = true;
        }
        return { receipt, rejectedThrew };
        """,
        {"receiptPath": str(receipt_path)},
    )

    receipt = result["receipt"]
    assert result["rejectedThrew"] is True
    assert receipt["status"] == "accepted"
    assert receipt["http"] == 200
    assert receipt["code"] == 0
    assert receipt["aid"] == 1122334455
    assert receipt["bvid"] == "BV1i21vzoEe4"
    assert receipt["requested_dtime"] == 1796898600
    assert receipt["category"] == 47
    assert receipt["human_type2"] == 1005
    assert receipt["no_reprint"] == 0
    assert receipt["open_elec"] == 0
    assert all(receipt["flags"].values())

    raw_text = receipt_path.read_text(encoding="utf-8")
    for forbidden in (
        "SECRET_BILI_JCT",
        "SECRET_SESS",
        "99887766",
        "private_creator_name",
        "@private_handle",
        "SIGNED_SECRET",
        "auth_key",
        "hdslb.com",
        "SESSDATA",
        "DedeUserID",
    ):
        assert forbidden not in raw_text, f"Leaked sensitive token {forbidden!r} into receipt"

    mode = stat.S_IMODE(os.stat(receipt_path).st_mode)
    assert mode == 0o600, f"Expected 0o600 receipt permissions, got {oct(mode)}"


def test_captcha_and_login_redirect_exit_3_guard(tmp_path: Path) -> None:
    # 1. Pure classifier assertions
    gate = run_node_eval(
        """
        return {
          clean: mod.classifySecurityGate({
            url: 'https://member.bilibili.com/platform/upload/video/frame',
            hasCaptcha: false,
          }),
          login: mod.classifySecurityGate({
            url: 'https://passport.bilibili.com/login?gourl=https%3A%2F%2Fmember.bilibili.com',
            hasCaptcha: false,
          }),
          captcha: mod.classifySecurityGate({
            url: 'https://member.bilibili.com/platform/upload/video/frame',
            hasCaptcha: true,
          }),
        };
        """
    )
    assert gate["clean"]["blocked"] is False
    assert gate["login"] == {
        "blocked": True,
        "kind": "login_redirect",
        "exitCode": 3,
        "message": "LOGIN_REDIRECT_DETECTED",
    }
    assert gate["captcha"] == {
        "blocked": True,
        "kind": "captcha",
        "exitCode": 3,
        "message": "CAPTCHA_CHALLENGE_DETECTED",
    }

    # 2. End-to-end CLI exit code 3 test using an offline stub --playwright-module
    proj_dir = tmp_path / "proj_guard"
    (proj_dir / "delivery").mkdir(parents=True)
    video_file = proj_dir / "delivery/v.mp4"
    cover169 = proj_dir / "delivery/c169.jpg"
    cover43 = proj_dir / "delivery/c43.jpg"
    storage_state = tmp_path / "storage_state.json"
    for f in (video_file, cover169, cover43):
        f.write_bytes(b"stub")
    storage_state.write_text('{"cookies": []}', encoding="utf-8")

    meta_file = tmp_path / "meta.json"
    meta_file.write_text(
        json.dumps(
            {
                "project": str(proj_dir),
                "video_path": str(video_file),
                "cover_16x9_path": str(cover169),
                "cover_4x3_path": str(cover43),
                "title": "安全拦截测试稿",
                "description": "测试简介 " * 60 + "\n【AIGC 标识】GB 45438-2025",
                "tags": ["原创动画"],
                "tid": 47,
                "web_category": "动画",
                "requested_dtime": 1796898600,
                "date": "2026-12-10",
                "time": "18:30",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    for scenario, page_url, captcha_visible, expected_msg in (
        ("login", "https://passport.bilibili.com/login", False, "LOGIN_REDIRECT_DETECTED"),
        ("captcha", "https://member.bilibili.com/platform/upload/video/frame", True, "CAPTCHA_CHALLENGE_DETECTED"),
    ):
        stub_pw = tmp_path / f"stub_pw_{scenario}.cjs"
        stub_pw.write_text(
            f"""
            module.exports = {{
              chromium: {{
                async launch() {{
                  return {{
                    async newContext() {{
                      return {{
                        async newPage() {{
                          return {{
                            setDefaultTimeout() {{}},
                            on() {{}},
                            async goto() {{}},
                            url() {{ return {json.dumps(page_url)}; }},
                            async evaluate() {{ return {json.dumps(captcha_visible)}; }},
                            async screenshot() {{}},
                          }};
                        }},
                      }};
                    }},
                    async close() {{}},
                  }};
                }},
              }},
            }};
            """,
            encoding="utf-8",
        )
        proc = subprocess.run(
            [
                "node",
                str(SCRIPT_PATH),
                "--meta",
                str(meta_file),
                "--dry",
                "--storage-state",
                str(storage_state),
                "--playwright-module",
                str(stub_pw),
                "--chromium-path",
                "",
                "--proxy",
                "none",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        assert proc.returncode == 3, f"{scenario}: expected exit 3, got {proc.returncode}, stderr={proc.stderr!r}"
        assert expected_msg in proc.stderr
        assert not (proj_dir / "output/creator-reconciliation/official-form.json").exists()


def test_topic_cli_args_brief_autoload_and_overrides(tmp_path: Path) -> None:
    proj_dir = tmp_path / "039_topic_demo"
    (proj_dir / "delivery").mkdir(parents=True)
    (proj_dir / "delivery/bilibili.md").write_text(EP034_STYLE_MD, encoding="utf-8")
    (proj_dir / "brief.json").write_text(
        json.dumps(
            {
                "project_id": "039_topic_demo",
                "bilibili_web_category": "动画",
                "bilibili_topic_name": "UP动画剧场",
                "bilibili_topic_id": 1186234,
                "deliverables": {
                    "final_video": "delivery/demo_final.mp4",
                    "cover_16x9": "delivery/demo_cover.jpg",
                    "cover_4x3": "delivery/demo_cover_4x3.jpg",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    meta_file = tmp_path / "standalone_meta.json"
    meta_file.write_text(
        json.dumps(
            {
                "project": str(proj_dir),
                "video_path": "delivery/demo_final.mp4",
                "cover_16x9_path": "delivery/demo_cover.jpg",
                "cover_4x3_path": "delivery/demo_cover_4x3.jpg",
                "title": "独立Meta话题测试",
                "description": "测试简介 " * 60 + "\n【AIGC 标识】GB 45438-2025",
                "tags": ["原创动画", "现代修仙"],
                "tid": 47,
                "web_category": "动画",
                "bilibili_topic_name": "#UP动画剧场#",
                "bilibili_topic_id": 1186234,
                "schedule_at": "2026-12-13T12:00:00+08:00",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = run_node_eval(
        """
        const base = ['--project', payload.projectDir, '--schedule-at', '2026-12-13T12:00:00+08:00'];
        const autoBrief = mod.loadMeta(mod.parseArgs(base));
        const overrideNameOnly = mod.loadMeta(mod.parseArgs([...base, '--topic', '#我的年度剧场#']));
        const overrideBoth = mod.loadMeta(mod.parseArgs([...base, '--topic=我的年度剧场', '--topic-id=223344']));
        const disabled = mod.loadMeta(mod.parseArgs([...base, '--topic', 'none']));
        const fromMetaJson = mod.loadMeta(mod.parseArgs(['--meta', payload.metaFile]));

        const badErrors = [];
        for (const bad of [
          [...base, '--topic-id', '0'],
          [...base, '--topic-id', '-7'],
          [...base, '--topic-id', 'not-a-num'],
          [...base, '--topic', '@forbidden_handle'],
          [...base, '--topic', 'https://example.invalid/topic'],
        ]) {
          try {
            mod.parseArgs(bad);
            badErrors.push(null);
          } catch (err) {
            badErrors.push({ exitCode: err.exitCode, message: err.message });
          }
        }
        return { autoBrief, overrideNameOnly, overrideBoth, disabled, fromMetaJson, badErrors };
        """,
        {"projectDir": str(proj_dir), "metaFile": str(meta_file)},
    )

    assert result["autoBrief"]["topic_name"] == "UP动画剧场"
    assert result["autoBrief"]["topic_id"] == 1186234
    assert result["overrideNameOnly"]["topic_name"] == "我的年度剧场"
    # Overriding topic name without --topic-id must NOT inherit a stale brief topic_id.
    assert result["overrideNameOnly"]["topic_id"] is None
    assert result["overrideBoth"]["topic_name"] == "我的年度剧场"
    assert result["overrideBoth"]["topic_id"] == 223344
    assert result["disabled"]["topic_name"] is None
    assert result["disabled"]["topic_id"] is None
    assert result["fromMetaJson"]["topic_name"] == "UP动画剧场"
    assert result["fromMetaJson"]["topic_id"] == 1186234
    assert all(item is not None and item["exitCode"] == 2 for item in result["badErrors"])


def test_topic_chip_matching_and_9_tag_slot_reservation() -> None:
    result = run_node_eval(
        """
        const tenPlain = ['原创动画', '现代修仙', '自律', '系统流', '爽番', '搞笑动画', 'AI动画', '60帧', '国产动画', '省钱'];
        const tenWithTopic = ['UP动画剧场', '原创动画', '搞笑动画', 'AI动画', '大肥鱼', '年终奖', '整活', '60帧', '日常', '脑洞'];
        const sixPlain = ['原创动画', '现代修仙', '自律', '系统流', '爽番', '60帧'];

        return {
          matches: {
            exact: mod.matchesTopicChipText('UP动画剧场', 'UP动画剧场'),
            hashWrapped: mod.matchesTopicChipText('#UP动画剧场#', 'UP动画剧场'),
            badgeMultiline: mod.matchesTopicChipText('活动\\n#UP动画剧场#\\n12.3万参与', 'UP动画剧场'),
            badgeInline: mod.matchesTopicChipText('热 #UP动画剧场#', 'UP动画剧场'),
            hashIconLine: mod.matchesTopicChipText('#\\nUP动画剧场', 'UP动画剧场'),
            differentTopic: mod.matchesTopicChipText('其他动画活动', 'UP动画剧场'),
            prefixSubstring: mod.matchesTopicChipText('UP动画剧场精选合集', 'UP动画剧场'),
            rowContainer: mod.matchesTopicChipText('参与话题\\nUP动画剧场', 'UP动画剧场'),
          },
          planTrim10To9: mod.prepareTagsForTopic(tenPlain, 'UP动画剧场', {
            topicSelected: true,
            preExistingTopicTags: ['UP动画剧场'],
          }),
          planDedupIncluded: mod.prepareTagsForTopic(tenWithTopic, 'UP动画剧场', {
            topicSelected: true,
            preExistingTopicTags: ['UP动画剧场'],
          }),
          planReserveWithoutAutoChip: mod.prepareTagsForTopic(tenPlain, 'UP动画剧场', {
            topicSelected: true,
            preExistingTopicTags: [],
          }),
          planSixTags: mod.prepareTagsForTopic(sixPlain, 'UP动画剧场', {
            topicSelected: true,
            preExistingTopicTags: ['UP动画剧场'],
          }),
          planUnavailableFallback: mod.prepareTagsForTopic(tenPlain, 'UP动画剧场', {
            topicSelected: false,
            preExistingTopicTags: [],
          }),
        };
        """
    )

    m = result["matches"]
    assert m["exact"] is True
    assert m["hashWrapped"] is True
    assert m["badgeMultiline"] is True
    assert m["badgeInline"] is True
    assert m["hashIconLine"] is True
    assert m["differentTopic"] is False
    assert m["prefixSubstring"] is False
    assert m["rowContainer"] is False

    trim10 = result["planTrim10To9"]
    assert len(trim10["plainTags"]) == 9
    assert trim10["trimmedTags"] == ["省钱"]
    assert trim10["reservedSlots"] == 1
    assert trim10["topicTagDeduped"] is False

    dedup = result["planDedupIncluded"]
    assert len(dedup["plainTags"]) == 9
    assert "UP动画剧场" not in dedup["plainTags"]
    assert dedup["trimmedTags"] == []
    assert dedup["reservedSlots"] == 1
    assert dedup["topicTagDeduped"] is True

    no_auto = result["planReserveWithoutAutoChip"]
    assert len(no_auto["plainTags"]) == 9
    assert no_auto["trimmedTags"] == ["省钱"]
    assert no_auto["reservedSlots"] == 1

    six = result["planSixTags"]
    assert len(six["plainTags"]) == 6
    assert six["trimmedTags"] == []

    fallback = result["planUnavailableFallback"]
    assert len(fallback["plainTags"]) == 10
    assert fallback["trimmedTags"] == []
    assert fallback["reservedSlots"] == 0


def test_validate_form_dump_with_topic_selected_and_unavailable() -> None:
    ten_tags = ["原创动画", "现代修仙", "自律", "系统流", "爽番", "搞笑动画", "AI动画", "60帧", "国产动画", "省钱"]
    meta = {
        "title": "原创动画话题校验测试",
        "web_category": "动画",
        "tags": ten_tags,
        "topic_name": "UP动画剧场",
        "topic_id": 1186234,
        "date": "2026-12-13",
        "time": "12:00",
    }
    base_dump = {
        "title": meta["title"],
        "aiDecl": "含AI生成内容",
        "category": "动画",
        "dateVal": ["2026-12-13"],
        "timeVal": ["12:00"],
        "descLen": 320,
    }

    result = run_node_eval(
        """
        const { meta, baseDump } = payload;
        const ninePlain = meta.tags.slice(0, 9);
        return {
          topicWithAutoTag: mod.validateFormDump(
            {
              ...baseDump,
              tagsText: ['UP动画剧场', ...ninePlain],
              topicSelected: true,
              topicName: 'UP动画剧场',
              topicInsertedTags: ['UP动画剧场'],
            },
            meta
          ),
          topicNoAutoTag: mod.validateFormDump(
            {
              ...baseDump,
              tagsText: ninePlain,
              topicSelected: true,
              topicName: 'UP动画剧场',
              topicInsertedTags: [],
            },
            meta
          ),
          topicDedicatedWidgetSlot: mod.validateFormDump(
            {
              ...baseDump,
              tagsText: ninePlain,
              tagHint: '还可以添加0个标签',
              topicSelected: true,
              topicName: 'UP动画剧场',
              topicInsertedTags: ['UP动画剧场'],
            },
            meta
          ),
          topicMissingPlainTag: mod.validateFormDump(
            {
              ...baseDump,
              tagsText: ['UP动画剧场', ...ninePlain.slice(0, 8)],
              topicSelected: true,
              topicName: 'UP动画剧场',
              topicInsertedTags: ['UP动画剧场'],
            },
            meta
          ),
          topicExtraUnknownTag: mod.validateFormDump(
            {
              ...baseDump,
              tagsText: ['UP动画剧场', ...ninePlain.slice(0, 8), '无关多余标签'],
              topicSelected: true,
              topicName: 'UP动画剧场',
              topicInsertedTags: ['UP动画剧场'],
            },
            meta
          ),
          topicUnavailableCleanFallback: mod.validateFormDump(
            {
              ...baseDump,
              tagsText: meta.tags,
              topicSelected: false,
              topicName: null,
              topicInsertedTags: [],
            },
            meta
          ),
        };
        """,
        {"meta": meta, "baseDump": base_dump},
    )

    assert result["topicWithAutoTag"] == {"ok": True, "errors": []}
    assert result["topicNoAutoTag"] == {"ok": True, "errors": []}
    assert result["topicDedicatedWidgetSlot"] == {"ok": True, "errors": []}
    assert result["topicMissingPlainTag"]["ok"] is False
    assert result["topicExtraUnknownTag"]["ok"] is False
    assert result["topicUnavailableCleanFallback"] == {"ok": True, "errors": []}


def test_select_activity_topic_mock_page_selected_and_graceful_unavailable() -> None:
    result = run_node_eval_async(
        """
        const makePage = (evalReplies) => {
          let idx = 0;
          return {
            async evaluate() {
              const reply = evalReplies[Math.min(idx, evalReplies.length - 1)];
              idx += 1;
              return reply;
            },
            async waitForTimeout() {},
            keyboard: { async press() {} },
          };
        };

        // 1. Chip found & clicked, auto-inserts topic tag
        let tagsCall = 0;
        const selected = await mod.selectActivityTopic(
          makePage([
            { found: true, alreadyActive: false, clicked: true, matchedText: 'UP动画剧场', domTopicId: '1186234' },
            null,
          ]),
          { topic_name: 'UP动画剧场', topic_id: null },
          async () => (tagsCall++ === 0 ? [] : ['UP动画剧场'])
        );

        // 2. Chip already active
        const alreadyActive = await mod.selectActivityTopic(
          makePage([
            { found: true, alreadyActive: true, clicked: false, matchedText: 'UP动画剧场', domTopicId: '1186234' },
            null,
          ]),
          { topic_name: 'UP动画剧场', topic_id: 1186234 },
          async () => ['UP动画剧场']
        );

        // 3. Chip unavailable on current category -> non-fatal clean fallback
        const unavailable = await mod.selectActivityTopic(
          makePage([
            { found: false, hasRow: true },
            false,
          ]),
          { topic_name: 'UP动画剧场', topic_id: 1186234 },
          async () => []
        );

        // 4. Toast rejects topic -> non-fatal clean fallback with fixed safe reason
        const toastRejected = await mod.selectActivityTopic(
          makePage([
            { found: true, alreadyActive: false, clicked: true, matchedText: 'UP动画剧场', domTopicId: null },
            '该话题仅限特定分区参与',
          ]),
          { topic_name: 'UP动画剧场', topic_id: 1186234 },
          async () => []
        );

        // 5. No topic configured -> noop
        const noop = await mod.selectActivityTopic(makePage([]), { topic_name: null, topic_id: null }, async () => []);

        return { selected, alreadyActive, unavailable, toastRejected, noop };
        """
    )

    assert result["selected"] == {
        "requestedName": "UP动画剧场",
        "requestedId": None,
        "selected": True,
        "topicName": "UP动画剧场",
        "topicId": 1186234,
        "method": "row_chip",
        "insertedTags": ["UP动画剧场"],
        "reason": None,
    }
    assert result["alreadyActive"]["selected"] is True
    assert result["alreadyActive"]["method"] == "already_selected"
    assert result["unavailable"] == {
        "requestedName": "UP动画剧场",
        "requestedId": 1186234,
        "selected": False,
        "topicName": None,
        "topicId": None,
        "method": "none",
        "insertedTags": [],
        "reason": "topic_chip_not_available",
    }
    assert result["toastRejected"]["selected"] is False
    assert result["toastRejected"]["reason"] == "topic_rejected_by_toast"
    assert result["noop"]["selected"] is False
    assert result["noop"]["reason"] == "no_topic_requested"


def test_build_sanitized_receipt_topic_fields_zero_pii(tmp_path: Path) -> None:
    receipt_path = tmp_path / "output/creator-reconciliation/official-form.json"
    result = run_node_eval(
        """
        const baseMeta = {
          title: '原创修仙季终测试',
          tid: 47,
          requested_dtime: 1797134400,
          topic_name: 'UP动画剧场',
          topic_id: 1186234,
        };
        const baseReq = {
          title: '原创修仙季终测试',
          desc: '简介内容 【AIGC 标识】依据 GB 45438-2025 声明',
          tag: 'UP动画剧场,原创动画,现代修仙',
          tid: 47,
          human_type2: { id: 1005, name: '动画' },
          dtime: 1797134400,
          creation_statement: { id: 1 },
          no_reprint: 0,
          open_elec: 1,
          videos: [{ filename: 'f99999', title: 'P1' }],
          cover: 'https://i0.hdslb.com/bfs/archive/c169.jpg',
          cover43: 'https://i0.hdslb.com/bfs/archive/c43.jpg',
        };
        const resp = {
          http: 200,
          json: { code: 0, data: { aid: 1122334466, bvid: 'BV1WekzzrEzg' } },
        };

        // 1. Bound topic in request payload (ID only in payload -> resolves clean name from meta/selection)
        const withTopic = mod.buildSanitizedReceipt(
          baseMeta,
          { ...baseReq, topic_id: 1186234 },
          resp,
          { selected: true, topicName: 'UP动画剧场', topicId: 1186234 }
        );
        mod.writeReceiptAtomic(payload.receiptPath, withTopic);

        // 2. Topic requested in meta but unavailable on category (req.topic_id = 0) -> null in receipt
        const unavailableTopic = mod.buildSanitizedReceipt(
          baseMeta,
          { ...baseReq, topic_id: 0 },
          resp,
          { selected: false, topicName: null, topicId: null }
        );

        // 3. Untrusted PII injected into req.topic_name -> stripped to null
        const piiScrubbed = mod.buildSanitizedReceipt(
          { ...baseMeta, topic_name: null, topic_id: null },
          { ...baseReq, topic_id: 1186234, topic_name: 'SESSDATA=SECRET_TOKEN @private_user' },
          resp
        );

        return { withTopic, unavailableTopic, piiScrubbed };
        """,
        {"receiptPath": str(receipt_path)},
    )

    with_topic = result["withTopic"]
    assert with_topic["topic_id"] == 1186234
    assert with_topic["topic_name"] == "UP动画剧场"
    assert with_topic["open_elec"] == 1
    assert all(with_topic["flags"].values())

    unavailable = result["unavailableTopic"]
    assert unavailable["topic_id"] is None
    assert unavailable["topic_name"] is None

    scrubbed = result["piiScrubbed"]
    assert scrubbed["topic_id"] == 1186234
    assert scrubbed["topic_name"] is None

    raw_text = receipt_path.read_text(encoding="utf-8")
    assert '"topic_id": 1186234' in raw_text
    assert '"topic_name": "UP动画剧场"' in raw_text
    for forbidden in ("SESSDATA", "SECRET_TOKEN", "@private_user", "hdslb.com"):
        assert forbidden not in raw_text
    assert stat.S_IMODE(os.stat(receipt_path).st_mode) == 0o600


def test_assert_local_inputs_quality_gate_submit_vs_dry_and_skip_flag(tmp_path: Path) -> None:
    proj_dir = tmp_path / "051_qc_gate_demo"
    (proj_dir / "delivery").mkdir(parents=True)
    (proj_dir / "delivery/bilibili.md").write_text(EP034_STYLE_MD, encoding="utf-8")
    (proj_dir / "delivery/demo_final.mp4").write_bytes(b"mp4")
    (proj_dir / "delivery/demo_cover.jpg").write_bytes(b"jpg169")
    (proj_dir / "delivery/demo_cover_4x3.jpg").write_bytes(b"jpg43")
    (proj_dir / "brief.json").write_text(
        json.dumps(
            {
                "project_id": "051_qc_gate_demo",
                "bilibili_web_category": "动画",
                "deliverables": {
                    "final_video": "delivery/demo_final.mp4",
                    "cover_16x9": "delivery/demo_cover.jpg",
                    "cover_4x3": "delivery/demo_cover_4x3.jpg",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    storage_state = tmp_path / "storage_state.json"
    storage_state.write_text('{"cookies": []}', encoding="utf-8")

    # --help documents --skip-quality-gate
    help_proc = subprocess.run(
        ["node", str(SCRIPT_PATH), "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert help_proc.returncode == 0
    assert "--skip-quality-gate" in help_proc.stdout

    result = run_node_eval(
        """
        const fs = require('node:fs');
        const path = require('node:path');
        const baseArgs = [
          '--project', payload.projectDir,
          '--schedule-at', '2026-12-20T18:30:00+08:00',
          '--storage-state', payload.storageState,
        ];
        const qcPath = path.join(payload.projectDir, 'output', 'quality_check.json');

        function tryAssert(extraArgs) {
          const opts = mod.parseArgs([...baseArgs, ...extraArgs]);
          const meta = mod.loadMeta(opts);
          const warnings = [];
          const origWarn = console.warn;
          console.warn = (...a) => warnings.push(a.join(' '));
          try {
            mod.assertLocalInputs(opts, meta);
            return { ok: true, error: null, warnings, skipQualityGate: opts.skipQualityGate };
          } catch (err) {
            return { ok: false, error: err.message, warnings, skipQualityGate: opts.skipQualityGate };
          } finally {
            console.warn = origWarn;
          }
        }

        // 1. Missing quality_check.json: --dry warns gracefully, --submit fails, --submit --skip-quality-gate bypasses
        const dryMissing = tryAssert(['--dry']);
        const submitMissing = tryAssert(['--submit']);
        const submitSkipped = tryAssert(['--submit', '--skip-quality-gate']);

        // 2. Failing quality_check.json (score < 90, passed=false)
        fs.mkdirSync(path.dirname(qcPath), { recursive: true });
        fs.writeFileSync(qcPath, JSON.stringify({ passed: false, total_score: 82.0, blockers: [] }));
        const dryFail = tryAssert(['--dry']);
        const submitFail = tryAssert(['--submit']);

        // 3. Blocker present even with score >= 90 -> fails --submit
        fs.writeFileSync(qcPath, JSON.stringify({ passed: false, total_score: 94.0, blockers: ['duration_too_short'] }));
        const submitBlocker = tryAssert(['--submit']);

        // 4. Passing by strict AND: passed === true && total_score >= 90 && Array.isArray(blockers) && blockers.length === 0
        fs.writeFileSync(qcPath, JSON.stringify({ passed: true, total_score: 95.0, blockers: [] }));
        const submitPassFlag = tryAssert(['--submit']);

        // 5. Missing passed/blockers even with total_score >= 90 MUST fail strict AND
        fs.writeFileSync(qcPath, JSON.stringify({ total_score: 91.5 }));
        const submitMissingFields = tryAssert(['--submit']);

        // 6. passed === true with total_score < 90 MUST fail strict AND
        fs.writeFileSync(qcPath, JSON.stringify({ passed: true, total_score: 82.0, blockers: [] }));
        const submitLowScorePassedTrue = tryAssert(['--submit']);
        const dryLowScorePassedTrue = tryAssert(['--dry']);

        // 7. Non-array / string blockers MUST fail strict AND
        fs.writeFileSync(qcPath, JSON.stringify({ passed: true, total_score: 95.0, blockers: 'audio_clipped' }));
        const submitStringBlockers = tryAssert(['--submit']);
        fs.writeFileSync(qcPath, JSON.stringify({ passed: true, total_score: 95.0, blockers: 'none' }));
        const submitStringNoneBlockers = tryAssert(['--submit']);
        fs.writeFileSync(qcPath, JSON.stringify({ passed: true, total_score: 95.0, blockers: null }));
        const submitNullBlockers = tryAssert(['--submit']);

        // 8. Freshness check: media mtime > evaluated_at + 10000ms MUST fail --submit and warn --dry
        const staleIso = new Date(Date.now() - 60_000).toISOString();
        fs.writeFileSync(
          qcPath,
          JSON.stringify({ passed: true, total_score: 95.0, blockers: [], evaluated_at: staleIso })
        );
        const submitStale = tryAssert(['--submit']);
        const dryStale = tryAssert(['--dry']);

        // 9. Fresh evaluated_at (>= media mtime) MUST pass --submit
        const freshIso = new Date(Date.now() + 5_000).toISOString();
        fs.writeFileSync(
          qcPath,
          JSON.stringify({ passed: true, total_score: 95.0, blockers: [], evaluated_at: freshIso })
        );
        const submitFresh = tryAssert(['--submit']);

        return {
          dryMissing,
          submitMissing,
          submitSkipped,
          dryFail,
          submitFail,
          submitBlocker,
          submitPassFlag,
          submitMissingFields,
          submitLowScorePassedTrue,
          dryLowScorePassedTrue,
          submitStringBlockers,
          submitStringNoneBlockers,
          submitNullBlockers,
          submitStale,
          dryStale,
          submitFresh,
        };
        """,
        {"projectDir": str(proj_dir), "storageState": str(storage_state)},
    )

    assert result["dryMissing"]["ok"] is True
    assert any("QUALITY_GATE_WARNING" in w for w in result["dryMissing"]["warnings"])

    assert result["submitMissing"]["ok"] is False
    assert "quality_check.json" in result["submitMissing"]["error"]
    assert "cli.py quality-check" in result["submitMissing"]["error"]

    assert result["submitSkipped"]["ok"] is True
    assert result["submitSkipped"]["skipQualityGate"] is True
    assert any("QUALITY_GATE_SKIPPED" in w for w in result["submitSkipped"]["warnings"])

    assert result["dryFail"]["ok"] is True
    assert any("QUALITY_GATE_WARNING" in w for w in result["dryFail"]["warnings"])
    assert result["submitFail"]["ok"] is False
    assert result["submitBlocker"]["ok"] is False
    assert result["submitPassFlag"]["ok"] is True
    assert result["submitPassFlag"]["warnings"] == []

    # Strict AND enforcement
    assert result["submitMissingFields"]["ok"] is False
    assert result["submitLowScorePassedTrue"]["ok"] is False
    assert result["dryLowScorePassedTrue"]["ok"] is True
    assert any("QUALITY_GATE_WARNING" in w for w in result["dryLowScorePassedTrue"]["warnings"])
    assert result["submitStringBlockers"]["ok"] is False
    assert result["submitStringNoneBlockers"]["ok"] is False
    assert result["submitNullBlockers"]["ok"] is False

    # Freshness enforcement
    assert result["submitStale"]["ok"] is False
    assert "Stale quality gate report" in result["submitStale"]["error"]
    assert result["dryStale"]["ok"] is True
    assert any("Stale quality gate report" in w for w in result["dryStale"]["warnings"])
    assert result["submitFresh"]["ok"] is True
    assert result["submitFresh"]["warnings"] == []


def test_meta_mode_enforces_quality_gate_for_project_and_sibling_qc(tmp_path: Path) -> None:
    proj_dir = tmp_path / "052_meta_qc_demo"
    (proj_dir / "delivery").mkdir(parents=True)
    video = proj_dir / "delivery/demo_final.mp4"
    c169 = proj_dir / "delivery/demo_cover.jpg"
    c43 = proj_dir / "delivery/demo_cover_4x3.jpg"
    for media in (video, c169, c43):
        media.write_bytes(b"media")
    storage_state = tmp_path / "storage_state.json"
    storage_state.write_text('{"cookies": []}', encoding="utf-8")

    # 1. --meta JSON pointing to a resolvable project dir
    meta_with_proj = tmp_path / "meta_with_proj.json"
    meta_with_proj.write_text(
        json.dumps(
            {
                "project": str(proj_dir),
                "video_path": "delivery/demo_final.mp4",
                "cover_16x9_path": "delivery/demo_cover.jpg",
                "cover_4x3_path": "delivery/demo_cover_4x3.jpg",
                "title": "Meta 模式门禁测试",
                "description": "测试简介 " * 60 + "\n【AIGC 标识】GB 45438-2025",
                "tags": ["原创动画"],
                "tid": 47,
                "web_category": "动画",
                "schedule_at": "2026-12-20T18:30:00+08:00",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # 2. --meta JSON without explicit project, but with sibling output/quality_check.json
    sib_dir = tmp_path / "sibling_meta_dir"
    (sib_dir / "output").mkdir(parents=True)
    meta_sibling = sib_dir / "meta.json"
    meta_sibling.write_text(
        json.dumps(
            {
                "video_path": str(video),
                "cover_16x9_path": str(c169),
                "cover_4x3_path": str(c43),
                "title": "Sibling QC 测试",
                "description": "测试简介 " * 60 + "\n【AIGC 标识】GB 45438-2025",
                "tags": ["原创动画"],
                "tid": 47,
                "web_category": "动画",
                "schedule_at": "2026-12-20T18:30:00+08:00",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # 3. Purely standalone --meta JSON without project or sibling QC
    solo_dir = tmp_path / "solo_meta_dir"
    solo_dir.mkdir(parents=True)
    meta_solo = solo_dir / "meta.json"
    meta_solo.write_text(
        json.dumps(
            {
                "video_path": str(video),
                "cover_16x9_path": str(c169),
                "cover_4x3_path": str(c43),
                "title": "纯独立 Meta 测试",
                "description": "测试简介 " * 60 + "\n【AIGC 标识】GB 45438-2025",
                "tags": ["原创动画"],
                "tid": 47,
                "web_category": "动画",
                "schedule_at": "2026-12-20T18:30:00+08:00",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = run_node_eval(
        """
        const fs = require('node:fs');
        const path = require('node:path');

        function runAssert(metaFile, extraArgs) {
          const opts = mod.parseArgs([
            '--meta', metaFile,
            '--storage-state', payload.storageState,
            ...extraArgs,
          ]);
          const meta = mod.loadMeta(opts);
          const warnings = [];
          const origWarn = console.warn;
          console.warn = (...a) => warnings.push(a.join(' '));
          try {
            mod.assertLocalInputs(opts, meta);
            return { ok: true, error: null, warnings };
          } catch (err) {
            return { ok: false, error: err.message, warnings };
          } finally {
            console.warn = origWarn;
          }
        }

        const projQc = path.join(payload.projDir, 'output', 'quality_check.json');
        const projMissingSubmit = runAssert(payload.metaWithProj, ['--submit']);
        const projMissingDry = runAssert(payload.metaWithProj, ['--dry']);

        fs.mkdirSync(path.dirname(projQc), { recursive: true });
        fs.writeFileSync(projQc, JSON.stringify({ passed: true, total_score: 85.0, blockers: [] }));
        const projLowScoreSubmit = runAssert(payload.metaWithProj, ['--submit']);

        fs.writeFileSync(projQc, JSON.stringify({ passed: true, total_score: 96.0, blockers: [] }));
        const projPassSubmit = runAssert(payload.metaWithProj, ['--submit']);

        const sibQc = path.join(payload.sibDir, 'output', 'quality_check.json');
        fs.writeFileSync(sibQc, JSON.stringify({ passed: true, total_score: 80.0, blockers: [] }));
        const sibFailSubmit = runAssert(payload.metaSibling, ['--submit']);
        fs.writeFileSync(sibQc, JSON.stringify({ passed: true, total_score: 93.0, blockers: [] }));
        const sibPassSubmit = runAssert(payload.metaSibling, ['--submit']);

        const soloSubmit = runAssert(payload.metaSolo, ['--submit']);

        return {
          projMissingSubmit,
          projMissingDry,
          projLowScoreSubmit,
          projPassSubmit,
          sibFailSubmit,
          sibPassSubmit,
          soloSubmit,
        };
        """,
        {
            "projDir": str(proj_dir),
            "sibDir": str(sib_dir),
            "metaWithProj": str(meta_with_proj),
            "metaSibling": str(meta_sibling),
            "metaSolo": str(meta_solo),
            "storageState": str(storage_state),
        },
    )

    assert result["projMissingSubmit"]["ok"] is False
    assert "Missing quality gate report" in result["projMissingSubmit"]["error"]
    assert result["projMissingDry"]["ok"] is True
    assert any("QUALITY_GATE_WARNING" in w for w in result["projMissingDry"]["warnings"])
    assert result["projLowScoreSubmit"]["ok"] is False
    assert result["projPassSubmit"]["ok"] is True
    assert result["sibFailSubmit"]["ok"] is False
    assert result["sibPassSubmit"]["ok"] is True
    assert result["soloSubmit"]["ok"] is True
