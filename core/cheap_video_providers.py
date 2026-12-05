"""Low-cost cloud video & image API adapters, pricing catalog, and async task helpers.

Covers verified 2026 cost-optimized backends:
- Zhipu BigModel Video (``cogvideox-flash`` free tier & ``cogvideox-3`` pay-per-call with first/last frame)
- Zhipu BigModel Image (``glm-image`` ¥0.10/call, ``cogview-4-250304`` ¥0.06/call, ``cogview-3-flash`` ¥0 free)
- Alibaba Cloud DashScope Wan (``wan2.2-i2v-flash``, ``wan2.2-kf2v-flash``, ``wan2.6-i2v-flash``, ``wan2.6-i2v``)
- Vidu Open Platform (``viduq3-turbo``, ``viduq3``, ``vidu2.0`` with 50% off-peak queue discount)
"""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass
import io
import math
import mimetypes
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from PIL import Image, ImageFilter
import requests

DEFAULT_ZHIPU_BASE_URL = "https://open.bigmodel.cn/api/paas/v4"
DEFAULT_DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/api/v1"
DEFAULT_VIDU_BASE_URL = "https://api.vidu.cn/ent/v2"


def _scrub_secret(text: str, secret: str) -> str:
    """Replaces any accidental occurrences of a raw API key in error/log strings."""
    cleaned = str(text or "")
    token = str(secret or "").strip()
    if token:
        cleaned = cleaned.replace(token, "<REDACTED>")
    return cleaned


