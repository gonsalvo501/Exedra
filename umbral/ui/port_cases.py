from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)

from ..models import Game, slugify
from ..paths import data_dir

_FONT_FAMILY_CACHE: Optional[str] = None


def _heading_font(px: int, spacing: float = 2.0) -> QFont:
    global _FONT_FAMILY_CACHE
    if _FONT_FAMILY_CACHE is None:
        ttf = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "Cinzel.ttf"
        if ttf.is_file():
            fid = QFontDatabase.addApplicationFont(str(ttf))
            fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
            _FONT_FAMILY_CACHE = fams[0] if fams else "Cinzel"
        else:
            _FONT_FAMILY_CACHE = "Cinzel"
    f = QFont(_FONT_FAMILY_CACHE)
    f.setPixelSize(px)
    f.setWeight(QFont.Bold)
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def _detect_theme(game: Game) -> str:
    text = f"{game.title} {game.executable} {game.emulator}".lower()
    if any(k in text for k in ("mario", "sm64", "luigi", "peach", "yoshi", "toad")):
        return "mario"
    if any(k in text for k in ("zelda", "hyrule", "link", "ocarina", "majora", "wind waker")):
        return "zelda"
    if any(k in text for k in ("sonic", "sega", "tails", "knuckles")):
        return "sonic"
    if any(k in text for k in ("halo", "doom", "quake", "half-life", "portal", "metroid", "star fox", "f-zero")):
        return "scifi"
    return "adaptive"


