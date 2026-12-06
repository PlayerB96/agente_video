"""Generador ligero de efectos de sonido (WAV) para reglas animadas (Suscríbete y Comenta)."""

import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 44100


def _mix_tone(
    buf: list[float],
    *,
    start_sec: float,
    dur_sec: float,
    freq_start: float,
    freq_end: float | None = None,
    amp: float = 0.35,
    attack_sec: float = 0.006,
    decay_power: float = 2.0,
) -> None:
    """Mezcla un tono senoidal con envolvente suave sobre el buffer mono [-1, 1]."""
    f1 = freq_end if freq_end is not None else freq_start
    start_idx = max(0, int(start_sec * SAMPLE_RATE))
    n_samples = int(dur_sec * SAMPLE_RATE)
    end_idx = min(len(buf), start_idx + n_samples)
    phase = 0.0
    for i in range(start_idx, end_idx):
        t = (i - start_idx) / SAMPLE_RATE
        progress = t / max(dur_sec, 1e-6)
        freq = freq_start + (f1 - freq_start) * progress
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = min(1.0, t / attack_sec) if attack_sec > 0 else 1.0
        env *= (1.0 - progress) ** decay_power
        buf[i] += math.sin(phase) * amp * env


def _write_wav(output_path: Path, samples: list[float]) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pcm = bytearray(len(samples) * 2)
    for idx, val in enumerate(samples):
        clamped = max(-1.0, min(1.0, val))
        struct.pack_into("<h", pcm, idx * 2, int(clamped * 32767))
    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(pcm))
    return output_path


def generate_subscribe_sfx_wav(output_path: Path, *, duration_sec: float = 3.5) -> Path:
    """Genera el audio sincronizado de la tarjeta YouTube: pop inicial + clic + campanita."""
    total_sec = max(1.6, duration_sec)
    buf = [0.0] * int(total_sec * SAMPLE_RATE)

    # 1. Pop suave al deslizarse la tarjeta
    _mix_tone(buf, start_sec=0.04, dur_sec=0.11, freq_start=320, freq_end=640, amp=0.28, decay_power=1.8)

    # 2. Clic nítido cuando el cursor pulsa "Suscribirse" (~36% de la duración)
    click_t = total_sec * 0.36
    _mix_tone(buf, start_sec=click_t, dur_sec=0.045, freq_start=1400, freq_end=520, amp=0.45, attack_sec=0.002)
    _mix_tone(buf, start_sec=click_t + 0.01, dur_sec=0.06, freq_start=900, freq_end=1200, amp=0.22, attack_sec=0.003)

    # 3. Campanita brillante cuando se activa la notificación (~62% de la duración)
    bell_t = total_sec * 0.62
    for offset, gain in ((0.0, 1.0), (0.14, 0.72)):
        t0 = bell_t + offset
        _mix_tone(buf, start_sec=t0, dur_sec=0.38, freq_start=1568, amp=0.32 * gain, attack_sec=0.004, decay_power=2.6)
        _mix_tone(buf, start_sec=t0, dur_sec=0.28, freq_start=3136, amp=0.16 * gain, attack_sec=0.003, decay_power=3.0)
        _mix_tone(buf, start_sec=t0, dur_sec=0.20, freq_start=4704, amp=0.08 * gain, attack_sec=0.002, decay_power=3.5)

    return _write_wav(output_path, buf)


def generate_comment_sfx_wav(output_path: Path) -> Path:
    """Genera un chime ascendente tipo notificación moderna para banners CTA (p. ej. Comenta)."""
    buf = [0.0] * int(0.55 * SAMPLE_RATE)
    # Dos notas cálidas ascendentes (Do6 -> Mi6) con ligero armónico
    _mix_tone(buf, start_sec=0.02, dur_sec=0.18, freq_start=587.3, freq_end=620.0, amp=0.32, decay_power=2.0)
    _mix_tone(buf, start_sec=0.11, dur_sec=0.32, freq_start=880.0, amp=0.36, decay_power=2.2)
    _mix_tone(buf, start_sec=0.11, dur_sec=0.24, freq_start=1760.0, amp=0.12, decay_power=2.8)
    return _write_wav(output_path, buf)