@dataclass(frozen=True)
class VideoPricingSpec:
    """Verified pricing & capability entry for one cloud/local video backend model."""

    provider: str
    model: str
    display_name: str
    tier: str
    min_recharge_cny: float
    failed_billed: bool
    rates_cny_per_sec: Dict[str, float]
    per_call_cny: Optional[float] = None
    supports_t2v: bool = True
    supports_i2v: bool = True
    supports_first_last_frame: bool = False
    supports_refs: bool = False
    supports_off_peak: bool = False
    supports_native_audio: bool = False
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Serializes pricing spec into plain dict for CLI/API status."""
        return asdict(self)


VIDEO_PROVIDER_PRICING: tuple[VideoPricingSpec, ...] = (
    VideoPricingSpec(
        provider="local_zero_cost",
        model="motion_card_ffmpeg",
        display_name="本地零成本管线 (Motion Cards / 录屏 / Ken Burns)",
        tier="free",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"480p": 0.0, "720p": 0.0, "1080p": 0.0},
        supports_off_peak=False,
        notes="零 API 费；适用于 HTML 互动卡、工具演示与静帧镜头",
    ),
    VideoPricingSpec(
        provider="zhipu_cogvideo",
        model="cogvideox-flash",
        display_name="智谱 BigModel CogVideoX-Flash",
        tier="free",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"480p": 0.0, "720p": 0.0, "1080p": 0.0, "720p_audio": 0.0, "1080p_audio": 0.0},
        supports_native_audio=True,
        notes="开放平台限免 ($0)；零起充门槛，支持文/图生 5-10s 视频与 60fps",
    ),
    VideoPricingSpec(
        provider="zhipu_cogvideo",
        model="cogvideox-3",
        display_name="智谱 BigModel CogVideoX-3",
        tier="economy",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"720p": 0.10, "1080p": 0.10, "720p_audio": 0.10, "1080p_audio": 0.10},
        per_call_cny=1.00,
        supports_first_last_frame=True,
        supports_native_audio=True,
        notes="按次计费 ¥1.00/次（10s 折合 ¥0.10/s、5s 折合 ¥0.20/s），支持首尾帧控制",
    ),
    VideoPricingSpec(
        provider="dashscope_wan",
        model="wan2.2-i2v-flash",
        display_name="阿里云百炼 Wan2.2-I2V-Flash",
        tier="economy",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"480p": 0.10, "720p": 0.20, "1080p": 0.48},
        supports_t2v=False,
        notes="按量秒计，无最低起充且失败 0 扣费；480P 仅 ¥0.10/s、720P ¥0.20/s",
    ),
    VideoPricingSpec(
        provider="dashscope_wan",
        model="wan2.2-kf2v-flash",
        display_name="阿里云百炼 Wan2.2-KF2V-Flash (首尾帧)",
        tier="economy",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"480p": 0.10, "720p": 0.20, "1080p": 0.48},
        supports_t2v=False,
        supports_first_last_frame=True,
        notes="首尾帧过渡专用，按成功秒计费，失败 0 扣费",
    ),
    VideoPricingSpec(
        provider="dashscope_wan",
        model="wan2.6-i2v-flash",
        display_name="阿里云百炼 Wan2.6-I2V-Flash",
        tier="economy",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"720p": 0.15, "1080p": 0.25, "720p_audio": 0.30, "1080p_audio": 0.50},
        supports_t2v=False,
        supports_native_audio=True,
        notes="1080P 无声低至 ¥0.25/s（有声 ¥0.50/s），按量秒计且失败 0 扣费",
    ),
    VideoPricingSpec(
        provider="dashscope_wan",
        model="wan2.6-i2v",
        display_name="阿里云百炼 Wan2.6-I2V (标准电影档)",
        tier="balanced",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"720p": 0.60, "1080p": 1.00, "720p_audio": 0.60, "1080p_audio": 1.00},
        supports_t2v=False,
        supports_native_audio=True,
        notes="多镜头叙事与更高物理保真，新客常带体验额度，失败 0 扣费",
    ),
    VideoPricingSpec(
        provider="vidu",
        model="viduq3-turbo",
        display_name="Vidu Q3 Turbo (支持错峰 5 折)",
        tier="economy",
        min_recharge_cny=500.0,
        failed_billed=False,
        rates_cny_per_sec={
            "540p": 0.22,
            "720p": 0.34,
            "1080p": 0.44,
            "540p_off_peak": 0.13,
            "720p_off_peak": 0.17,
            "1080p_off_peak": 0.22,
        },
        supports_first_last_frame=True,
        supports_refs=True,
        supports_off_peak=True,
        notes="自助套餐 ¥500 起充 (16,000积分)；off_peak=true 错峰 5 折后 1080P 约 ¥0.22/s",
    ),
    VideoPricingSpec(
        provider="vidu",
        model="viduq3",
        display_name="Vidu Q3 (支持错峰 5 折 + 主体一致)",
        tier="balanced",
        min_recharge_cny=500.0,
        failed_billed=False,
        rates_cny_per_sec={
            "720p": 0.48,
            "1080p": 0.60,
            "720p_off_peak": 0.24,
            "1080p_off_peak": 0.30,
        },
        supports_first_last_frame=True,
        supports_refs=True,
        supports_off_peak=True,
        notes="强二次元/真人角色多主体参考一致，错峰半价 1080P 约 ¥0.30/s",
    ),
    VideoPricingSpec(
        provider="minimax",
        model="MiniMax-H3",
        display_name="MiniMax 海螺 H3 (768P 抽卡再升 2K)",
        tier="balanced",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"720p": 0.58, "768p": 0.58, "1080p": 0.92, "2k": 0.92},
        supports_native_audio=True,
        notes="自带原生立体声；先用 768P (¥0.58/s) 抽卡再补差价升 2K 降废片",
    ),
    VideoPricingSpec(
        provider="kling_ai",
        model="kling-video-v4_0",
        display_name="可灵 Kling 4.0 (国内会员 CLI 旗舰)",
        tier="flagship",
        min_recharge_cny=58.0,
        failed_billed=True,
        rates_cny_per_sec={"720p": 0.52, "1080p": 0.65, "1080p_audio": 0.95},
        supports_first_last_frame=True,
        supports_native_audio=True,
        notes="黄金 ¥58/月 (660积分)；适合作 2K 关键帧 (¥0.15/张) 与高光 1-2 镜点睛",
    ),
    VideoPricingSpec(
        provider="volcengine_seedance",
        model="doubao-seedance-1-5-pro-250528",
        display_name="火山方舟 Seedance 1.5 Pro",
        tier="flagship",
        min_recharge_cny=0.0,
        failed_billed=False,
        rates_cny_per_sec={"720p": 0.85, "1080p": 1.25},
        supports_off_peak=True,
        notes="在线推理较贵；仅建议搭配离线批量推理 (¥4-8/百万Token) 使用",
    ),
)

_PRICING_INDEX: Dict[tuple[str, str], VideoPricingSpec] = {
    (spec.provider, spec.model): spec for spec in VIDEO_PROVIDER_PRICING
}


def get_pricing_spec(provider: str, model: Optional[str] = None) -> Optional[VideoPricingSpec]:
    """Looks up a pricing specification by `(provider, model)` or returns the first match for `provider`."""
    if model and (provider, model) in _PRICING_INDEX:
        return _PRICING_INDEX[(provider, model)]
    for spec in VIDEO_PROVIDER_PRICING:
        if spec.provider == provider:
            return spec
    return None


def estimate_clip_cost_cny(
    provider: str,
    model: Optional[str] = None,
    duration_sec: float = 5.0,
    resolution: str = "720p",
    off_peak: bool = True,
    with_audio: bool = False,
) -> float:
    """Estimates the RMB (CNY) cost for one video generation clip under verified 2026 pricing."""
    dur = max(0.0, float(duration_sec))
    if provider in {"local_simulator", "local_zero_cost"} or dur == 0.0:
        return 0.0

    spec = get_pricing_spec(provider, model)
    if spec is None:
        return round(dur * 0.50, 2)

    if spec.per_call_cny is not None:
        calls = max(1, int(math.ceil(dur / 10.0)))
        return round(calls * spec.per_call_cny, 2)

    res = str(resolution or "720p").strip().lower()
    rates = spec.rates_cny_per_sec
    candidate_keys: List[str] = []
    if off_peak and spec.supports_off_peak:
        candidate_keys.append(f"{res}_off_peak")
    if with_audio and spec.supports_native_audio:
        candidate_keys.append(f"{res}_audio")
    candidate_keys.extend([res, "720p", "1080p", "768p", "480p"])

    rate = next((rates[k] for k in candidate_keys if k in rates), 0.50)
    return round(dur * rate, 2)


def _norm_zhipu_model(model_name: Optional[str], has_last_frame: bool) -> str:
    cleaned = str(model_name or "").strip()
    if has_last_frame:
        if cleaned and "flash" in cleaned.lower():
            raise ValueError("cogvideox-flash does not support last_frame; use model='cogvideox-3'")
        return cleaned or "cogvideox-3"
    return cleaned or "cogvideox-flash"


def _norm_dashscope_model(model_name: Optional[str], has_image: bool, has_last_frame: bool) -> str:
    cleaned = str(model_name or "").strip()
    if has_last_frame:
        if not cleaned or ("kf2v" not in cleaned and "wan2.2" not in cleaned):
            return "wan2.2-kf2v-flash"
        return cleaned
    if cleaned:
        return cleaned
    return "wan2.6-i2v-flash" if has_image else "wan2.6-t2v"


def _norm_dashscope_resolution(resolution: str) -> str:
    res = str(resolution or "720p").strip().upper()
    if res in {"480P", "720P", "1080P"}:
        return res
    return "1080P" if "1080" in res else ("480P" if "480" in res else "720P")


def _norm_vidu_resolution(resolution: str) -> str:
    res = str(resolution or "720p").strip().lower()
    if res in {"540p", "720p", "1080p"}:
        return res
    return "1080p" if "1080" in res else ("540p" if "540" in res else "720p")


def resolve_media_input_to_url_or_data_uri(media_input: Path | str, default_mime: str = "image/jpeg") -> str:
    """Passes HTTP(S)/data URIs through unchanged and Base64-encodes existing local files as RFC 2397 data URIs."""
    raw = str(media_input).strip()
    if raw.startswith(("http://", "https://", "data:")):
        return raw
    p = Path(raw).resolve()
    if not p.exists():
        raise FileNotFoundError(f"Media file not found: {p}")
    mime_type, _ = mimetypes.guess_type(str(p))
    if not mime_type:
        ext = p.suffix.lower()
        mime_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
        }.get(ext, default_mime)
    encoded = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def submit_zhipu_video_task(
    *,
    api_key: str,
    prompt: str,
    image_input: Optional[Path | str] = None,
    last_frame_input: Optional[Path | str] = None,
    model: Optional[str] = None,
    duration: int = 5,
    fps: int = 30,
    quality: str = "quality",
    with_audio: bool = False,
    base_url: str = DEFAULT_ZHIPU_BASE_URL,
    http_timeout: float = 60.0,
) -> Dict[str, Any]:
    """Submits a non-blocking Zhipu BigModel video task (`POST /videos/generations`)."""
    has_last = last_frame_input is not None
    selected_model = _norm_zhipu_model(model, has_last_frame=has_last)
    payload: Dict[str, Any] = {
        "model": selected_model,
        "prompt": str(prompt),
        "duration": 10 if int(duration) >= 8 else 5,
        "fps": 60 if int(fps) >= 60 else 30,
        "quality": quality if quality in {"quality", "speed"} else "quality",
        "with_audio": bool(with_audio),
    }
    if image_input is not None:
        payload["image_url"] = resolve_media_input_to_url_or_data_uri(image_input)
    if last_frame_input is not None:
        payload["last_frame_url"] = resolve_media_input_to_url_or_data_uri(last_frame_input)

    cleaned_key = str(api_key or "").strip()
    url = f"{base_url.rstrip('/')}/videos/generations"
    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {cleaned_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=http_timeout,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Zhipu submit request failed: {_scrub_secret(str(exc), cleaned_key)}") from None
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Zhipu submit HTTP {resp.status_code}: {_scrub_secret(resp.text[:300], cleaned_key)}")
    try:
        body = resp.json()
    except ValueError:
        raise RuntimeError(
            f"Zhipu submit returned invalid JSON (HTTP {resp.status_code}): "
            f"{_scrub_secret(resp.text[:300], cleaned_key)}"
        ) from None
    if not isinstance(body, dict):
        raise RuntimeError(f"Zhipu submit returned unexpected payload: {_scrub_secret(str(body)[:300], cleaned_key)}")
    task_id = str(body.get("id") or body.get("task_id") or "").strip()
    if not task_id:
        raise RuntimeError(f"Zhipu submit response missing task id: {_scrub_secret(str(body)[:300], cleaned_key)}")
    return {
        "provider": "zhipu_cogvideo",
        "model": selected_model,
        "task_id": task_id,
        "status": "pending",
        "raw_status": str(body.get("task_status") or "PROCESSING"),
    }


def query_zhipu_video_task(
    *,
    api_key: str,
    task_id: str,
    base_url: str = DEFAULT_ZHIPU_BASE_URL,
    http_timeout: float = 60.0,
) -> Dict[str, Any]:
    """Queries a Zhipu BigModel video task (`GET /async-result/{id}`) once."""
    cleaned_key = str(api_key or "").strip()
    url = f"{base_url.rstrip('/')}/async-result/{task_id}"
    try:
        resp = requests.get(
            url,
            headers={"Authorization": f"Bearer {cleaned_key}"},
            timeout=http_timeout,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Zhipu query request failed: {_scrub_secret(str(exc), cleaned_key)}") from None
    if resp.status_code != 200:
        raise RuntimeError(f"Zhipu query HTTP {resp.status_code}: {_scrub_secret(resp.text[:300], cleaned_key)}")
    try:
        body = resp.json()
    except ValueError:
        raise RuntimeError(
            f"Zhipu query returned invalid JSON (HTTP {resp.status_code}): "
            f"{_scrub_secret(resp.text[:300], cleaned_key)}"
        ) from None
    if not isinstance(body, dict):
        raise RuntimeError(f"Zhipu query returned unexpected payload: {_scrub_secret(str(body)[:300], cleaned_key)}")
    raw_status = str(body.get("task_status") or "").upper()
    if raw_status == "SUCCESS":
        results = body.get("video_result")
        video_url = (
            str(results[0].get("url") or "").strip()
            if isinstance(results, list) and results and isinstance(results[0], dict)
            else ""
        )
        if not video_url:
            raise RuntimeError(
                f"Zhipu task {task_id} succeeded without video_result url: "
                f"{_scrub_secret(str(body)[:300], cleaned_key)}"
            )
        return {"provider": "zhipu_cogvideo", "task_id": task_id, "status": "succeeded", "video_url": video_url}
    if raw_status in {"FAIL", "FAILED", "ERROR", "CANCELLED"}:
        err = body.get("error") or body.get("message") or raw_status
        return {
            "provider": "zhipu_cogvideo",
            "task_id": task_id,
            "status": "failed",
            "error": _scrub_secret(str(err), cleaned_key),
        }
    return {"provider": "zhipu_cogvideo", "task_id": task_id, "status": "pending", "raw_status": raw_status}


def submit_dashscope_wan_task(
    *,
    api_key: str,
    prompt: str,
    image_input: Optional[Path | str] = None,
    last_frame_input: Optional[Path | str] = None,
    model: Optional[str] = None,
    duration: int = 5,
    resolution: str = "720p",
    prompt_extend: bool = True,
    watermark: bool = False,
    seed: Optional[int] = None,
    base_url: str = DEFAULT_DASHSCOPE_BASE_URL,
    http_timeout: float = 60.0,
) -> Dict[str, Any]:
    """Submits a non-blocking Alibaba Cloud DashScope Wan task (`X-DashScope-Async: enable`)."""
    selected_model = _norm_dashscope_model(
        model,
        has_image=image_input is not None,
        has_last_frame=last_frame_input is not None,
    )
    input_block: Dict[str, Any] = {"prompt": str(prompt)}
    if last_frame_input is not None:
        if image_input is None:
            raise ValueError("DashScope keyframe-to-video requires `image_input` alongside `last_frame_input`")
        input_block["first_frame_url"] = resolve_media_input_to_url_or_data_uri(image_input)
        input_block["last_frame_url"] = resolve_media_input_to_url_or_data_uri(last_frame_input)
    elif image_input is not None:
        input_block["img_url"] = resolve_media_input_to_url_or_data_uri(image_input)

    parameters: Dict[str, Any] = {
        "resolution": _norm_dashscope_resolution(resolution),
        "duration": max(2, min(int(duration), 15)),
        "prompt_extend": bool(prompt_extend),
        "watermark": bool(watermark),
    }
    if seed is not None:
        parameters["seed"] = int(seed)

    url = f"{base_url.rstrip('/')}/services/aigc/video-generation/video-synthesis"
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable",
        },
        json={"model": selected_model, "input": input_block, "parameters": parameters},
        timeout=http_timeout,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"DashScope submit HTTP {resp.status_code}: {resp.text[:300]}")
    body = resp.json()
    output = body.get("output") if isinstance(body.get("output"), dict) else {}
    task_id = str(output.get("task_id") or body.get("task_id") or "").strip()
    if not task_id:
        raise RuntimeError(f"DashScope submit response missing task_id: {body}")
    return {
        "provider": "dashscope_wan",
        "model": selected_model,
        "task_id": task_id,
        "status": "pending",
        "raw_status": str(output.get("task_status") or "PENDING"),
    }


def query_dashscope_wan_task(
    *,
    api_key: str,
    task_id: str,
    base_url: str = DEFAULT_DASHSCOPE_BASE_URL,
    http_timeout: float = 60.0,
) -> Dict[str, Any]:
    """Queries a DashScope Wan video task (`GET /tasks/{task_id}`) once."""
    url = f"{base_url.rstrip('/')}/tasks/{task_id}"
    resp = requests.get(
        url,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=http_timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"DashScope query HTTP {resp.status_code}: {resp.text[:300]}")
    body = resp.json()
    output = body.get("output") if isinstance(body.get("output"), dict) else {}
    raw_status = str(output.get("task_status") or "").upper()
    if raw_status == "SUCCEEDED":
        video_url = str(output.get("video_url") or "")
        if not video_url:
            results = output.get("results") or []
            if results and isinstance(results[0], dict):
                video_url = str(results[0].get("url") or "")
        if not video_url:
            raise RuntimeError(f"DashScope task {task_id} succeeded without video_url")
        return {"provider": "dashscope_wan", "task_id": task_id, "status": "succeeded", "video_url": video_url}
    if raw_status in {"FAILED", "CANCELED", "UNKNOWN"}:
        err = output.get("message") or output.get("code") or raw_status
        return {"provider": "dashscope_wan", "task_id": task_id, "status": "failed", "error": str(err)}
    return {"provider": "dashscope_wan", "task_id": task_id, "status": "pending", "raw_status": raw_status}


def submit_vidu_video_task(
    *,
    api_key: str,
    prompt: str,
    image_input: Optional[Path | str] = None,
    last_frame_input: Optional[Path | str] = None,
    reference_images: Optional[Sequence[Path | str]] = None,
    model: Optional[str] = None,
    duration: int = 5,
    resolution: str = "1080p",
    off_peak: bool = True,
    base_url: str = DEFAULT_VIDU_BASE_URL,
    http_timeout: float = 60.0,
) -> Dict[str, Any]:
    """Submits a non-blocking Vidu Open Platform v2 task (`img2video` / `start-end2video` / `reference2video`)."""
    selected_model = str(model or "viduq3-turbo").strip()
    payload: Dict[str, Any] = {
        "model": selected_model,
        "prompt": str(prompt),
        "duration": max(1, int(duration)),
        "resolution": _norm_vidu_resolution(resolution),
        "off_peak": bool(off_peak),
    }

    refs = list(reference_images or [])
    if refs:
        endpoint = "reference2video"
        payload["images"] = [resolve_media_input_to_url_or_data_uri(r) for r in refs]
    elif last_frame_input is not None:
        if image_input is None:
            raise ValueError("Vidu start-end2video requires both `image_input` and `last_frame_input`")
        endpoint = "start-end2video"
        payload["images"] = [
            resolve_media_input_to_url_or_data_uri(image_input),
            resolve_media_input_to_url_or_data_uri(last_frame_input),
        ]
    elif image_input is not None:
        endpoint = "img2video"
        payload["images"] = [resolve_media_input_to_url_or_data_uri(image_input)]
    else:
        endpoint = "text2video"

    url = f"{base_url.rstrip('/')}/{endpoint}"
    resp = requests.post(
        url,
        headers={"Authorization": f"Token {api_key}", "Content-Type": "application/json"},
        json=payload,
        timeout=http_timeout,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Vidu submit HTTP {resp.status_code}: {resp.text[:300]}")
    body = resp.json()
    task_id = str(body.get("task_id") or body.get("id") or "").strip()
    if not task_id:
        raise RuntimeError(f"Vidu submit response missing task_id: {body}")
    return {
        "provider": "vidu",
        "model": selected_model,
        "endpoint": endpoint,
        "task_id": task_id,
        "status": "pending",
        "raw_status": str(body.get("state") or "created"),
    }


def query_vidu_video_task(
    *,
    api_key: str,
    task_id: str,
    base_url: str = DEFAULT_VIDU_BASE_URL,
    http_timeout: float = 60.0,
) -> Dict[str, Any]:
    """Queries a Vidu task creation result (`GET /tasks/{task_id}/creations`) once."""
    url = f"{base_url.rstrip('/')}/tasks/{task_id}/creations"
    resp = requests.get(
        url,
        headers={"Authorization": f"Token {api_key}"},
        timeout=http_timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Vidu query HTTP {resp.status_code}: {resp.text[:300]}")
    body = resp.json()
    raw_state = str(body.get("state") or body.get("status") or "").lower()
    if raw_state in {"success", "succeeded"}:
        creations = body.get("creations") or []
        video_url = ""
        if creations and isinstance(creations[0], dict):
            video_url = str(creations[0].get("url") or creations[0].get("video_url") or "")
        if not video_url:
            raise RuntimeError(f"Vidu task {task_id} succeeded without creation url")
        return {"provider": "vidu", "task_id": task_id, "status": "succeeded", "video_url": video_url}
    if raw_state in {"failed", "error", "cancelled"}:
        err = body.get("err_code") or body.get("message") or raw_state
        return {"provider": "vidu", "task_id": task_id, "status": "failed", "error": str(err)}
    return {"provider": "vidu", "task_id": task_id, "status": "pending", "raw_status": raw_state}


def poll_async_video_task(
    query_fn: Callable[[str], Mapping[str, Any]],
    task_id: str,
    *,
    poll_interval: float = 3.0,
    poll_timeout: float = 300.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    """Polls `query_fn(task_id)` until `succeeded`, failing cleanly on terminal errors or timeout."""
    deadline = time.monotonic() + max(float(poll_timeout), 0.1)
    while True:
        res = query_fn(task_id)
        status = str(res.get("status") or "").lower()
        if status == "succeeded":
            video_url = str(res.get("video_url") or "").strip()
            if not video_url:
                raise RuntimeError(f"Task {task_id} succeeded with empty video_url")
            return video_url
        if status == "failed":
            raise RuntimeError(f"Task {task_id} failed: {res.get('error') or 'unknown error'}")
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Timed out polling video task {task_id} after {poll_timeout}s")
        sleep_fn(poll_interval)


@dataclass(frozen=True)
class ImagePricingSpec:
    """Verified pricing & dimension capability entry for one cloud image generation model."""

    provider: str
    model: str
    display_name: str
    tier: str
    per_call_cny: float
    min_recharge_cny: float = 0.0
    failed_billed: bool = False
    default_size: str = "1472x832"
    size_multiple: int = 32
    min_dim: int = 512
    max_dim: int = 2048
    max_pixels: int = 2**22
    supports_quality: bool = True
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Serializes image pricing spec into plain dict for CLI/API status."""
        return asdict(self)