def _extract_palette(cover_path: str, theme: str, seed_text: str) -> tuple[QColor, QColor, QColor]:
    """Extract 3 harmonious colors (primary_dark, accent, secondary) from cover or theme."""
    defaults = {
        "mario": (QColor("#1a2754"), QColor("#e52521"), QColor("#facc15")),
        "zelda": (QColor("#162c22"), QColor("#d4af37"), QColor("#4ade80")),
        "sonic": (QColor("#0f2557"), QColor("#2563eb"), QColor("#facc15")),
        "scifi": (QColor("#101826"), QColor("#38bdf8"), QColor("#f59e0b")),
    }
    if cover_path and Path(cover_path).is_file():
        img = QImage(cover_path)
        if not img.isNull():
            tiny = img.scaled(24, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
            samples: list[QColor] = []
            for y in range(tiny.height()):
                for x in range(tiny.width()):
                    samples.append(tiny.pixelColor(x, y))
            # Pick saturated accent and deep primary
            vibrant = max(samples, key=lambda c: c.saturationF() * (0.4 + 0.6 * c.valueF()))
            deep = min(
                samples,
                key=lambda c: abs(c.lightnessF() - 0.18) + (0.25 if c.saturationF() < 0.12 else 0.0),
            )
            if vibrant.saturationF() > 0.22:
                primary = QColor(deep)
                if primary.lightnessF() > 0.28:
                    primary = primary.darker(190)
                if primary.lightnessF() < 0.08:
                    primary = QColor.fromHsv(vibrant.hsvHue(), min(255, int(vibrant.saturation() * 0.65)), 48)
                accent = QColor(vibrant)
                if accent.lightnessF() < 0.42:
                    accent = accent.lighter(135)
                secondary = QColor.fromHsv((accent.hsvHue() + 42) % 360, min(255, accent.saturation()), 240)
                if theme in defaults:
                    # Blend cover vibe with iconic saga accent
                    _, t_acc, t_sec = defaults[theme]
                    accent = QColor(
                        (accent.red() + t_acc.red() * 2) // 3,
                        (accent.green() + t_acc.green() * 2) // 3,
                        (accent.blue() + t_acc.blue() * 2) // 3,
                    )
                    secondary = t_sec
                return primary, accent, secondary
    if theme in defaults:
        return defaults[theme]
    hue = sum(ord(ch) for ch in (seed_text or "port")) * 37 % 360
    return (
        QColor.fromHsv(hue, 140, 44),
        QColor.fromHsv(hue, 210, 225),
        QColor.fromHsv((hue + 45) % 360, 190, 240),
    )


def _draw_star(p: QPainter, cx: float, cy: float, r_out: float, r_in: float, col: QColor) -> None:
    pts: list[QPointF] = []
    for i in range(10):
        ang = -math.pi * 0.5 + i * (math.pi / 5.0)
        r = r_out if i % 2 == 0 else r_in
        pts.append(QPointF(cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawPolygon(QPolygonF(pts))


def _draw_diamond(p: QPainter, cx: float, cy: float, rx: float, ry: float, col: QColor) -> None:
    pts = [QPointF(cx, cy - ry), QPointF(cx + rx, cy), QPointF(cx, cy + ry), QPointF(cx - rx, cy)]
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawPolygon(QPolygonF(pts))


def _draw_theme_ornaments(
    p: QPainter,
    rect: QRectF,
    theme: str,
    accent: QColor,
    secondary: QColor,
) -> None:
    p.save()
    l, t, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    if theme == "mario":
        for cx, cy in ((l + 28, t + 36), (r - 28, t + 36), (l + 24, b - 17), (r - 24, b - 17)):
            _draw_star(p, cx, cy, 9.5, 4.2, secondary)
    elif theme == "zelda":
        for cx, cy in ((l + 22, t + 22), (r - 22, t + 22), (l + 22, b - 22), (r - 22, b - 22)):
            _draw_diamond(p, cx, cy, 8.0, 12.0, secondary)
    elif theme == "sonic":
        p.setPen(QPen(secondary, 3.0))
        for cx, cy, dx, dy in ((l + 14, t + 14, 1, 1), (r - 14, t + 14, -1, 1), (l + 14, b - 14, 1, -1), (r - 14, b - 14, -1, -1)):
            p.drawLine(QPointF(cx, cy), QPointF(cx + dx * 22, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * 22))
    elif theme == "scifi":
        p.setPen(QPen(accent, 2.5))
        for cx, cy, dx, dy in ((l + 12, t + 12, 1, 1), (r - 12, t + 12, -1, 1), (l + 12, b - 12, 1, -1), (r - 12, b - 12, -1, -1)):
            p.drawLine(QPointF(cx + dx * 10, cy), QPointF(cx + dx * 28, cy))
            p.drawLine(QPointF(cx, cy + dy * 10), QPointF(cx, cy + dy * 28))
            p.drawLine(QPointF(cx + dx * 10, cy), QPointF(cx, cy + dy * 10))
    else:
        for cx, cy in ((l + 20, t + 20), (r - 20, t + 20), (l + 20, b - 20), (r - 20, b - 20)):
            _draw_diamond(p, cx, cy, 6.5, 6.5, accent)
    p.restore()


def _badge_label(game: Game, theme: str) -> str:
    emu = (game.emulator or "").strip()
    if emu:
        return emu.upper()[:14]
    if theme == "mario":
        return "SUPER MARIO 64"
    return "PC PORT"


def _draw_blue_plastic_rim(p: QPainter, w: int, h: int, art_rect: QRectF) -> None:
    """Render realistic 3D molded translucent blue plastic shell around the printed sleeve."""
    outer = QPainterPath()
    outer.addRoundedRect(QRectF(0, 0, w, h), 14.0, 14.0)
    sleeve_outer = QPainterPath()
    sleeve_outer.addRoundedRect(art_rect.adjusted(-10.0, -10.0, 10.0, 10.0), 10.0, 10.0)
    rim_path = outer.subtracted(sleeve_outer)

    # Molded blue plastic body
    blue_grad = QLinearGradient(0, 0, w, h)
    blue_grad.setColorAt(0.0, QColor("#2575fc"))
    blue_grad.setColorAt(0.35, QColor("#0e47b8"))
    blue_grad.setColorAt(0.75, QColor("#082f85"))
    blue_grad.setColorAt(1.0, QColor("#1255d1"))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(blue_grad))
    p.drawPath(rim_path)

    # Specular bevel highlight on top & left molded plastic edge
    p.setPen(QPen(QColor(190, 225, 255, 165), 2.2))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(1.5, 1.5, w - 3.0, h - 3.0), 13.0, 13.0)

    # Inner recessed shadow groove where the printed sleeve tucks under the plastic lip
    p.setPen(QPen(QColor(2, 8, 28, 210), 3.2))
    p.drawRoundedRect(art_rect.adjusted(-10.0, -10.0, 10.0, 10.0), 10.0, 10.0)
    p.setPen(QPen(QColor(135, 195, 255, 95), 1.2))
    p.drawRoundedRect(art_rect.adjusted(-12.0, -12.0, 12.0, 12.0), 11.0, 11.0)


def _render_front(
    out_path: Path,
    game: Game,
    theme: str,
    primary: QColor,
    accent: QColor,
    secondary: QColor,
) -> None:
    w, h = 512, 720
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)

    # Printed sleeve sits inside the 3D blue plastic shell
    sleeve_rect = QRectF(14.0, 14.0, w - 28.0, h - 28.0)
    art_rect = QRectF(32.0, 82.0, w - 64.0, h - 122.0)

    sleeve_path = QPainterPath()
    sleeve_path.addRoundedRect(sleeve_rect, 10.0, 10.0)
    cut_path = QPainterPath()
    cut_path.addRoundedRect(art_rect, 7.0, 7.0)
    border_path = sleeve_path.subtracted(cut_path)

    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0.0, primary.lighter(125))
    grad.setColorAt(0.5, primary)
    grad.setColorAt(1.0, primary.darker(150))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(grad))
    p.drawPath(border_path)

    # Header bar inside sleeve
    hdr = QRectF(sleeve_rect.left(), sleeve_rect.top(), sleeve_rect.width(), 68.0)
    hdr_grad = QLinearGradient(hdr.left(), hdr.top(), hdr.right(), hdr.bottom())
    hdr_grad.setColorAt(0.0, primary.darker(140))
    hdr_grad.setColorAt(0.5, accent.darker(150))
    hdr_grad.setColorAt(1.0, primary.darker(140))
    p.save()
    p.setClipPath(sleeve_path)
    p.fillRect(hdr, hdr_grad)
    p.setPen(QPen(secondary, 2.0))
    p.drawLine(QPointF(hdr.left() + 14, hdr.bottom() - 2), QPointF(hdr.right() - 14, hdr.bottom() - 2))
    p.restore()

    # Theme badge text in header
    lbl = _badge_label(game, theme)
    p.setFont(_heading_font(21, 2.5))
    p.setPen(QColor("#f8fafc"))
    p.drawText(QRectF(58, sleeve_rect.top() + 8, w - 116, 52), Qt.AlignCenter, lbl)

    # Inner metallic frame + recessed shadow around artwork cutout
    p.setPen(QPen(QColor(0, 0, 0, 150), 3.0))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(art_rect.adjusted(-1.0, -1.0, 1.0, 1.0), 8.0, 8.0)
    p.setPen(QPen(accent, 2.2))
    p.drawRoundedRect(art_rect.adjusted(-2.0, -2.0, 2.0, 2.0), 8.5, 8.5)
    p.setPen(QPen(secondary, 1.1))
    p.drawRoundedRect(art_rect.adjusted(-5.5, -5.5, 5.5, 5.5), 10.0, 10.0)

    _draw_theme_ornaments(p, sleeve_rect, theme, accent, secondary)

    # Bottom edition strip
    p.setFont(_heading_font(12, 2.6))
    p.setPen(secondary)
    p.drawText(QRectF(44, h - 38, w - 88, 22), Qt.AlignCenter, "PC PORT  ·  EDICIÓN NATIVA")

    # Outer 3D molded blue plastic rim & plastic sheen
    _draw_blue_plastic_rim(p, w, h, QRectF(24.0, 24.0, w - 48.0, h - 48.0))
    gloss = QLinearGradient(0, 0, w * 0.72, h * 0.52)
    gloss.setColorAt(0.0, QColor(255, 255, 255, 38))
    gloss.setColorAt(0.35, QColor(210, 232, 255, 14))
    gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(gloss))
    p.drawPath(border_path)
    p.end()
    img.save(str(out_path))


