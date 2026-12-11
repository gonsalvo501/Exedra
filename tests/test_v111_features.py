import zipfile

from PySide6.QtWidgets import QApplication

from umbral import save_backup
from umbral.models import Game
from umbral.store import Store
from umbral.ui import sfx
from umbral.ui.gamepad import GamepadWatcher
from umbral.ui.pages import StatsPage
from umbral.ui.shelf import ShelfCanvas


def test_game_v111_fields_roundtrip():
    game = Game(
        id="test-v111",
        title="Bloodborne",
        system="PlayStation 4",
        system_key="ps4",
        case_color="#1d4ed8",
        disc_label_path="C:/tmp/disc.png",
        stickers=["GOTY", "Favorito"],
        save_dir="C:/tmp/saves",
    )
    restored = Game.from_dict(game.to_dict())
    assert restored.case_color == "#1d4ed8"
    assert restored.disc_label_path == "C:/tmp/disc.png"
    assert restored.stickers == ["GOTY", "Favorito"]
    assert restored.save_dir == "C:/tmp/saves"


def test_save_backup_creates_zip_prunes_and_mirrors(tmp_path, monkeypatch):
    data_root = tmp_path / "data"
    cloud_root = tmp_path / "cloud"
    src_saves = tmp_path / "game_saves"
    src_saves.mkdir()
    (src_saves / "slot1.sav").write_bytes(b"SAVE_DATA_1234")
    monkeypatch.setattr(save_backup, "data_dir", lambda: data_root)

    game = Game(id="zelda-totk", title="Tears of the Kingdom", system="Switch", system_key="switch", save_dir=str(src_saves))
    archive = save_backup.backup_game_saves(game, cloud_dir=str(cloud_root), keep_last=2)
    assert archive is not None and archive.is_file()
    with zipfile.ZipFile(archive, "r") as zf:
        assert "slot1.sav" in zf.namelist()
    cloud_copies = list((cloud_root / "UmbralSaves" / "zelda-totk").glob("*.zip"))
    assert len(cloud_copies) == 1


def test_shelf_display_modes():
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QMouseEvent

    _app = QApplication.instance() or QApplication([])
    canvas = ShelfCanvas()
    assert canvas.display_mode() == "carousel"
    canvas.set_games([
        Game(id="g1", title="Zelda", system="Ports", system_key="ports", playtime_seconds=7200),
        Game(id="g2", title="Hades", system="Steam", system_key="steam", playtime_seconds=1200),
        Game(id="g3", title="Portal", system="Steam", system_key="steam", playtime_seconds=0),
    ])
    canvas.resize(1100, 760)
    canvas.show()
    _app.processEvents()
    canvas.set_chrome_insets(200, 20, bottom=180, header=76)
    for mode in ("carousel", "shelf", "showcase", "wall"):
        canvas.set_display_mode(mode)
        assert canvas.display_mode() == mode
        canvas.repaint()

    # Check safe bounds and hover selection in wall and shelf modes
    selected_titles: list[str | None] = []
    canvas.selection_changed.connect(lambda g: selected_titles.append(g.title if g is not None else None))
    for mode in ("wall", "shelf"):
        canvas.index = 0
        canvas.set_display_mode(mode)
        canvas.repaint()
        if mode == "wall":
            for rect in canvas._mode_rects.values():
                assert rect.top() >= 96.0 - 1.0
                assert rect.bottom() <= 760.0 - 180.0 + 1.0
        else:
            # First shelf row sits strictly inside the bookcase interior
            assert canvas._mode_rects[0].top() >= 96.0 - 1.0
            assert canvas._mode_rects[0].bottom() <= 760.0 - 180.0 + 1.0
        # Inspection/flip/zoom blocked outside carousel
        canvas.toggle_flip()
        assert not canvas.is_flipped()
        canvas.set_back_zoom(True)
        assert not canvas.is_back_zoomed()

        rect_g2 = canvas._mode_rects[1]
        base_w = rect_g2.width()
        mv = QMouseEvent(QEvent.MouseMove, rect_g2.center(), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
        canvas.mouseMoveEvent(mv)
        canvas._hover_lift = 1.0
        canvas.repaint()
        assert canvas.index == 1
        assert selected_titles[-1] == "Hades"
        if mode == "wall":
            assert canvas._mode_rects[1].width() > base_w
        else:
            # In bookshelf mode, hovered case pulls forward & tilts without enlarging
            assert abs(canvas._mode_rects[1].width() - base_w) < 0.5
            # Moving cursor off any case in shelf mode deselects
            from PySide6.QtCore import QPointF
            mv_empty = QMouseEvent(QEvent.MouseMove, QPointF(1050.0, 300.0), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
            canvas.mouseMoveEvent(mv_empty)
            assert canvas.index == -1
            assert selected_titles[-1] is None
    canvas.close()


def test_sfx_material_sounds_generated():
    for kind in ("open_steelbook", "open_cartridge", "disc_spin"):
        wav = sfx._build_sound(kind)
        assert wav.startswith(b"RIFF")
        assert len(wav) > 100


def test_gamepad_device_family():
    _app = QApplication.instance() or QApplication([])
    gp = GamepadWatcher()
    gp._device_name = "Mando de PS5 (DualSense)"
    assert gp.device_family() == "ps"
    gp._device_name = "Mando de Xbox Series X|S"
    assert gp.device_family() == "xbox"


def test_stats_wrapped_refresh(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("UMBRAL_DATA_DIR", str(tmp_path))
    store = Store()
    store.games = [
        Game(id="g1", title="Elden Ring", system="PC", system_key="pc", playtime_seconds=7200, sessions=3, progress="finished"),
    ]
    page = StatsPage(store)
    from PySide6.QtWidgets import QLabel
    page.refresh()
    texts = [lbl.text() for lbl in page.wrapped_tiles[0].findChildren(QLabel)]
    assert "Elden Ring" in texts
    page.close()


def test_detect_longshot_prefers_launcher(tmp_path, monkeypatch):
    from umbral.detect import detect_longshot
    from umbral.index import FileIndex

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    launcher = tmp_path / "LongshotLauncher.exe"
    launcher.write_bytes(b"MZ" + b"\x00" * 64)
    game_exe = tmp_path / "Longshot.exe"
    game_exe.write_bytes(b"MZ" + b"\x00" * 6_000_000)
    emu = detect_longshot({}, FileIndex(), candidates=[game_exe, launcher])
    assert emu.found is True
    assert emu.executable == str(launcher)