ZHIPU_IMAGE_PRICING: tuple[ImagePricingSpec, ...] = (
    ImagePricingSpec(
        provider="zhipu_image",
        model="glm-image",
        display_name="智谱 BigModel GLM-Image (旗舰文生图/中文排版)",
        tier="flagship",
        per_call_cny=0.10,
        min_recharge_cny=0.0,
        failed_billed=False,
        default_size="1472x832",
        size_multiple=32,
        min_dim=512,
        max_dim=2048,
        max_pixels=2**22,
        supports_quality=True,
        notes="旗舰按次 ¥0.10/张；支持 32 倍数自定义分辨率（默认 1472x832 近似 16:9），支持 quality=hd/standard",
    ),
    ImagePricingSpec(
        provider="zhipu_image",
        model="cogview-4-250304",
        display_name="智谱 BigModel CogView-4 (250304 高性价比高清)",
        tier="balanced",
        per_call_cny=0.06,
        min_recharge_cny=0.0,
        failed_billed=False,
        default_size="1472x832",
        size_multiple=16,
        min_dim=512,
        max_dim=2048,
        max_pixels=2**21,
        supports_quality=True,
        notes="按次 ¥0.06/张；支持 16 倍数自定义尺寸（≤2^21 像素），支持 quality=hd/standard",
    ),
    ImagePricingSpec(
        provider="zhipu_image",
        model="cogview-3-flash",
        display_name="智谱 BigModel CogView-3-Flash (免费快速生图)",
        tier="free",
        per_call_cny=0.0,
        min_recharge_cny=0.0,
        failed_billed=False,
        default_size="1472x832",
        size_multiple=16,
        min_dim=512,
        max_dim=2048,
        max_pixels=2**21,
        supports_quality=False,
        notes="开放平台限免 (¥0/张)；零成本快速试稿，支持 16 倍数尺寸（如 1472x832 / 1344x768 / 1024x1024）",
    ),
)

