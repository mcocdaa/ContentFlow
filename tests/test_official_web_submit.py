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