def _render_back(
    out_path: Path,
    game: Game,
    theme: str,
    primary: QColor,
    accent: QColor,
    secondary: QColor,
) -> None:
    w, h = 512, 720
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)

    sleeve_rect = QRectF(14.0, 14.0, w - 28.0, h - 28.0)
    win_rect = QRectF(40.0, 88.0, w - 80.0, h - 156.0)
    outer = QPainterPath()
    outer.addRoundedRect(sleeve_rect, 10.0, 10.0)
    cut = QPainterPath()
    cut.addRoundedRect(win_rect, 10.0, 10.0)
    frame = outer.subtracted(cut)

    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0.0, primary.darker(120))
    grad.setColorAt(0.5, primary)
    grad.setColorAt(1.0, primary.darker(160))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(grad))
    p.drawPath(frame)

    p.setPen(QPen(accent, 2.2))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(win_rect.adjusted(-1.5, -1.5, 1.5, 1.5), 11.0, 11.0)
    _draw_theme_ornaments(p, sleeve_rect, theme, accent, secondary)

    p.setFont(_heading_font(18, 2.0))
    p.setPen(secondary)
    p.drawText(QRectF(40, 28, w - 80, 42), Qt.AlignCenter, _badge_label(game, theme))

    _draw_blue_plastic_rim(p, w, h, QRectF(24.0, 24.0, w - 48.0, h - 48.0))
    p.end()
    img.save(str(out_path))