ZHIPU_IMAGE_MODELS: tuple[str, ...] = tuple(spec.model for spec in ZHIPU_IMAGE_PRICING)

_IMAGE_PRICING_INDEX: Dict[tuple[str, str], ImagePricingSpec] = {
    (spec.provider, spec.model): spec for spec in ZHIPU_IMAGE_PRICING
}
_IMAGE_MODEL_INDEX: Dict[str, ImagePricingSpec] = {spec.model: spec for spec in ZHIPU_IMAGE_PRICING}
_SIZE_PATTERN = re.compile(r"^\s*(\d+)\s*[xX]\s*(\d+)\s*$")


def get_image_pricing_spec(
    provider: str = "zhipu_image",
    model: Optional[str] = None,
) -> Optional[ImagePricingSpec]:
    """Looks up an image pricing spec by `(provider, model)` or direct model name."""
    raw_first = str(provider or "").strip()
    if model is None and raw_first in _IMAGE_MODEL_INDEX:
        return _IMAGE_MODEL_INDEX[raw_first]

    norm_prov = "zhipu_image" if raw_first.lower() in {"zhipu", "zhipu_image"} else raw_first.lower()
    if model:
        cleaned_model = str(model).strip()
        if (norm_prov, cleaned_model) in _IMAGE_PRICING_INDEX:
            return _IMAGE_PRICING_INDEX[(norm_prov, cleaned_model)]
        if cleaned_model in _IMAGE_MODEL_INDEX and norm_prov == "zhipu_image":
            return _IMAGE_MODEL_INDEX[cleaned_model]
        return None

    for spec in ZHIPU_IMAGE_PRICING:
        if spec.provider == norm_prov:
            return spec
    return None


