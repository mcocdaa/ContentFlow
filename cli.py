#!/usr/bin/env python3
"""ContentFlow CLI: Universal Multi-Modal Content and Video Production Suite.

Generates complete, publication-ready multi-platform copywriting and rendered MP4
videos powered by MoneyPrinterTurbo.
"""

import argparse
import json
import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

# Add project root to sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from config.settings import (
    CONTENTFLOW_ROOT,
    PROJECTS_DIR,
)
from core.asset_builder import AssetBuilder
from core.copywriting import CopywritingEngine
from core.models import FactSheet
from core.video_engine import VideoEngine


def resolve_project_dir(project_name: str) -> Path:
    """Resolves project directory by exact name, 00x sequence prefix, or substring."""
    direct = PROJECTS_DIR / project_name
    if direct.exists() and direct.is_dir():
        return direct

    if not PROJECTS_DIR.exists():
        return direct

    candidates = [p for p in PROJECTS_DIR.iterdir() if p.is_dir()]

    # If project_name is a number like "5" or "005"
    if project_name.isdigit():
        target_prefix = f"{int(project_name):03d}_"
        for c in candidates:
            if c.name.startswith(target_prefix):
                return c

    # If project_name matches start of directory (e.g. "005")
    for c in candidates:
        if c.name.startswith(f"{project_name}_"):
            return c

    # Substring matching (e.g. "demo" -> "001_demo_project")
    matched = [c for c in candidates if project_name.lower() in c.name.lower()]
    if len(matched) == 1:
        return matched[0]
    elif len(matched) > 1:
        for m in matched:
            if m.name.endswith(f"_{project_name.lower()}"):
                return m
        return matched[0]

    return direct


def cmd_init_project(args):
    """Initializes a new project workspace with 00x sequential numbering and a boilerplate brief.json."""
    existing = [p.name for p in PROJECTS_DIR.iterdir() if p.is_dir()] if PROJECTS_DIR.exists() else []
    seq_nums = []
    for name in existing:
        if len(name) >= 4 and name[:3].isdigit() and name[3] == "_":
            seq_nums.append(int(name[:3]))
    next_seq = max(seq_nums, default=0) + 1

    clean_name = args.name.lower().replace(" ", "_").strip()
    if len(clean_name) >= 4 and clean_name[:3].isdigit() and clean_name[3] == "_":
        project_id = clean_name
    else:
        project_id = f"{next_seq:03d}_{clean_name}"

    proj_dir = PROJECTS_DIR / project_id
    proj_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = proj_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    brief_file = proj_dir / "brief.json"
    if brief_file.exists() and not args.force:
        print(f"[-] Project '{project_id}' already exists at: {proj_dir}")
        print("    Use --force to overwrite boilerplate.")
        return 0

    boilerplate = {
        "project_id": project_id,
        "name": args.name,
        "tagline": "A revolutionary open-source platform that eliminates manual toil",
        "category": "Developer Tools & AI",
        "description": f"{args.name} is a high-performance system engineered for reliable automation and seamless developer experience.",
        "target_audience": [
            "Software Engineers and Architects",
            "Indie Hackers and Technical Founders",
            "DevOps and Infrastructure Teams",
        ],
        "pain_points": [
            "Excessive glue code and fragile manual scripts that break silently",
            "Heavyweight enterprise suites with steep learning curves and painful bloat",
            "Lack of end-to-end visibility, audit trails, and deterministic execution",
        ],
        "solutions": [
            "Lightweight single-binary or container deployment with zero external lock-in",
            "Fully deterministic execution pipeline with sub-millisecond coordination",
            "Native extensible protocol and open interoperability",
        ],
        "key_features": [
            {
                "name": "Zero-Overhead Core",
                "headline": "Instant cold starts and minimal resource footprint",
                "detail": "Engineered with modern best practices, consuming under 50MB RAM while handling concurrent pipelines effortlessly.",
            },
            {
                "name": "Deterministic Engine",
                "headline": "Rock-solid reliability with full state snapshotting",
                "detail": "Eliminates random flakiness and provides time-travel inspection of every execution step.",
            },
            {
                "name": "Universal Interop",
                "headline": "Drop-in compatibility with standard tooling and APIs",
                "detail": "Seamlessly integrates into CI/CD, terminals, and webhooks without custom adapters.",
            },
        ],
        "tech_stack": ["Python 3.11+", "FastAPI / Standard Library", "Modern Native Web Components"],
        "highlights": [
            "Zero cloud lock-in: 100% self-hosted & local-first",
            "Production-ready out of the box",
            "Comprehensive test coverage and active open source community",
        ],
        "call_to_action": f"Star {args.name} on GitHub and deploy your first workflow in under 2 minutes!",
        "links": {
            "github": f"https://github.com/example/{project_id}",
            "docs": f"https://example.com/docs/{project_id}",
        },
    }

    with open(brief_file, "w", encoding="utf-8") as f:
        json.dump(boilerplate, f, ensure_ascii=False, indent=2)

    print(f"[+] Initialized project workspace: {proj_dir}")
    print(f"    - Brief:  {brief_file}")
    print(f"    - Assets: {assets_dir}")
    return 0


