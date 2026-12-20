"""Detección y recorte de la persona que aparece en un fotograma (webcam PiP o plano)."""

from __future__ import annotations

from PIL import Image, ImageEnhance, ImageFilter, ImageStat

from app.agent.tools.face_gaze import direct_camera_look_score, estimate_camera_gaze

# Por debajo de esta fracción del fotograma, el sujeto se trata como webcam superpuesta.
_PIP_AREA_RATIO = 0.22


def isolate_person(cutout: Image.Image) -> Image.Image | None:
    """Se queda solo con la mancha opaca más grande, para ignorar iconos sueltos del escritorio."""
    rgba = cutout.convert("RGBA")
    alpha = rgba.getchannel("A")
    sample_w = 180
    sample_h = max(1, int(alpha.height * sample_w / max(1, alpha.width)))
    small = alpha.resize((sample_w, sample_h), Image.Resampling.NEAREST)
    mask = small.point(lambda value: 255 if value >= 32 else 0)
    pixels = mask.load()
    if pixels is None:
        return None

    visited = [[False] * sample_w for _ in range(sample_h)]
    best_cells: list[tuple[int, int]] = []

    for y in range(sample_h):
        for x in range(sample_w):
            if visited[y][x] or pixels[x, y] == 0:
                continue
            stack = [(x, y)]
            visited[y][x] = True
            cells: list[tuple[int, int]] = []
            while stack:
                cx, cy = stack.pop()
                cells.append((cx, cy))
                for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                    if 0 <= nx < sample_w and 0 <= ny < sample_h and not visited[ny][nx] and pixels[nx, ny] != 0:
                        visited[ny][nx] = True
                        stack.append((nx, ny))
            if len(cells) > len(best_cells):
                best_cells = cells

    if len(best_cells) < 12:
        return None

    keep = Image.new("L", (sample_w, sample_h), 0)
    keep_px = keep.load()
    if keep_px is None:
        return None
    for x, y in best_cells:
        keep_px[x, y] = 255
    keep = keep.resize(rgba.size, Image.Resampling.NEAREST)
    isolated = rgba.copy()
    isolated.putalpha(Image.composite(alpha, Image.new("L", rgba.size, 0), keep))
    if isolated.getbbox() is None:
        return None
    return isolated


def person_bbox(cutout: Image.Image, *, min_opaque: int = 600) -> tuple[int, int, int, int] | None:
    """Caja del sujeto opaco, o None si el recorte no tiene persona útil."""
    isolated = isolate_person(cutout)
    if isolated is None:
        return None
    alpha = isolated.getchannel("A")
    if sum(alpha.histogram()[32:]) < min_opaque:
        return None
    return isolated.getbbox()


