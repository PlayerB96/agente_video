"""Validación de segmentos del modo video largo."""

from app.agent.orchestrator.long_planner import (
    is_within_tolerance,
    normalize_segments,
    total_duration,
)


def test_normalize_segments_sorts_and_drops_overlaps() -> None:
    raw = [
        {"title": "B", "start": 100.0, "end": 130.0},
        {"title": "A", "start": 10.0, "end": 40.0},
        {"title": "Solapado", "start": 35.0, "end": 60.0},
        {"title": "C", "start": 200.0, "end": 230.0},
    ]

    segments = normalize_segments(raw, duration_sec=600.0)

    assert [seg.title for seg in segments] == ["A", "B", "C"]
    assert all(a.end <= b.start for a, b in zip(segments, segments[1:], strict=False))


def test_normalize_segments_clamps_to_video_duration_and_drops_short_items() -> None:
    raw = [
        {"title": "Final", "start": 80.0, "end": 500.0},
        {"title": "Muy corto", "start": 0.0, "end": 2.0},
        {"title": "Sin tiempos"},
        "no-es-dict",
    ]

    segments = normalize_segments(raw, duration_sec=100.0)

    assert len(segments) == 1
    assert segments[0].end == 100.0


def test_total_duration_and_tolerance() -> None:
    raw = [
        {"title": "A", "start": 0.0, "end": 300.0},
        {"title": "B", "start": 400.0, "end": 700.0},
    ]
    segments = normalize_segments(raw, duration_sec=1000.0)

    total = total_duration(segments)

    assert total == 600.0
    assert is_within_tolerance(total, 600.0)
    assert not is_within_tolerance(total, 510.0)  # 90 s de diferencia > 76.5 s permitidos (15%)
    assert is_within_tolerance(total, 650.0)  # 50 s de diferencia <= 97.5 s permitidos