def _render_spine(
    out_path: Path,
    game: Game,
    theme: str,
    primary: QColor,
    accent: QColor,
    secondary: QColor,
) -> None:
    w, h = 64, 512
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)

    # Molded blue plastic outer edges + cylindrical curved spine insert
    p.fillRect(0, 0, w, h, QColor("#0a3aa8"))
    grad = QLinearGradient(4, 0, w - 4, 0)
    grad.setColorAt(0.0, primary.darker(145))
    grad.setColorAt(0.18, primary.lighter(115))
    grad.setColorAt(0.50, primary.lighter(130))
    grad.setColorAt(0.82, primary.lighter(110))
    grad.setColorAt(1.0, primary.darker(145))
    p.fillRect(4, 6, w - 8, h - 12, grad)

    # Top accent cap & theme emblem (stays strictly above 0.28 * h so _stamp_spine_title never clips it)
    p.fillRect(4, 6, w - 8, int(h * 0.23), accent.darker(130))
    p.setPen(QPen(secondary, 2.0))
    p.drawLine(6, int(h * 0.24), w - 6, int(h * 0.24))
    if theme == "mario":
        _draw_star(p, w * 0.5, h * 0.12, 15.0, 6.5, secondary)
    elif theme == "zelda":
        _draw_diamond(p, w * 0.5, h * 0.12, 10.5, 17.0, secondary)
    else:
        _draw_diamond(p, w * 0.5, h * 0.12, 11.5, 11.5, secondary)

    # Bottom PC badge
    p.fillRect(4, int(h * 0.88), w - 8, int(h * 0.11), primary.darker(160))
    p.setPen(QPen(accent, 1.5))
    p.drawLine(6, int(h * 0.88), w - 6, int(h * 0.88))
    p.setFont(_heading_font(13, 1.0))
    p.setPen(QColor("#f8fafc"))
    p.drawText(QRectF(0, h * 0.89, w, h * 0.09), Qt.AlignCenter, "PC")

    # Glossy blue plastic edge highlights on spine borders
    p.setPen(QPen(QColor(135, 195, 255, 145), 1.5))
    p.drawLine(2, 4, 2, h - 4)
    p.setPen(QPen(QColor(4, 16, 56, 190), 1.5))
    p.drawLine(w - 2, 4, w - 2, h - 4)
    p.end()
    img.save(str(out_path))


def _render_right(out_path: Path, primary: QColor, accent: QColor) -> None:
    w, h = 40, 512
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    # Translucent royal-blue molded plastic right edge with recessed thumb-notch clasp
    grad = QLinearGradient(0, 0, w, 0)
    grad.setColorAt(0.0, QColor("#185ad9"))
    grad.setColorAt(0.30, QColor("#0d42b0"))
    grad.setColorAt(0.75, QColor("#072a7a"))
    grad.setColorAt(1.0, QColor("#1a63eb"))
    p.fillRect(0, 0, w, h, grad)
    # Specular plastic ridge
    p.setPen(QPen(QColor(190, 225, 255, 140), 1.5))
    p.drawLine(4, 6, 4, h - 6)
    p.drawLine(w - 4, 6, w - 4, h - 6)
    # Finger clasp indentation
    clasp = QRectF(8.0, 176.0, w - 16.0, 160.0)
    c_grad = QLinearGradient(clasp.left(), clasp.top(), clasp.right(), clasp.top())
    c_grad.setColorAt(0.0, QColor("#041645"))
    c_grad.setColorAt(0.5, QColor("#092b78"))
    c_grad.setColorAt(1.0, QColor("#041645"))
    p.setPen(QPen(QColor(120, 185, 255, 95), 1.0))
    p.setBrush(c_grad)
    p.drawRoundedRect(clasp, 4.0, 4.0)
    p.end()
    img.save(str(out_path))


def ensure_port_case_templates(game: Game) -> tuple[str, QColor, QColor]:
    """Generate and cache game-adaptive custom case PNGs for any native Port without static art."""
    theme = _detect_theme(game)
    key = slugify(f"port-{game.id or game.title}")
    cases_dir = data_dir() / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    front_path = cases_dir / f"{key}.png"
    back_path = cases_dir / f"{key}_back.png"
    spine_path = cases_dir / f"{key}_spine.png"
    right_path = cases_dir / f"{key}_right.png"

    cover = (getattr(game, "cover_path", "") or "").strip()
    primary, accent, secondary = _extract_palette(cover, theme, game.title or game.id)

    if not (front_path.is_file() and back_path.is_file() and spine_path.is_file() and right_path.is_file()):
        _render_front(front_path, game, theme, primary, accent, secondary)
        _render_back(back_path, game, theme, primary, accent, secondary)
        _render_spine(spine_path, game, theme, primary, accent, secondary)
        _render_right(right_path, primary, accent)

    return key, primary, accent
