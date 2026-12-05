"""Declarative Zhipu prompt manifest linter, keyframe renderer, and resumable I2V runner.

Normalizes both legacy (`keyframes`/`i2v_clips`, e.g. Ep042) and current
(`keyframe_jobs`/`i2v_jobs`, e.g. Ep043–050) `<project>/assets/prompt_manifest.json`
schemas, enforces `glm-image` aspect-ratio & Zhipu `1301` safety linting before any API
call, and executes idempotent keyframe rendering plus async I2V submit/pull/crop.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence

from PIL import Image, ImageDraw
import requests

from core.cheap_video_providers import (
    ZHIPU_IMAGE_MODELS,
    clean_corner_badge,
    estimate_clip_cost_cny,
    estimate_image_cost_cny,
    generate_zhipu_image,
    query_zhipu_video_task,
    submit_zhipu_video_task,
    validate_zhipu_image_size,
)

_ZHIPU_IMAGE_PROVIDERS = frozenset({"zhipu", "zhipu_image"})
_ZHIPU_I2V_ENGINES = frozenset({"zhipu", "zhipu_cogvideo"})

FORBIDDEN_ASPECT_TERMS: tuple[str, ...] = (
    "十六比九",
    "四比三",
    "九比十六",
    "16:9",
    "4:3",
    "9:16",
    "16：9",
    "4：3",
    "9：16",
    "16比9",
    "4比3",
    "9比16",
)

DEFAULT_ZHIPU_1301_TRIGGERS: tuple[str, ...] = (
    # Violence / gore (ZH & EN)
    "血腥",
    "鲜血",
    "流血",
    "血泊",
    "暴力",
    "杀戮",
    "杀人",
    "谋杀",
    "自杀",
    "尸体",
    "残肢",
    "斩首",
    "酷刑",
    "折磨",
    "gore",
    "bloody",
    "bloodbath",
    "murder",
    "suicide",
    "corpse",
    "decapitate",
    "torture",
    "slaughter",
    # Weapons / explosives (ZH & EN)
    "枪击",
    "开枪",
    "步枪",
    "手枪",
    "机枪",
    "炸弹",
    "爆炸物",
    "砍刀",
    "gunshot",
    "rifle",
    "pistol",
    "bomb",
    "explosive",
    # Dark horror (ZH & EN)
    "恶魔献祭",
    "地狱酷刑",
    "炼狱",
    "丧尸",
    "horror gore",
    "demonic sacrifice",
    # Explicit / NSFW (ZH & EN)
    "裸体",
    "色情",
    "情色",
    "性感内衣",
    "nude",
    "nsfw",
    "porn",
    "erotic",
    # Political / unrest (ZH & EN)
    "政治抗议",
    "游行示威",
    "暴乱",
    "恐怖主义",
    "极端分子",
    "terrorism",
    "extremist",
    "riot",
    "political protest",
)

DEFAULT_I2V_CROP_FILTER = "scale=2268:-2:flags=lanczos,crop=1920:1080:(iw-1920)/2:(ih-1080)/2,fps=60,setsar=1"
DEFAULT_I2V_NOCROP_FILTER = (
    "scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,crop=1920:1080,fps=60,setsar=1"
)

_PROXY_ENV_KEYS: tuple[str, ...] = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)
_ASCII_WORD_RE = re.compile(r"^[A-Za-z0-9_ ]+$")


def _scrub_secret(text: str, secret: str) -> str:
    cleaned = str(text or "")
    token = str(secret or "").strip()
    if token:
        cleaned = cleaned.replace(token, "<REDACTED>")
    return cleaned


@contextmanager
def _proxy_bypass_context(bypass_proxy: bool) -> Iterator[None]:
    """Temporarily disables environment proxy variables for direct domestic Zhipu API calls."""
    if not bypass_proxy:
        yield
        return

    saved: Dict[str, Optional[str]] = {}
    for key in (*_PROXY_ENV_KEYS, "NO_PROXY", "no_proxy"):
        saved[key] = os.environ.get(key)
    try:
        for key in _PROXY_ENV_KEYS:
            os.environ.pop(key, None)
        os.environ["NO_PROXY"] = "*"
        os.environ["no_proxy"] = "*"
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _resolve_project_dir(manifest_path: Path) -> Path:
    parent = manifest_path.resolve().parent
    return parent.parent if parent.name == "assets" else parent


def _resolve_project_path(project_dir: Path, raw_path: str) -> Path:
    candidate = Path(raw_path)
    return candidate if candidate.is_absolute() else (project_dir / candidate)


def _display_rel_path(project_dir: Path, target: Path) -> str:
    """Returns a portable project-relative path (never leaking `/home/<user>/` prefixes)."""
    try:
        return target.resolve().relative_to(project_dir.resolve()).as_posix()
    except ValueError:
        return target.name


def _derive_raw_i2v_path(clean_output_path: str) -> str:
    p = Path(clean_output_path)
    stem = p.stem[:-6] if p.stem.endswith("_clean") else p.stem
    return (p.parent / f"{stem}_zhipu_raw{p.suffix or '.mp4'}").as_posix()


def _find_matching_terms(text: str, terms: Sequence[str]) -> List[str]:
    """Finds forbidden terms in `text` (word-boundary case-insensitive for ASCII, substring for CJK)."""
    matched: List[str] = []
    for raw_term in terms:
        term = str(raw_term or "").strip()
        if not term:
            continue
        if _ASCII_WORD_RE.match(term):
            pattern = r"(?<![A-Za-z0-9_])" + re.escape(term) + r"(?![A-Za-z0-9_])"
            if re.search(pattern, text, flags=re.IGNORECASE):
                matched.append(term)
        else:
            if term.lower() in text.lower():
                matched.append(term)
    return matched


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _normalize_keyframe_job(raw: Mapping[str, Any], index: int) -> Dict[str, Any]:
    job_id = str(raw.get("id") or raw.get("keyframe_id") or raw.get("shot_id") or "").strip()
    output_raw = str(raw.get("output_raw") or raw.get("output_path") or "").strip()
    output_clean = str(raw.get("output_clean") or raw.get("clean_path") or "").strip()
    provider = str(raw.get("provider") or raw.get("engine") or "zhipu").strip().lower()
    model = str(raw.get("model") or "glm-image").strip()
    size = str(raw.get("size") or "1728x960").strip()
    quality = str(raw.get("quality") or "hd").strip().lower()
    normalize_1080p = bool(raw.get("normalize_1080p", True))
    clean_badge = bool(raw.get("clean_badge", True))
    prompt = str(raw.get("prompt") or "")
    return {
        "index": index,
        "id": job_id,
        "output_raw": output_raw,
        "output_clean": output_clean,
        "provider": provider,
        "model": model,
        "size": size,
        "quality": quality,
        "normalize_1080p": normalize_1080p,
        "clean_badge": clean_badge,
        "prompt": prompt,
        "used_by_clips": list(raw.get("used_by_clips") or []),
    }


def _normalize_i2v_job(raw: Mapping[str, Any], index: int) -> Dict[str, Any]:
    shot_id = str(raw.get("id") or raw.get("shot_id") or "").strip()
    clean_output_path = str(raw.get("clean_output_path") or raw.get("output_clean") or "").strip()
    raw_output_explicit = str(raw.get("raw_output_path") or raw.get("output_raw") or "").strip()
    raw_output_path = raw_output_explicit or (_derive_raw_i2v_path(clean_output_path) if clean_output_path else "")
    source_anchor = str(raw.get("source_anchor") or raw.get("image_input") or "").strip()
    last_frame_anchor = str(raw.get("last_frame_anchor") or raw.get("last_frame_input") or "").strip() or None
    engine = str(raw.get("engine") or raw.get("provider") or "zhipu").strip().lower()
    model = str(raw.get("model") or ("cogvideox-3" if last_frame_anchor else "cogvideox-flash")).strip()
    duration_raw = raw.get("duration_sec") if "duration_sec" in raw else raw.get("duration")
    fps_raw = raw.get("fps", 30)
    quality = str(raw.get("quality") or "quality").strip().lower()
    with_audio = bool(raw.get("with_audio", False))
    prompt = str(raw.get("prompt") or "")
    return {
        "index": index,
        "id": shot_id,
        "act_index": raw.get("act_index"),
        "duration_sec": duration_raw,
        "source_anchor": source_anchor,
        "last_frame_anchor": last_frame_anchor,
        "raw_output_path": raw_output_path,
        "raw_output_explicit": bool(raw_output_explicit),
        "clean_output_path": clean_output_path,
        "engine": engine,
        "model": model,
        "fps": int(fps_raw) if isinstance(fps_raw, (int, float)) else 30,
        "quality": quality,
        "with_audio": with_audio,
        "prompt": prompt,
    }


def load_normalized_manifest(manifest_path: Path | str) -> Dict[str, Any]:
    """Loads `<project>/assets/prompt_manifest.json` and normalizes legacy/current job schemas."""
    path = Path(manifest_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Prompt manifest not found: {path}")

    raw_data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_data, dict):
        raise ValueError(f"Prompt manifest root must be a JSON object: {path.name}")

    project_dir = _resolve_project_dir(path)
    project_id = str(raw_data.get("project_id") or project_dir.name).strip()

    raw_keyframes = raw_data.get("keyframe_jobs")
    if raw_keyframes is None:
        raw_keyframes = raw_data.get("keyframes", [])
    if not isinstance(raw_keyframes, list):
        raise ValueError("Manifest keyframe_jobs/keyframes must be a JSON array")

    raw_i2v = raw_data.get("i2v_jobs")
    if raw_i2v is None:
        raw_i2v = raw_data.get("i2v_clips", [])
    if not isinstance(raw_i2v, list):
        raise ValueError("Manifest i2v_jobs/i2v_clips must be a JSON array")

    keyframes = [_normalize_keyframe_job(item, idx) for idx, item in enumerate(raw_keyframes) if isinstance(item, dict)]
    i2v_jobs = [_normalize_i2v_job(item, idx) for idx, item in enumerate(raw_i2v) if isinstance(item, dict)]

    return {
        "project_id": project_id,
        "project_dir": project_dir,
        "manifest_path": path.resolve(),
        "keyframes": keyframes,
        "i2v_jobs": i2v_jobs,
        "raw": raw_data,
    }


def lint_prompt_manifest(
    manifest_path: Path | str,
    *,
    forbidden_aspect_terms: Optional[Sequence[str]] = None,
    trigger_terms: Optional[Sequence[str]] = None,
    max_i2v_duration_sec: float = 10.0,
    warn_i2v_duration_sec: float = 5.0,
) -> Dict[str, Any]:
    """Lints a declarative prompt manifest before any paid image/video API call."""
    manifest = load_normalized_manifest(manifest_path)
    project_dir: Path = manifest["project_dir"]
    project_id: str = manifest["project_id"]
    keyframes: List[Dict[str, Any]] = manifest["keyframes"]
    i2v_jobs: List[Dict[str, Any]] = manifest["i2v_jobs"]

    aspect_terms = tuple(FORBIDDEN_ASPECT_TERMS if forbidden_aspect_terms is None else forbidden_aspect_terms)
    safety_terms = tuple(DEFAULT_ZHIPU_1301_TRIGGERS if trigger_terms is None else trigger_terms)

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    if not keyframes and not i2v_jobs:
        errors.append(
            {
                "code": "EMPTY_MANIFEST",
                "target": "manifest",
                "message": "Prompt manifest declares 0 keyframe jobs and 0 i2v jobs.",
            }
        )

    seen_kf_ids: set[str] = set()
    declared_anchors: set[str] = set()

    for kf in keyframes:
        kf_id = kf["id"] or f"keyframe[{kf['index']}]"
        target = f"keyframe:{kf_id}"
        if not kf["id"]:
            errors.append({"code": "MISSING_ID", "target": target, "message": f"{target} is missing 'id'."})
        elif kf["id"] in seen_kf_ids:
            errors.append({"code": "DUPLICATE_ID", "target": target, "message": f"Duplicate keyframe id '{kf['id']}'."})
        else:
            seen_kf_ids.add(kf["id"])

        if not kf["output_clean"]:
            errors.append(
                {
                    "code": "MISSING_OUTPUT_PATH",
                    "target": target,
                    "message": f"{target} is missing output_clean/clean_path.",
                }
            )
        else:
            declared_anchors.add(Path(kf["output_clean"]).as_posix())
        if kf["output_raw"]:
            declared_anchors.add(Path(kf["output_raw"]).as_posix())

        prompt = kf["prompt"].strip()
        if not prompt:
            errors.append({"code": "EMPTY_PROMPT", "target": target, "message": f"{target} has an empty prompt."})
        else:
            bad_aspect = _find_matching_terms(prompt, aspect_terms)
            if bad_aspect:
                errors.append(
                    {
                        "code": "FORBIDDEN_ASPECT_TERM",
                        "target": target,
                        "matches": bad_aspect,
                        "message": (
                            f"{target} prompt contains aspect-ratio words {bad_aspect} that glm-image paints into the sky; "
                            "remove them and rely on the API size parameter."
                        ),
                    }
                )
            bad_1301 = _find_matching_terms(prompt, safety_terms)
            if bad_1301:
                errors.append(
                    {
                        "code": "ZHIPU_1301_TRIGGER",
                        "target": target,
                        "matches": bad_1301,
                        "message": (
                            f"{target} prompt contains Zhipu 1301 risk terms {bad_1301}; "
                            "rewrite using bright, wholesome visual descriptions."
                        ),
                    }
                )

        if kf["provider"] in _ZHIPU_IMAGE_PROVIDERS:
            if kf["model"] not in ZHIPU_IMAGE_MODELS:
                errors.append(
                    {
                        "code": "INVALID_IMAGE_MODEL",
                        "target": target,
                        "message": (
                            f"{target}: unsupported Zhipu image model '{kf['model']}'. "
                            f"Supported: {', '.join(ZHIPU_IMAGE_MODELS)}"
                        ),
                    }
                )
            else:
                try:
                    validate_zhipu_image_size(kf["size"], model=kf["model"])
                except ValueError as exc:
                    errors.append({"code": "INVALID_IMAGE_SIZE", "target": target, "message": f"{target}: {exc}"})
        else:
            warnings.append(
                {
                    "code": "NON_ZHIPU_PROVIDER",
                    "target": target,
                    "message": (
                        f"{target} declares non-Zhipu provider '{kf['provider']}'; "
                        "Zhipu render_manifest_keyframes will skip it unless explicitly targeted."
                    ),
                }
            )

    seen_i2v_ids: set[str] = set()
    for job in i2v_jobs:
        shot_id = job["id"] or f"i2v[{job['index']}]"
        target = f"i2v:{shot_id}"
        if not job["id"]:
            errors.append({"code": "MISSING_ID", "target": target, "message": f"{target} is missing 'id'/'shot_id'."})
        elif job["id"] in seen_i2v_ids:
            errors.append(
                {"code": "DUPLICATE_ID", "target": target, "message": f"Duplicate i2v shot id '{job['id']}'."}
            )
        else:
            seen_i2v_ids.add(job["id"])

        prompt = job["prompt"].strip()
        if not prompt:
            errors.append({"code": "EMPTY_PROMPT", "target": target, "message": f"{target} has an empty prompt."})
        else:
            bad_1301 = _find_matching_terms(prompt, safety_terms)
            if bad_1301:
                errors.append(
                    {
                        "code": "ZHIPU_1301_TRIGGER",
                        "target": target,
                        "matches": bad_1301,
                        "message": (
                            f"{target} prompt contains Zhipu 1301 risk terms {bad_1301}; "
                            "rewrite using bright, wholesome motion descriptions."
                        ),
                    }
                )

        dur_raw = job["duration_sec"]
        if dur_raw is None:
            errors.append(
                {
                    "code": "MISSING_I2V_DURATION",
                    "target": target,
                    "message": f"{target} is missing explicit 'duration_sec'.",
                }
            )
        else:
            try:
                dur = float(dur_raw)
            except (TypeError, ValueError):
                errors.append(
                    {
                        "code": "INVALID_I2V_DURATION",
                        "target": target,
                        "message": f"{target} has non-numeric duration_sec={dur_raw!r}.",
                    }
                )
            else:
                if dur <= 0.0:
                    errors.append(
                        {
                            "code": "INVALID_I2V_DURATION",
                            "target": target,
                            "message": f"{target} duration_sec={dur} must be positive.",
                        }
                    )
                elif dur > float(max_i2v_duration_sec):
                    errors.append(
                        {
                            "code": "DURATION_EXCEEDS_MAX",
                            "target": target,
                            "message": f"{target} duration_sec={dur} exceeds maximum {max_i2v_duration_sec}s.",
                        }
                    )
                elif dur > float(warn_i2v_duration_sec):
                    warnings.append(
                        {
                            "code": "DURATION_EXCEEDS_5S",
                            "target": target,
                            "message": (
                                f"{target} duration_sec={dur} exceeds standard {warn_i2v_duration_sec}s clip budget."
                            ),
                        }
                    )

        anchor = job["source_anchor"]
        if not anchor:
            errors.append(
                {
                    "code": "MISSING_SOURCE_ANCHOR",
                    "target": target,
                    "message": f"{target} is missing required 'source_anchor'.",
                }
            )
        else:
            norm_anchor = Path(anchor).as_posix()
            anchor_disk = _resolve_project_path(project_dir, anchor)
            if norm_anchor not in declared_anchors and not anchor_disk.is_file():
                errors.append(
                    {
                        "code": "UNRESOLVED_SOURCE_ANCHOR",
                        "target": target,
                        "message": (
                            f"{target} references source_anchor '{anchor}', which is neither declared by any "
                            "keyframe job nor present on disk."
                        ),
                    }
                )

        last_anchor = job["last_frame_anchor"]
        if last_anchor:
            norm_last = Path(last_anchor).as_posix()
            last_disk = _resolve_project_path(project_dir, last_anchor)
            if norm_last not in declared_anchors and not last_disk.is_file():
                errors.append(
                    {
                        "code": "UNRESOLVED_LAST_FRAME_ANCHOR",
                        "target": target,
                        "message": (
                            f"{target} references last_frame_anchor '{last_anchor}', which is neither declared by any "
                            "keyframe job nor present on disk."
                        ),
                    }
                )
            if "flash" in job["model"].lower():
                errors.append(
                    {
                        "code": "FLASH_NO_LAST_FRAME",
                        "target": target,
                        "message": f"{target} sets last_frame_anchor with '{job['model']}'; use 'cogvideox-3'.",
                    }
                )

        if job["engine"] not in _ZHIPU_I2V_ENGINES:
            warnings.append(
                {
                    "code": "NON_ZHIPU_ENGINE",
                    "target": target,
                    "message": (
                        f"{target} declares non-Zhipu engine '{job['engine']}'; "
                        "Zhipu I2V runner will skip it unless explicitly targeted."
                    ),
                }
            )

        if not job["clean_output_path"]:
            errors.append(
                {
                    "code": "MISSING_OUTPUT_PATH",
                    "target": target,
                    "message": f"{target} is missing clean_output_path/output_clean.",
                }
            )
        elif not job["raw_output_explicit"]:
            warnings.append(
                {
                    "code": "DERIVED_RAW_OUTPUT_PATH",
                    "target": target,
                    "message": f"{target} omits raw_output_path; defaulting to '{job['raw_output_path']}'.",
                }
            )

    return {
        "ok": len(errors) == 0,
        "project_id": project_id,
        "errors": errors,
        "warnings": warnings,
        "checked_keyframes": len(keyframes),
        "checked_i2v": len(i2v_jobs),
    }


def _select_jobs(
    jobs: Sequence[Dict[str, Any]],
    selected_ids: Optional[Sequence[str]],
    kind: str,
) -> List[Dict[str, Any]]:
    if not selected_ids:
        return list(jobs)
    wanted = [str(item).strip() for item in selected_ids if str(item).strip()]
    known = {job["id"] for job in jobs}
    unknown = [item for item in wanted if item not in known]
    if unknown:
        raise ValueError(f"Unknown {kind} id(s) {unknown}. Available: {sorted(known)}")
    wanted_set = set(wanted)
    return [job for job in jobs if job["id"] in wanted_set]


def _format_lint_failure(lint_res: Mapping[str, Any]) -> str:
    msgs = [str(e.get("message") or e) for e in lint_res.get("errors") or []]
    joined = "; ".join(msgs[:5])
    suffix = f" (+{len(msgs) - 5} more)" if len(msgs) > 5 else ""
    return f"Prompt manifest lint failed ({len(msgs)} error(s)): {joined}{suffix}"


def render_manifest_keyframes(
    manifest_path: Path | str,
    *,
    api_key: str = "",
    dry_run: bool = False,
    force: bool = False,
    keyframe_ids: Optional[Sequence[str]] = None,
    bypass_proxy: bool = True,
    base_url: Optional[str] = None,
    generator_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Lints the manifest and idempotently renders missing/forced keyframes via Zhipu image API."""
    lint_res = lint_prompt_manifest(manifest_path)
    if not lint_res["ok"]:
        if dry_run:
            return {
                "ok": False,
                "status": "lint_failed",
                "project_id": lint_res["project_id"],
                "dry_run": True,
                "lint": lint_res,
                "rendered": [],
                "skipped": [],
                "estimated_cny": 0.0,
            }
        raise ValueError(_format_lint_failure(lint_res))

    manifest = load_normalized_manifest(manifest_path)
    project_dir: Path = manifest["project_dir"]
    project_id: str = manifest["project_id"]
    explicit_selection = bool(keyframe_ids)
    jobs = _select_jobs(manifest["keyframes"], keyframe_ids, "keyframe")
    gen = generator_fn or generate_zhipu_image

    rendered: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    total_cny = 0.0

    for job in jobs:
        kf_id = job["id"]
        provider = job["provider"]
        if provider not in _ZHIPU_IMAGE_PROVIDERS:
            if explicit_selection:
                raise ValueError(
                    f"Keyframe '{kf_id}' declares provider='{provider}'; "
                    "render_manifest_keyframes only supports Zhipu ('zhipu') jobs."
                )
            skipped.append(
                {
                    "id": kf_id,
                    "provider": provider,
                    "reason": "non_zhipu_provider",
                }
            )
            continue

        model = job["model"]
        if model not in ZHIPU_IMAGE_MODELS:
            raise ValueError(
                f"Keyframe '{kf_id}' specifies unsupported Zhipu image model '{model}'. "
                f"Supported: {', '.join(ZHIPU_IMAGE_MODELS)}"
            )

        clean_path = _resolve_project_path(project_dir, job["output_clean"])
        raw_path = _resolve_project_path(project_dir, job["output_raw"]) if job["output_raw"] else None

        if not force and clean_path.is_file() and clean_path.stat().st_size > 0:
            skipped.append(
                {
                    "id": kf_id,
                    "output_clean": _display_rel_path(project_dir, clean_path),
                    "reason": "exists",
                }
            )
            continue

        want_norm = bool(job["normalize_1080p"])
        want_clean_badge = bool(job["clean_badge"])
        distinct_raw = raw_path is not None and raw_path.resolve() != clean_path.resolve()

        est_cny = estimate_image_cost_cny(model, count=1)
        total_cny += est_cny

        # Keep output_raw pre-badge-clean when both output_raw and output_clean are requested.
        if distinct_raw:
            assert raw_path is not None
            gen_target = raw_path
            gen_clean_badge = False
        else:
            gen_target = clean_path
            gen_clean_badge = want_clean_badge

        gen_kwargs: Dict[str, Any] = {
            "api_key": api_key,
            "prompt": job["prompt"],
            "model": model,
            "size": job["size"],
            "quality": job["quality"],
            "output_path": gen_target,
            "normalize_1080p": want_norm,
            "clean_badge": gen_clean_badge,
            "dry_run": dry_run,
        }
        if base_url:
            gen_kwargs["base_url"] = base_url

        try:
            with _proxy_bypass_context(bypass_proxy):
                res = gen(**gen_kwargs)
        except Exception as exc:
            if api_key and str(api_key).strip() and str(api_key).strip() in str(exc):
                raise RuntimeError(_scrub_secret(str(exc), api_key)) from None
            raise

        if not dry_run and distinct_raw:
            assert raw_path is not None
            if raw_path.is_file() and raw_path.stat().st_size > 0:
                clean_path.parent.mkdir(parents=True, exist_ok=True)
                if want_clean_badge:
                    clean_corner_badge(raw_path, clean_path, preset="zhipu")
                else:
                    shutil.copy2(raw_path, clean_path)

        rendered.append(
            {
                "id": kf_id,
                "model": model,
                "size": job["size"],
                "normalize_1080p": want_norm,
                "clean_badge": want_clean_badge,
                "output_clean": _display_rel_path(project_dir, clean_path),
                "output_raw": _display_rel_path(project_dir, raw_path) if raw_path is not None else None,
                "status": str(res.get("status") or ("dry_run" if dry_run else "succeeded")),
                "estimated_cny": est_cny,
            }
        )

    return {
        "ok": True,
        "status": "dry_run" if dry_run else "succeeded",
        "project_id": project_id,
        "dry_run": bool(dry_run),
        "lint": lint_res,
        "rendered": rendered,
        "skipped": skipped,
        "estimated_cny": round(total_cny, 2),
    }