def estimate_image_cost_cny(
    model: str = "glm-image",
    *,
    provider: str = "zhipu_image",
    count: int = 1,
) -> float:
    """Estimates the RMB (CNY) cost for generating `count` images under verified 2026 pricing."""
    n = max(0, int(count))
    if n == 0:
        return 0.0
    spec = get_image_pricing_spec(provider, model)
    if spec is None:
        return round(n * 0.10, 2)
    return round(n * spec.per_call_cny, 2)


def validate_zhipu_image_size(size: str, model: str = "glm-image") -> tuple[int, int]:
    """Validates `WxH` dimensions against Zhipu BigModel image API constraints."""
    selected_model = str(model or "glm-image").strip()
    spec = _IMAGE_MODEL_INDEX.get(selected_model)
    if spec is None:
        raise ValueError(
            f"Unsupported Zhipu image model '{selected_model}'. Supported: {', '.join(ZHIPU_IMAGE_MODELS)}"
        )

    match = _SIZE_PATTERN.match(str(size or ""))
    if not match:
        raise ValueError(f"Invalid image size '{size}'. Expected '<width>x<height>' (e.g. '{spec.default_size}').")

    width = int(match.group(1))
    height = int(match.group(2))
    if not (spec.min_dim <= width <= spec.max_dim and spec.min_dim <= height <= spec.max_dim):
        raise ValueError(
            f"Image size '{width}x{height}' out of bounds for {spec.model}: "
            f"width and height must be within [{spec.min_dim}, {spec.max_dim}]."
        )
    if width % spec.size_multiple != 0 or height % spec.size_multiple != 0:
        raise ValueError(
            f"Image size '{width}x{height}' invalid for {spec.model}: "
            f"width and height must be multiples of {spec.size_multiple} "
            f"(use e.g. '{spec.default_size}' with normalize_1080p=True for exact 1920x1080)."
        )
    if width * height > spec.max_pixels:
        raise ValueError(
            f"Image size '{width}x{height}' exceeds max pixel budget ({spec.max_pixels}) for {spec.model}."
        )
    return width, height


