"""Low-cost cloud video API adapters, pricing catalog, and async task helpers.

Covers verified 2026 cost-optimized backends:
- Zhipu BigModel (``cogvideox-flash`` free tier & ``cogvideox-3`` pay-per-call with first/last frame)
- Alibaba Cloud DashScope Wan (``wan2.2-i2v-flash``, ``wan2.2-kf2v-flash``, ``wan2.6-i2v-flash``, ``wan2.6-i2v``)
- Vidu Open Platform (``viduq3-turbo``, ``viduq3``, ``vidu2.0`` with 50% off-peak queue discount)
"""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass
import math
import mimetypes
from pathlib import Path
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import requests

DEFAULT_ZHIPU_BASE_URL = "https://open.bigmodel.cn/api/paas/v4"
DEFAULT_DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/api/v1"
DEFAULT_VIDU_BASE_URL = "https://api.vidu.cn/ent/v2"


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

    url = f"{base_url.rstrip('/')}/videos/generations"
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=payload,
        timeout=http_timeout,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"Zhipu submit HTTP {resp.status_code}: {resp.text[:300]}")
    body = resp.json()
    task_id = str(body.get("id") or body.get("task_id") or "").strip()
    if not task_id:
        raise RuntimeError(f"Zhipu submit response missing task id: {body}")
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
    url = f"{base_url.rstrip('/')}/async-result/{task_id}"
    resp = requests.get(
        url,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=http_timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Zhipu query HTTP {resp.status_code}: {resp.text[:300]}")
    body = resp.json()
    raw_status = str(body.get("task_status") or "").upper()
    if raw_status == "SUCCESS":
        results = body.get("video_result") or []
        video_url = str(results[0].get("url") or "") if results and isinstance(results[0], dict) else ""
        if not video_url:
            raise RuntimeError(f"Zhipu task {task_id} succeeded without video_result url")
        return {"provider": "zhipu_cogvideo", "task_id": task_id, "status": "succeeded", "video_url": video_url}
    if raw_status in {"FAIL", "FAILED", "ERROR", "CANCELLED"}:
        err = body.get("error") or body.get("message") or raw_status
        return {"provider": "zhipu_cogvideo", "task_id": task_id, "status": "failed", "error": str(err)}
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
