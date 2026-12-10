from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEasingCurve, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..store import Store, format_seconds
from .ost import OstPlayer
from .sfx import play_ui_sound
from .style import active as active_style
from .widgets import CoverArt


def _theme_gradients() -> tuple[tuple[str, str, str], ...]:
    s = active_style()
    return (
        (s.bg, s.surface, s.surface_3),
        (s.surface, s.surface_2, s.bg),
        (s.bg, s.surface_2, s.surface_3),
        (s.surface_2, s.surface, s.bg),
        (s.bg, s.surface_3, s.surface),
        (s.surface, s.bg, s.surface_2),
        (s.bg, s.surface, s.surface_2),
    )


class _StoryCanvas(QFrame):
    """Vibrant gradient backdrop container for each slide of Tu Año en Umbral."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._colors = _theme_gradients()[0]

    def set_gradient(self, colors: tuple[str, str, str]) -> None:
        self._colors = colors
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        s = active_style()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        grad = QLinearGradient(0, 0, self.width(), self.height())
        grad.setColorAt(0.0, QColor(self._colors[0]))
        grad.setColorAt(0.5, QColor(self._colors[1]))
        grad.setColorAt(1.0, QColor(self._colors[2]))
        p.setBrush(grad)
        border_col = QColor(s.border)
        border_col.setAlpha(190)
        p.setPen(QPen(border_col, 1.2))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 16, 16)
        p.end()


class _MonthlyBarsWidget(QWidget):
    """Compact month-by-month comparison bar chart for Slide 5 & StatsPage."""

    def __init__(self, months: list[int], labels: list[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._months = list(months or [0] * 12)
        self._labels = list(labels or [])
        self.setMinimumHeight(140)

    def set_data(self, months: list[int], labels: list[str]) -> None:
        self._months = list(months or [0] * 12)
        self._labels = list(labels or [])
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()
        n = max(1, len(self._months))
        peak = max(1, max(self._months))
        col_w = w / n
        bar_area_h = max(24.0, h - 26.0)
        s = active_style()
        for i, val in enumerate(self._months):
            frac = val / peak if val > 0 else 0.0
            bh = max(4.0 if val > 0 else 2.0, frac * (bar_area_h - 8.0))
            bx = i * col_w + col_w * 0.18
            bw = max(6.0, col_w * 0.64)
            by = bar_area_h - bh
            p.setPen(Qt.NoPen)
            if val == peak and val > 0:
                col = QColor(s.accent)
            elif val > 0:
                col = QColor(s.accent_2)
                col.setAlpha(155)
            else:
                col = QColor(s.border_soft)
                col.setAlpha(110)
            p.setBrush(col)
            p.drawRoundedRect(int(bx), int(by), int(bw), int(bh), 4, 4)
            p.setPen(QColor(s.muted))
            p.setFont(QFont("Segoe UI", 8, QFont.Bold))
            lbl = (self._labels[i][:3] if i < len(self._labels) else str(i + 1)).upper()
            p.drawText(int(i * col_w), int(bar_area_h + 2), int(col_w), 20, Qt.AlignCenter, lbl)
        p.end()


class AnnualSummaryDialog(QDialog):
    """Interactive Spotify-Wrapped-style 7-slide Stories experience: 'Tu Año en Umbral'."""

    def __init__(self, store: Store, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.store = store
        self._current_year = datetime.now().year
        self._slide_index = 0
        self._paused = False
        self._auto_ticks = 0
        self._ost = OstPlayer(self)
        self._count_anim: Optional[QVariantAnimation] = None
        self._intro_value_lbl: Optional[QLabel] = None
        self._stats: dict = {}

        self.setWindowTitle("Tu Año en Umbral")
        self.setModal(True)
        self.resize(520, 760)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        # Top controls: Period selector + Sound + Export + Close
        ctrl = QHBoxLayout()
        ctrl.setSpacing(8)
        self.period_combo = QComboBox()
        self.period_combo.addItem(f"Año {self._current_year}", self._current_year)
        self.period_combo.addItem("Histórico completo", None)
        self.period_combo.currentIndexChanged.connect(self._reload_period)
        ctrl.addWidget(self.period_combo)
        ctrl.addStretch(1)

        self.mute_btn = QPushButton("🔊 OST")
        self.mute_btn.setObjectName("ghost")
        self.mute_btn.setCursor(Qt.PointingHandCursor)
        self.mute_btn.clicked.connect(self._toggle_mute)
        ctrl.addWidget(self.mute_btn)

        self.pause_btn = QPushButton("⏸")
        self.pause_btn.setObjectName("ghost")
        self.pause_btn.setCursor(Qt.PointingHandCursor)
        self.pause_btn.setToolTip("Pausar / reanudar avance automático")
        self.pause_btn.clicked.connect(self._toggle_pause)
        ctrl.addWidget(self.pause_btn)

        export_slide = QPushButton("Guardar PNG")
        export_slide.setObjectName("ghost")
        export_slide.setCursor(Qt.PointingHandCursor)
        export_slide.clicked.connect(self._export_current_png)
        ctrl.addWidget(export_slide)
        outer.addLayout(ctrl)

        # Vibrant Story Card (9:16 feel)
        self.story = _StoryCanvas(self)
        story_lay = QVBoxLayout(self.story)
        story_lay.setContentsMargins(20, 16, 20, 18)
        story_lay.setSpacing(10)

        # Segmented progress bars
        bars_row = QHBoxLayout()
        bars_row.setSpacing(4)
        self._bars: list[QProgressBar] = []
        s = active_style()
        for _ in range(7):
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setTextVisible(False)
            bar.setFixedHeight(3)
            bar.setStyleSheet(
                f"QProgressBar {{ background: {s.border_soft}; border: none; border-radius: 2px; }}"
                f"QProgressBar::chunk {{ background: {s.accent}; border-radius: 2px; }}"
            )
            bars_row.addWidget(bar, 1)
            self._bars.append(bar)
        story_lay.addLayout(bars_row)

        hdr = QHBoxLayout()
        self.hdr_title = QLabel(f"TU AÑO EN UMBRAL · {self._current_year}")
        self.hdr_title.setStyleSheet(f"color: {s.muted}; font-size: 11px; font-weight: 800; letter-spacing: 1.2px;")
        self.hdr_idx = QLabel("1 / 7")
        self.hdr_idx.setStyleSheet(
            f"color: {s.accent_2}; background: {s.surface_3}; border: 1px solid {s.border}; "
            "padding: 2px 9px; border-radius: 9px; font-size: 11px; font-weight: 700;"
        )
        hdr.addWidget(self.hdr_title)
        hdr.addStretch(1)
        hdr.addWidget(self.hdr_idx)
        story_lay.addLayout(hdr)

        self.fallback_note = QLabel("")
        self.fallback_note.setStyleSheet("color: rgba(253,230,138,220); font-size: 10px;")
        self.fallback_note.setWordWrap(True)
        self.fallback_note.hide()
        story_lay.addWidget(self.fallback_note)

        self.stack = QStackedWidget()
        story_lay.addWidget(self.stack, 1)

        outer.addWidget(self.story, 1)

        nav = QHBoxLayout()
        nav.setSpacing(10)
        self.prev_btn = QPushButton("◀ Anterior")
        self.prev_btn.setObjectName("ghost")
        self.prev_btn.clicked.connect(lambda: self.go(-1))
        self.next_btn = QPushButton("Siguiente ▶")
        self.next_btn.setObjectName("primary")
        self.next_btn.clicked.connect(lambda: self.go(1))
        close_btn = QPushButton("Cerrar")
        close_btn.setObjectName("ghost")
        close_btn.clicked.connect(self.accept)
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.next_btn, 1)
        nav.addWidget(close_btn)
        outer.addLayout(nav)

        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(80)
        self._auto_timer.timeout.connect(self._tick_auto)

        self._reload_period()
        self._auto_timer.start()

    def _reload_period(self) -> None:
        year = self.period_combo.currentData()
        self._stats = self.store.year_stats(year=year)
        label = str(year) if year is not None else "HISTÓRICO"
        self.hdr_title.setText(f"TU AÑO EN UMBRAL · {label}")
        if year is not None and self._stats.get("using_library_fallback"):
            self.fallback_note.setText(
                "Nota: algunos juegos (como Steam) no tienen sesiones fechadas; se usan los totales exactos registrados."
            )
            self.fallback_note.show()
        else:
            self.fallback_note.hide()

        while self.stack.count() > 0:
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()

        for builder in (
            self._slide_intro,
            self._slide_top_games,
            self._slide_systems,
            self._slide_archetype,
            self._slide_months_streak,
            self._slide_achievements,
            self._slide_summary_card,
        ):
            self.stack.addWidget(builder())

        top_games = self._stats.get("top_games") or []
        if top_games:
            top_ost = (getattr(top_games[0][0], "ost_path", "") or "").strip()
            if top_ost:
                self._ost.play_file(top_ost)

        self._show_slide(0)

    def _slide_container(self) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 10, 4, 6)
        lay.setSpacing(10)
        return w, lay

    def _kicker(self, text: str) -> QLabel:
        s = active_style()
        lbl = QLabel(text.upper())
        lbl.setStyleSheet(f"color: {s.muted}; font-size: 11px; font-weight: 800; letter-spacing: 1.5px;")
        return lbl

    def _headline(self, text: str, size: int = 38) -> QLabel:
        s = active_style()
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        h_font = s.heading_font or "Cinzel"
        lbl.setStyleSheet(f'font-family: "{h_font}"; color: {s.accent_2}; font-size: {size}px; font-weight: 700;')
        return lbl

    def _fact_box(self, text: str) -> QLabel:
        s = active_style()
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            f"color: {s.text}; background: {s.surface_2}; border: 1px solid {s.border}; "
            "border-radius: 10px; padding: 12px 14px; font-size: 13px;"
        )
        return lbl

    def _slide_intro(self) -> QWidget:
        w, lay = self._slide_container()
        lay.addStretch(1)
        lay.addWidget(self._kicker("Tu tiempo total de juego"))
        total_min = int(self._stats.get("total_minutes", 0))
        self._intro_value_lbl = self._headline(f"{total_min} min", 48)
        lay.addWidget(self._intro_value_lbl)
        total_sec = int(self._stats.get("total_seconds", 0))
        s = active_style()
        sub = QLabel(
            f"Equivale a {format_seconds(total_sec)} repartidos en {self._stats.get('games_played', 0)} juegos "
            f"y {self._stats.get('sessions', 0)} sesiones."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color: {s.text}; font-size: 15px;")
        lay.addWidget(sub)
        lay.addWidget(self._fact_box(f"💡 {self._stats.get('fun_fact', '')}"))
        lay.addStretch(1)
        return w

    def _slide_top_games(self) -> QWidget:
        w, lay = self._slide_container()
        lay.addWidget(self._kicker("Tu Podio · Top 5 Juegos"))
        top = self._stats.get("top_games") or []
        total_sec = max(1, int(self._stats.get("total_seconds", 1)))
        if not top:
            lay.addWidget(self._headline("Aún sin partidas", 28))
            lay.addStretch(1)
            return w

        s = active_style()
        for idx, (game, sec) in enumerate(top, 1):
            card = QFrame()
            card.setStyleSheet(f"background: {s.surface_2}; border: 1px solid {s.border_soft}; border-radius: 11px;")
            row = QHBoxLayout(card)
            row.setContentsMargins(10, 8, 12, 8)
            row.setSpacing(10)
            rank = QLabel(f"#{idx}")
            rank.setFixedWidth(26)
            rank.setStyleSheet(f"color: {s.accent}; font-size: 15px; font-weight: 900;")
            row.addWidget(rank)
            row.addWidget(CoverArt(game, width=36, height=48))
            info = QVBoxLayout()
            info.setSpacing(2)
            t = QLabel(game.title)
            t.setStyleSheet(f"color: {s.text}; font-size: 13px; font-weight: 700;")
            pct = int(round((sec / total_sec) * 100))
            m = QLabel(f"{game.system} · {pct}% del total")
            m.setStyleSheet(f"color: {s.muted}; font-size: 11px;")
            info.addWidget(t)
            info.addWidget(m)
            row.addLayout(info, 1)
            mins = QLabel(f"{sec // 60} min")
            mins.setStyleSheet(f"color: {s.accent_2}; font-size: 13px; font-weight: 800;")
            row.addWidget(mins)
            lay.addWidget(card)

        l_sec = int(self._stats.get("longest_session_seconds", 0))
        if l_sec > 0:
            lay.addWidget(
                self._fact_box(
                    f"⏱️ Tu sesión más larga: {format_seconds(l_sec)} en {self._stats.get('longest_session_title', '')}."
                )
            )
        lay.addStretch(1)
        return w

    def _slide_systems(self) -> QWidget:
        w, lay = self._slide_container()
        lay.addStretch(1)
        lay.addWidget(self._kicker("Tu Consola / Sistema Rey"))
        systems: dict[str, int] = self._stats.get("systems") or {}
        total_sec = max(1, int(self._stats.get("total_seconds", 1)))
        if systems:
            top_sys, top_sec = max(systems.items(), key=lambda kv: kv[1])
            pct = int(round((top_sec / total_sec) * 100))
            lay.addWidget(self._headline(top_sys, 38))
            lay.addWidget(self._fact_box(f"Representa el {pct}% de tu tiempo ({top_sec // 60} min exactos)."))
            s = active_style()
            for name, sec in sorted(systems.items(), key=lambda kv: kv[1], reverse=True)[:4]:
                lbl = QLabel(f"{name}: {format_seconds(sec)} ({sec // 60} min)")
                lbl.setStyleSheet(f"color: {s.text}; font-size: 13px; font-weight: 600;")
                lay.addWidget(lbl)
        else:
            lay.addWidget(self._headline("Sin sistemas aún", 30))
        lay.addStretch(1)
        return w

    def _slide_archetype(self) -> QWidget:
        w, lay = self._slide_container()
        lay.addStretch(1)
        lay.addWidget(self._kicker("Tu Personalidad Gamer"))
        lay.addWidget(self._headline(self._stats.get("archetype", "Explorador del Umbral"), 34))
        genres: dict[str, int] = self._stats.get("genres") or {}
        if genres:
            top_genres = ", ".join(g for g, _ in sorted(genres.items(), key=lambda kv: kv[1], reverse=True)[:3])
            lay.addWidget(self._fact_box(f"🎭 Tus géneros dominantes: {top_genres}."))
        fav_slot = self._stats.get("favorite_slot", "Tarde")
        lay.addWidget(self._fact_box(f"🌙 Tu horario favorito para jugar: {fav_slot}."))
        lay.addStretch(1)
        return w

    def _slide_months_streak(self) -> QWidget:
        w, lay = self._slide_container()
        lay.addWidget(self._kicker("Comparativa Mes a Mes y Racha"))
        lay.addWidget(self._headline(f"Mes rey: {self._stats.get('best_month', '—')}", 30))
        chart = _MonthlyBarsWidget(self._stats.get("months", [0] * 12), self._stats.get("month_names", []))
        lay.addWidget(chart)
        streak = int(self._stats.get("streak_days", 0))
        days_active = len(self._stats.get("day_counts") or {})
        lay.addWidget(
            self._fact_box(
                f"🔥 Racha máxima: {streak} día(s) seguidos · Días activos registrados: {days_active}."
            )
        )
        lay.addStretch(1)
        return w

    def _slide_achievements(self) -> QWidget:
        w, lay = self._slide_container()
        lay.addStretch(1)
        lay.addWidget(self._kicker("Logros y Juegos Terminados"))
        finished = int(self._stats.get("finished_count", 0))
        ach_u = int(self._stats.get("achievements_unlocked", 0))
        ach_t = int(self._stats.get("achievements_total", 0))
        lay.addWidget(self._headline(f"{finished} completados", 38))
        if ach_t > 0:
            lay.addWidget(self._fact_box(f"🏆 Logros desbloqueados: {ach_u} / {ach_t} en tu biblioteca."))
        else:
            lay.addWidget(self._fact_box("🏆 Sincroniza logros de Steam o RetroAchievements en Ajustes para verlos aquí."))
        lay.addStretch(1)
        return w

    def _slide_summary_card(self) -> QWidget:
        w, lay = self._slide_container()
        lay.addWidget(self._kicker("Tarjeta Resumen · Lista para compartir"))
        top = self._stats.get("top_games") or []
        top_name = top[0][0].title if top else "—"
        top_min = f"{top[0][1] // 60} min" if top else "0 min"
        systems: dict[str, int] = self._stats.get("systems") or {}
        top_sys = max(systems.items(), key=lambda kv: kv[1])[0] if systems else "—"

        items = [
            ("Tiempo total", f"{format_seconds(int(self._stats.get('total_seconds', 0)))} ({self._stats.get('total_minutes', 0)} min)"),
            ("Juego #1", f"{top_name} ({top_min})"),
            ("Sistema Rey", top_sys),
            ("Arquetipo", self._stats.get("archetype", "Explorador del Umbral")),
            ("Mes rey / Racha", f"{self._stats.get('best_month', '—')} · {self._stats.get('streak_days', 0)} días"),
            ("Completados", str(self._stats.get("finished_count", 0))),
        ]
        s = active_style()
        for k, v in items:
            row_f = QFrame()
            row_f.setStyleSheet(f"background: {s.surface_2}; border: 1px solid {s.border_soft}; border-radius: 10px;")
            hl = QHBoxLayout(row_f)
            hl.setContentsMargins(12, 8, 12, 8)
            kl = QLabel(k)
            kl.setStyleSheet(f"color: {s.muted}; font-size: 12px;")
            vl = QLabel(v)
            vl.setStyleSheet(f"color: {s.accent_2}; font-size: 13px; font-weight: 800;")
            hl.addWidget(kl)
            hl.addStretch(1)
            hl.addWidget(vl)
            lay.addWidget(row_f)
        lay.addStretch(1)
        return w

    def _show_slide(self, idx: int) -> None:
        self._slide_index = max(0, min(6, idx))
        self._auto_ticks = 0
        self.stack.setCurrentIndex(self._slide_index)
        grads = _theme_gradients()
        self.story.set_gradient(grads[self._slide_index % len(grads)])
        self.hdr_idx.setText(f"{self._slide_index + 1} / 7")
        for i, bar in enumerate(self._bars):
            bar.setValue(100 if i < self._slide_index else 0)
        self.prev_btn.setEnabled(self._slide_index > 0)
        self.next_btn.setText("Finalizar" if self._slide_index == 6 else "Siguiente ▶")
        if self._slide_index == 0 and self._intro_value_lbl is not None:
            target = int(self._stats.get("total_minutes", 0))
            if self._count_anim is not None:
                self._count_anim.stop()
            anim = QVariantAnimation(self)
            anim.setDuration(680)
            anim.setStartValue(0)
            anim.setEndValue(target)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.valueChanged.connect(lambda v: self._intro_value_lbl and self._intro_value_lbl.setText(f"{int(v)} min"))
            self._count_anim = anim
            anim.start()

    def go(self, delta: int) -> None:
        nxt = self._slide_index + delta
        if nxt >= 7:
            self.accept()
            return
        if nxt < 0:
            return
        play_ui_sound("step")
        self._show_slide(nxt)

    def _tick_auto(self) -> None:
        if self._paused or self._slide_index >= 6:
            return
        self._auto_ticks += 1
        pct = min(100, int((self._auto_ticks / 75.0) * 100))
        self._bars[self._slide_index].setValue(pct)
        if self._auto_ticks >= 75:
            self.go(1)

    def _toggle_pause(self) -> None:
        self._paused = not self._paused
        self.pause_btn.setText("▶" if self._paused else "⏸")

    def _toggle_mute(self) -> None:
        muted = self._ost.toggle_mute()
        self.mute_btn.setText("🔇 OST" if muted else "🔊 OST")

    def _export_current_png(self) -> None:
        was_paused = self._paused
        self._paused = True
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar Tu Año en Umbral",
            str(Path.home() / "Downloads" / "Tu_Ano_en_Umbral.png"),
            "Imagen PNG (*.png)",
        )
        if path:
            self.story.grab().save(path, "PNG")
        self._paused = was_paused

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.story.geometry().contains(event.pos()):
            if event.pos().x() < self.width() * 0.35:
                self.go(-1)
            else:
                self.go(1)
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Right, Qt.Key_Space):
            self.go(1)
            return
        if event.key() == Qt.Key_Left:
            self.go(-1)
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._auto_timer.stop()
        self._ost.stop()
        super().closeEvent(event)