def normalize_image_to_1080p(image: Image.Image) -> Image.Image:
    """Center-crops an image to exact 16:9 aspect ratio and Lanczos-resizes to 1920x1080."""
    target_w, target_h = 1920, 1080
    src_w, src_h = image.size
    if src_w <= 0 or src_h <= 0:
        raise ValueError(f"Invalid image dimensions: {src_w}x{src_h}")

    if src_w == target_w and src_h == target_h:
        return image.copy()

    target_ratio = target_w / target_h
    src_ratio = src_w / src_h

    if src_ratio > target_ratio:
        crop_w = max(1, min(src_w, int(round(src_h * target_ratio))))
        left = (src_w - crop_w) // 2
        cropped = image.crop((left, 0, left + crop_w, src_h))
    elif src_ratio < target_ratio:
        crop_h = max(1, min(src_h, int(round(src_w / target_ratio))))
        top = (src_h - crop_h) // 2
        cropped = image.crop((0, top, src_w, top + crop_h))
    else:
        cropped = image

    resampling = getattr(Image, "Resampling", Image).LANCZOS
    result = cropped.resize((target_w, target_h), resampling)
    if cropped is not image:
        cropped.close()
    return result


CORNER_BADGE_PRESETS: Dict[str, tuple[int, int, int, int, int, int]] = {
    # (ref_width, ref_height, x0, y0, x1, y1) — verified on live Zhipu glm-image 1920x1080 outputs
    "zhipu": (1920, 1080, 1720, 986, 1916, 1076),
}

_RETRYABLE_DOWNLOAD_HTTP_CODES = frozenset({429, 500, 502, 503, 504})


def _import_cv2() -> Any:
    """Lazily imports OpenCV (`cv2`) if installed; returns None when unavailable."""
    try:
        import cv2  # type: ignore[import-not-found]

        return cv2
    except ImportError:
        return None


