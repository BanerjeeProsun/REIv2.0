"""Tests verifying design/tokens.json completeness and WCAG AA contrast ratios."""

from __future__ import annotations

import json
from pathlib import Path


def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    assert len(h) == 6, f"Expected 6-digit hex color, got {hex_color!r}"
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

    def _linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def _contrast_ratio(fg: str, bg: str) -> float:
    l1 = _relative_luminance(fg)
    l2 = _relative_luminance(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def test_tokens_json_structure_and_wcag_aa_contrast() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    tokens = json.loads((repo_root / "design" / "tokens.json").read_text(encoding="utf-8"))

    assert tokens["elevation"]["shadows"] is False
    assert tokens["themePersistence"]["default"] == "dark"
    assert set(tokens["themePersistence"]["modes"]) == {"dark", "light", "system"}

    fonts = tokens["typography"]["fonts"]
    assert fonts["display"]["windows"] == "Segoe UI Variable Display"
    assert fonts["text"]["windows"] == "Segoe UI Variable Text"
    assert "Inter" in fonts["display"]["bundleFallbacks"]
    assert "SF Pro" in fonts["display"]["doNotBundle"]

    dark = tokens["palettes"]["dark"]
    assert dark["neutral"] == "#000000"
    assert dark["surface"] == "#1D1D1F"
    assert dark["subdued"] == "#0E0E0E"
    assert dark["primary"] == "#F5F5F7"
    assert dark["secondary"] == "#86868B"
    assert dark["tertiary"] == "#2997FF"
    assert dark["onSurface"] == "#F5F5F7"
    assert dark["border"] == "#333336"
    assert dark["error"] == "#FF453A"
    assert dark["buttonPrimaryFill"] == "#F5F5F7"
    assert dark["buttonPrimaryText"] == "#1D1D1F"

    for bg_key in ("canvas", "subdued", "surface", "surfaceHover"):
        for fg_key in ("primary", "onSurface", "secondary", "tertiary", "error"):
            ratio = _contrast_ratio(dark[fg_key], dark[bg_key])
            assert ratio >= 4.5, f"Dark {fg_key} on {bg_key} failed WCAG AA: {ratio:.2f}:1"
    assert _contrast_ratio(dark["buttonPrimaryText"], dark["buttonPrimaryFill"]) >= 4.5

    light = tokens["palettes"]["light"]
    for bg_key in ("canvas", "subdued", "surface", "surfaceAlt", "surfaceHover"):
        for fg_key in ("primary", "onSurface", "secondary", "tertiary", "error"):
            ratio = _contrast_ratio(light[fg_key], light[bg_key])
            assert ratio >= 4.5, f"Light {fg_key} on {bg_key} failed WCAG AA: {ratio:.2f}:1"
    assert _contrast_ratio(light["buttonPrimaryText"], light["buttonPrimaryFill"]) >= 4.5
