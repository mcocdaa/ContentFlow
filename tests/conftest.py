"""Pytest isolation fixtures ensuring open-source tests never read host-local StudioPacks."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_studio_pack(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTENTFLOW_STUDIO_PACK", "none")