def cmd_generate_copy(args):
    """Generates complete multi-platform copywriting assets."""
    proj_dir = resolve_project_dir(args.project)
    project_id = proj_dir.name
    brief_file = proj_dir / "brief.json"

    if not brief_file.exists():
        print(f"[-] brief.json not found in: {proj_dir}")
        print(f"    Run: python cli.py init-project {args.project} first.")
        return 1

    with open(brief_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    facts = FactSheet.from_dict(data)
    engine = CopywritingEngine(theme_name=args.theme)
    package = engine.generate_all(facts)

    copy_out = proj_dir / "output" / "copy"
    copy_out.mkdir(parents=True, exist_ok=True)

    # Save WeChat MD & HTML
    with open(copy_out / "wechat.md", "w", encoding="utf-8") as f:
        f.write(package.wechat_md)
    with open(copy_out / "wechat.html", "w", encoding="utf-8") as f:
        f.write(package.wechat_html)

    # Save XHS
    with open(copy_out / "xiaohongshu.md", "w", encoding="utf-8") as f:
        f.write(package.xiaohongshu)

    # Save Zhihu
    with open(copy_out / "zhihu.md", "w", encoding="utf-8") as f:
        f.write(package.zhihu)

    # Save V2EX
    with open(copy_out / "v2ex.md", "w", encoding="utf-8") as f:
        f.write(package.v2ex)

    # Save Release
    with open(copy_out / "release.md", "w", encoding="utf-8") as f:
        f.write(package.release)

    # Save Video Script & Storyboard
    with open(copy_out / "video_script.txt", "w", encoding="utf-8") as f:
        f.write(package.video_script)

    storyboard_data = [
        {
            "scene_id": s.scene_id,
            "title": s.title,
            "narration": s.narration,
            "visual_description": s.visual_description,
            "duration_estimate": s.duration_estimate,
        }
        for s in package.scenes
    ]
    with open(copy_out / "storyboard.json", "w", encoding="utf-8") as f:
        json.dump(storyboard_data, f, ensure_ascii=False, indent=2)

    print(f"[+] Multi-platform copywriting generated successfully for '{project_id}':")
    print(f"    - WeChat Article (MD):   {copy_out / 'wechat.md'}")
    print(f"    - WeChat Inline HTML:    {copy_out / 'wechat.html'}")
    print(f"    - Xiaohongshu Card:      {copy_out / 'xiaohongshu.md'}")
    print(f"    - Zhihu Technical Post:  {copy_out / 'zhihu.md'}")
    print(f"    - V2EX Community Post:   {copy_out / 'v2ex.md'}")
    print(f"    - Release Announcement:  {copy_out / 'release.md'}")
    print(f"    - Video Script & Board:  {copy_out / 'storyboard.json'}")
    return 0


def cmd_generate_video(args):
    """Generates rendered video using MoneyPrinterTurbo engine."""
    proj_dir = resolve_project_dir(args.project)
    copy_dir = proj_dir / "output" / "copy"
    video_out = proj_dir / "output" / "video"
    video_out.mkdir(parents=True, exist_ok=True)

    # Load brief
    brief_file = proj_dir / "brief.json"
    if not brief_file.exists():
        print(f"[-] brief.json not found in: {proj_dir}")
        return 1

    with open(brief_file, "r", encoding="utf-8") as f:
        facts = FactSheet.from_dict(json.load(f))

    # Ensure storyboard and script exist
    storyboard_file = copy_dir / "storyboard.json"
    script_file = copy_dir / "video_script.txt"
    if not storyboard_file.exists() or not script_file.exists():
        print("[*] Copy assets not found. Generating copywriting & storyboard first...")
        cmd_generate_copy(args)

    custom_script_file = proj_dir / "script.txt"
    if custom_script_file.exists():
        with open(custom_script_file, "r", encoding="utf-8") as f:
            script_text = f.read().strip()
    else:
        with open(script_file, "r", encoding="utf-8") as f:
            script_text = f.read().strip()

    with open(storyboard_file, "r", encoding="utf-8") as f:
        scenes = json.load(f)

    # Collect materials: check storyboard scene asset mappings first
    storyboard_materials = []
    for sc in scenes:
        ap = sc.get("asset_path")
        if ap:
            p = CONTENTFLOW_ROOT / ap
            if p.exists():
                storyboard_materials.append(p)

    assets_dir = proj_dir / "assets"
    existing_materials = sorted(
        [p for p in assets_dir.glob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4"}]
    )

    final_materials = []
    aspect = args.aspect or "16:9"
    size = (1920, 1080) if aspect == "16:9" else ((1080, 1920) if aspect == "9:16" else (1080, 1080))

    if storyboard_materials:
        print(f"[*] Found {len(storyboard_materials)} storyboard scene assets mapped in order from storyboard.json")
        final_materials.extend(storyboard_materials)
    elif existing_materials:
        print(f"[*] Found {len(existing_materials)} user materials in {assets_dir}")
        final_materials.extend(existing_materials)
    else:
        print(f"[*] No raw media in assets/. Auto-generating {len(scenes)} visual slides...")
        builder = AssetBuilder(video_out / "slides")
        for sc in scenes:
            slide_path = builder.create_scene_slide(
                scene_id=sc["scene_id"],
                title=sc["title"],
                subtitle=sc["narration"][:35] + "...",
                bullets=[facts.tagline, *facts.highlights[:2]],
                size=size,
            )
            final_materials.append(slide_path)

    print("[*] Invoking MoneyPrinterTurbo Engine...")
    print(f"    - Aspect:     {aspect}")
    print(f"    - Voice:      {args.voice}")
    print(f"    - BGM:        {args.bgm}")
    print(f"    - Materials:  {len(final_materials)} items")

    engine = VideoEngine()
    result = engine.render(
        subject=facts.name,
        script=script_text,
        materials=final_materials,
        output_dir=video_out,
        aspect=aspect,
        voice_name=args.voice,
        bgm_type=args.bgm,
        font_name=args.font,
        fast_image_convert=not args.slow_zoom,
    )

    if not result.success:
        print(f"[-] Video rendering failed: {result.error}")
        return 1

    print("[+] Video rendered successfully!")
    print(f"    - Task ID:    {result.task_id}")
    print(f"    - Video MP4:  {result.video_path}")
    print(f"    - Audio MP3:  {result.audio_path}")
    print(f"    - Subtitle:   {result.subtitle_path}")
    print(f"    - Cover JPG:  {result.cover_path}")
    return 0


def cmd_run_all(args):
    """Generates all copy and renders video in a single command."""
    ret = cmd_generate_copy(args)
    if ret != 0:
        return ret
    return cmd_generate_video(args)


def cmd_list_assets(args):
    """Lists all cataloged reusable assets in the central library."""
    from core.asset_library import AssetLibrary

    lib = AssetLibrary(root_dir=CONTENTFLOW_ROOT)
    assets = lib.search_assets(
        character_id=args.character if args.character != "all" else None,
        emotion=args.emotion if args.emotion != "all" else None,
        aspect_ratio=args.aspect if args.aspect != "all" else None,
    )
    print(f"\n=== ContentFlow Asset Library ({len(assets)} assets found) ===")
    for a in assets:
        char_tag = f"[{a.character_id}] " if a.character_id else ""
        emo_tag = f"({a.emotion}) " if a.emotion else ""
        print(f"• ID: {a.id:<32} {char_tag}{emo_tag}| {a.aspect_ratio} ({a.resolution}) | Tags: {','.join(a.tags)}")
        print(f"  Path: {a.file_path}")
    print()
    return 0


def cmd_reuse_asset(args):
    """Imports an asset from the central library into a project workspace."""
    from core.asset_library import AssetLibrary

    lib = AssetLibrary(root_dir=CONTENTFLOW_ROOT)
    asset_id = getattr(args, "asset", None)
    char_id = getattr(args, "char_id", None)
    pose = getattr(args, "pose", None)

    item = None
    if asset_id and asset_id in lib.assets:
        item = lib.assets[asset_id]
    elif char_id or pose:
        matches = []
        for candidate in lib.assets.values():
            if char_id:
                c_match = (
                    candidate.character_id == char_id
                    or (candidate.character_id and char_id.lower() in candidate.character_id.lower())
                    or char_id.lower() in candidate.id.lower()
                )
                if not c_match:
                    continue
            if pose:
                p_match = (
                    candidate.emotion == pose
                    or pose.lower() in candidate.id.lower()
                    or any(pose.lower() in t.lower() for t in candidate.tags)
                )
                if not p_match:
                    continue
            matches.append(candidate)
        if matches:
            matches.sort(
                key=lambda c: (
                    0 if (pose and c.emotion == pose) else 1,
                    1 if "master_reference" in (c.file_path or "") else 0,
                    0 if all(ord(ch) < 128 for ch in Path(c.file_path or "").name) else 1,
                )
            )
            item = matches[0]

    if item is None:
        target_desc = asset_id or f"char_id={char_id}, pose={pose}"
        print(f"[-] Asset '{target_desc}' not found in library.")
        return 1

    proj_dir = resolve_project_dir(args.project) / "assets"
    proj_dir.mkdir(parents=True, exist_ok=True)
    src_file = CONTENTFLOW_ROOT / item.file_path
    dest_file = proj_dir / src_file.name
    shutil.copy2(src_file, dest_file)
    dest_file.touch()
    setattr(args, "_reused_dest_path", str(dest_file))
    project_name = resolve_project_dir(args.project).name
    if project_name not in item.used_in_projects:
        item.used_in_projects.append(project_name)
        lib.save_registry()
    print(f"[+] Reused asset '{item.id}' in project '{args.project}': {dest_file}")
    return 0


def cmd_figure_status(args):
    """Reports status of the 3 figure anime dance video pipelines."""
    from core.figure_orchestrator import FigureVideoOrchestrator

    fo = FigureVideoOrchestrator()
    readiness = fo.get_pipeline_readiness()
    print("\n=== ContentFlow 3D Figure Anime Dance Pipelines Readiness ===")
    for key, info in readiness.items():
        print(f"\n[{key.upper()}] {info['name']}")
        print(f"  • Overall Status: {info['status']}")
        for k, v in info.items():
            if k not in ("name", "status"):
                print(f"    - {k}: {v}")
    print()
    return 0


def cmd_figure_video(args):
    """Executes one of the 3 figure anime dance video pipelines."""
    from core.figure_orchestrator import FigureVideoOrchestrator

    fo = FigureVideoOrchestrator()
    proj_dir = resolve_project_dir(args.project)
    if not proj_dir.exists():
        print(f"[-] Project directory '{args.project}' not found (searched in {PROJECTS_DIR}).")
        return 1

    char_img = proj_dir / "assets" / args.character if getattr(args, "character", None) else None
    audio = proj_dir / "assets" / args.audio if getattr(args, "audio", None) else None

    print(f"[+] Starting Figure Dance Pipeline: {args.pipeline} for project: {args.project}")
    out = fo.run_pipeline(
        mode=args.pipeline,
        project_dir=proj_dir,
        character_image=char_img,
        audio_file=audio,
        prompt=args.prompt,
        model=getattr(args, "model", None),
        motion=getattr(args, "motion", None),
        frames=getattr(args, "frames", 60),
    )
    print(f"[+] Figure video generated successfully: {out}")
    return 0


cmd_init = cmd_init_project


def cmd_format_html(args):
    """Formats a Markdown/text file into standalone inline-CSS HTML."""
    from core.html_formatter import HTMLFormatter

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"[-] Input file not found: {in_path}")
        return 1
    text = in_path.read_text(encoding="utf-8")
    html_out = HTMLFormatter.format_text_to_html(
        text=text,
        title=getattr(args, "title", None),
        theme_name=getattr(args, "theme", "tech_blue"),
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")
    print(f"[+] Formatted inline-CSS HTML written to: {out_path}")
    return 0


def cmd_serve(args):
    """Starts the ContentFlow Canonical HTTP JSON API server and Studio WebUI."""
    from core.server import run_server

    return run_server(host=args.host, port=args.port)


def cmd_auth_status(args):
    """Lists all supported platforms, redacted identity, verification state, and session file path (Zero-PII)."""
    from core.auth_vault import AuthVault, redact_status_info

    vault = AuthVault(vault_dir=getattr(args, "vault_dir", None))
    verify_online = bool(getattr(args, "verify", False))
    statuses = vault.get_all_statuses(verify_online=verify_online, redact=True)

    print("\n=== ContentFlow Social Matrix Auth Vault Status ===")
    for platform, raw_info in statuses.items():
        info = redact_status_info(raw_info)
        if info["logged_in"]:
            state_str = "LOGGED IN"
        elif info.get("verify_error"):
            state_str = "VERIFY ERROR"
        else:
            state_str = "NOT LOGGED IN"
        ident_parts = [
            f"logged_in={info['logged_in']}",
            f"uname={info.get('uname') or '-'}",
            f"uid={info.get('mid') or '-'}",
        ]
        if info.get("level") is not None:
            ident_parts.append(f"Lv.{info['level']}")
        if "verified_online" in info:
            ident_parts.append(f"verified_online={info['verified_online']}")
        if info.get("api_code") is not None:
            ident_parts.append(f"api_code={info['api_code']}")
        print(f"• [{platform:<12}] {state_str:<15} | {', '.join(ident_parts)}")
        if info.get("verify_error"):
            print(f"  Verify Error: {info['verify_error']}")
        print(f"  Session File: {info['session_file']}")
    print()
    return 0


def cmd_auth_login(args):
    """Initiates QR code generation and polling for platform login (WSL-friendly)."""
    from core.auth_vault import (
        DEFAULT_QR_OUTPUT_PATH,
        SUPPORTED_PLATFORMS,
        AuthVault,
        generate_bilibili_qr,
        poll_bilibili_qr,
    )

    platform = args.platform.lower().strip()
    if platform not in SUPPORTED_PLATFORMS:
        print(f"[-] Unsupported platform '{platform}'. Supported: {', '.join(SUPPORTED_PLATFORMS)}")
        return 1

    vault = AuthVault(vault_dir=getattr(args, "vault_dir", None))
    vault.get_platform_dir(platform, create=True)

    if platform == "bilibili":
        qr_out = Path(args.qr_output) if getattr(args, "qr_output", None) else DEFAULT_QR_OUTPUT_PATH
        qr_info = generate_bilibili_qr(qr_image_path=qr_out, print_terminal=True)
        if getattr(args, "no_poll", False):
            return 0
        print(f"[*] Waiting up to {args.timeout}s for Bilibili mobile app scan & confirmation...")
        poll_res = poll_bilibili_qr(
            qrcode_key=qr_info["qrcode_key"],
            timeout=args.timeout,
            vault=vault,
        )
        if poll_res.get("status") == "confirmed":
            prof = poll_res.get("profile") or {}
            level_str = f", Lv.{prof['level']}" if prof.get("level") is not None else ""
            print(f"[+] Bilibili login confirmed! (uname=<REDACTED>, UID=<REDACTED>{level_str})")
            print(f"    - Cookies saved (0600):       {poll_res['cookies_path']}")
            print(f"    - Storage state saved (0600): {poll_res['storage_state_path']}")
            return 0
        print(f"[-] Bilibili QR login ended with status '{poll_res.get('status')}': {poll_res.get('message', '')}")
        return 1

    print(f"[*] Vault directory initialized for '{platform}': {vault.get_platform_dir(platform)}")
    return 0


def cmd_publish(args):
    """Stages or publishes a project's video & copywriting package and outputs an Advisor Receipt."""
    from core.publisher import MatrixPublisher

    raw_platforms = getattr(args, "platforms", ["bilibili"])
    if isinstance(raw_platforms, str):
        platforms = [p.strip() for p in raw_platforms.split(",") if p.strip()]
    else:
        platforms = []
        for item in raw_platforms:
            platforms.extend([p.strip() for p in str(item).split(",") if p.strip()])
    if not platforms:
        platforms = ["bilibili"]

    vault_dir = getattr(args, "vault_dir", None)
    from core.auth_vault import AuthVault

    vault = AuthVault(vault_dir=vault_dir) if vault_dir else AuthVault()
    publisher = MatrixPublisher(vault=vault, projects_dir=PROJECTS_DIR)

    dry_run = bool(getattr(args, "dry_run", False))
    exec_upload_arg = bool(getattr(args, "execute_upload", False))
    remote_sched_arg = False if dry_run else bool(getattr(args, "remote_schedule", False))
    execute_upload = False if dry_run else (True if exec_upload_arg else None)
    ai_declaration = bool(getattr(args, "ai_declaration", True))
    neutral_mark = getattr(args, "neutral_mark", None)

    try:
        result = publisher.publish_project(
            project=args.project,
            platforms=platforms,
            mode=args.mode,
            schedule_at=getattr(args, "schedule_at", None),
            execute_upload=execute_upload,
            remote_schedule=remote_sched_arg,
            ai_declaration=ai_declaration,
            neutral_mark=neutral_mark,
        )
    except Exception as exc:
        print(f"[-] Publish failed: {exc}")
        return 1

    print(f"\n=== ContentFlow Advisor Publish Receipt ({result['project_id']}) ===")
    print(
        f"  • Safety Mode: {result['safety_mode']}"
        + (f" @ {result['schedule_at']}" if result.get("schedule_at") else "")
    )
    for plat, manifest in result["platforms"].items():
        receipt = manifest.get("advisor_receipt", {})
        print(f"\n  [{plat.upper()}] Status: {receipt.get('status')}")
        print(f"    - Title:     {manifest['title']}")
        print(f"    - TID/Cat:   {manifest['tid']} ({manifest['category']})")
        print(f"    - Tags:      {', '.join(manifest['tags'])}")
        print(f"    - Video:     {manifest['video_path']}")
        print(f"    - Cover:     {manifest['cover_path']}")
        if receipt.get("neutral_mark"):
            print(f"    - AI Decl:   {receipt.get('neutral_mark')}")
        if receipt.get("bvid"):
            print(f"    - BVID/AID:  {receipt.get('bvid')} (aid={receipt.get('aid')})")
        if receipt.get("dtime_iso"):
            print(f"    - Scheduled: {receipt.get('dtime_iso')} (dtime={receipt.get('dtime')})")
        if receipt.get("manage_url"):
            print(f"    - Creator:   {receipt.get('manage_url')}")
        print(f"    - Manifest:  {manifest['manifest_path']}")
        print(f"    - Receipt:   {manifest['receipt_md_path']}")
    print()
    return 0


def cmd_analytics(args):
    """Fetches Bilibili account stats, submitted archive views, trending radar, and track strategy."""
    from core.analytics import BilibiliAnalytics
    from core.auth_vault import AuthVault

    vault_dir = getattr(args, "vault_dir", None)
    vault = AuthVault(vault_dir=vault_dir) if vault_dir else AuthVault()
    analytics = BilibiliAnalytics(vault=vault)
    report = analytics.generate_report(save_snapshot=not getattr(args, "no_save", False))

    acc = report["account"]
    counts = report["archives_summary"]
    totals = report["totals"]

    print("\n=== ContentFlow Bilibili Autonomous Analytics & Track Radar ===")
    print(
        f"  • Account:   {acc.get('uname')} (UID: {acc.get('uid')}, Lv.{acc.get('level')}) | "
        f"Followers: {acc.get('follower')} | Following: {acc.get('following')}"
    )
    print(
        f"  • Archives:  {counts['pubed']} published | {counts['is_pubing']} auditing/scheduled | "
        f"{counts['not_pubed']} rejected"
    )
    print(
        f"  • Totals:    Views={totals['view']} | Likes={totals['like']} | Coins={totals['coin']} | "
        f"Favs={totals['favorite']} | Danmaku={totals['danmaku']} | Replies={totals['reply']}"
    )

    arcs = report.get("archives") or []
    if arcs:
        print("\n  [Submitted Videos]")
        for a in arcs:
            s = a["stat"]
            sched_str = f" (Scheduled: {a['dtime_iso']})" if a.get("dtime_iso") else ""
            print(
                f"    • {a.get('bvid') or a.get('aid')} [{a.get('state_desc')}]{sched_str}: {a.get('title')}\n"
                f"      Views={s['view']} | Likes={s['like']} | Coins={s['coin']} | Favs={s['favorite']} | "
                f"Danmaku={s['danmaku']} | Replies={s['reply']}"
            )
    else:
        print("\n  [Submitted Videos] None yet.")

    if getattr(args, "radar", False):
        print("\n  [Trending Radar Top 3 per Partition]")
        for part_name, items in (report.get("trending_radar") or {}).items():
            print(f"    - {part_name.upper()}:")
            for item in items[:3]:
                print(
                    f"      * [{item.get('bvid')}] {item.get('title')} "
                    f"(Views={item.get('view')}, Likes={item.get('like')}, Coins={item.get('coin')})"
                )

    print("\n  [Autonomous Viral Track Strategy]")
    for t in report.get("recommended_tracks") or []:
        print(f"    • {t['name']} (tid={t['target_tid']})")
        print(f"      Hook: {t['viral_hook']}")

    directives = report.get("optimization_directives") or []
    if directives:
        print("\n  [Auto-Optimization Directives from Crowd & Comments]")
        for d in directives:
            print(f"    • [{d.get('priority', 'P1')}] ({d.get('type')}) {d.get('bvid', '')}: {d.get('reason')}")
            if d.get("action"):
                print(f"      Action: {d['action']}")

    if report.get("snapshot_md"):
        print(f"\n  • Saved Snapshot JSON: {report.get('snapshot_json')}")
        print(f"  • Saved Growth Report: {report.get('snapshot_md')}\n")
    return 0


def _configure_sync_pins_parser(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect actual upper.top pin status without posting or pinning live comments",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output structured Zero-PII JSON report to stdout",
    )
    return parser


def cmd_sync_pins(args: Any) -> int:
    """Verifies live `upper.top` pin status and optionally posts/pins saved comments on public Bilibili videos."""
    from core.publisher import MatrixPublisher

    if isinstance(args, (list, tuple)):
        parsed_args = _configure_sync_pins_parser(argparse.ArgumentParser(prog="sync-pins")).parse_args(list(args))
    else:
        parsed_args = args

    dry_run = bool(getattr(parsed_args, "dry_run", False))
    pub = MatrixPublisher()
    try:
        items = pub.sync_live_pinned_comments(dry_run=dry_run)
    except Exception as exc:
        print(f"[-] sync-pins failed: {type(exc).__name__}: {exc}")
        return 1

    if bool(getattr(parsed_args, "json", False)):
        status_counts: dict[str, int] = {}
        for item in items:
            st = str(item.get("status") or "unknown")
            status_counts[st] = status_counts.get(st, 0) + 1
        print(
            json.dumps(
                {
                    "dry_run": dry_run,
                    "matched_count": len(items),
                    "status_counts": status_counts,
                    "items": items,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    mode_prefix = "[DRY-RUN] " if dry_run else ""
    print(f"[+] {mode_prefix}Checked public Bilibili archives ({len(items)} project match(es)):")
    for item in items:
        details: list[str] = [f"aid={item['aid']}"]
        if item.get("rpid") is not None:
            details.append(f"rpid={item['rpid']}")
        if item.get("planned_action"):
            details.append(f"planned={item['planned_action']}")
        elif item.get("error"):
            details.append(f"error={item['error']}")
        print(f"    • {item['project_id']} [{item['bvid']}]: {item['status']} ({', '.join(details)})")
    return 0


def cmd_quality_check(args):
    """Runs the 100-point objective VideoQualityGate on a project."""
    from core.quality_gate import VideoQualityGate

    gate = VideoQualityGate(
        root_dir=CONTENTFLOW_ROOT,
        pass_threshold=float(getattr(args, "threshold", 90.0)),
    )
    report = gate.evaluate_project(
        project=args.project,
        video_path=getattr(args, "video", None),
        cover_path=getattr(args, "cover", None),
    )

    online_rep = None
    if getattr(args, "online_eval", False):
        from core.human_preference_scorer import HumanPreferenceScorer

        online_rep = HumanPreferenceScorer(root_dir=CONTENTFLOW_ROOT).evaluate_project(
            project=args.project,
            video_path=Path(args.video) if getattr(args, "video", None) else None,
            cover_path=Path(args.cover) if getattr(args, "cover", None) else None,
            allow_online=True,
        )

    payload = report.to_dict()
    if online_rep is not None:
        payload["human_preference"] = online_rep.to_dict()

    explicit_out = getattr(args, "output_json", None)
    no_save = bool(getattr(args, "no_save", False))
    saved_path: Path | None = None
    if explicit_out:
        saved_path = Path(explicit_out)
    elif not no_save:
        proj_dir = Path(report.project_dir)
        if proj_dir.is_dir():
            saved_path = proj_dir / "output" / "quality_check.json"

    if saved_path is not None:
        saved_path.parent.mkdir(parents=True, exist_ok=True)
        saved_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(report.format_terminal_report())
        if online_rep is not None:
            _print_human_preference_summary(online_rep)
        if saved_path is not None:
            print(f"[+] Saved quality report: {saved_path}")

    return 0 if report.passed else 1


def _print_human_preference_summary(rep: Any) -> None:
    print(f"=== Online & Local Human-Perception Aesthetic Report: {rep.project_id} ===")
    print(f"  • Human Appeal Index:      {rep.human_appeal_index:.1f} / 100")
    print(
        f"  • Anime Appeal (skytnt):   full_cover={rep.full_cover_anime_score} | "
        f"hero_portrait={rep.hero_portrait_anime_score} | keyframe_char={rep.keyframe_hero_anime_score}"
    )
    print(
        f"  • Audio MOS (Audiobox):    PQ={rep.audiobox_pq} | PC={rep.audiobox_pc} | "
        f"CE={rep.audiobox_ce} | CU={rep.audiobox_cu}"
    )
    print(
        f"  • Local Aesthetics & Bed:  cover_IQA={rep.local_cover_aesthetic_10} | "
        f"video_IQA={rep.local_video_aesthetic_10} | audio_rich={rep.local_audio_richness_10} "
        f"(dead_air={rep.dead_air_ratio:.1%})"
    )
    for r in rep.recommendations:
        print(f"    → {r}")
    print("")


def cmd_human_score(args):
    """Scores a project using online Anime Aesthetic + Meta Audiobox Aesthetics + local IQA."""
    from core.human_preference_scorer import HumanPreferenceScorer

    scorer = HumanPreferenceScorer(root_dir=CONTENTFLOW_ROOT)
    rep = scorer.evaluate_project(
        project=args.project,
        video_path=Path(args.video) if getattr(args, "video", None) else None,
        cover_path=Path(args.cover) if getattr(args, "cover", None) else None,
        allow_online=not getattr(args, "offline", False),
    )
    if getattr(args, "json", False):
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
    else:
        _print_human_preference_summary(rep)
    return 0


def cmd_design_cover(args):
    """Renders a 1920x1080 (16:9) high-CTR Bilibili cover and 1440x1080 (4:3) safe crop."""
    from core.cover_designer import CoverDesigner

    proj_dir = resolve_project_dir(args.project)
    if not proj_dir.exists():
        print(f"[-] Project directory '{args.project}' not found (searched in {PROJECTS_DIR}).")
        return 1

    designer = CoverDesigner(font_path=getattr(args, "font", None))
    raw_tags = getattr(args, "tags", None)
    tags_list = None
    if raw_tags:
        if isinstance(raw_tags, str):
            tags_list = [t.strip() for t in raw_tags.split(",") if t.strip()]
        else:
            tags_list = [str(t).strip() for t in raw_tags if str(t).strip()]

    raw_style = getattr(args, "style", "auto")
    eff_style = None if raw_style == "auto" else raw_style

    base_img = getattr(args, "base_image", None)
    out_path = getattr(args, "output", None)
    if base_img:
        b_path = Path(base_img) if Path(base_img).exists() else (proj_dir / base_img)
        target_out = Path(out_path) if out_path else (proj_dir / "delivery" / f"{proj_dir.name}_cover.jpg")
        res = designer.design_cover(
            base_image_path=b_path,
            output_path=target_out,
            hook_line1=getattr(args, "hook_line1", None) or "AI自动化制片实录",
            hook_line2=getattr(args, "hook_line2", None) or "全流程高能亮点",
            hook_line3=getattr(args, "hook_line3", None) or "60帧流畅成片！",
            badge_text=getattr(args, "badge", None) or "ContentFlow 出品",
            bottom_tags=tags_list,
            cover_style=eff_style or "tech_split",
        )
    else:
        res = designer.design_project_cover(
            project_dir=proj_dir,
            hook_line1=getattr(args, "hook_line1", None),
            hook_line2=getattr(args, "hook_line2", None),
            hook_line3=getattr(args, "hook_line3", None),
            badge_text=getattr(args, "badge", None),
            bottom_tags=tags_list,
            output_path=out_path,
            cover_style=eff_style,
        )

    print(f"[+] Bilibili 16:9 High-CTR Cover rendered for '{proj_dir.name}':")
    print(f"    - Layout Mode:     {res.layout_mode} (from {res.source_size[0]}x{res.source_size[1]})")
    print(f"    - 16:9 Cover JPG:  {res.output_path} ({res.width}x{res.height})")
    print(f"    - 4:3 Safe Crop:   {res.output_4x3_path} (1440x1080)")
    print(f"    - Hook Lines:      {' | '.join(res.hook_lines)}")
    return 0


def cmd_benchmark(args):
    """Benchmarks a project's cover & pacing against viral Bilibili peers or runs cohort attribution."""
    from core.competitor_benchmark import CompetitorBenchmarkEngine

    engine = CompetitorBenchmarkEngine(root_dir=CONTENTFLOW_ROOT)
    want_attr = bool(getattr(args, "attribution", False))
    analytics_json = getattr(args, "analytics_json", None)
    proj_arg = getattr(args, "project", None)

    if not proj_arg and not want_attr:
        print("[-] Provide --project <id> or --attribution.")
        return 1

    if want_attr and not proj_arg:
        attr_report = engine.analyze_telemetry_attribution(
            analytics_json_path=Path(analytics_json) if analytics_json else None
        )
        if getattr(args, "json", False):
            print(json.dumps(attr_report, ensure_ascii=False, indent=2))
        else:
            print(attr_report["markdown_summary"])
        return 0

    assert proj_arg is not None
    report = engine.compare_project_against_benchmarks(
        project=proj_arg,
        competitor_video_path=Path(args.competitor_video) if getattr(args, "competitor_video", None) else None,
        competitor_cover_path=Path(args.competitor_cover) if getattr(args, "competitor_cover", None) else None,
        fetch_online=bool(getattr(args, "online", False)),
        save_report=not bool(getattr(args, "no_save", False)),
    )
    if want_attr:
        report["telemetry_attribution"] = engine.analyze_telemetry_attribution(
            analytics_json_path=Path(analytics_json) if analytics_json else None
        )
    if getattr(args, "json", False):
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print(f"\n=== ContentFlow Competitor Benchmark: {report['project_id']} ===")
    if report["cover_metrics"]:
        cm = report["cover_metrics"]
        print(
            f"  • Cover:  brightness={cm['mean_brightness']} | sat={cm['saturation']} | "
            f"dark(<45)={cm['dark_area_ratio']:.1%}"
        )
    if report["video_metrics"]:
        vm = report["video_metrics"]
        print(
            f"  • Video:  dur={vm['duration_sec']}s | cuts={int(vm['scene_cuts'])} "
            f"({vm['cuts_per_10s']} cuts/10s) | luma={vm['mean_brightness']}±{vm['brightness_std']}"
        )
    for gap in report["gaps"]:
        print(f"  [{gap['severity']} GAP - {gap['area']}] {gap['detail']}")
    if not report["gaps"]:
        print("  ✅ No cover brightness or pacing gaps detected against viral baselines.")
    if report.get("report_path"):
        print(f"  • Saved Report: {report['report_path']}")
    if want_attr and "telemetry_attribution" in report:
        print()
        print(report["telemetry_attribution"]["markdown_summary"])
    print()
    return 0


def _configure_breakout_radar_parser(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    from core.breakout_radar import RADAR_QUERY_PRESETS

    parser.add_argument(
        "--queries",
        default=None,
        help="Optional comma-separated Bilibili WBI search queries (overrides --preset)",
    )
    parser.add_argument(
        "--preset",
        default="default",
        choices=list(RADAR_QUERY_PRESETS.keys()),
        help=(
            "Built-in search query preset: default or anime_short (原创动画,脑洞动画,系统流动画,搞笑动画短片,AI漫剧)"
        ),
    )
    parser.add_argument(
        "--max-followers",
        type=int,
        default=50000,
        help="Maximum creator follower count for dark-horse filter (default: 50000)",
    )
    parser.add_argument(
        "--min-views",
        type=int,
        default=30000,
        help="Minimum video views for dark-horse filter (default: 30000)",
    )
    parser.add_argument(
        "--min-duration",
        type=int,
        default=45,
        help="Minimum video duration in seconds (default: 45)",
    )
    parser.add_argument(
        "--max-age-days",
        type=float,
        default=None,
        help="Optional maximum video age in days to filter out older videos (e.g. 90)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=12,
        help="Maximum search candidates fetched per query (default: 12)",
    )
    parser.add_argument(
        "--horse-race",
        action="store_true",
        help="Evaluate local channel horse-race performance only (zero network calls)",
    )
    parser.add_argument(
        "--analytics-json",
        default=None,
        help="Optional path to redacted Bilibili analytics JSON snapshot",
    )
    parser.add_argument(
        "--studio-pack",
        default=None,
        help="Optional StudioPack JSON path for custom radar queries and keywords",
    )
    parser.add_argument(
        "--save",
        action="store_true",
        help="Save breakout_radar_latest.json and breakout_radar_latest.md to library/benchmarks/",
    )
    parser.add_argument("--json", action="store_true", help="Output structured JSON report to stdout")
    return parser


def cmd_breakout_radar(args: Any) -> int:
    """Runs Bilibili dark-horse breakout radar and/or local channel horse-race evaluation (Zero-PII)."""
    import re

    from core.breakout_radar import DEFAULT_ANALYTICS_SNAPSHOT, BreakoutRadarEngine

    if isinstance(args, (list, tuple)):
        parsed_args = _configure_breakout_radar_parser(argparse.ArgumentParser(prog="breakout-radar")).parse_args(
            list(args)
        )
    else:
        parsed_args = args

    horse_race_only = bool(getattr(parsed_args, "horse_race", False))
    analytics_arg = getattr(parsed_args, "analytics_json", None)
    analytics_path = Path(analytics_arg) if analytics_arg else None

    engine = BreakoutRadarEngine(
        root_dir=CONTENTFLOW_ROOT,
        cookies={} if horse_race_only else None,
        studio_pack=getattr(parsed_args, "studio_pack", None),
    )

    radar_report: dict[str, Any] | None = None
    if not horse_race_only:
        raw_queries = getattr(parsed_args, "queries", None)
        query_list: list[str] | None = None
        if raw_queries:
            parsed_q = [q.strip() for q in re.split(r"[,，]", str(raw_queries)) if q.strip()]
            if parsed_q:
                query_list = parsed_q
        preset_name = str(getattr(parsed_args, "preset", "default") or "default").strip().lower()
        raw_max_age = getattr(parsed_args, "max_age_days", None)
        max_age_days = float(raw_max_age) if raw_max_age is not None else None
        try:
            radar_report = engine.scan_dark_horses(
                queries=query_list,
                max_followers=int(getattr(parsed_args, "max_followers", 50000)),
                min_views=int(getattr(parsed_args, "min_views", 30000)),
                min_duration_sec=int(getattr(parsed_args, "min_duration", 45)),
                per_query_limit=int(getattr(parsed_args, "limit", 12)),
                max_age_days=max_age_days,
                preset=preset_name,
            )
        except ValueError as exc:
            print(f"[-] breakout-radar invalid arguments: {exc}")
            return 1

    horse_race_report: dict[str, Any] | None = None
    if horse_race_only:
        horse_race_report = engine.evaluate_channel_horse_race(analytics_json_path=analytics_path)
    else:
        snap_target = analytics_path if analytics_path is not None else DEFAULT_ANALYTICS_SNAPSHOT
        if snap_target.exists():
            horse_race_report = engine.evaluate_channel_horse_race(analytics_json_path=snap_target)

    md_text = engine.format_radar_markdown(radar_report, horse_race_report)
    payload: dict[str, Any] = {
        "mode": "horse_race" if horse_race_only else "full",
        "radar": radar_report,
        "horse_race": horse_race_report,
    }

    if bool(getattr(parsed_args, "save", False)):
        json_path, md_path = engine.save_report(payload, md_text)
        payload["saved_files"] = {"json": str(json_path), "markdown": str(md_path)}

    if bool(getattr(parsed_args, "json", False)):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(md_text, end="")
        if "saved_files" in payload:
            print(f"[+] Saved JSON:     {payload['saved_files']['json']}")
            print(f"[+] Saved Markdown: {payload['saved_files']['markdown']}")
    return 0


def _configure_evaluate_trials_parser(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    from core.trial_evaluator import DEFAULT_TRIAL_TIER

    parser.add_argument(
        "--tier",
        default=DEFAULT_TRIAL_TIER,
        help=f"Series tier tag in projects/*/brief.json to evaluate (default: {DEFAULT_TRIAL_TIER}; 'all' for any tier)",
    )
    parser.add_argument(
        "--analytics",
        default=None,
        help="Optional path to redacted Bilibili analytics JSON snapshot (defaults to ~/.contentflow/accounts/analytics/bilibili_latest.json)",
    )
    parser.add_argument(
        "--projects-dir",
        default=None,
        help="Optional override path for projects root directory",
    )
    parser.add_argument(
        "--ledger",
        default=None,
        help="Optional override path for creative_ledger.json",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output structured Zero-PII JSON report to stdout",
    )
    parser.add_argument(
        "--save",
        default=None,
        help="Optional output Markdown file path to save the rendered report",
    )
    return parser


def cmd_evaluate_trials(args: Any) -> int:
    """Evaluates free-trial series pilots against the 72h L1/L2 graduation rubric (Zero-PII)."""
    from core.trial_evaluator import (
        DEFAULT_TRIAL_TIER,
        evaluate_trial_projects,
        render_trial_report_markdown,
    )

    if isinstance(args, (list, tuple)):
        parsed_args = _configure_evaluate_trials_parser(argparse.ArgumentParser(prog="evaluate-trials")).parse_args(
            list(args)
        )
    else:
        parsed_args = args

    analytics_arg = getattr(parsed_args, "analytics", None)
    analytics_path: Path | None = None
    if analytics_arg:
        analytics_path = Path(analytics_arg)
        if not analytics_path.is_file():
            print(f"[-] Analytics snapshot not found: {analytics_path}")
            return 1

    projects_arg = getattr(parsed_args, "projects_dir", None)
    projects_root = Path(projects_arg) if projects_arg else PROJECTS_DIR

    ledger_arg = getattr(parsed_args, "ledger", None)
    ledger_path = Path(ledger_arg) if ledger_arg else (CONTENTFLOW_ROOT / "library" / "creative_ledger.json")

    tier = str(getattr(parsed_args, "tier", DEFAULT_TRIAL_TIER) or DEFAULT_TRIAL_TIER).strip()

    try:
        report = evaluate_trial_projects(
            projects_root=projects_root,
            ledger_path=ledger_path,
            analytics_path=analytics_path,
            tier=tier,
        )
    except Exception as exc:
        print(f"[-] evaluate-trials failed: {type(exc).__name__}: {exc}")
        return 1

    md_text = render_trial_report_markdown(report)
    save_arg = getattr(parsed_args, "save", None)
    saved_path: Path | None = None
    if save_arg:
        saved_path = Path(save_arg)
        saved_path.parent.mkdir(parents=True, exist_ok=True)
        saved_path.write_text(md_text, encoding="utf-8")

    if bool(getattr(parsed_args, "json", False)):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(md_text, end="")
        if saved_path is not None:
            print(f"[+] Saved Markdown: {saved_path}")
    return 0


def cmd_assemble_episode(args):
    """Assembles a multi-act 60FPS episode from an EpisodeSpec JSON manifest."""
    from core.episode_assembler import EpisodeAssembler

    res = EpisodeAssembler.assemble_from_json(Path(args.spec))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_fetch_bgm(args):
    """Searches Bilibili viral BGM candidates or extracts a 48kHz stereo WAV accompaniment clip."""
    from core.bgm_hunter import BilibiliBgmHunter

    hunter = BilibiliBgmHunter()
    if getattr(args, "query", None):
        items = hunter.search_bgm(args.query, limit=int(getattr(args, "limit", 8)))
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return 0

    src = getattr(args, "bvid", None) or getattr(args, "source", None)
    if not src:
        print("[-] Provide either --query <keyword> or --bvid/--source <bvid|path>")
        return 1
    out = Path(getattr(args, "output", None) or "extracted_bgm.wav")
    dur = float(args.duration) if getattr(args, "duration", None) is not None else None
    info = hunter.extract_audio_clip(
        source=src,
        output_wav=out,
        start_sec=float(getattr(args, "start", 0.0)),
        duration_sec=dur,
    )
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_audio_router_status(args: argparse.Namespace) -> int:
    """Displays sanitized configuration & fallback readiness for external speech & music providers."""
    from core.audio_router import AudioGenerationRouter

    router = AudioGenerationRouter(studio_pack=getattr(args, "studio_pack", None))
    status = router.get_status()

    if getattr(args, "json", False):
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0

    print("\n=== ContentFlow Audio Generation Router Status ===")
    for track_name, title in (("speech", "Expressive Speech (TTS)"), ("music", "Background Music (BGM)")):
        track = status[track_name]
        fb_note = " (fallback)" if track["using_fallback"] else ""
        print(f"\n[{title}] Active: {track['active_provider']}{fb_note}")
        print(f"  Priority: {' -> '.join(track['priority'])}")
        for pname in track["priority"]:
            info = track["providers"][pname]
            state = "READY" if info["available"] else "UNCONFIGURED"
            model_str = f" | model={info['active_model']}" if info.get("active_model") else ""
            env_list = ", ".join(info["required_env"]) if info["required_env"] else "none (built-in)"
            print(f"    • {pname:<22} [{state:<12}] env={env_list}{model_str}")

    profiles = status.get("voice_profiles") or {}
    if profiles:
        print("\n[Character Voice Profiles]")
        for cid, prof in profiles.items():
            fish_state = "configured" if prof.get("fish_reference_configured") else "default"
            mm_tag = f"{prof['minimax_voice_id']} (pitch={prof['minimax_pitch']:+d})"
            print(
                f"    • {cid:<12} ({prof['display_name']}) | "
                f"MiniMax={mm_tag} | FishRef={fish_state} | "
                f"Local={prof['local_kokoro_voice']} / {prof['edge_tts_voice']} "
                f"({prof.get('edge_tts_pitch', '+0Hz')}) | "
                f"Default={prof['default_emotion']}@{prof['default_speed']:.2f}x"
            )
    print()
    return 0


def cmd_synthesize_speech(args: argparse.Namespace) -> int:
    """Synthesizes an expressive character speech clip via AudioGenerationRouter (K6)."""
    from core.audio_router import AudioGenerationRouter, SpeechRequest

    router = AudioGenerationRouter(studio_pack=getattr(args, "studio_pack", None))
    req = SpeechRequest(
        text=args.text,
        output_path=args.output,
        emotion=getattr(args, "emotion", None),
        voice=getattr(args, "voice", None),
        speed=getattr(args, "speed", None),
        provider=getattr(args, "provider", None),
        character=getattr(args, "character", None),
        pitch=getattr(args, "pitch", None),
    )
    try:
        res = router.synthesize_speech(req, allow_fallback=not bool(getattr(args, "no_fallback", False)))
    except Exception as exc:
        print(f"[-] synthesize-speech failed: {exc}")
        return 1

    payload = res.to_dict()
    meta = dict(payload.get("metadata") or {})
    if "reference_id" in meta:
        meta["reference_configured"] = bool(meta.pop("reference_id"))
        payload["metadata"] = meta

    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        char_label = meta.get("display_name") or meta.get("character") or "default"
        print(
            f"[+] Speech synthesized via '{res.provider}'{' (fallback)' if res.used_fallback else ''}: {res.audio_path}"
        )
        print(
            f"    - Character: {char_label} | Emotion: {meta.get('emotion')} | "
            f"Speed: {meta.get('speed')}x | Sample Rate: {res.sample_rate}Hz"
        )
    return 0


def cmd_video_router_status(args: argparse.Namespace) -> int:
    """Displays sanitized status of cloud video providers, tier selections, and verified 2026 pricing."""
    from core.video_api_router import VideoApiRouter

    router = VideoApiRouter()
    creds = router.verify_credentials(check_remote=False)
    avail = router.get_available_providers()
    tiers = {t: list(router.select_provider_for_tier(t)) for t in ("free", "economy", "balanced", "flagship")}
    pricing = router.get_pricing_overview()
    payload = {
        "available_providers": avail,
        "tiers": tiers,
        "credentials": creds,
        "pricing": pricing,
    }

    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print("\n=== ContentFlow Video Generation Router & 2026 Pricing Overview ===")
    print("\n[Tier Routing Selection (Current Environment)]")
    for tier, (prov, model) in tiers.items():
        print(f"    • {tier:<10} -> {prov} ({model})")

    print("\n[Verified Provider & Model Pricing (CNY)]")
    for row in pricing:
        status = "READY" if row.get("configured") else "UNCONFIGURED"
        rates = ", ".join(f"{k}=¥{v:.2f}/s" for k, v in (row.get("rates_cny_per_sec") or {}).items())
        min_top = f"起充¥{int(row['min_recharge_cny'])}" if row.get("min_recharge_cny", 0) > 0 else "无起充门槛"
        fail_rule = "失败扣费" if row.get("failed_billed") else "失败0扣费"
        print(f"    • [{status:<12}] {row['provider']}/{row['model']} ({min_top}, {fail_rule}) -> {rates}")
        if row.get("notes"):
            print(f"      {row['notes']}")
    print()
    return 0


def cmd_plan_production(args: argparse.Namespace) -> int:
    """Scaffolds a genre-agnostic SeriesBible/StoryboardPlan or estimates CNY budget & ShotCache hits."""
    from core.production_studio import (
        SeriesBible,
        ShotCache,
        StoryboardPlan,
        estimate_storyboard_budget,
        scaffold_production_template,
    )
    from core.video_api_router import VideoApiRouter

    init_mode = getattr(args, "init_mode", None)
    bible_arg = getattr(args, "bible", None)
    board_arg = getattr(args, "storyboard", None)
    scaffold_paths: dict[str, str] = {}

    if init_mode:
        out_dir = Path(getattr(args, "out_dir", None) or (PROJECTS_DIR / f"plan_{args.series_id}"))
        created = scaffold_production_template(
            mode=init_mode,
            series_id=str(getattr(args, "series_id", "series_01")),
            title=str(getattr(args, "title", "新连载剧集")),
            out_dir=out_dir,
        )
        bible_path = created["bible_path"]
        board_path = created["storyboard_path"]
        scaffold_paths = {"bible_path": str(bible_path), "storyboard_path": str(board_path)}
    else:
        if not bible_arg or not board_arg:
            print("[-] Provide both --bible and --storyboard, or specify --init-mode <mode>.")
            return 1
        bible_path = Path(bible_arg)
        board_path = Path(board_arg)
        if not bible_path.exists() or not board_path.exists():
            print(f"[-] Missing bible or storyboard file: {bible_path}, {board_path}")
            return 1

    bible = SeriesBible.load(bible_path)
    plan = StoryboardPlan.load(board_path)
    router = VideoApiRouter()
    cache_dir = Path(args.cache_dir) if getattr(args, "cache_dir", None) else None
    reroll_factor = float(getattr(args, "reroll_factor", 1.25))

    budget = estimate_storyboard_budget(
        bible,
        plan,
        router=router,
        reroll_factor=reroll_factor,
        cache_dir=cache_dir,
    )
    cache_diff = ShotCache(cache_dir).diff_plan(bible, plan, router=router) if cache_dir else None

    result: dict[str, Any] = {
        "scaffold": scaffold_paths or None,
        "budget": budget,
        "cache_diff": cache_diff,
    }

    if getattr(args, "json", False):
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print(f"\n=== ContentFlow Production Plan [{budget['production_mode']}] : {plan.title} ===")
    if scaffold_paths:
        print(f"  • Scaffolded Bible:      {scaffold_paths['bible_path']}")
        print(f"  • Scaffolded Storyboard: {scaffold_paths['storyboard_path']}")
    print(
        f"  • Shots: {budget['shot_count']} ({budget['zero_cost_shots']} zero-cost / {budget['paid_shots']} AI) | "
        f"Duration: {budget['total_duration_sec']}s"
    )
    print(
        f"  • Cost Estimate: Base ¥{budget['base_cny']:.2f} | Cached Saved ¥{budget['cached_savings_cny']:.2f} | "
        f"Remaining ¥{budget['remaining_base_cny']:.2f} | With {reroll_factor:.2f}x Reroll: ¥{budget['with_reroll_cny']:.2f}"
    )
    for shot in budget["shots"]:
        tag = "[CACHED]" if shot["cached"] else f"¥{shot['estimated_cny']:.2f}"
        default_note = " (catalog est)" if shot["is_catalog_default"] else ""
        print(
            f"    - {shot['shot_id']} ({shot['shot_type']}, {shot['duration_sec']}s, tier={shot['budget_tier']}): "
            f"{shot['provider']}/{shot['model']}{default_note} -> {tag}"
        )
    print()
    return 0


def cmd_export_vertical(args: argparse.Namespace) -> int:
    """Exports a project's 16:9 master video into a bright 9:16 (1080x1920) vertical video."""
    from core.vertical_exporter import export_vertical_video

    raw_proj = Path(str(args.project))
    proj_dir = raw_proj.resolve() if (raw_proj.exists() and raw_proj.is_dir()) else resolve_project_dir(args.project)
    if not proj_dir.exists() or not proj_dir.is_dir():
        print(f"[-] Project directory '{args.project}' not found (searched in {PROJECTS_DIR}).")
        return 1

    try:
        result = export_vertical_video(
            proj_dir,
            input_video=getattr(args, "video", None),
            output_mp4=getattr(args, "output", None),
            background_png=getattr(args, "bg_png", None),
            sample_png=getattr(args, "sample_png", None),
            sample_sec=float(getattr(args, "sample_sec", 2.0)),
            badge=getattr(args, "badge", None),
            headline=getattr(args, "headline", None),
            subline=getattr(args, "subline", None),
            cta_title=getattr(args, "cta_title", None),
            cta_body=getattr(args, "cta_body", None),
            vote_lines=getattr(args, "vote_lines", None),
            footer_note=getattr(args, "footer_note", None),
            font_path=getattr(args, "font", None),
            dry_run=bool(getattr(args, "dry_run", False)),
        )
    except Exception as exc:
        print(f"[-] export-vertical failed: {exc}")
        return 1

    if getattr(args, "json", False):
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return 0

    mode_label = "DRY-RUN" if result.dry_run else "EXPORTED"
    metrics = result.canvas_metrics
    print(f"\n=== ContentFlow 9:16 Vertical Exporter [{mode_label}] : {result.project_id} ===")
    print(f"  • Source Video:    {result.spec.input_video}")
    print(f"  • Background PNG:  {result.background_png}")
    print(f"  • Output MP4:      {result.output_mp4}")
    if result.sample_png is not None:
        print(f"  • Sample Frame:    {result.sample_png}")
    print(
        f"  • Canvas Metrics:  {metrics.get('width')}x{metrics.get('height')} | "
        f"brightness={metrics.get('mean_brightness')} | dark_ratio={metrics.get('dark_ratio', 0.0):.2%}"
    )
    print(f"  • Top Copy:        [{result.spec.badge}] {' / '.join(ln for ln in result.spec.headline_lines if ln)}")
    print(f"  • Subline:         {result.spec.subline}")
    print(f"  • CTA Card:        {result.spec.cta_title} -> {result.spec.cta_body}")
    if result.spec.vote_lines:
        print(f"  • Vote Options:    {' | '.join(result.spec.vote_lines)}")
    print(f"  • FFmpeg Command:  {' '.join(result.ffmpeg_command)}")
    if result.sample_command:
        print(f"  • Sample Command:  {' '.join(result.sample_command)}")
    print()
    return 0


_IMAGE_PLACEHOLDER_KEYS = {"", "dummy_zhipu_key", "your_api_key", "your_zhipu_api_key"}


def _read_env_or_dotenv(key: str, dotenv_path: Path) -> str:
    """Reads an environment variable, falling back to `dotenv_path` without mutating `os.environ`."""
    import os

    if key in os.environ:
        return (os.environ.get(key) or "").strip()
    if dotenv_path.exists():
        with open(dotenv_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == key:
                    return v.strip().strip("'\"")
    return ""


def cmd_generate_image(args: argparse.Namespace) -> int:
    """Generates an image via cloud provider (e.g. Zhipu BigModel glm-image/cogview) with zero-PII output."""
    from core.cheap_video_providers import DEFAULT_ZHIPU_BASE_URL, generate_zhipu_image

    provider = str(getattr(args, "provider", "zhipu") or "zhipu").strip().lower()
    if provider not in {"zhipu", "zhipu_image"}:
        print(f"[-] Unsupported image provider '{provider}'. Supported: zhipu")
        return 1

    dry_run = bool(getattr(args, "dry_run", False))
    dotenv_path = CONTENTFLOW_ROOT / ".env"
    api_key = _read_env_or_dotenv("ZHIPU_API_KEY", dotenv_path)
    if not dry_run and (not api_key or api_key in _IMAGE_PLACEHOLDER_KEYS):
        print("[-] ZHIPU_API_KEY is not configured (or is a placeholder). Set ZHIPU_API_KEY or pass --dry-run.")
        return 1

    base_url = (
        getattr(args, "base_url", None) or _read_env_or_dotenv("ZHIPU_BASE_URL", dotenv_path) or DEFAULT_ZHIPU_BASE_URL
    )

    try:
        result = generate_zhipu_image(
            api_key=api_key,
            prompt=str(args.prompt),
            model=str(getattr(args, "model", "glm-image") or "glm-image"),
            size=str(getattr(args, "size", "1472x832") or "1472x832"),
            quality=str(getattr(args, "quality", "hd") or "hd"),
            output_path=getattr(args, "output", None),
            normalize_1080p=bool(getattr(args, "normalize_1080p", False)),
            clean_badge=bool(getattr(args, "clean_badge", False)),
            dry_run=dry_run,
            base_url=str(base_url),
            http_timeout=float(getattr(args, "timeout", 120.0)),
        )
    except Exception as exc:
        msg = str(exc).replace(api_key, "<REDACTED>") if api_key else str(exc)
        print(f"[-] generate-image failed: {msg}")
        return 1

    if getattr(args, "json", False):
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    mode_label = "DRY-RUN" if result.get("dry_run") else "GENERATED"
    print(f"\n=== ContentFlow Image Generator [{mode_label}] : {result['provider']}/{result['model']} ===")
    qual_str = f" (quality={result['quality']})" if result.get("quality") else ""
    print(f"  • Size:          {result['size']}{qual_str}")
    print(f"  • Est. Cost:     ¥{result['estimated_cny']:.2f} CNY")
    if result.get("image_url"):
        print(f"  • Image URL:     {result['image_url']}")
    if result.get("output_path"):
        dims = result.get("output_dimensions")
        dim_str = f" ({dims[0]}x{dims[1]})" if isinstance(dims, list) and len(dims) == 2 else ""
        norm_str = " [normalized 16:9 1080p]" if result.get("normalized_1080p") else ""
        badge_str = f" [badge cleaned: {result.get('badge_clean_method')}]" if result.get("badge_cleaned") else ""
        print(f"  • Output Path:   {result['output_path']}{dim_str}{norm_str}{badge_str}")
    print()
    return 0


def _configure_sync_collections_parser(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    from core.collection_manager import VALID_MODES

    parser.add_argument(
        "--inspect",
        action="store_true",
        help="Read-only live dump of Bilibili Official Seasons, Space Series, eligibility, and coverage (zero PII)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute idempotent sync diff without writing to Bilibili (default when no action flag is passed)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute live collection sync via official Bilibili API and verify online readback",
    )
    parser.add_argument(
        "--mode",
        choices=list(VALID_MODES),
        default="auto",
        help="Target mechanism: auto (prefer official Season if enabled, else Space Series), season, or series",
    )
    parser.add_argument(
        "--manifest",
        default=None,
        help="Path to declarative collections manifest JSON (default: library/collections_manifest.json)",
    )
    parser.add_argument(
        "--projects-dir",
        default=None,
        help="Optional projects root directory for dynamic series_id / series_tier matching",
    )
    parser.add_argument(
        "--ledger",
        default=None,
        help="Optional creative_ledger.json path for project -> BVID resolution",
    )
    parser.add_argument(
        "--analytics",
        default=None,
        help="Optional offline Bilibili analytics snapshot JSON path (used with --offline)",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Compute dry-run diff offline from --analytics snapshot without live HTTP calls",
    )
    parser.add_argument(
        "--no-save-manifest",
        action="store_true",
        help="Do not persist newly created series_id / season_id back into the manifest on --apply",
    )
    parser.add_argument(
        "--repair-drafts",
        action="store_true",
        help="Recreate invisible state=1 Space Series drafts via createAndAddArchives so they publish as state=2",
    )
    parser.add_argument("--json", action="store_true", help="Output zero-PII structured JSON report to stdout")
    parser.add_argument("--save", default=None, help="Optional path to save zero-PII Markdown report")
    return parser


def cmd_sync_collections(args: argparse.Namespace) -> int:
    """Inspects, previews, or idempotently synchronizes Bilibili Seasons / Space Series (K29)."""
    from core.collection_manager import (
        DEFAULT_LEDGER_PATH,
        DEFAULT_MANIFEST_PATH,
        DEFAULT_PROJECTS_DIR,
        BilibiliCollectionManager,
        CollectionManifest,
        render_collection_report_markdown,
    )

    inspect_flag = bool(getattr(args, "inspect", False))
    apply_flag = bool(getattr(args, "apply", False))
    dry_run_flag = bool(getattr(args, "dry_run", False))
    offline_flag = bool(getattr(args, "offline", False))

    selected_actions = sum([inspect_flag, apply_flag, dry_run_flag])
    if selected_actions > 1:
        print("[-] Choose only one of --inspect, --dry-run, or --apply.")
        return 1
    if selected_actions == 0:
        dry_run_flag = True

    if offline_flag and (inspect_flag or apply_flag):
        print("[-] --offline is supported only with --dry-run.")
        return 1

    manifest_path = Path(args.manifest) if getattr(args, "manifest", None) else DEFAULT_MANIFEST_PATH
    projects_dir = Path(args.projects_dir) if getattr(args, "projects_dir", None) else DEFAULT_PROJECTS_DIR
    ledger_path = Path(args.ledger) if getattr(args, "ledger", None) else DEFAULT_LEDGER_PATH

    manifest: Any = None
    if manifest_path.is_file():
        try:
            manifest = CollectionManifest.load(manifest_path)
        except Exception as exc:
            print(f"[-] Failed to load manifest {manifest_path}: {exc}")
            return 1
    elif not inspect_flag:
        print(f"[-] Manifest not found: {manifest_path}")
        return 1

    manager = BilibiliCollectionManager()
    mode = str(getattr(args, "mode", "auto") or "auto")

    try:
        if inspect_flag:
            report = manager.inspect_live(
                manifest=manifest,
                projects_dir=projects_dir,
                ledger_path=ledger_path,
            )
            exit_code = 0
        elif dry_run_flag:
            offline_path: Any = None
            if offline_flag:
                offline_path = (
                    Path(args.analytics)
                    if getattr(args, "analytics", None)
                    else (Path.home() / ".contentflow" / "accounts" / "analytics" / "bilibili_latest.json")
                )
                if not offline_path.is_file():
                    print(f"[-] Offline analytics snapshot not found: {offline_path}")
                    return 1
            report = manager.plan_sync(
                manifest,
                mode=mode,
                projects_dir=projects_dir,
                ledger_path=ledger_path,
                offline_analytics=offline_path,
                repair_drafts=bool(getattr(args, "repair_drafts", False)),
            )
            exit_code = 0
        else:
            report = manager.apply_sync(
                manifest,
                mode=mode,
                projects_dir=projects_dir,
                ledger_path=ledger_path,
                manifest_path=manifest_path,
                save_manifest=not bool(getattr(args, "no_save_manifest", False)),
                repair_drafts=bool(getattr(args, "repair_drafts", False)),
            )
            exit_code = 0 if bool(report.get("all_verified", False)) else 1
    except Exception as exc:
        safe_msg = manager.sanitize(str(exc))
        print(f"[-] sync-collections failed: {type(exc).__name__}: {safe_msg}")
        return 1

    markdown_text = render_collection_report_markdown(report)
    save_path = getattr(args, "save", None)
    if save_path:
        target_md = Path(save_path)
        target_md.parent.mkdir(parents=True, exist_ok=True)
        target_md.write_text(markdown_text, encoding="utf-8")

    if getattr(args, "json", False):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(markdown_text)

    return exit_code


def _configure_daily_ops_parser(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    from core.collection_manager import VALID_MODES
    from core.trial_evaluator import DEFAULT_TRIAL_TIER

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute live writes (save analytics snapshot, sync pins, apply collections). Default is read-only dry-run",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run strictly offline using cached analytics snapshot with zero network calls (incompatible with --apply)",
    )
    parser.add_argument(
        "--tier",
        default=DEFAULT_TRIAL_TIER,
        help=f"Series tier tag for free-trial A/B/C evaluation (default: {DEFAULT_TRIAL_TIER}; 'all' for any tier)",
    )
    parser.add_argument(
        "--mode",
        choices=list(VALID_MODES),
        default="auto",
        help="Collection sync mode: auto (prefer Season if enabled, else Space Series), season, or series",
    )
    parser.add_argument(
        "--skip-analytics", action="store_true", help="Skip step 1 (analytics refresh / cached summary)"
    )
    parser.add_argument("--skip-pins", action="store_true", help="Skip step 2 (pinned comments verification / sync)")
    parser.add_argument("--skip-collections", action="store_true", help="Skip step 3 (collections / Space Series sync)")
    parser.add_argument("--skip-trials", action="store_true", help="Skip step 4 (free-trial A/B/C race evaluation)")
    parser.add_argument("--projects-dir", default=None, help="Optional override path for projects root directory")
    parser.add_argument("--ledger", default=None, help="Optional override path for creative_ledger.json")
    parser.add_argument("--manifest", default=None, help="Optional override path for collections_manifest.json")
    parser.add_argument("--analytics", default=None, help="Optional override path for redacted analytics JSON snapshot")
    parser.add_argument("--json", action="store_true", help="Output structured Zero-PII JSON report to stdout")
    parser.add_argument(
        "--save", default=None, help="Optional file path to save the rendered Zero-PII Markdown dashboard"
    )
    return parser


def cmd_daily_ops(args: Any) -> int:
    """Runs the unified Zero-PII daily post-publish ops pipeline (safe read-only dry-run by default)."""
    from core.daily_ops import (
        DailyOpsOptions,
        render_daily_ops_markdown,
        run_daily_ops,
        scrub_text,
    )
    from core.trial_evaluator import DEFAULT_TRIAL_TIER

    if isinstance(args, (list, tuple)):
        parsed_args = _configure_daily_ops_parser(argparse.ArgumentParser(prog="daily-ops")).parse_args(list(args))
    else:
        parsed_args = args

    options = DailyOpsOptions(
        apply=bool(getattr(parsed_args, "apply", False)),
        offline=bool(getattr(parsed_args, "offline", False)),
        tier=str(getattr(parsed_args, "tier", DEFAULT_TRIAL_TIER) or DEFAULT_TRIAL_TIER).strip(),
        collection_mode=str(getattr(parsed_args, "mode", "auto") or "auto").strip().lower(),
        skip_analytics=bool(getattr(parsed_args, "skip_analytics", False)),
        skip_pins=bool(getattr(parsed_args, "skip_pins", False)),
        skip_collections=bool(getattr(parsed_args, "skip_collections", False)),
        skip_trials=bool(getattr(parsed_args, "skip_trials", False)),
    )

    try:
        options.validate()
    except ValueError as exc:
        print(f"[-] daily-ops invalid arguments: {scrub_text(str(exc))}")
        return 1

    projects_arg = getattr(parsed_args, "projects_dir", None)
    ledger_arg = getattr(parsed_args, "ledger", None)
    manifest_arg = getattr(parsed_args, "manifest", None)
    analytics_arg = getattr(parsed_args, "analytics", None)

    report = run_daily_ops(
        options,
        projects_dir=Path(projects_arg) if projects_arg else None,
        ledger_path=Path(ledger_arg) if ledger_arg else None,
        manifest_path=Path(manifest_arg) if manifest_arg else None,
        analytics_path=Path(analytics_arg) if analytics_arg else None,
    )

    markdown_text = render_daily_ops_markdown(report)
    save_arg = getattr(parsed_args, "save", None)
    if save_arg:
        target_md = Path(save_arg)
        target_md.parent.mkdir(parents=True, exist_ok=True)
        target_md.write_text(markdown_text, encoding="utf-8")

    if bool(getattr(parsed_args, "json", False)):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(markdown_text, end="")

    return 0 if bool(report.get("ok", False)) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ContentFlow: Universal Multi-Modal Content & Video Engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # init-project / init
    p_init = subparsers.add_parser("init-project", aliases=["init"], help="Initialize a new project workspace")
    p_init.add_argument("name", help="Name of the product/topic (e.g. 'DevPulse')")
    p_init.add_argument("--mode", default="hybrid", help="Pipeline mode (default: hybrid)")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing brief")
    p_init.set_defaults(func=cmd_init_project)

    # generate-copy
    p_copy = subparsers.add_parser("generate-copy", help="Generate all copywriting packages")
    p_copy.add_argument("--project", required=True, help="Project ID/name")
    p_copy.add_argument("--theme", default="tech_blue", choices=["tech_blue", "emerald"], help="HTML theme")
    p_copy.set_defaults(func=cmd_generate_copy)

    # generate-video
    p_video = subparsers.add_parser("generate-video", help="Render video using MoneyPrinterTurbo")
    p_video.add_argument("--project", required=True, help="Project ID/name")
    p_video.add_argument("--aspect", default="16:9", choices=["16:9", "9:16", "1:1"], help="Video aspect ratio")
    p_video.add_argument("--voice", default="zh-CN-YunxiNeural", help="TTS Voice Name")
    p_video.add_argument("--bgm", default="random", choices=["random", "none", "custom"], help="Background music mode")
    p_video.add_argument(
        "--font",
        default="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        help="Subtitle font path (open-source commercial compliant)",
    )
    p_video.add_argument(
        "--slow-zoom", action="store_true", help="Use MoviePy software zoom instead of fast ffmpeg conversion"
    )
    p_video.add_argument("--theme", default="tech_blue", help="Fallback theme")
    p_video.set_defaults(func=cmd_generate_video)

    # run-all
    p_all = subparsers.add_parser("run-all", help="Generate both copy and video in one go")
    p_all.add_argument("--project", required=True, help="Project ID/name")
    p_all.add_argument("--aspect", default="16:9", choices=["16:9", "9:16", "1:1"], help="Video aspect ratio")
    p_all.add_argument("--voice", default="zh-CN-YunxiNeural", help="TTS Voice Name")
    p_all.add_argument("--bgm", default="random", choices=["random", "none", "custom"], help="Background music mode")
    p_all.add_argument(
        "--font",
        default="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        help="Subtitle font path (open-source commercial compliant)",
    )
    p_all.add_argument(
        "--slow-zoom", action="store_true", help="Use MoviePy software zoom instead of fast ffmpeg conversion"
    )
    p_all.add_argument("--theme", default="tech_blue", help="HTML theme")
    p_all.set_defaults(func=cmd_run_all)

    # list-assets
    p_assets = subparsers.add_parser("list-assets", help="List reusable assets in central library")
    p_assets.add_argument("--character", default="all", help="Filter by character ID (or 'all')")
    p_assets.add_argument("--emotion", default="all", help="Filter by emotion (or 'all')")
    p_assets.add_argument("--aspect", default="all", help="Filter by aspect ratio ('16:9', '9:16', '1:1', or 'all')")
    p_assets.set_defaults(func=cmd_list_assets)

    # reuse-asset
    p_reuse = subparsers.add_parser("reuse-asset", help="Reuse an asset from central library in a project")
    p_reuse.add_argument("--project", required=True, help="Target project ID/name")
    p_reuse.add_argument("--asset", default=None, help="Asset ID in central library")
    p_reuse.add_argument("--char-id", "--char", dest="char_id", default=None, help="Character ID in central library")
    p_reuse.add_argument("--pose", default=None, help="Pose or emotion tag in central library")
    p_reuse.set_defaults(func=cmd_reuse_asset)

    # format-html
    p_fmt = subparsers.add_parser("format-html", help="Format Markdown/text into inline-CSS WeChat/Whiteboard HTML")
    p_fmt.add_argument("--input", required=True, help="Input Markdown/text file path")
    p_fmt.add_argument("--output", required=True, help="Output HTML file path")
    p_fmt.add_argument("--title", default=None, help="Optional HTML title")
    p_fmt.add_argument("--theme", default="tech_blue", choices=["tech_blue", "emerald"], help="HTML theme")
    p_fmt.set_defaults(func=cmd_format_html)

    # figure-status
    p_fstatus = subparsers.add_parser("figure-status", help="Inspect readiness of 3 figure animation pipelines")
    p_fstatus.set_defaults(func=cmd_figure_status)

    # figure-video
    p_fvideo = subparsers.add_parser("figure-video", help="Generate 3D figure dance video (3d, keyframe, or api)")
    p_fvideo.add_argument(
        "--pipeline", required=True, choices=["3d", "keyframe", "api"], help="Pipeline mode to execute"
    )
    p_fvideo.add_argument("--project", required=True, help="Project name (e.g. 001_demo_project)")
    p_fvideo.add_argument(
        "--character", default="character_reference.jpg", help="Character image filename in project assets"
    )
    p_fvideo.add_argument("--model", default=None, help="PMX model name, keyword (e.g. 'miku', 'luka'), or path")
    p_fvideo.add_argument("--motion", default=None, help="VMD dance motion name or path")
    p_fvideo.add_argument("--frames", type=int, default=60, help="Number of 3D frames to render (default: 60)")
    p_fvideo.add_argument("--audio", default=None, help="Audio/BGM filename in project assets")
    p_fvideo.add_argument(
        "--prompt", default="3D anime figure girl dancing gracefully, studio lighting", help="Prompt description"
    )
    p_fvideo.set_defaults(func=cmd_figure_video)

    # serve
    p_serve = subparsers.add_parser("serve", help="Start ContentFlow Canonical HTTP API & Studio WebUI")
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8090, help="Bind port (default: 8090)")
    p_serve.set_defaults(func=cmd_serve)

    # auth (status / login)
    p_auth = subparsers.add_parser("auth", help="Manage social matrix authentication vault & QR login")
    auth_sub = p_auth.add_subparsers(dest="auth_action", required=True)

    p_auth_status = auth_sub.add_parser("status", help="List login status across all supported platforms")
    p_auth_status.add_argument("--verify", action="store_true", help="Verify active session online via platform API")
    p_auth_status.set_defaults(func=cmd_auth_status)

    p_auth_login = auth_sub.add_parser("login", help="Initiate QR code generation and polling for platform login")
    p_auth_login.add_argument(
        "--platform",
        default="bilibili",
        choices=["bilibili", "douyin", "xiaohongshu", "wechat_mp"],
        help="Target platform (default: bilibili)",
    )
    p_auth_login.add_argument(
        "--timeout", type=int, default=180, help="QR scan polling timeout in seconds (default: 180)"
    )
    p_auth_login.add_argument("--qr-output", default=None, help="Custom path to save QR code PNG")
    p_auth_login.add_argument("--no-poll", action="store_true", help="Generate QR code and exit without polling")
    p_auth_login.set_defaults(func=cmd_auth_login)

    # publish
    p_pub = subparsers.add_parser("publish", help="Stage or publish a project's video & copywriting package")
    p_pub.add_argument("--project", required=True, help="Project ID or name (e.g. 005 or 006)")
    p_pub.add_argument(
        "--platforms",
        "--platform",
        dest="platforms",
        nargs="+",
        default=["bilibili"],
        help="Target platforms (default: bilibili; comma or space separated)",
    )
    p_pub.add_argument(
        "--mode",
        default="draft",
        choices=["draft", "schedule", "direct"],
        help="Advisor safety mode (default: draft)",
    )
    p_pub.add_argument("--schedule-at", default=None, help="Schedule time in HH:MM, +Nh, or ISO format")
    p_pub.add_argument(
        "--execute-upload",
        action="store_true",
        help="Execute real video & cover upload to platform API",
    )
    p_pub.add_argument(
        "--remote-schedule",
        action="store_true",
        help="Upload to Bilibili Creator Center as a scheduled draft (>=4h in future)",
    )
    p_pub.add_argument(
        "--dry-run",
        action="store_true",
        help="Stage locally without making remote upload API calls (overrides --execute-upload and --remote-schedule)",
    )
    p_pub.add_argument(
        "--ai-declaration",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Include native Bilibili AI synthesis declaration (neutral_mark) (default: True; pass --no-ai-declaration to omit)",
    )
    p_pub.add_argument(
        "--neutral-mark",
        default=None,
        help="Optional custom Bilibili neutral_mark declaration text",
    )
    p_pub.set_defaults(func=cmd_publish)

    # analytics
    p_ana = subparsers.add_parser(
        "analytics", help="Fetch Bilibili account views, archive performance, and viral track radar"
    )
    p_ana.add_argument("--radar", action="store_true", help="Include real-time Bilibili partition trending radar")
    p_ana.add_argument("--no-save", action="store_true", help="Do not write snapshot files to library/analytics/")
    p_ana.set_defaults(func=cmd_analytics)

    # sync-pins
    p_pins = subparsers.add_parser(
        "sync-pins",
        help="Verify upper.top pins and post/pin saved comments on newly opened Bilibili videos",
    )
    _configure_sync_pins_parser(p_pins)
    p_pins.set_defaults(func=cmd_sync_pins)

    # quality-check
    p_qc = subparsers.add_parser("quality-check", help="Run 100-point objective VideoQualityGate on a project")
    p_qc.add_argument("--project", required=True, help="Project ID or name (e.g. 007 or 005)")
    p_qc.add_argument("--video", default=None, help="Optional explicit video file path")
    p_qc.add_argument("--cover", default=None, help="Optional explicit cover file path")
    p_qc.add_argument("--threshold", type=float, default=90.0, help="Passing score threshold (default: 90.0)")
    p_qc.add_argument("--online-eval", action="store_true", help="Also run online HuggingFace Aesthetic + Audiobox MOS")
    p_qc.add_argument("--json", action="store_true", help="Output structured JSON report to stdout")
    p_qc.add_argument(
        "--output-json",
        default=None,
        help="Save structured JSON report to explicit file path (default: <project>/output/quality_check.json)",
    )
    p_qc.add_argument(
        "--no-save",
        action="store_true",
        help="Do not auto-save <project>/output/quality_check.json",
    )
    p_qc.set_defaults(func=cmd_quality_check)

    # human-score
    p_hs = subparsers.add_parser("human-score", help="Score visual & audio appeal via online HF Spaces + local IQA")
    p_hs.add_argument("--project", required=True, help="Project ID or name (e.g. 008 or 003)")
    p_hs.add_argument("--video", default=None, help="Optional explicit video file path")
    p_hs.add_argument("--cover", default=None, help="Optional explicit cover file path")
    p_hs.add_argument("--offline", action="store_true", help="Skip remote HF Space HTTP calls and score locally")
    p_hs.add_argument("--json", action="store_true", help="Output structured JSON report to stdout")
    p_hs.set_defaults(func=cmd_human_score)

    # design-cover
    p_dc = subparsers.add_parser(
        "design-cover", help="Render Bilibili 16:9 high-CTR viral cover (1920x1080) & 4:3 safe crop"
    )
    p_dc.add_argument("--project", required=True, help="Project ID or name (e.g. 007 or 005)")
    p_dc.add_argument("--hook-line1", default=None, help="Main hook title line 1 (Gold #FFD700)")
    p_dc.add_argument("--hook-line2", default=None, help="Main hook title line 2 (White #FFFFFF)")
    p_dc.add_argument("--hook-line3", default=None, help="Main hook title line 3 (Cyan #00F0FF)")
    p_dc.add_argument("--badge", default=None, help="Top capsule badge text (e.g. 'AI接管账号实录')")
    p_dc.add_argument("--tags", default=None, help="Comma-separated bottom highlight tags (e.g. '2K重绘,60FPS满帧')")
    p_dc.add_argument("--base-image", default=None, help="Optional explicit base image path")
    p_dc.add_argument("--output", default=None, help="Optional explicit output cover path")
    p_dc.add_argument("--font", default=None, help="Optional path to open-source CJK bold font")
    p_dc.add_argument(
        "--style",
        default="auto",
        choices=["auto", "tech_split", "vivid_scene"],
        help="Cover visual style (default: auto selects vivid_scene for dance/meme projects)",
    )
    p_dc.set_defaults(func=cmd_design_cover)

    # benchmark
    p_bm = subparsers.add_parser("benchmark", help="Benchmark a project's cover & pacing against viral Bilibili peers")
    p_bm.add_argument("--project", default=None, help="Project ID or name (required unless --attribution is set)")
    p_bm.add_argument("--competitor-video", default=None, help="Optional local competitor MP4 path for head-to-head")
    p_bm.add_argument("--competitor-cover", default=None, help="Optional local competitor cover JPG path")
    p_bm.add_argument("--online", action="store_true", help="Fetch live Bilibili partition rankings")
    p_bm.add_argument(
        "--attribution",
        action="store_true",
        help="Analyze post-publish Bilibili telemetry cohort attribution (vivid entertainment vs legacy whiteboard)",
    )
    p_bm.add_argument(
        "--analytics-json",
        default=None,
        help="Optional path to redacted Bilibili analytics JSON snapshot",
    )
    p_bm.add_argument("--no-save", action="store_true", help="Do not write JSON report to library/benchmarks/")
    p_bm.add_argument("--json", action="store_true", help="Output structured JSON report to stdout")
    p_bm.set_defaults(func=cmd_benchmark)

    # breakout-radar
    p_br = subparsers.add_parser(
        "breakout-radar",
        help="Scan Bilibili small-account dark-horse breakouts and evaluate local channel horse-race tracks",
    )
    _configure_breakout_radar_parser(p_br)
    p_br.set_defaults(func=cmd_breakout_radar)

    # evaluate-trials
    p_et = subparsers.add_parser(
        "evaluate-trials",
        help="Evaluate free-trial series pilots against the 72h L1/L2 graduation rubric (Zero-PII)",
    )
    _configure_evaluate_trials_parser(p_et)
    p_et.set_defaults(func=cmd_evaluate_trials)

    # assemble-episode
    p_ae = subparsers.add_parser("assemble-episode", help="Assemble a multi-act 60FPS MP4 from an EpisodeSpec JSON")
    p_ae.add_argument("--spec", required=True, help="Path to EpisodeSpec JSON file")
    p_ae.set_defaults(func=cmd_assemble_episode)

    # fetch-bgm
    p_bgm = subparsers.add_parser("fetch-bgm", help="Search viral BGM tracks or extract 48kHz stereo WAV slices")
    p_bgm.add_argument("--query", default=None, help="WBI search keyword on Bilibili")
    p_bgm.add_argument("--limit", type=int, default=8, help="Max search results (default: 8)")
    p_bgm.add_argument("--bvid", default=None, help="Bilibili BVID to extract audio from")
    p_bgm.add_argument("--source", default=None, help="Local media path to extract audio from")
    p_bgm.add_argument("--start", type=float, default=0.0, help="Start offset in seconds")
    p_bgm.add_argument("--duration", type=float, default=None, help="Duration in seconds")
    p_bgm.add_argument("--output", default=None, help="Output 48kHz stereo WAV path")
    p_bgm.set_defaults(func=cmd_fetch_bgm)

    # audio-router-status
    p_ar = subparsers.add_parser(
        "audio-router-status",
        help="Show sanitized status of external speech & music providers, character profiles, and zero-key fallbacks",
    )
    p_ar.add_argument("--studio-pack", default=None, help="Optional StudioPack JSON path for custom voice profiles")
    p_ar.add_argument("--json", action="store_true", help="Output structured JSON status to stdout")
    p_ar.set_defaults(func=cmd_audio_router_status)

    # synthesize-speech
    p_synth = subparsers.add_parser(
        "synthesize-speech",
        help="Synthesize expressive speech for a studio character via AudioGenerationRouter (K6)",
    )
    p_synth.add_argument("--text", required=True, help="Speech line text to synthesize")
    p_synth.add_argument("--output", required=True, help="Output audio file path (.wav or .mp3)")
    p_synth.add_argument(
        "--character",
        default=None,
        help="Character profile ID or alias (e.g. host_a, host_b, host_c, narrator, or custom StudioPack ID)",
    )
    p_synth.add_argument("--studio-pack", default=None, help="Optional StudioPack JSON path for custom voice profiles")
    p_synth.add_argument(
        "--emotion",
        default=None,
        help="Expressive emotion or livestream mood (e.g. happy, excited, calm, 破防, 吐槽)",
    )
    p_synth.add_argument("--voice", default=None, help="Explicit voice ID or Fish reference ID override")
    p_synth.add_argument("--speed", type=float, default=None, help="Explicit speaking speed multiplier")
    p_synth.add_argument("--pitch", type=int, default=None, help="Explicit MiniMax semitone pitch offset (-12..12)")
    p_synth.add_argument(
        "--provider",
        choices=["minimax_speech", "fish_audio", "deepseek_tts", "local_kokoro"],
        default=None,
        help="Optional explicit speech provider override",
    )
    p_synth.add_argument("--no-fallback", action="store_true", help="Fail instead of falling back on error")
    p_synth.add_argument("--json", action="store_true", help="Output sanitized JSON result to stdout")
    p_synth.set_defaults(func=cmd_synthesize_speech)

    # video-router-status
    p_vr = subparsers.add_parser(
        "video-router-status",
        help="Show sanitized cloud video backend status, tier selection, and verified 2026 CNY pricing",
    )
    p_vr.add_argument("--json", action="store_true", help="Output structured JSON status to stdout")
    p_vr.set_defaults(func=cmd_video_router_status)

    # plan-production
    from core.production_studio import PRODUCTION_MODES

    p_pp = subparsers.add_parser(
        "plan-production",
        help="Scaffold a genre-agnostic SeriesBible/StoryboardPlan or estimate CNY cost & ShotCache hits",
    )
    p_pp.add_argument("--bible", default=None, help="Path to SeriesBible JSON")
    p_pp.add_argument("--storyboard", default=None, help="Path to StoryboardPlan JSON")
    p_pp.add_argument("--init-mode", choices=PRODUCTION_MODES, default=None, help="Scaffold starter template mode")
    p_pp.add_argument("--out-dir", default=None, help="Output directory when using --init-mode")
    p_pp.add_argument("--series-id", default="series_01", help="Series identifier (default: series_01)")
    p_pp.add_argument("--title", default="新连载剧集", help="Series title when scaffolding")
    p_pp.add_argument("--cache-dir", default=None, help="Optional ShotCache directory for single-shot diff")
    p_pp.add_argument("--reroll-factor", type=float, default=1.25, help="Reroll multiplier (default: 1.25)")
    p_pp.add_argument("--json", action="store_true", help="Output structured JSON plan to stdout")
    p_pp.set_defaults(func=cmd_plan_production)

    # export-vertical
    p_ve = subparsers.add_parser(
        "export-vertical",
        help="Render a bright 9:16 (1080x1920) vertical framing canvas and export 60FPS bt709 vertical MP4",
    )
    p_ve.add_argument("--project", required=True, help="Project ID, name, or directory path")
    p_ve.add_argument("--video", default=None, help="Optional explicit 16:9 source MP4 path override")
    p_ve.add_argument("--output", default=None, help="Optional explicit output 9:16 MP4 path")
    p_ve.add_argument("--bg-png", default=None, help="Optional explicit path for rendered 1080x1920 background PNG")
    p_ve.add_argument(
        "--sample-png",
        default=None,
        help="Optional path to extract a composite 9:16 verification frame PNG",
    )
    p_ve.add_argument(
        "--sample-sec",
        type=float,
        default=2.0,
        help="Timestamp in seconds for --sample-png extraction (default: 2.0)",
    )
    p_ve.add_argument("--badge", default=None, help="Override top capsule badge text")
    p_ve.add_argument(
        "--headline",
        default=None,
        help="Override top 2-line hook headline (use '\\n' or '|' to split lines explicitly)",
    )
    p_ve.add_argument("--subline", default=None, help="Override subline hook strip below headline")
    p_ve.add_argument("--cta-title", default=None, help="Override bottom CTA card header title")
    p_ve.add_argument("--cta-body", default=None, help="Override bottom CTA card body text")
    p_ve.add_argument(
        "--vote-lines",
        nargs="+",
        default=None,
        help="Override bottom interactive vote bar lines (space-separated items or pipe-delimited string)",
    )
    p_ve.add_argument("--footer-note", default=None, help="Override subtle bottom footer caption")
    p_ve.add_argument("--font", default=None, help="Optional open-source CJK bold font path")
    p_ve.add_argument(
        "--dry-run",
        action="store_true",
        help="Render background PNG and output exact FFmpeg command + metadata without running FFmpeg",
    )
    p_ve.add_argument("--json", action="store_true", help="Output structured JSON result to stdout")
    p_ve.set_defaults(func=cmd_export_vertical)

    # generate-image
    from core.cheap_video_providers import ZHIPU_IMAGE_MODELS

    p_gi = subparsers.add_parser(
        "generate-image",
        help="Generate an image via Zhipu BigModel (glm-image / cogview-4-250304 / cogview-3-flash)",
    )
    p_gi.add_argument(
        "--provider",
        default="zhipu",
        choices=["zhipu", "zhipu_image"],
        help="Cloud image provider backend (default: zhipu)",
    )
    p_gi.add_argument(
        "--model",
        default="glm-image",
        choices=list(ZHIPU_IMAGE_MODELS),
        help="Image model ID (default: glm-image)",
    )
    p_gi.add_argument("--prompt", required=True, help="Visual text prompt describing the image to generate")
    p_gi.add_argument(
        "--size",
        default="1472x832",
        help="Image dimensions WxH (default: 1472x832; multiples of 32 for glm-image, 16 for cogview)",
    )
    p_gi.add_argument(
        "--quality",
        default="hd",
        choices=["hd", "standard"],
        help="Rendering quality for glm-image / cogview-4-250304 (default: hd)",
    )
    p_gi.add_argument(
        "--output",
        default=None,
        help="Optional local output path (e.g. anchor.png) to download and save the image",
    )
    p_gi.add_argument(
        "--normalize-1080p",
        action="store_true",
        help="Center-crop to exact 16:9 and Lanczos-resize saved image to 1920x1080",
    )
    p_gi.add_argument(
        "--clean-badge",
        action="store_true",
        help="Clean the bottom-right Zhipu 'AI生成' corner badge on the saved image",
    )
    p_gi.add_argument(
        "--base-url",
        default=None,
        help="Optional API base URL override (defaults to ZHIPU_BASE_URL or BigModel paas v4)",
    )
    p_gi.add_argument(
        "--timeout",
        type=float,
        default=120.0,
        help="HTTP timeout in seconds (default: 120.0)",
    )
    p_gi.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate inputs and estimate CNY cost without making HTTP calls",
    )
    p_gi.add_argument("--json", action="store_true", help="Output sanitized JSON metadata to stdout")
    p_gi.set_defaults(func=cmd_generate_image)

    # sync-collections
    p_sc = subparsers.add_parser(
        "sync-collections",
        help="Inspect, dry-run, or idempotently sync Bilibili Official Seasons / Space Series (Zero-PII)",
    )
    _configure_sync_collections_parser(p_sc)
    p_sc.set_defaults(func=cmd_sync_collections)

    # daily-ops
    p_do = subparsers.add_parser(
        "daily-ops",
        help="Run unified Zero-PII daily post-publish ops (analytics, pins, collections, trials; safe dry-run by default)",
    )
    _configure_daily_ops_parser(p_do)
    p_do.set_defaults(func=cmd_daily_ops)

    return parser


def _silence_broken_stdout() -> None:
    """Redirects a broken stdout pipe/socket to os.devnull so shutdown flush stays silent."""
    try:
        fd = sys.stdout.fileno()
        mode = os.fstat(fd).st_mode
        if stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode):
            devnull = os.open(os.devnull, os.O_WRONLY)
            try:
                os.dup2(devnull, fd)
            finally:
                os.close(devnull)
            sys.stdout.flush()
    except (AttributeError, OSError, ValueError):
        pass


def main() -> int:
    try:
        parser = build_parser()
        args = parser.parse_args()
        rc = args.func(args)
        sys.stdout.flush()
        return rc if isinstance(rc, int) and not isinstance(rc, bool) else 0
    except BrokenPipeError:
        _silence_broken_stdout()
        return 0
    except SystemExit:
        try:
            sys.stdout.flush()
        except BrokenPipeError:
            _silence_broken_stdout()
            return 0
        raise


if __name__ == "__main__":
    sys.exit(main())
