"""Mirada a cámara a partir de los puntos faciales de YuNet."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

_MODEL_PATH = Path(__file__).with_name("models") / "face_detection_yunet_2023mar.onnx"
_LANDMARKER_PATH = Path(__file__).with_name("models") / "face_landmarker.task"
_SESSION: Any = None
_LANDMARKER: Any = None
_INPUT_SIZE = 640
_STRIDES = (8, 16, 32)
_SCORE_THRESHOLD = 0.62


@dataclass(frozen=True, slots=True)
class FaceGaze:
    detected: bool
    score: float
    yaw: float
    center_x: float = 0.0
    center_y: float = 0.0
    eye_dist: float = 0.0


def _session() -> Any | None:
    global _SESSION
    if _SESSION is not None:
        return _SESSION
    if not _MODEL_PATH.is_file():
        return None
    try:
        import onnxruntime as ort
    except ImportError:
        return None
    _SESSION = ort.InferenceSession(str(_MODEL_PATH), providers=["CPUExecutionProvider"])
    return _SESSION


def _letterbox(image: Image.Image) -> tuple[np.ndarray, float, int, int]:
    rgb = image.convert("RGB")
    width, height = rgb.size
    scale = _INPUT_SIZE / max(width, height)
    new_w = max(1, int(round(width * scale)))
    new_h = max(1, int(round(height * scale)))
    resized = rgb.resize((new_w, new_h), Image.Resampling.BILINEAR)
    canvas = Image.new("RGB", (_INPUT_SIZE, _INPUT_SIZE), (0, 0, 0))
    pad_x = (_INPUT_SIZE - new_w) // 2
    pad_y = (_INPUT_SIZE - new_h) // 2
    canvas.paste(resized, (pad_x, pad_y))
    # YuNet espera BGR en rango 0-255.
    blob = np.asarray(canvas, dtype=np.float32)[:, :, ::-1]
    return np.transpose(blob, (2, 0, 1))[None, ...], scale, pad_x, pad_y


def _best_face(outputs: dict[str, np.ndarray]) -> tuple[float, list[tuple[float, float]]] | None:
    best: tuple[float, list[tuple[float, float]]] | None = None
    for stride in _STRIDES:
        cls = outputs[f"cls_{stride}"][0, :, 0]
        obj = outputs[f"obj_{stride}"][0, :, 0]
        kps = outputs[f"kps_{stride}"][0]
        cols = _INPUT_SIZE // stride
        for index in range(int(cls.shape[0])):
            score = math.sqrt(max(0.0, float(cls[index])) * max(0.0, float(obj[index])))
            if score < _SCORE_THRESHOLD:
                continue
            if best is not None and score <= best[0]:
                continue
            row, col = divmod(index, cols)
            points: list[tuple[float, float]] = []
            for point in range(5):
                kx = (float(kps[index, point * 2]) + col) * stride
                ky = (float(kps[index, point * 2 + 1]) + row) * stride
                points.append((kx, ky))
            best = (score, points)
    return best


def estimate_camera_gaze(image: Image.Image) -> FaceGaze:
    """Devuelve qué tan de frente mira la cara. 1.0 es mirada directa a cámara."""
    session = _session()
    if session is None:
        return FaceGaze(detected=False, score=0.0, yaw=1.0)

    blob, scale, pad_x, pad_y = _letterbox(image)
    raw = session.run(None, {"input": blob})
    names = [item.name for item in session.get_outputs()]
    outputs = {name: value for name, value in zip(names, raw, strict=True)}
    face = _best_face(outputs)
    if face is None:
        return FaceGaze(detected=False, score=0.0, yaw=1.0)

    _score, points = face
    mapped = [((x - pad_x) / scale, (y - pad_y) / scale) for x, y in points]
    right_eye, left_eye, nose = mapped[0], mapped[1], mapped[2]
    eye_dist = math.hypot(left_eye[0] - right_eye[0], left_eye[1] - right_eye[1])
    if eye_dist < 8:
        return FaceGaze(detected=True, score=0.0, yaw=1.0)

    eye_mid_x = (left_eye[0] + right_eye[0]) / 2
    eye_mid_y = (left_eye[1] + right_eye[1]) / 2
    yaw = abs(nose[0] - eye_mid_x) / eye_dist
    # De perfil la nariz se aleja del centro de los ojos.
    frontal = max(0.0, min(1.0, (0.34 - yaw) / 0.34))
    # Una cara de frente muestra más separación entre ojos que un perfil cerrado.
    facing = max(0.0, min(1.0, (eye_dist / max(1, image.width) - 0.035) / 0.04))
    pitch = (nose[1] - eye_mid_y) / eye_dist
    # Si la nariz baja respecto de los ojos, la persona mira la pantalla y no la cámara.
    looking_down = max(0.0, min(0.55, (pitch - 0.62) * 1.35))
    score = max(0.0, min(1.0, frontal * 0.78 + facing * 0.22 - looking_down))
    return FaceGaze(
        detected=True,
        score=score,
        yaw=yaw,
        center_x=eye_mid_x,
        center_y=eye_mid_y,
        eye_dist=eye_dist,
    )


def _landmarker() -> Any | None:
    global _LANDMARKER
    if _LANDMARKER is not None:
        return _LANDMARKER
    if not _LANDMARKER_PATH.is_file():
        return None
    os.environ.setdefault("GLOG_minloglevel", "2")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
    try:
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions
    except ImportError:
        return None
    options = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(_LANDMARKER_PATH)),
        num_faces=1,
        output_face_blendshapes=True,
        output_facial_transformation_matrixes=True,
    )
    _LANDMARKER = vision.FaceLandmarker.create_from_options(options)
    return _LANDMARKER


def _head_pose(matrix: Any) -> tuple[float, float]:
    data = np.asarray(matrix, dtype=np.float64).reshape(4, 4)
    scale = math.sqrt(float(data[0, 0]) ** 2 + float(data[1, 0]) ** 2)
    pitch = math.degrees(math.atan2(-float(data[2, 0]), scale))
    yaw = math.degrees(math.atan2(float(data[1, 0]), float(data[0, 0])))
    return pitch, yaw


def direct_camera_look_score(image: Image.Image) -> float:
    """1.0 cuando la cabeza y la mirada apuntan a la cámara, no a la pantalla."""
    gaze = estimate_camera_gaze(image)
    landmarker = _landmarker()
    if landmarker is None or not gaze.detected or gaze.eye_dist < 8:
        return gaze.score

    rgb = image.convert("RGB")
    half = int(max(90, gaze.eye_dist * 4.2))
    left = max(0, int(gaze.center_x - half))
    top = max(0, int(gaze.center_y - half))
    right = min(rgb.width, int(gaze.center_x + half))
    bottom = min(rgb.height, int(gaze.center_y + half * 1.15))
    if right - left < 24 or bottom - top < 24:
        return gaze.score
    face = rgb.crop((left, top, right, bottom)).resize((384, 384), Image.Resampling.LANCZOS)
    try:
        import mediapipe as mp

        result = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.asarray(face)))
    except Exception:
        return gaze.score
    if not result.facial_transformation_matrixes:
        return gaze.score * 0.35

    pitch, yaw = _head_pose(result.facial_transformation_matrixes[0])
    # Mirar la pantalla baja la cabeza; mirar a cámara deja el pitch cerca de 0.
    pitch_score = max(0.0, 1.0 - abs(pitch) / 10.0)
    yaw_score = max(0.0, 1.0 - abs(yaw) / 12.0)
    side = 0.0
    if result.face_blendshapes:
        blends = {item.category_name: float(item.score) for item in result.face_blendshapes[0]}
        side = (
            blends.get("eyeLookInLeft", 0.0)
            + blends.get("eyeLookOutLeft", 0.0)
            + blends.get("eyeLookInRight", 0.0)
            + blends.get("eyeLookOutRight", 0.0)
        ) / 4
    side_score = max(0.0, 1.0 - side / 0.25)
    score = pitch_score * 0.50 + yaw_score * 0.35 + side_score * 0.15
    # Al mirar la pantalla la nariz baja respecto a la frente; a cámara la cara queda más nivelada.
    if result.face_landmarks:
        landmarks = result.face_landmarks[0]
        face_h = max(1e-6, float(landmarks[152].y) - float(landmarks[10].y))
        nose_ratio = (float(landmarks[1].y) - float(landmarks[10].y)) / face_h
        score -= max(0.0, min(0.28, (nose_ratio - 0.625) * 4.0))
    return max(0.0, min(1.0, score))


def crop_face_window(image: Image.Image, *, aspect: float = 0.78) -> Image.Image:
    """Recorta una ventana vertical centrada en la cara, para no cortarla al pasar a 9:16."""
    rgb = image.convert("RGBA")
    gaze = estimate_camera_gaze(rgb)
    if not gaze.detected or gaze.eye_dist <= 0:
        return rgb
    win_h = rgb.height
    win_w = min(rgb.width, max(32, int(win_h * aspect)))
    if win_w >= rgb.width - 2:
        return rgb
    left = int(gaze.center_x - win_w / 2)
    left = max(0, min(rgb.width - win_w, left))
    return rgb.crop((left, 0, left + win_w, win_h))
