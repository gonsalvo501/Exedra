from datetime import datetime

from PySide6.QtWidgets import QApplication

from umbral.models import Game
from umbral.store import Store
from umbral.ui.pages import HeatmapWidget, StatsPage
from umbral.ui.wrapped_dialog import AnnualSummaryDialog


def test_year_stats_exact_minutes_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("UMBRAL_DATA_DIR", str(tmp_path))
    store = Store()
    yr = datetime.now().year
    g1 = Game(
        id="tp",
        title="Twilight Princess",
        system="Ports",
        system_key="ports",
        genre="Action, Adventure",
        playtime_seconds=214 * 60 + 45,
        sessions=2,
        last_played=f"{yr}-05-10T18:30:00",
    )
    g2 = Game(
        id="ds",
        title="Dark Souls",
        system="Steam",
        system_key="steam",
        genre="RPG",
        playtime_seconds=65 * 60 + 20,
        sessions=1,
        session_history=[
            {"started_at": f"{yr}-05-11T22:00:00", "ended_at": f"{yr}-05-11T23:05:20", "duration": 65 * 60 + 20}
        ],
    )
    store.games = [g1, g2]

    ys = store.year_stats(year=yr)
    assert ys["total_seconds"] == (214 * 60 + 45) + (65 * 60 + 20)
    assert ys["total_minutes"] == ys["total_seconds"] // 60
    assert ys["top_games"][0][0].id == "tp"
    assert ys["best_month"] == "Mayo"
    assert ys["streak_days"] == 2
    assert ys["using_library_fallback"] is True


def test_annual_summary_dialog_slides_and_navigation(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("UMBRAL_DATA_DIR", str(tmp_path))
    store = Store()
    store.games = [
        Game(id="g1", title="Zelda OoT", system="Ports", system_key="ports", playtime_seconds=3600, sessions=1)
    ]
    dlg = AnnualSummaryDialog(store)
    assert dlg.windowTitle() == "Tu Año en Exedra"
    assert dlg.stack.count() == 7
    assert dlg._slide_index == 0
    dlg.go(1)
    assert dlg._slide_index == 1
    dlg.go(-1)
    assert dlg._slide_index == 0
    dlg.close()


def test_stats_page_heatmap_and_monthly_bars(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("UMBRAL_DATA_DIR", str(tmp_path))
    store = Store()
    store.games = [
        Game(
            id="g1",
            title="Elden Ring",
            system="PC",
            system_key="pc",
            playtime_seconds=5400,
            sessions=1,
            session_history=[{"started_at": "2026-06-01T16:00:00", "ended_at": "2026-06-01T17:30:00", "duration": 5400}],
        )
    ]
    page = StatsPage(store)
    page.refresh()
    assert isinstance(page.heatmap, HeatmapWidget)
    assert "Horario favorito:" in page.habit_label.text()
    page.close()


def test_new_sober_themes_registered_without_duplicates():
    from umbral.ui.style import STYLE_BY_KEY, STYLES

    for key in ("museum", "swiss", "leather"):
        assert key in STYLE_BY_KEY
    assert len({s.bg for s in STYLES}) == len(STYLES)


def test_uninstalled_game_preserved_in_stats(tmp_path, monkeypatch):
    monkeypatch.setenv("UMBRAL_DATA_DIR", str(tmp_path))
    store = Store()
    g = Game(
        id="uninstalled-100h",
        title="The Witcher 3",
        system="Steam",
        system_key="steam",
        playtime_seconds=100 * 3600,
        sessions=25,
        last_played="2026-04-12T20:00:00",
    )
    store.games = [g]
    store.save_library()
    # Now uninstall / remove from active library
    store.games = []
    store.save_library()

    st = store.stats()
    assert st["total_seconds"] == 100 * 3600
    assert st["archived_count"] == 1
    ys = store.year_stats(year=None)
    assert ys["total_minutes"] == 100 * 60
    assert ys["top_games"][0][0].title == "The Witcher 3"