def is_picture_in_picture(frame: Image.Image, bbox: tuple[int, int, int, int]) -> bool:
    frame_area = max(1, frame.width * frame.height)
    box_area = max(1, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
    return (box_area / frame_area) < _PIP_AREA_RATIO


def expand_bbox(
    bbox: tuple[int, int, int, int],
    *,
    width: int,
    height: int,
    pad_x: float = 0.42,
    pad_y: float = 0.38,
    pad_top: float | None = None,
) -> tuple[int, int, int, int]:
    """Amplía la caja de la persona para incluir hombros y un poco de entorno."""
    x0, y0, x1, y1 = bbox
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    top_pad = pad_y if pad_top is None else pad_top
    nx0 = max(0, int(x0 - bw * pad_x))
    ny0 = max(0, int(y0 - bh * top_pad))
    nx1 = min(width, int(x1 + bw * pad_x))
    ny1 = min(height, int(y1 + bh * pad_y * 0.35))
    if nx1 - nx0 < 8 or ny1 - ny0 < 8:
        return bbox
    return nx0, ny0, nx1, ny1


def trim_dark_borders(image: Image.Image, *, threshold: int = 24) -> Image.Image:
    """Quita barras negras y bordes muertos alrededor de la webcam."""
    gray = image.convert("L")
    width, height = gray.size

    def _luma(x: int, y: int) -> int:
        value = gray.getpixel((x, y))
        if isinstance(value, int):
            return value
        if isinstance(value, tuple) and value:
            return int(value[0])
        return 0

    def row_lit(y: int) -> bool:
        lit = 0
        total = 0
        for x in range(0, width, 3):
            total += 1
            if _luma(x, y) > threshold:
                lit += 1
        mean = sum(_luma(x, y) for x in range(0, width, 3)) / max(1, total)
        return lit / max(1, total) > 0.18 and mean > 18

    def col_lit(x: int) -> bool:
        lit = 0
        total = 0
        for y in range(0, height, 3):
            total += 1
            if _luma(x, y) > threshold:
                lit += 1
        return lit / max(1, total) > 0.18

    top = 0
    while top < height - 8 and not row_lit(top):
        top += 1
    bottom = height - 1
    while bottom > top + 8 and not row_lit(bottom):
        bottom -= 1
    left = 0
    while left < width - 8 and not col_lit(left):
        left += 1
    right = width - 1
    while right > left + 8 and not col_lit(right):
        right -= 1
    if right - left < width * 0.45 or bottom - top < height * 0.45:
        return image
    return image.crop((left, top, right + 1, bottom + 1))


def detect_webcam_rect(frame: Image.Image) -> tuple[int, int, int, int] | None:
    """Localiza la webcam superpuesta abajo al centro, sin el panel que queda encima."""
    gray = frame.convert("L")
    width, height = gray.size
    if width < 640 or height < 360:
        return None

    def _mean(x0: int, y0: int, x1: int, y1: int) -> float:
        total = 0
        count = 0
        for y in range(y0, y1, 3):
            for x in range(x0, x1, 4):
                value = gray.getpixel((x, y))
                if isinstance(value, int):
                    total += value
                    count += 1
        return total / max(1, count)

    side = _mean(int(width * 0.04), int(height * 0.78), int(width * 0.18), int(height * 0.96))
    rows: list[int] = []
    for y in range(int(height * 0.70), height - 4):
        center = _mean(int(width * 0.36), y, int(width * 0.64), min(height, y + 2))
        if center > side + 18 and center > 46:
            rows.append(y)
    if len(rows) < int(height * 0.10):
        return None

    best: tuple[int, int] | None = None
    start = rows[0]
    prev = rows[0]
    for y in rows[1:] + [rows[-1] + 8]:
        if y - prev > 6:
            if best is None or prev - start > best[1] - best[0]:
                best = (start, prev)
            start = y
        prev = y
    if best is None:
        return None
    top, bottom = best
    if bottom - top < int(height * 0.12) or bottom - top > int(height * 0.34):
        return None

    cols: list[int] = []
    for x in range(int(width * 0.22), int(width * 0.78)):
        total = 0
        count = 0
        for y in range(top + 4, bottom - 2, 3):
            value = gray.getpixel((x, y))
            if isinstance(value, int):
                total += value
                count += 1
        if total / max(1, count) > 42:
            cols.append(x)
    if len(cols) < int(width * 0.10):
        return None
    left, right = cols[0], cols[-1]
    if right - left < int(width * 0.12) or right - left > int(width * 0.42):
        return None
    inset = 3
    return left + inset, top + inset, right - inset, bottom - inset


def crop_presenter(frame: Image.Image, cutout: Image.Image | None) -> Image.Image:
    """Devuelve un recorte nítido de la persona, ampliado si venía en una webcam pequeña."""
    rgba = frame.convert("RGBA")
    isolated = isolate_person(cutout) if cutout is not None else None
    bbox = person_bbox(isolated) if isolated is not None else None
    webcam = detect_webcam_rect(rgba)
    if webcam is not None and (bbox is None or is_picture_in_picture(rgba, bbox)):
        # El rectángulo de la webcam deja fuera cualquier panel de la grabación.
        return enhance_presenter(rgba.crop(webcam))
    if bbox is None:
        return enhance_presenter(rgba)

    if is_picture_in_picture(rgba, bbox):
        # Poco margen superior: en la webcam suele haber texto encima de la cabeza.
        box = expand_bbox(
            bbox,
            width=rgba.width,
            height=rgba.height,
            pad_x=0.34,
            pad_y=0.16,
            pad_top=0.04,
        )
        cropped = trim_dark_borders(rgba.crop(box))
        inset_x = max(0, int(cropped.width * 0.02))
        inset_y = max(0, int(cropped.height * 0.03))
        if cropped.width - 2 * inset_x > 40 and cropped.height - 2 * inset_y > 40:
            cropped = cropped.crop((inset_x, inset_y, cropped.width - inset_x, cropped.height - inset_y))
    else:
        box = expand_bbox(bbox, width=rgba.width, height=rgba.height, pad_x=0.18, pad_y=0.12)
        cropped = rgba.crop(box)
    return enhance_presenter(cropped)


def cutout_is_solid(cutout: Image.Image) -> bool:
    rgba = cutout.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox is None:
        return False
    cropped = rgba.crop(bbox)
    opaque = sum(cropped.getchannel("A").histogram()[32:])
    return opaque / max(1, cropped.width * cropped.height) >= 0.62


def crop_cutout(cutout: Image.Image) -> Image.Image:
    isolated = isolate_person(cutout) or cutout.convert("RGBA")
    bbox = isolated.getbbox()
    if bbox is None:
        return isolated
    return isolated.crop(bbox)


def enhance_presenter(image: Image.Image) -> Image.Image:
    """Reescala en dos pasos y enfoca poco, para no pixelar la webcam."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    target = 1080
    if width < target:
        scale = min(3.4, target / max(1, width))
        mid_w = max(1, int(width * min(scale, 2.0)))
        mid_h = max(1, int(height * min(scale, 2.0)))
        if (mid_w, mid_h) != (width, height):
            rgba = rgba.resize((mid_w, mid_h), Image.Resampling.LANCZOS)
        final_w = max(1, int(width * scale))
        final_h = max(1, int(height * scale))
        if rgba.size != (final_w, final_h):
            rgba = rgba.resize((final_w, final_h), Image.Resampling.LANCZOS)
    rgb = rgba.convert("RGB")
    rgb = rgb.filter(ImageFilter.UnsharpMask(radius=1.15, percent=118, threshold=2))
    rgb = ImageEnhance.Contrast(rgb).enhance(1.06)
    rgb = ImageEnhance.Color(rgb).enhance(1.04)
    return rgb.convert("RGBA")


def presenter_sharpness(image: Image.Image) -> float:
    gray = image.convert("L")
    edges = gray.filter(ImageFilter.FIND_EDGES)
    return float(ImageStat.Stat(edges).var[0])


def presenter_exposure(image: Image.Image) -> float:
    """1.0 si la luminancia media está en un rango usable; baja si está quemada u oscura."""
    mean = float(ImageStat.Stat(image.convert("L")).mean[0])
    if mean < 28 or mean > 230:
        return 0.15
    if 55 <= mean <= 175:
        return 1.0
    return 0.55


def gaze_toward_camera_score(photo: Image.Image) -> float:
    """0-1: más alto cuando la cara mira de frente a la cámara, no de perfil."""
    return direct_camera_look_score(photo)


def quick_presenter_gaze(frame: Image.Image) -> float:
    """Mirada a cámara sin recortar con rembg. Si hay webcam abajo, esa cara manda."""
    rgb = frame.convert("RGB")
    width, height = rgb.size
    if width >= 640 and height >= 360:
        pip = rgb.crop((int(width * 0.30), int(height * 0.58), int(width * 0.70), height))
        if estimate_camera_gaze(pip).detected:
            return direct_camera_look_score(pip)
    if estimate_camera_gaze(rgb).detected:
        return direct_camera_look_score(rgb)
    return 0.0


def code_scene_score(frame: Image.Image) -> float:
    """Puntúa un editor con código real y descarta escritorio, ajustes o paneles ajenos."""
    rgb = frame.convert("RGB")
    width, height = rgb.size
    preview = rgb.resize((96, 54), Image.Resampling.BOX)
    blue = 0
    for y in range(54):
        for x in range(96):
            pixel = preview.getpixel((x, y))
            if not isinstance(pixel, tuple) or len(pixel) < 3:
                continue
            red, green, blue_ch = int(pixel[0]), int(pixel[1]), int(pixel[2])
            if blue_ch > red + 25 and blue_ch > green + 10 and blue_ch > 60:
                blue += 1
    # El escritorio con varias ventanas deja ver el fondo azul del sistema.
    if blue / (96 * 54) > 0.04:
        return 0.0
    panel = crop_code_panel(rgb).resize((80, 48), Image.Resampling.BOX)
    panel_blue = 0
    for y in range(48):
        for x in range(80):
            pixel = panel.getpixel((x, y))
            if not isinstance(pixel, tuple) or len(pixel) < 3:
                continue
            red, green, blue_ch = int(pixel[0]), int(pixel[1]), int(pixel[2])
            if blue_ch > red + 25 and blue_ch > green + 10 and blue_ch > 60:
                panel_blue += 1
    # Un recorte de editor es oscuro; otro panel deja ver el fondo azul.
    if panel_blue / (80 * 48) >= 0.02:
        return 0.0

    region = rgb.crop((int(width * 0.28), int(height * 0.14), int(width * 0.72), int(height * 0.55)))
    sample = region.resize((480, 240), Image.Resampling.BOX)
    syntax = 0
    bright = 0
    code_lines = 0
    starts: list[int] = []
    total = 480 * 240
    for y in range(240):
        xs: list[int] = []
        for x in range(480):
            pixel = sample.getpixel((x, y))
            if not isinstance(pixel, tuple) or len(pixel) < 3:
                continue
            red, green, blue_ch = int(pixel[0]), int(pixel[1]), int(pixel[2])
            luma = 0.299 * red + 0.587 * green + 0.114 * blue_ch
            sat = max(red, green, blue_ch) - min(red, green, blue_ch)
            if luma > 205:
                bright += 1
            if sat > 26 and 45 < luma < 215:
                syntax += 1
                xs.append(x)
        if len(xs) >= 6:
            code_lines += 1
            starts.append(min(xs))
    if bright / total > 0.25:
        return 0.0
    indent_bins = len({start // 12 for start in starts})
    syntax_ratio = syntax / total
    # Un editor de código tiene líneas con sangría distinta; una tabla no.
    return code_lines * 1.6 + indent_bins * 10 + syntax_ratio * 420


def crop_code_panel(frame: Image.Image) -> Image.Image:
    """Recorta el panel central del editor, sin chat, webcam ni barras laterales."""
    rgb = frame.convert("RGB")
    width, height = rgb.size
    # Pestañas y líneas completas, sin barra lateral, chat ni webcam.
    return rgb.crop((int(width * 0.359), int(height * 0.146), int(width * 0.735), int(height * 0.547)))


CODE_SCENE_MIN_SCORE = 120.0


def code_crop_starts_clean(frame: Image.Image) -> bool:
    """True si el recorte empieza en la barra del archivo y no a mitad de una línea."""
    panel = crop_code_panel(frame).convert("L")
    width, height = panel.size
    pixels = panel.load()
    if pixels is None:
        return False
    limit = min(40, height)
    for y in range(limit):
        bright = 0
        for x in range(0, width, 2):
            value = pixels[x, y]
            if isinstance(value, int) and value > 70:
                bright += 1
        if bright >= 60:
            return True
    return False


def score_presenter_frame(frame: Image.Image, cutout: Image.Image | None) -> float:
    """Puntúa un fotograma: persona visible, mirada a cámara, nitidez y exposición."""
    isolated = isolate_person(cutout) if cutout is not None else None
    bbox = person_bbox(isolated) if isolated is not None else None
    if bbox is None or isolated is None:
        return presenter_sharpness(frame) * 0.04 + presenter_exposure(frame) * 8

    crop = crop_presenter(frame, isolated)
    area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
    frame_area = max(1, frame.width * frame.height)
    coverage = min(1.0, area / frame_area * (6.0 if is_picture_in_picture(frame, bbox) else 1.8))
    gaze = gaze_toward_camera_score(crop)
    return (
        presenter_sharpness(crop) * 0.18
        + coverage * 70
        + presenter_exposure(crop) * 28
        + gaze * 1400
    )
