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

    # Outer bezel frame with transparent center cutout for cover artwork
    art_rect = QRectF(26.0, 74.0, w - 52.0, h - 108.0)
    frame_path = QPainterPath()
    frame_path.addRoundedRect(QRectF(0, 0, w, h), 14.0, 14.0)
    cut_path = QPainterPath()
    cut_path.addRoundedRect(art_rect, 8.0, 8.0)
    border_path = frame_path.subtracted(cut_path)

    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0.0, primary.lighter(125))
    grad.setColorAt(0.5, primary)
    grad.setColorAt(1.0, primary.darker(145))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(grad))
    p.drawPath(border_path)

    # Header bar
    hdr = QRectF(0, 0, w, 74.0)
    hdr_grad = QLinearGradient(0, 0, w, 74.0)
    hdr_grad.setColorAt(0.0, primary.darker(135))
    hdr_grad.setColorAt(0.5, accent.darker(150))
    hdr_grad.setColorAt(1.0, primary.darker(135))
    p.fillRect(hdr, hdr_grad)
    p.setPen(QPen(secondary, 2.2))
    p.drawLine(QPointF(18, 72), QPointF(w - 18, 72))

    # Theme badge text in header
    lbl = _badge_label(game, theme)
    p.setFont(_heading_font(22, 2.5))
    p.setPen(QColor("#f8fafc"))
    p.drawText(QRectF(56, 12, w - 112, 50), Qt.AlignCenter, lbl)

    # Inner metallic frame around artwork cutout
    p.setPen(QPen(accent, 2.4))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(art_rect.adjusted(-1.5, -1.5, 1.5, 1.5), 9.0, 9.0)
    p.setPen(QPen(secondary, 1.2))
    p.drawRoundedRect(art_rect.adjusted(-5.5, -5.5, 5.5, 5.5), 11.0, 11.0)

    _draw_theme_ornaments(p, QRectF(0, 0, w, h), theme, accent, secondary)

    # Bottom edition strip
    p.setFont(_heading_font(13, 2.8))
    p.setPen(secondary)
    p.drawText(QRectF(42, h - 30, w - 84, 24), Qt.AlignCenter, "PC PORT  ·  EDICIÓN NATIVA")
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

    # Full back sleeve with transparent center window (x=36..476, y=82..656) for synopsis
    win_rect = QRectF(36.0, 82.0, w - 72.0, h - 146.0)
    outer = QPainterPath()
    outer.addRoundedRect(QRectF(0, 0, w, h), 14.0, 14.0)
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
    _draw_theme_ornaments(p, QRectF(0, 0, w, h), theme, accent, secondary)

    p.setFont(_heading_font(18, 2.0))
    p.setPen(secondary)
    p.drawText(QRectF(36, 22, w - 72, 42), Qt.AlignCenter, _badge_label(game, theme))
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

    grad = QLinearGradient(0, 0, w, 0)
    grad.setColorAt(0.0, primary.darker(135))
    grad.setColorAt(0.5, primary.lighter(115))
    grad.setColorAt(1.0, primary.darker(135))
    p.fillRect(0, 0, w, h, grad)

    # Top accent cap & theme emblem (stays strictly above 0.28 * h so _stamp_spine_title never clips it)
    p.fillRect(0, 0, w, int(h * 0.24), accent.darker(130))
    p.setPen(QPen(secondary, 2.0))
    p.drawLine(4, int(h * 0.24), w - 4, int(h * 0.24))
    if theme == "mario":
        _draw_star(p, w * 0.5, h * 0.12, 16.0, 7.0, secondary)
    elif theme == "zelda":
        _draw_diamond(p, w * 0.5, h * 0.12, 11.0, 18.0, secondary)
    else:
        _draw_diamond(p, w * 0.5, h * 0.12, 12.0, 12.0, secondary)

    # Bottom PC badge
    p.fillRect(0, int(h * 0.88), w, int(h * 0.12), primary.darker(160))
    p.setPen(QPen(accent, 1.5))
    p.drawLine(4, int(h * 0.88), w - 4, int(h * 0.88))
    p.setFont(_heading_font(13, 1.0))
    p.setPen(QColor("#f8fafc"))
    p.drawText(QRectF(0, h * 0.89, w, h * 0.10), Qt.AlignCenter, "PC")
    p.end()
    img.save(str(out_path))


def _render_right(out_path: Path, primary: QColor, accent: QColor) -> None:
    w, h = 40, 512
    img = QImage(w, h, QImage.Format_RGBA8888)
    img.fill(Qt.transparent)
    p = QPainter(img)
    grad = QLinearGradient(0, 0, w, 0)
    grad.setColorAt(0.0, primary.darker(140))
    grad.setColorAt(0.5, primary)
    grad.setColorAt(1.0, primary.darker(150))
    p.fillRect(0, 0, w, h, grad)
    p.fillRect(w // 2 - 4, 160, 8, 192, accent.darker(130))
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