def _resolve_corner_badge_region(
    width: int,
    height: int,
    *,
    preset: str = "zhipu",
    region: Optional[tuple[int, int, int, int]] = None,
) -> tuple[int, int, int, int]:
    """Resolves clamped `(x0, y0, x1, y1)` corner badge coordinates for `(width, height)`."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid image dimensions: {width}x{height}")

    if region is not None:
        raw_x0, raw_y0, raw_x1, raw_y1 = (int(v) for v in region)
    else:
        preset_key = str(preset or "zhipu").strip().lower()
        spec = CORNER_BADGE_PRESETS.get(preset_key)
        if spec is None:
            raise ValueError(
                f"Unsupported corner badge preset '{preset}'. Supported: {', '.join(CORNER_BADGE_PRESETS)}"
            )
        ref_w, ref_h, rx0, ry0, rx1, ry1 = spec
        raw_x0 = int(round(rx0 * width / ref_w))
        raw_y0 = int(round(ry0 * height / ref_h))
        raw_x1 = int(round(rx1 * width / ref_w))
        raw_y1 = int(round(ry1 * height / ref_h))

    x0 = max(0, min(width - 1, raw_x0))
    y0 = max(0, min(height - 1, raw_y0))
    x1 = max(x0 + 1, min(width, raw_x1))
    y1 = max(y0 + 1, min(height, raw_y1))
    return (x0, y0, x1, y1)


def _inpaint_region_pillow_fallback(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """Pure-Pillow border-patch fallback for removing a corner badge when OpenCV is unavailable."""
    x0, y0, x1, y1 = box
    w, h = image.size
    bw = x1 - x0
    bh = y1 - y0
    result = image.copy()

    resampling = getattr(Image, "Resampling", Image).BILINEAR
    transpose = getattr(Image, "Transpose", Image)
    patches: List[Image.Image] = []

    if y0 > 0:
        strip_h = min(y0, max(4, min(24, max(1, bh // 3))))
        top_strip = image.crop((x0, y0 - strip_h, x1, y0)).transpose(transpose.FLIP_TOP_BOTTOM)
        patches.append(top_strip.resize((bw, bh), resampling))
        top_strip.close()

    if x0 > 0:
        strip_w = min(x0, max(4, min(24, max(1, bw // 3))))
        left_strip = image.crop((x0 - strip_w, y0, x0, y1)).transpose(transpose.FLIP_LEFT_RIGHT)
        patches.append(left_strip.resize((bw, bh), resampling))
        left_strip.close()

    if not patches and y1 < h:
        strip_h = min(h - y1, max(4, min(24, max(1, bh // 3))))
        bot_strip = image.crop((x0, y1, x1, y1 + strip_h)).transpose(transpose.FLIP_TOP_BOTTOM)
        patches.append(bot_strip.resize((bw, bh), resampling))
        bot_strip.close()

    if not patches and x1 < w:
        strip_w = min(w - x1, max(4, min(24, max(1, bw // 3))))
        right_strip = image.crop((x1, y0, x1 + strip_w, y1)).transpose(transpose.FLIP_LEFT_RIGHT)
        patches.append(right_strip.resize((bw, bh), resampling))
        right_strip.close()

    if not patches:
        return result

    try:
        if len(patches) >= 2:
            blended = Image.blend(patches[0], patches[1], 0.5)
        else:
            blended = patches[0].copy()
        blur_radius = max(1.0, min(3.0, min(bw, bh) / 30.0))
        smoothed = blended.filter(ImageFilter.GaussianBlur(radius=blur_radius))
        result.paste(smoothed, (x0, y0))
        smoothed.close()
        blended.close()
    finally:
        for patch_img in patches:
            patch_img.close()

    return result


def clean_corner_badge(
    image_path: Path | str,
    output_path: Optional[Path | str] = None,
    preset: str = "zhipu",
    *,
    region: Optional[tuple[int, int, int, int]] = None,
) -> Dict[str, Any]:
    """Removes a corner AI watermark badge (e.g. Zhipu bottom-right 'AI生成') using `cv2.inpaint` or Pillow fallback.

    At `1920x1080`, `preset="zhipu"` targets `(x=1720..1916, y=986..1076)` and scales proportionally for other sizes.
    """
    in_p = Path(image_path)
    if not in_p.exists() or not in_p.is_file():
        raise FileNotFoundError(f"Image file not found: {in_p}")
    out_p = Path(output_path) if output_path is not None else in_p

    preset_key = str(preset or "zhipu").strip().lower()
    with Image.open(in_p) as raw_img:
        rgb_img = raw_img.convert("RGB")

    cleaned_img: Optional[Image.Image] = None
    try:
        w, h = rgb_img.size
        box = _resolve_corner_badge_region(w, h, preset=preset_key, region=region)
        x0, y0, x1, y1 = box

        cv2_mod = _import_cv2()
        method = "pillow_border_patch"
        if cv2_mod is not None and hasattr(cv2_mod, "inpaint"):
            try:
                import numpy as np

                arr_rgb = np.asarray(rgb_img, dtype=np.uint8)
                arr_bgr = np.ascontiguousarray(arr_rgb[:, :, ::-1])
                mask = np.zeros((h, w), dtype=np.uint8)
                mask[y0:y1, x0:x1] = 255
                inpaint_radius = float(max(3, min(9, min(x1 - x0, y1 - y0) // 12)))
                inpaint_flag = int(getattr(cv2_mod, "INPAINT_TELEA", 1))
                inpainted_bgr = cv2_mod.inpaint(arr_bgr, mask, inpaint_radius, inpaint_flag)
                inpainted_rgb = np.ascontiguousarray(inpainted_bgr[:, :, ::-1])
                cleaned_img = Image.fromarray(inpainted_rgb, mode="RGB")
                method = "cv2_inpaint"
            except Exception:
                cleaned_img = None

        if cleaned_img is None:
            cleaned_img = _inpaint_region_pillow_fallback(rgb_img, box)
            method = "pillow_border_patch"

        out_p.parent.mkdir(parents=True, exist_ok=True)
        ext = out_p.suffix.lower()
        if ext in {".jpg", ".jpeg"}:
            cleaned_img.save(out_p, format="JPEG", quality=95)
        elif ext == ".webp":
            cleaned_img.save(out_p, format="WEBP", quality=95)
        else:
            cleaned_img.save(out_p, format="PNG")
    finally:
        if cleaned_img is not None:
            cleaned_img.close()
        rgb_img.close()

    return {
        "input_path": str(in_p),
        "output_path": str(out_p),
        "preset": preset_key if region is None else "custom",
        "method": method,
        "region": [x0, y0, x1, y1],
        "image_dimensions": [w, h],
    }


def _download_zhipu_image_bytes(
    image_url: str,
    *,
    api_key: str = "",
    timeout: float = 120.0,
    max_attempts: int = 3,
    backoff_sec: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> bytes:
    """Downloads image bytes from Zhipu CDN with exponential backoff retry and URL-preserving error reporting."""
    attempts = max(1, int(max_attempts))
    base_delay = max(0.0, float(backoff_sec))

    for attempt in range(1, attempts + 1):
        try:
            dl_resp = requests.get(image_url, timeout=timeout)
        except (requests.RequestException, OSError) as exc:
            if attempt < attempts:
                sleep_fn(base_delay * (2 ** (attempt - 1)))
                continue
            raise RuntimeError(
                f"Zhipu image download failed after {attempts} attempts (image_url={image_url}): "
                f"{_scrub_secret(str(exc), api_key)}"
            ) from None

        status_code = int(getattr(dl_resp, "status_code", 0))
        if status_code in _RETRYABLE_DOWNLOAD_HTTP_CODES:
            if attempt < attempts:
                sleep_fn(base_delay * (2 ** (attempt - 1)))
                continue
            raise RuntimeError(
                f"Zhipu image download HTTP {status_code} after {attempts} attempts (image_url={image_url}): "
                f"{_scrub_secret(str(getattr(dl_resp, 'text', ''))[:300], api_key)}"
            )
        if status_code != 200:
            raise RuntimeError(
                f"Zhipu image download HTTP {status_code} (image_url={image_url}): "
                f"{_scrub_secret(str(getattr(dl_resp, 'text', ''))[:300], api_key)}"
            )
        content = getattr(dl_resp, "content", b"")
        if not content:
            if attempt < attempts:
                sleep_fn(base_delay * (2 ** (attempt - 1)))
                continue
            raise RuntimeError(
                f"Zhipu image download returned empty body after {attempts} attempts (image_url={image_url})"
            )
        return bytes(content)

    raise RuntimeError(f"Zhipu image download failed after {attempts} attempts (image_url={image_url})")


def generate_zhipu_image(
    *,
    api_key: str = "",
    prompt: str,
    model: str = "glm-image",
    size: str = "1472x832",
    quality: str = "hd",
    output_path: Optional[Path | str] = None,
    normalize_1080p: bool = False,
    clean_badge: bool = False,
    watermark_enabled: Optional[bool] = None,
    dry_run: bool = False,
    base_url: str = DEFAULT_ZHIPU_BASE_URL,
    http_timeout: float = 120.0,
    download_retries: int = 3,
    download_backoff_sec: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Dict[str, Any]:
    """Generates an image via Zhipu BigModel `POST /images/generations` and optionally saves it locally.

    Returns sanitized metadata (`provider`, `model`, `size`, `image_url`, `output_path`, `estimated_cny`,
    zero API keys/PII). When `dry_run=True`, validates inputs and estimates cost with zero HTTP calls.
    """
    selected_model = str(model or "glm-image").strip()
    spec = _IMAGE_MODEL_INDEX.get(selected_model)
    if spec is None:
        raise ValueError(
            f"Unsupported Zhipu image model '{selected_model}'. Supported: {', '.join(ZHIPU_IMAGE_MODELS)}"
        )

    cleaned_prompt = str(prompt or "").strip()
    if not cleaned_prompt:
        raise ValueError("prompt must be a non-empty string")

    width, height = validate_zhipu_image_size(size, model=selected_model)
    normalized_size = f"{width}x{height}"

    normalized_quality = str(quality or "hd").strip().lower()
    if normalized_quality not in {"hd", "standard"}:
        raise ValueError(f"Unsupported Zhipu image quality '{quality}'. Supported: hd, standard")

    estimated_cny = estimate_image_cost_cny(selected_model, provider=spec.provider, count=1)
    payload: Dict[str, Any] = {
        "model": selected_model,
        "prompt": cleaned_prompt,
        "size": normalized_size,
    }
    if spec.supports_quality:
        payload["quality"] = normalized_quality
    if watermark_enabled is not None:
        payload["watermark_enabled"] = bool(watermark_enabled)

    url = f"{base_url.rstrip('/')}/images/generations"

    if dry_run:
        return {
            "provider": spec.provider,
            "model": selected_model,
            "size": normalized_size,
            "quality": normalized_quality if spec.supports_quality else None,
            "image_url": None,
            "output_path": str(Path(output_path)) if output_path is not None else None,
            "normalize_1080p": bool(normalize_1080p),
            "normalized_1080p": False,
            "clean_badge": bool(clean_badge),
            "badge_cleaned": False,
            "badge_clean_method": None,
            "badge_region": None,
            "output_dimensions": [1920, 1080] if normalize_1080p else [width, height],
            "estimated_cny": estimated_cny,
            "dry_run": True,
            "status": "dry_run",
            "endpoint": url,
            "payload": payload,
        }

    cleaned_key = str(api_key or "").strip()
    if not cleaned_key:
        raise ValueError("Zhipu API key is required for image generation (set ZHIPU_API_KEY or pass --dry-run)")

    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {cleaned_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=http_timeout,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Zhipu image request failed: {_scrub_secret(str(exc), cleaned_key)}") from None

    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Zhipu image HTTP {resp.status_code}: {_scrub_secret(resp.text[:300], cleaned_key)}")

    try:
        body = resp.json()
    except ValueError:
        raise RuntimeError(
            f"Zhipu image returned invalid JSON (HTTP {resp.status_code}): {_scrub_secret(resp.text[:300], cleaned_key)}"
        ) from None

    data = body.get("data") if isinstance(body, dict) else None
    image_url = ""
    if isinstance(data, list) and data and isinstance(data[0], dict):
        image_url = str(data[0].get("url") or "").strip()
    if not image_url or not image_url.startswith(("http://", "https://")):
        raise RuntimeError("Zhipu image response missing valid data[0].url")

    saved_path_str: Optional[str] = None
    output_dimensions: Optional[List[int]] = None
    did_normalize = False
    did_clean_badge = False
    badge_clean_method: Optional[str] = None
    badge_region: Optional[List[int]] = None

    if output_path is not None:
        dl_bytes = _download_zhipu_image_bytes(
            image_url,
            api_key=cleaned_key,
            timeout=http_timeout,
            max_attempts=download_retries,
            backoff_sec=download_backoff_sec,
            sleep_fn=sleep_fn,
        )

        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(io.BytesIO(dl_bytes)) as raw_img:
            rgb_img = raw_img.convert("RGB")
            final_img = normalize_image_to_1080p(rgb_img) if normalize_1080p else rgb_img
            try:
                ext = out_p.suffix.lower()
                if ext in {".jpg", ".jpeg"}:
                    final_img.save(out_p, format="JPEG", quality=95)
                elif ext == ".webp":
                    final_img.save(out_p, format="WEBP", quality=95)
                else:
                    final_img.save(out_p, format="PNG")
                output_dimensions = [final_img.width, final_img.height]
                did_normalize = bool(normalize_1080p)
            finally:
                if final_img is not rgb_img:
                    final_img.close()
                rgb_img.close()
        if clean_badge:
            badge_info = clean_corner_badge(out_p, out_p, preset="zhipu")
            did_clean_badge = True
            badge_clean_method = str(badge_info.get("method") or "")
            raw_region = badge_info.get("region")
            if isinstance(raw_region, list):
                badge_region = [int(v) for v in raw_region]
        saved_path_str = str(out_p)

    return {
        "provider": spec.provider,
        "model": selected_model,
        "size": normalized_size,
        "quality": normalized_quality if spec.supports_quality else None,
        "image_url": image_url,
        "output_path": saved_path_str,
        "normalize_1080p": bool(normalize_1080p),
        "normalized_1080p": did_normalize,
        "clean_badge": bool(clean_badge),
        "badge_cleaned": did_clean_badge,
        "badge_clean_method": badge_clean_method,
        "badge_region": badge_region,
        "output_dimensions": output_dimensions,
        "estimated_cny": estimated_cny,
        "dry_run": False,
        "status": "succeeded",
    }
