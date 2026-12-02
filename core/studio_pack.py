"""External pluggable channel/persona StudioPack loader for ContentFlow.

Allows private creator personas, voice profiles, cover presets, attribution rules,
live cast configurations, and topic radar defaults to live completely outside the
open-source repository (defaulting to `~/.contentflow/studio/studio_pack.json` or
`$CONTENTFLOW_STUDIO_PACK`).
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Union

logger = logging.getLogger(__name__)

_DISABLED_VALUES = frozenset({"", "none", "off", "false", "0"})


def resolve_studio_dir(env: Optional[Mapping[str, str]] = None) -> Path:
    """Resolve the local studio configuration directory (`~/.contentflow/studio`)."""
    env_map = env if env is not None else os.environ
    override = env_map.get("CONTENTFLOW_STUDIO_DIR")
    if override and override.strip():
        return Path(override).expanduser()
    return Path.home() / ".contentflow" / "studio"


def resolve_studio_pack_path(
    pack_path: Optional[Union["StudioPack", str, Path]] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
    use_default_home: bool = True,
) -> Optional[Path]:
    """Resolve an optional StudioPack JSON path without forcing local host state into CI."""
    if isinstance(pack_path, StudioPack):
        return pack_path.source_path
    if pack_path is not None:
        raw = str(pack_path).strip()
        if raw.lower() in _DISABLED_VALUES:
            return None
        return Path(raw).expanduser()

    env_map = env if env is not None else os.environ
    if "CONTENTFLOW_STUDIO_PACK" in env_map:
        raw_env = env_map["CONTENTFLOW_STUDIO_PACK"].strip()
        if raw_env.lower() in _DISABLED_VALUES:
            return None
        return Path(raw_env).expanduser()

    if use_default_home:
        candidate = resolve_studio_dir(env_map) / "studio_pack.json"
        if candidate.is_file():
            return candidate
    return None


@dataclass(frozen=True)
class StudioPack:
    """Pluggable channel-specific pack keeping private IPs/configs outside `core/`."""

    voice_profiles: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    attribution_rules: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    cover_presets: List[Dict[str, Any]] = field(default_factory=list)
    radar: Dict[str, Any] = field(default_factory=dict)
    live_cast: Dict[str, Any] = field(default_factory=dict)
    source_path: Optional[Path] = None

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any], *, source_path: Optional[Path] = None) -> "StudioPack":
        """Build a StudioPack safely from a parsed JSON mapping."""
        raw_voices = payload.get("voice_profiles")
        voice_profiles = (
            {str(k): dict(v) for k, v in raw_voices.items() if isinstance(v, Mapping)}
            if isinstance(raw_voices, Mapping)
            else {}
        )

        raw_attrs = payload.get("attribution_rules")
        attribution_rules = (
            {str(k): dict(v) for k, v in raw_attrs.items() if isinstance(v, Mapping)}
            if isinstance(raw_attrs, Mapping)
            else {}
        )

        raw_presets = payload.get("cover_presets")
        cover_presets = (
            [dict(item) for item in raw_presets if isinstance(item, Mapping)] if isinstance(raw_presets, list) else []
        )

        raw_radar = payload.get("radar")
        radar = dict(raw_radar) if isinstance(raw_radar, Mapping) else {}

        raw_live = payload.get("live_cast")
        live_cast = dict(raw_live) if isinstance(raw_live, Mapping) else {}

        return cls(
            voice_profiles=voice_profiles,
            attribution_rules=attribution_rules,
            cover_presets=cover_presets,
            radar=radar,
            live_cast=live_cast,
            source_path=source_path,
        )


def load_studio_pack(
    pack_path: Optional[Union[StudioPack, str, Path]] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
    use_default_home: bool = True,
) -> StudioPack:
    """Load a StudioPack JSON file if configured and present; otherwise return an empty pack."""
    if isinstance(pack_path, StudioPack):
        return pack_path
    resolved = resolve_studio_pack_path(pack_path, env=env, use_default_home=use_default_home)
    if resolved is None or not resolved.is_file():
        return StudioPack()
    try:
        parsed = json.loads(resolved.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to load StudioPack from %s: %s", resolved, exc)
        return StudioPack()
    if not isinstance(parsed, Mapping):
        logger.warning("Ignoring non-object StudioPack in %s", resolved)
        return StudioPack()
    return StudioPack.from_dict(parsed, source_path=resolved)
