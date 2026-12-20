"""Validación de duración dura por plataforma en el planificador de clips."""

import json

import pytest

from app.agent.orchestrator.planner import OpenAIClipPlanner, normalize_clips
from app.agent.tools.presets import PLATFORMS


def test_normalize_clips_hard_caps_youtube_shorts_over_max() -> None:
    profile = PLATFORMS["youtube_shorts"]
    raw = [
        {"title": "Demasiado largo", "start": 10.0, "end": 250.0},  # 240 s > 58
        {"title": "Ok", "start": 300.0, "end": 340.0},  # 40 s
        {"title": "Corto", "start": 0.0, "end": 2.0},
    ]

    clips = normalize_clips(
        raw,
        max_clips=5,
        duration_sec=600.0,
        min_sec=profile.min_sec,
        max_sec=profile.max_sec,
    )

    assert len(clips) == 2
    assert clips[0].title == "Demasiado largo"
    assert clips[0].end - clips[0].start == pytest.approx(profile.max_sec)
    assert clips[0].start == 10.0
    assert clips[0].end == 10.0 + profile.max_sec
    assert clips[1].end - clips[1].start == pytest.approx(40.0)


def test_normalize_clips_never_exceeds_three_minutes_even_if_profile_higher() -> None:
    """YouTube Shorts admite ≤180 s; el perfil actual es más estricto (58 s)."""
    clips = normalize_clips(
        [{"title": "X", "start": 0.0, "end": 400.0}],
        max_clips=1,
        duration_sec=500.0,
        min_sec=20,
        max_sec=58,
    )
    assert clips[0].end - clips[0].start <= 58
    assert clips[0].end - clips[0].start <= 180


def test_parse_applies_platform_max_sec() -> None:
    payload = json.dumps(
        {
            "clips": [
                {"title": "Short largo", "start": 5.0, "end": 200.0},
            ]
        }
    )
    clips = OpenAIClipPlanner._parse(payload, max_clips=3, duration_sec=600.0, platform=PLATFORMS["youtube_shorts"])
    assert len(clips) == 1
    assert clips[0].end - clips[0].start == PLATFORMS["youtube_shorts"].max_sec
