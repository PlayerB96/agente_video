"""Detección de palabras clave en la transcripción de Whisper para disparar acciones visuales."""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.agent.tools.base import Sentence

COOLDOWN_SEC = 4.0


class KeywordRuleLike(Protocol):
    id: int
    enabled: bool
    keywords: str
    action_type: str
    display_text: str
    asset_path: str | None
    position: str
    duration_sec: float
    animation: str


@dataclass(frozen=True, slots=True)
class OverlayEvent:
    """Acción disparada por una palabra clave dentro de un clip."""

    start_rel: float
    end_rel: float
    action_type: str
    display_text: str
    asset_path: Path | None
    position: str
    animation: str


def normalize_text(text: str) -> str:
    """Normaliza a minúsculas, sin tildes y sin signos de puntuación."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    without_accents = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    cleaned = re.sub(r"[^a-z0-9\s]", " ", without_accents)
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_keywords(raw: str) -> list[str]:
    return [kw for part in raw.split(",") if (kw := normalize_text(part))]


def match_keyword_rules(
    sentences: list[Sentence],
    rules: list[KeywordRuleLike],
    *,
    clip_start: float,
    clip_end: float,
    logo_path: Path | None = None,
) -> list[OverlayEvent]:
    """Busca reglas activas sobre las oraciones dentro de [clip_start, clip_end]."""
    clip_duration = max(0.0, clip_end - clip_start)
    if clip_duration <= 0.0:
        return []

    active_rules = [(rule, _parse_keywords(rule.keywords)) for rule in rules if rule.enabled]
    active_rules = [(rule, kws) for rule, kws in active_rules if kws]
    if not active_rules:
        return []

    last_triggered: dict[int, float] = {}
    events: list[OverlayEvent] = []

    for sentence in sentences:
        if sentence.end <= clip_start or sentence.start >= clip_end:
            continue
        norm_sentence = normalize_text(sentence.text)
        if not norm_sentence:
            continue
        padded_sentence = f" {norm_sentence} "
        rel_start = max(0.0, sentence.start - clip_start)

        for rule, keywords in active_rules:
            prev = last_triggered.get(rule.id)
            if prev is not None and rel_start - prev < COOLDOWN_SEC:
                continue
            if not any(f" {kw} " in padded_sentence or kw in norm_sentence for kw in keywords):
                continue

            end_rel = min(clip_duration, rel_start + max(0.8, float(rule.duration_sec)))
            if end_rel - rel_start < 0.3:
                continue

            resolved_asset: Path | None = None
            if rule.action_type == "logo_pop":
                resolved_asset = logo_path if (logo_path and logo_path.is_file()) else None
            elif rule.asset_path:
                candidate = Path(rule.asset_path)
                if candidate.is_file():
                    resolved_asset = candidate
            elif rule.action_type == "cta_banner" and logo_path and logo_path.is_file():
                resolved_asset = logo_path

            events.append(
                OverlayEvent(
                    start_rel=rel_start,
                    end_rel=end_rel,
                    action_type=rule.action_type,
                    display_text=rule.display_text.strip(),
                    asset_path=resolved_asset,
                    position=rule.position,
                    animation=rule.animation,
                )
            )
            last_triggered[rule.id] = rel_start

    return events