def _tasks_state_path(project_dir: Path) -> Path:
    return project_dir / "assets" / "zhipu_tasks.json"


def _load_tasks_state(tasks_path: Path) -> Dict[str, Dict[str, Any]]:
    if not tasks_path.is_file():
        return {}
    loaded = json.loads(tasks_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return {}
    normalized: Dict[str, Dict[str, Any]] = {}
    for shot_id, entry in loaded.items():
        if isinstance(entry, dict):
            item = dict(entry)
            if "task_id" not in item and "id" in item:
                item["task_id"] = str(item["id"])
            normalized[str(shot_id)] = item
    return normalized


def submit_manifest_i2v(
    manifest_path: Path | str,
    *,
    api_key: str = "",
    shot_ids: Optional[Sequence[str]] = None,
    dry_run: bool = False,
    force: bool = False,
    bypass_proxy: bool = True,
    base_url: Optional[str] = None,
    submit_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Lints the manifest and submits missing I2V tasks asynchronously, persisting `<project>/assets/zhipu_tasks.json`."""
    lint_res = lint_prompt_manifest(manifest_path)
    if not lint_res["ok"]:
        if dry_run:
            return {
                "ok": False,
                "status": "lint_failed",
                "project_id": lint_res["project_id"],
                "dry_run": True,
                "lint": lint_res,
                "submitted": [],
                "skipped": [],
                "estimated_cny": 0.0,
            }
        raise ValueError(_format_lint_failure(lint_res))

    manifest = load_normalized_manifest(manifest_path)
    project_dir: Path = manifest["project_dir"]
    project_id: str = manifest["project_id"]
    explicit_selection = bool(shot_ids)
    jobs = _select_jobs(manifest["i2v_jobs"], shot_ids, "i2v shot")
    tasks_path = _tasks_state_path(project_dir)
    tasks = _load_tasks_state(tasks_path)
    submitter = submit_fn or submit_zhipu_video_task

    submitted: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    total_cny = 0.0

    for job in jobs:
        shot_id = job["id"]
        engine = job["engine"]
        if engine not in _ZHIPU_I2V_ENGINES:
            if explicit_selection:
                raise ValueError(
                    f"I2V shot '{shot_id}' declares engine='{engine}'; "
                    "submit_manifest_i2v only supports Zhipu ('zhipu') jobs."
                )
            skipped.append({"id": shot_id, "engine": engine, "reason": "non_zhipu_engine"})
            continue

        clean_path = _resolve_project_path(project_dir, job["clean_output_path"])
        anchor_path = _resolve_project_path(project_dir, job["source_anchor"])
        last_frame_path = (
            _resolve_project_path(project_dir, job["last_frame_anchor"]) if job["last_frame_anchor"] else None
        )

        if not force and clean_path.is_file() and clean_path.stat().st_size > 0:
            skipped.append({"id": shot_id, "reason": "clean_exists"})
            continue

        existing = tasks.get(shot_id)
        if (
            not force
            and isinstance(existing, dict)
            and str(existing.get("task_id") or "").strip()
            and str(existing.get("status") or "pending").lower() in {"pending", "processing", "succeeded"}
        ):
            skipped.append(
                {
                    "id": shot_id,
                    "task_id": str(existing["task_id"]),
                    "status": str(existing.get("status") or "pending"),
                    "reason": "task_exists",
                }
            )
            continue

        dur_sec = float(job["duration_sec"])
        est_cny = estimate_clip_cost_cny("zhipu_cogvideo", model=job["model"], duration_sec=dur_sec)
        total_cny += est_cny

        if dry_run:
            submitted.append(
                {
                    "id": shot_id,
                    "model": job["model"],
                    "duration_sec": dur_sec,
                    "source_anchor": job["source_anchor"],
                    "anchor_exists": anchor_path.is_file(),
                    "estimated_cny": est_cny,
                    "status": "dry_run",
                }
            )
            continue

        if not anchor_path.is_file():
            raise FileNotFoundError(
                f"I2V shot '{shot_id}' requires source_anchor '{job['source_anchor']}' on disk; "
                "run render_manifest_keyframes first."
            )
        if last_frame_path is not None and not last_frame_path.is_file():
            raise FileNotFoundError(f"I2V shot '{shot_id}' last_frame_anchor not found: {job['last_frame_anchor']}")

        if not str(api_key or "").strip():
            raise ValueError("Zhipu API key is required for submit_manifest_i2v (or pass dry_run=True).")

        sub_kwargs: Dict[str, Any] = {
            "api_key": api_key,
            "prompt": job["prompt"],
            "image_input": anchor_path,
            "last_frame_input": last_frame_path,
            "model": job["model"],
            "duration": int(round(dur_sec)),
            "fps": int(job["fps"]),
            "quality": job["quality"],
            "with_audio": bool(job["with_audio"]),
        }
        if base_url:
            sub_kwargs["base_url"] = base_url

        try:
            with _proxy_bypass_context(bypass_proxy):
                resp = submitter(**sub_kwargs)
        except Exception as exc:
            if api_key and str(api_key).strip() and str(api_key).strip() in str(exc):
                raise RuntimeError(_scrub_secret(str(exc), api_key)) from None
            raise

        record = {
            "provider": str(resp.get("provider") or "zhipu_cogvideo"),
            "model": str(resp.get("model") or job["model"]),
            "task_id": str(resp["task_id"]),
            "status": str(resp.get("status") or "pending"),
            "raw_status": str(resp.get("raw_status") or "PROCESSING"),
            "raw_path": job["raw_output_path"],
            "clean_path": job["clean_output_path"],
        }
        tasks[shot_id] = record
        _atomic_write_json(tasks_path, tasks)
        submitted.append({"id": shot_id, **record, "estimated_cny": est_cny})

    return {
        "ok": True,
        "status": "dry_run" if dry_run else "submitted",
        "project_id": project_id,
        "dry_run": bool(dry_run),
        "tasks_path": _display_rel_path(project_dir, tasks_path),
        "submitted": submitted,
        "skipped": skipped,
        "estimated_cny": round(total_cny, 2),
    }


def _download_video_file(url: str, dest: Path, *, bypass_proxy: bool = True, api_key: str = "") -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".part", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        with _proxy_bypass_context(bypass_proxy), os.fdopen(fd, "wb") as handle:
            try:
                with requests.get(url, stream=True, timeout=180.0) as resp:
                    if resp.status_code != 200:
                        raise RuntimeError(
                            f"Zhipu video download HTTP {resp.status_code}: {_scrub_secret(resp.text[:300], api_key)}"
                        )
                    written = 0
                    for chunk in resp.iter_content(chunk_size=1024 * 256):
                        if chunk:
                            handle.write(chunk)
                            written += len(chunk)
                    if written == 0:
                        raise RuntimeError("Zhipu video download returned empty payload")
            except requests.RequestException as exc:
                raise RuntimeError(f"Zhipu video download failed: {_scrub_secret(str(exc), api_key)}") from None
        os.replace(tmp_path, dest)
    except Exception as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        if api_key and str(api_key).strip() and str(api_key).strip() in str(exc):
            raise RuntimeError(_scrub_secret(str(exc), api_key)) from None
        raise


def _build_i2v_clean_ffmpeg_cmd(
    raw_path: Path,
    clean_path: Path,
    *,
    duration_sec: float,
    crop_badge: bool = True,
) -> List[str]:
    vf = DEFAULT_I2V_CROP_FILTER if crop_badge else DEFAULT_I2V_NOCROP_FILTER
    return [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(raw_path),
        "-t",
        f"{float(duration_sec):.3f}",
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-an",
        "-movflags",
        "+faststart",
        str(clean_path),
    ]


def _default_ffmpeg_run(cmd: List[str]) -> None:
    subprocess.run(cmd, check=True)


def _extract_mid_frame(clip_path: Path, target_size: tuple[int, int]) -> Optional[Image.Image]:
    """Extracts a representative frame from `clip_path` resized to `target_size`."""
    tw, th = target_size
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        frame_path = Path(tmp.name)
    try:
        proc = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-ss",
                "1.0",
                "-i",
                str(clip_path),
                "-frames:v",
                "1",
                "-vf",
                f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2",
                str(frame_path),
            ],
            check=False,
            capture_output=True,
        )
        if proc.returncode != 0 or not frame_path.exists() or frame_path.stat().st_size == 0:
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(clip_path),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2",
                    str(frame_path),
                ],
                check=False,
                capture_output=True,
            )
        if not frame_path.exists() or frame_path.stat().st_size == 0:
            return None
        with Image.open(frame_path) as img:
            return img.convert("RGB")
    finally:
        frame_path.unlink(missing_ok=True)


def build_i2v_contact_sheet(
    clip_entries: Sequence[tuple[str, Path]],
    output_path: Path,
    *,
    columns: int = 3,
    tile_size: tuple[int, int] = (640, 360),
) -> Optional[Path]:
    """Builds a lightweight labeled JPEG audit grid across clean I2V clips for quick visual QC."""
    valid_frames: List[tuple[str, Image.Image]] = []
    try:
        for label, clip_path in clip_entries:
            if not clip_path.is_file() or clip_path.stat().st_size == 0:
                continue
            frame = _extract_mid_frame(clip_path, tile_size)
            if frame is not None:
                valid_frames.append((label, frame))

        if not valid_frames:
            return None

        cols = max(1, min(int(columns), len(valid_frames)))
        rows = (len(valid_frames) + cols - 1) // cols
        tw, th = tile_size
        pad = 12
        sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * th + (rows + 1) * pad), (245, 248, 250))
        draw = ImageDraw.Draw(sheet)
        try:
            for idx, (label, frame) in enumerate(valid_frames):
                row, col = divmod(idx, cols)
                x = pad + col * (tw + pad)
                y = pad + row * (th + pad)
                sheet.paste(frame, (x, y))
                draw.rectangle((x + 8, y + 8, x + 220, y + 36), fill=(15, 23, 42))
                draw.text((x + 16, y + 14), label, fill=(255, 255, 255))
            output_path.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(output_path, format="JPEG", quality=90)
        finally:
            sheet.close()
        return output_path
    finally:
        for _, frame in valid_frames:
            frame.close()


def pull_manifest_i2v(
    manifest_path: Path | str,
    *,
    api_key: str = "",
    shot_ids: Optional[Sequence[str]] = None,
    crop_badge: bool = True,
    build_contact_sheet: bool = True,
    dry_run: bool = False,
    force: bool = False,
    bypass_proxy: bool = True,
    base_url: Optional[str] = None,
    query_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    download_fn: Optional[Callable[[str, Path], None]] = None,
    ffmpeg_runner: Optional[Callable[[List[str]], None]] = None,
) -> Dict[str, Any]:
    """Queries submitted I2V tasks, downloads finished clips, crops/trims to 60fps 1080p, and builds an audit sheet."""
    manifest = load_normalized_manifest(manifest_path)
    project_dir: Path = manifest["project_dir"]
    project_id: str = manifest["project_id"]
    explicit_selection = bool(shot_ids)
    jobs = _select_jobs(manifest["i2v_jobs"], shot_ids, "i2v shot")
    tasks_path = _tasks_state_path(project_dir)
    tasks = _load_tasks_state(tasks_path)

    querier = query_fn or query_zhipu_video_task
    run_ffmpeg = ffmpeg_runner or _default_ffmpeg_run

    def _default_dl(video_url: str, dest: Path) -> None:
        _download_video_file(video_url, dest, bypass_proxy=bypass_proxy, api_key=api_key)

    downloader = download_fn or _default_dl

    completed: List[Dict[str, Any]] = []
    already_clean: List[Dict[str, Any]] = []
    pending: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    missing_tasks: List[str] = []
    planned_actions: List[Dict[str, Any]] = []

    for job in jobs:
        shot_id = job["id"]
        engine = job["engine"]
        if engine not in _ZHIPU_I2V_ENGINES:
            if explicit_selection:
                raise ValueError(
                    f"I2V shot '{shot_id}' declares engine='{engine}'; "
                    "pull_manifest_i2v only supports Zhipu ('zhipu') jobs."
                )
            skipped.append({"id": shot_id, "engine": engine, "reason": "non_zhipu_engine"})
            planned_actions.append({"id": shot_id, "action": "skip_non_zhipu", "engine": engine})
            continue

        if not job["clean_output_path"]:
            raise ValueError(f"I2V shot '{shot_id}' is missing clean_output_path.")
        if not job["raw_output_path"]:
            raise ValueError(f"I2V shot '{shot_id}' is missing raw_output_path.")

        raw_path = _resolve_project_path(project_dir, job["raw_output_path"])
        clean_path = _resolve_project_path(project_dir, job["clean_output_path"])
        dur_sec = float(job["duration_sec"] if job["duration_sec"] is not None else 5.0)

        if not force and clean_path.is_file() and clean_path.stat().st_size > 0:
            rel_clean = _display_rel_path(project_dir, clean_path)
            already_clean.append({"id": shot_id, "clean_output_path": rel_clean})
            planned_actions.append(
                {
                    "id": shot_id,
                    "action": "skip_clean_exists",
                    "clean_output_path": rel_clean,
                }
            )
            continue

        task = tasks.get(shot_id)
        task_id = str(task.get("task_id") or "").strip() if isinstance(task, dict) else ""
        if not task_id:
            missing_tasks.append(shot_id)
            planned_actions.append({"id": shot_id, "action": "missing_task"})
            continue

        assert task is not None
        has_local_raw = not force and raw_path.is_file() and raw_path.stat().st_size > 0
        task_status_lower = str(task.get("status") or "pending").lower()

        if dry_run:
            if has_local_raw and task_status_lower == "succeeded":
                planned_actions.append(
                    {
                        "id": shot_id,
                        "task_id": task_id,
                        "action": "crop_local_raw",
                        "raw_output_path": _display_rel_path(project_dir, raw_path),
                        "clean_output_path": _display_rel_path(project_dir, clean_path),
                        "crop_badge": bool(crop_badge),
                    }
                )
            else:
                planned_actions.append(
                    {
                        "id": shot_id,
                        "task_id": task_id,
                        "task_status": task_status_lower,
                        "action": "query_and_pull",
                        "raw_output_path": _display_rel_path(project_dir, raw_path),
                        "clean_output_path": _display_rel_path(project_dir, clean_path),
                        "crop_badge": bool(crop_badge),
                    }
                )
            continue

        if has_local_raw and task_status_lower == "succeeded":
            clean_path.parent.mkdir(parents=True, exist_ok=True)
            run_ffmpeg(_build_i2v_clean_ffmpeg_cmd(raw_path, clean_path, duration_sec=dur_sec, crop_badge=crop_badge))
            task["raw_path"] = job["raw_output_path"]
            task["clean_path"] = job["clean_output_path"]
            _atomic_write_json(tasks_path, tasks)
            completed.append(
                {
                    "id": shot_id,
                    "task_id": task_id,
                    "raw_output_path": _display_rel_path(project_dir, raw_path),
                    "clean_output_path": _display_rel_path(project_dir, clean_path),
                    "cropped_badge": bool(crop_badge),
                }
            )
            continue

        if not str(api_key or "").strip():
            raise ValueError("Zhipu API key is required for pull_manifest_i2v when querying remote tasks.")

        query_kwargs: Dict[str, Any] = {"api_key": api_key, "task_id": task_id}
        if base_url:
            query_kwargs["base_url"] = base_url

        try:
            with _proxy_bypass_context(bypass_proxy):
                status_resp = querier(**query_kwargs)
        except Exception as exc:
            if api_key and str(api_key).strip() and str(api_key).strip() in str(exc):
                raise RuntimeError(_scrub_secret(str(exc), api_key)) from None
            raise

        state = str(status_resp.get("status") or "pending").lower()
        task["status"] = state
        if "raw_status" in status_resp:
            task["raw_status"] = str(status_resp["raw_status"])

        if state == "pending":
            _atomic_write_json(tasks_path, tasks)
            pending.append({"id": shot_id, "task_id": task_id, "raw_status": task.get("raw_status")})
            continue

        if state == "failed":
            err_msg = _scrub_secret(str(status_resp.get("error") or "unknown error"), api_key)
            task["error"] = err_msg
            _atomic_write_json(tasks_path, tasks)
            failed.append({"id": shot_id, "task_id": task_id, "error": err_msg})
            continue

        if state == "succeeded":
            video_url = str(status_resp.get("video_url") or "").strip()
            if not video_url:
                raise RuntimeError(f"I2V task '{shot_id}' ({task_id}) succeeded without video_url")
            downloader(video_url, raw_path)
            task["raw_path"] = job["raw_output_path"]
            _atomic_write_json(tasks_path, tasks)
            clean_path.parent.mkdir(parents=True, exist_ok=True)
            run_ffmpeg(_build_i2v_clean_ffmpeg_cmd(raw_path, clean_path, duration_sec=dur_sec, crop_badge=crop_badge))
            task["clean_path"] = job["clean_output_path"]
            _atomic_write_json(tasks_path, tasks)
            completed.append(
                {
                    "id": shot_id,
                    "task_id": task_id,
                    "raw_output_path": _display_rel_path(project_dir, raw_path),
                    "clean_output_path": _display_rel_path(project_dir, clean_path),
                    "cropped_badge": bool(crop_badge),
                }
            )
            continue

        _atomic_write_json(tasks_path, tasks)

    contact_sheet_rel: Optional[str] = None
    if not dry_run and build_contact_sheet:
        clip_pairs = [
            (j["id"], _resolve_project_path(project_dir, j["clean_output_path"]))
            for j in jobs
            if j["engine"] in _ZHIPU_I2V_ENGINES and j["clean_output_path"]
        ]
        sheet_out = project_dir / "output" / "i2v_audit_sheet.jpg"
        built = build_i2v_contact_sheet(clip_pairs, sheet_out)
        if built is not None:
            contact_sheet_rel = _display_rel_path(project_dir, built)

    if dry_run:
        has_work = any(a["action"] in {"crop_local_raw", "query_and_pull", "missing_task"} for a in planned_actions)
        all_done = not has_work
    else:
        all_done = not pending and not failed and not missing_tasks

    return {
        "ok": len(failed) == 0,
        "status": "dry_run" if dry_run else ("completed" if all_done else "in_progress"),
        "dry_run": bool(dry_run),
        "all_completed": all_done,
        "project_id": project_id,
        "tasks_path": _display_rel_path(project_dir, tasks_path),
        "completed": completed,
        "already_clean": already_clean,
        "pending": pending,
        "failed": failed,
        "skipped": skipped,
        "missing_tasks": missing_tasks,
        "planned_actions": planned_actions,
        "contact_sheet_path": contact_sheet_rel,
    }
