from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path
from typing import Any

from . import __version__
from .models import Game, now_iso
from .paths import (
    backdrops_dir,
    backups_dir,
    covers_dir,
    data_dir,
    library_file,
    manuals_dir,
    path_key as _path_key,
    playtime_file,
    settings_file,
    usage_file,
)
from .profiles import profile_for_emulator
from .relink import is_installed
from .rom_rules import is_ambiguous, is_compatible_rom, plausible

BACKUP_COUNT = 3

DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "first_run": True,
    "accent": "#C9A45F",
    "style": "souls",
    "scan_folders": [],
    "emulator_paths": {},
    "custom_emulators": [],
    "hidden_games": [],
    "hidden_paths": [],
    "detection_version": 0,
    "sound": False,
    "update_dismissed_version": "",
    "library_view": "shelf",
    "hide_demos": False,
    "shelf_halo": True,
    "reduce_animations": False,
    "custom_collections": [],
}


def _backup_paths(path: Path) -> list[Path]:
    return [
        path.with_name(f"{path.name}.bak{index}")
        for index in range(1, BACKUP_COUNT + 1)
    ]


def _read_json(path: Path, default: Any) -> tuple[Any, Path | None]:
    if path.is_file():
        try:
            with path.open("r", encoding="utf-8") as handle:
                return json.load(handle), None
        except (OSError, ValueError):
            try:
                shutil.copy2(path, path.with_name(f"{path.name}.corrupt"))
            except OSError:
                pass
    for backup in _backup_paths(path):
        try:
            with backup.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        try:
            shutil.copy2(backup, path)
        except OSError:
            pass
        return data, backup
    return default, None


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    backups = _backup_paths(path)
    if path.is_file():
        valid = True
        try:
            with path.open("r", encoding="utf-8") as handle:
                json.load(handle)
        except (OSError, ValueError):
            valid = False
        if valid:
            for index in range(len(backups) - 1, 0, -1):
                source = backups[index - 1]
                target = backups[index]
                if source.is_file():
                    try:
                        os.replace(source, target)
                    except OSError:
                        pass
            try:
                shutil.copy2(path, backups[0])
            except OSError:
                pass
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


class Store:
    def __init__(self) -> None:
        loaded, settings_backup = _read_json(settings_file(), {})
        if not isinstance(loaded, dict):
            loaded = {}
        self.settings: dict[str, Any] = {**copy.deepcopy(DEFAULT_SETTINGS), **loaded}
        self.recovery_notice = ""
        if settings_backup is not None:
            self.recovery_notice = (
                f"settings.json restaurado desde {settings_backup.name}."
            )
        if str(self.settings.get("accent", "")).upper() == "#E9B949":
            self.settings["accent"] = "#C9A45F"
        self.settings.setdefault("emulator_paths", {})
        self.settings.setdefault("custom_emulators", [])
        self.settings.setdefault("scan_folders", [])
        self.settings.setdefault("hidden_games", [])
        self.settings.setdefault("hidden_paths", [])
        self.games: list[Game] = []
        self._load_library()
        self._record_usage_session()

    def _record_usage_session(self) -> None:
        try:
            path = usage_file()
            data, _ = _read_json(path, {})
            if not isinstance(data, dict):
                data = {}
            versions = list(data.get("versions_used", []))
            if __version__ not in versions:
                versions.append(__version__)
            data["versions_used"] = versions
            data["last_version"] = __version__
            data["last_opened_at"] = now_iso()
            data["app_launches"] = int(data.get("app_launches", 0) or 0) + 1
            data["total_games"] = len(self.games)
            _write_json(path, data)
        except OSError:
            pass

    def _load_library(self) -> None:
        raw, library_backup = _read_json(library_file(), {"games": []})
        if library_backup is not None:
            note = f"library.json restaurado desde {library_backup.name}."
            self.recovery_notice = f"{self.recovery_notice} {note}".strip()
        games = raw.get("games", []) if isinstance(raw, dict) else []
        self.games = [Game.from_dict(item) for item in games if isinstance(item, dict)]
        for game in self.games:
            if game.source == "steam":
                game.system = "Steam"
                game.system_key = "steam"
                game.subtitle = "Steam"
            elif game.source == "epic":
                game.system = "Epic Games"
                game.system_key = "epic"
                game.subtitle = "Epic Games"
            elif game.source == "gog":
                game.system = "GOG"
                game.system_key = "gog"
                game.subtitle = "GOG"
            elif game.source == "standalone" and game.subtitle == "PC · Steam":
                game.subtitle = "PC"
            elif (
                game.source == "manual"
                and game.system_key == "otros"
                and game.executable.lower().endswith(".exe")
                and not game.rom_path
            ):
                game.system = "PC"
                game.system_key = "pc"
                game.subtitle = "PC"
        changed = False
        for game in self.games:
            if game.executable.lower().endswith("dusklight.exe") and game.emulator != "Dusklight":
                game.emulator = "Dusklight"
                changed = True
            if (
                game.executable.lower().endswith("longshot.exe")
                and Path(game.executable).parent.name.lower() == "bin"
                and Path(game.working_dir).name.lower() == "bin"
            ):
                game.working_dir = str(Path(game.executable).parent.parent)
                changed = True
            if game.id == "ports-ocarina-of-time-longshot" and os.name == "nt":
                local_app = os.environ.get("LOCALAPPDATA", "")
                launcher_exe = Path(local_app) / "Programs" / "LongshotLauncher" / "LongshotLauncher.exe" if local_app else None
                if launcher_exe is not None and launcher_exe.is_file() and game.executable != str(launcher_exe):
                    game.executable = str(launcher_exe)
                    game.working_dir = str(launcher_exe.parent)
                    game.arguments = []
                    changed = True
            if game.cover and not Path(game.cover).is_file():
                migrated_cover = covers_dir() / Path(game.cover).name
                if migrated_cover.is_file():
                    game.cover = str(migrated_cover)
                else:
                    game.cover = ""
                changed = True
            if game.back_cover and not Path(game.back_cover).is_file():
                migrated_back = covers_dir() / Path(game.back_cover).name
                if migrated_back.is_file():
                    game.back_cover = str(migrated_back)
                else:
                    game.back_cover = ""
                changed = True
            if game.backdrop and not Path(game.backdrop).is_file():
                migrated_backdrop = backdrops_dir() / Path(game.backdrop).name
                if migrated_backdrop.is_file():
                    game.backdrop = str(migrated_backdrop)
                else:
                    game.backdrop = ""
                changed = True
            if game.manual_path and not Path(game.manual_path).is_file():
                migrated_manual = manuals_dir() / Path(game.manual_path).name
                if migrated_manual.is_file():
                    game.manual_path = str(migrated_manual)
                    changed = True
        saved_playtime, _ = _read_json(playtime_file(), {})
        if isinstance(saved_playtime, dict):
            for game in self.games:
                if self._restore_playtime_for(game, saved_playtime):
                    changed = True
        last_ver = str(self.settings.get("last_app_version") or "").strip()
        if last_ver != __version__:
            if self.games:
                try:
                    safe_ver = "".join(ch if ch.isalnum() or ch in ".-_" else "_" for ch in __version__)
                    self.export_library(backups_dir() / f"pre-{safe_ver}.json")
                except OSError:
                    pass
            self.settings["last_app_version"] = __version__
            self.save_settings()
        kept: list[Game] = []
        removed = 0
        hidden = {str(item) for item in self.settings.get("hidden_games", [])}
        hidden_paths = {_path_key(str(item)) for item in self.settings.get("hidden_paths", [])}
        for game in self.games:
            if game.id == "g1" and not game.executable and not game.rom_path and not getattr(game, "launch_uri", ""):
                removed += 1
                continue
            if game.id in hidden:
                removed += 1
                continue
            if game.rom_path and _path_key(game.rom_path) in hidden_paths:
                removed += 1
                continue
            if (
                not game.rom_path
                and game.system_key in {"pc", "ports"}
                and game.executable
                and _path_key(game.executable) in hidden_paths
            ):
                removed += 1
                continue
            if (
                game.source == "auto"
                and game.rom_path
                and Path(game.rom_path).exists()
                and not is_compatible_rom(
                    game.rom_path,
                    allowed_extensions=(prof.rom_extensions if (prof := profile_for_emulator(game.emulator, game.executable)) else ()),
                    system_key=game.system_key,
                    folder_markers=(prof.folder_markers if prof else ()),
                )
            ):
                removed += 1
                continue
            kept.append(game)
        if removed:
            self.games = kept
            changed = True
        if changed:
            self.save_library()

    @staticmethod
    def _title_backup_key(game: Game) -> str:
        import re as _re
        norm = _re.sub(r"[^a-z0-9]+", "", (game.title or "").lower())
        return f"by_title::{norm}::{game.system_key}" if norm else ""

    def _restore_playtime_for(self, game: Game, saved: dict[str, Any] | None = None) -> bool:
        if saved is None:
            raw, _ = _read_json(playtime_file(), {})
            saved = raw if isinstance(raw, dict) else {}
        entry = saved.get(game.id)
        if not isinstance(entry, dict):
            tkey = self._title_backup_key(game)
            entry = saved.get(tkey) if tkey else None
        if not isinstance(entry, dict):
            return False
        changed = False
        pt = int(entry.get("playtime_seconds") or 0)
        sess = int(entry.get("sessions") or 0)
        lp = str(entry.get("last_played") or "")
        if pt > game.playtime_seconds:
            game.playtime_seconds = pt
            changed = True
        if sess > game.sessions:
            game.sessions = sess
            changed = True
        if lp and lp > (game.last_played or ""):
            game.last_played = lp
            changed = True
        if not game.backdrop and entry.get("backdrop"):
            bp = backdrops_dir() / Path(str(entry["backdrop"])).name
            if bp.is_file():
                game.backdrop = str(bp)
                changed = True
        if not game.cover and entry.get("cover"):
            cp = covers_dir() / Path(str(entry["cover"])).name
            if cp.is_file():
                game.cover = str(cp)
                changed = True
        hist = entry.get("session_history")
        if isinstance(hist, list) and len(hist) > len(game.session_history):
            game.session_history = list(hist[-100:])
            changed = True
        return changed

    def save_library(self) -> None:
        _write_json(library_file(), {"version": 1, "games": [game.to_dict() for game in self.games]})
        self._save_playtime_snapshot()

    def _save_playtime_snapshot(self) -> None:
        existing, _ = _read_json(playtime_file(), {})
        snapshot: dict[str, dict[str, Any]] = dict(existing) if isinstance(existing, dict) else {}
        for game in self.games:
            if game.playtime_seconds > 0 or game.sessions > 0 or game.backdrop or game.cover:
                prev = snapshot.get(game.id, {})
                prev_hist = prev.get("session_history") if isinstance(prev.get("session_history"), list) else []
                hist = game.session_history if len(game.session_history) >= len(prev_hist) else prev_hist
                record = {
                    "title": game.title,
                    "system": game.system,
                    "system_key": game.system_key,
                    "genre": game.genre,
                    "playtime_seconds": max(game.playtime_seconds, int(prev.get("playtime_seconds") or 0)),
                    "sessions": max(game.sessions, int(prev.get("sessions") or 0)),
                    "last_played": max(game.last_played or "", str(prev.get("last_played") or "")),
                    "backdrop": game.backdrop or str(prev.get("backdrop") or ""),
                    "cover": game.cover or str(prev.get("cover") or ""),
                    "progress": game.progress or str(prev.get("progress") or ""),
                    "achievements_unlocked": max(int(getattr(game, "achievements_unlocked", 0) or 0), int(prev.get("achievements_unlocked") or 0)),
                    "achievements_total": max(int(getattr(game, "achievements_total", 0) or 0), int(prev.get("achievements_total") or 0)),
                    "session_history": list(hist[-100:]),
                }
                snapshot[game.id] = record
                tkey = self._title_backup_key(game)
                if tkey:
                    snapshot[tkey] = record
        try:
            _write_json(playtime_file(), snapshot)
        except OSError:
            pass

    def save_settings(self) -> None:
        _write_json(settings_file(), self.settings)

    def export_library(self, destination: Path) -> Path:
        payload = {
            "version": 1,
            "app": "Umbral",
            "exported_at": now_iso(),
            "games": [game.to_dict() for game in self.games],
            "settings": dict(self.settings),
        }
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(temporary, target)
        return target

    def export_full_zip(self, destination: Path) -> Path:
        import zipfile

        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        root = data_dir()
        tmp = target.with_name(target.name + ".tmp")
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name in ("library.json", "settings.json", "synopses.json"):
                f = root / name
                if f.is_file():
                    zf.write(f, name)
            for folder in ("covers", "backdrops", "manuals", "uso"):
                d = root / folder
                if d.is_dir():
                    for item in d.rglob("*"):
                        if item.is_file():
                            zf.write(item, str(item.relative_to(root)))
        os.replace(tmp, target)
        return target

    def import_full_zip(self, source: Path) -> tuple[int, int]:
        import tempfile
        import zipfile

        root = data_dir()
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            with zipfile.ZipFile(Path(source), "r") as zf:
                for member in zf.infolist():
                    if member.is_dir():
                        continue
                    rel = Path(member.filename)
                    if rel.is_absolute() or ".." in rel.parts:
                        continue
                    dest = tmp_root / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member) as src_h, dest.open("wb") as dst_h:
                        shutil.copyfileobj(src_h, dst_h)
            for folder in ("covers", "backdrops", "manuals", "uso"):
                src_dir = tmp_root / folder
                if src_dir.is_dir():
                    dst_dir = root / folder
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    for item in src_dir.rglob("*"):
                        if item.is_file():
                            out = dst_dir / item.relative_to(src_dir)
                            out.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(item, out)
            lib_json = tmp_root / "library.json"
            if lib_json.is_file():
                return self.import_library(lib_json)
        return 0, 0

    def import_library(self, source: Path) -> tuple[int, int]:
        path = Path(source)
        with path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        if not isinstance(raw, dict) or not isinstance(raw.get("games"), list):
            raise ValueError("El archivo no es una copia válida de Umbral.")

        added = 0
        updated = 0
        for item in raw["games"]:
            if not isinstance(item, dict) or not item.get("id") or not item.get("title"):
                continue
            incoming = Game.from_dict(item)
            existing = self.get(incoming.id)
            if existing is None:
                self.upsert(incoming)
                added += 1
                continue
            changed = False
            if incoming.playtime_seconds > existing.playtime_seconds:
                existing.playtime_seconds = incoming.playtime_seconds
                changed = True
            if incoming.sessions > existing.sessions:
                existing.sessions = incoming.sessions
                changed = True
            if incoming.last_played and incoming.last_played > (existing.last_played or ""):
                existing.last_played = incoming.last_played
                changed = True
            if incoming.favorite and not existing.favorite:
                existing.favorite = True
                changed = True
            if incoming.progress and not existing.progress:
                existing.progress = incoming.progress
                changed = True
            for attr in ("notes", "genre", "description"):
                if getattr(incoming, attr) and not getattr(existing, attr):
                    setattr(existing, attr, getattr(incoming, attr))
                    changed = True
            if incoming.year and not existing.year:
                existing.year = incoming.year
                changed = True
            if incoming.cover and not existing.cover and Path(incoming.cover).is_file():
                existing.cover = incoming.cover
                changed = True
            if changed:
                updated += 1

        imported_settings = raw.get("settings")
        if isinstance(imported_settings, dict):
            for key in ("scan_folders", "hidden_games", "hidden_paths"):
                values = imported_settings.get(key)
                if isinstance(values, list):
                    current = self.settings.setdefault(key, [])
                    for entry in values:
                        if entry not in current:
                            current.append(entry)
            emu_paths = imported_settings.get("emulator_paths")
            if isinstance(emu_paths, dict):
                current_paths = self.settings.setdefault("emulator_paths", {})
                for key, value in emu_paths.items():
                    if key not in current_paths and value:
                        current_paths[key] = value
            custom = imported_settings.get("custom_emulators")
            if isinstance(custom, list):
                current_custom = self.settings.setdefault("custom_emulators", [])
                known_keys = {
                    str(item.get("key")) for item in current_custom if isinstance(item, dict)
                }
                for item in custom:
                    if isinstance(item, dict) and str(item.get("key")) not in known_keys:
                        current_custom.append(item)
                        known_keys.add(str(item.get("key")))

        self.save_library()
        self.save_settings()
        return added, updated

    def get(self, game_id: str) -> Game | None:
        for game in self.games:
            if game.id == game_id:
                return game
        return None

    def upsert(self, game: Game) -> None:
        hidden = self.settings.get("hidden_games", [])
        changed = False
        if hidden and game.id in hidden:
            self.settings["hidden_games"] = [item for item in hidden if item != game.id]
            changed = True
        paths = self.settings.get("hidden_paths", [])
        keys = {_path_key(str(value)) for value in self._hidden_values(game)}
        if paths and keys.intersection({_path_key(str(item)) for item in paths}):
            self.settings["hidden_paths"] = [
                item for item in paths if _path_key(str(item)) not in keys
            ]
            changed = True
        if changed:
            self.save_settings()
        for index, existing in enumerate(self.games):
            if existing.id == game.id:
                self.games[index] = game
                return
        self.games.append(game)

    def remove(self, game_id: str) -> None:
        self.games = [game for game in self.games if game.id != game_id]

    def prune_missing(self, detected_ids: set[str] | None = None) -> list[Game]:
        """Remove games whose installed files or manifests are no longer present."""
        kept: list[Game] = []
        removed: list[Game] = []
        for game in self.games:
            if is_installed(game, detected_ids=detected_ids):
                kept.append(game)
            else:
                removed.append(game)
        if removed:
            self.games = kept
        return removed

    def hide(self, game_id: str) -> None:
        game = self.get(game_id)
        self.remove(game_id)
        hidden = self.settings.setdefault("hidden_games", [])
        if game_id not in hidden:
            hidden.append(game_id)
        if game is not None:
            paths = self.settings.setdefault("hidden_paths", [])
            for value in self._hidden_values(game):
                key = _path_key(str(value))
                if key not in {_path_key(str(item)) for item in paths}:
                    paths.append(key)
        self.save_settings()

    def unhide_game(self, game_id: str) -> bool:
        hidden = self.settings.get("hidden_games", [])
        if not isinstance(hidden, list) or game_id not in hidden:
            return False
        self.settings["hidden_games"] = [item for item in hidden if item != game_id]
        self.save_settings()
        return True

    def unhide_path(self, path: str) -> bool:
        target = _path_key(str(path))
        changed = False
        for key_name in ("hidden_paths", "ignored_executables"):
            paths = self.settings.get(key_name, [])
            if isinstance(paths, list):
                filtered = [item for item in paths if _path_key(str(item)) != target]
                if len(filtered) != len(paths):
                    self.settings[key_name] = filtered
                    changed = True
        if changed:
            self.save_settings()
        return changed

    @staticmethod
    def _hidden_values(game: Game) -> list[str]:
        values: list[str] = []
        if game.rom_path:
            values.append(game.rom_path)
        if game.system_key in {"pc", "ports"} and game.executable:
            values.append(game.executable)
        return values

    def merge_detected(self, detected: list[Game]) -> None:
        by_id = {game.id: game for game in self.games}
        updatable = (
            "title",
            "system",
            "system_key",
            "subtitle",
            "year",
            "genre",
            "description",
            "executable",
            "arguments",
            "working_dir",
            "rom_path",
            "emulator",
            "accent",
        )
        hidden = {str(item) for item in self.settings.get("hidden_games", [])}
        hidden_paths = {_path_key(str(item)) for item in self.settings.get("hidden_paths", [])}
        by_executable = {
            _path_key(game.executable): game
            for game in self.games
            if game.executable and game.system_key in {"pc", "ports"}
        }
        by_rom = {
            _path_key(game.rom_path): game
            for game in self.games
            if game.rom_path
        }
        for fresh in detected:
            if fresh.id in hidden:
                continue
            if fresh.rom_path:
                if _path_key(fresh.rom_path) in hidden_paths:
                    continue
            elif fresh.system_key in {"pc", "ports"} and fresh.executable:
                if _path_key(fresh.executable) in hidden_paths:
                    continue
            if (
                fresh.source == "auto"
                and fresh.rom_path
                and Path(fresh.rom_path).exists()
                and not is_compatible_rom(
                    fresh.rom_path,
                    allowed_extensions=(prof.rom_extensions if (prof := profile_for_emulator(fresh.emulator, fresh.executable)) else ()),
                    system_key=fresh.system_key,
                    folder_markers=(prof.folder_markers if prof else ()),
                )
            ):
                continue
            existing = by_id.get(fresh.id)
            if existing is None:
                twin = None
                if fresh.rom_path:
                    twin = by_rom.get(_path_key(fresh.rom_path))
                if twin is None and fresh.system_key in {"pc", "ports"} and fresh.executable:
                    twin = by_executable.get(_path_key(fresh.executable))
                if twin is not None:
                    if twin.source != "manual" or not twin.arguments:
                        twin.arguments = list(fresh.arguments)
                    if fresh.emulator and (twin.source != "manual" or not twin.emulator):
                        twin.emulator = fresh.emulator
                    if fresh.executable and (twin.source != "manual" or not twin.executable):
                        twin.executable = fresh.executable
                    if fresh.working_dir and (twin.source != "manual" or not twin.working_dir):
                        twin.working_dir = fresh.working_dir
                    if fresh.system_key in {"pc", "ports"} and fresh.rom_path:
                        if not twin.rom_path:
                            twin.rom_path = fresh.rom_path
                        if not twin.description:
                            twin.description = fresh.description
                    elif twin.source != "manual":
                        if fresh.title:
                            twin.title = fresh.title
                        if fresh.subtitle:
                            twin.subtitle = fresh.subtitle
                        if fresh.accent:
                            twin.accent = fresh.accent
                        if fresh.rom_path:
                            twin.rom_path = fresh.rom_path
                        if fresh.system_key:
                            twin.system_key = fresh.system_key
                            twin.system = fresh.system
                        if fresh.description:
                            twin.description = fresh.description
                        if fresh.year is not None:
                            twin.year = fresh.year
                        if fresh.genre:
                            twin.genre = fresh.genre
                    else:
                        if not twin.description:
                            twin.description = fresh.description
                        if not twin.year:
                            twin.year = fresh.year
                        if not twin.genre:
                            twin.genre = fresh.genre
                    continue
                self._restore_playtime_for(fresh)
                self.games.append(fresh)
                by_id[fresh.id] = fresh
                if fresh.rom_path:
                    by_rom[_path_key(fresh.rom_path)] = fresh
                elif fresh.system_key in {"pc", "ports"} and fresh.executable:
                    by_executable[_path_key(fresh.executable)] = fresh
                continue
            for name in updatable:
                if existing.source == "manual":
                    current = getattr(existing, name)
                    if name == "rom_path" and not current:
                        existing.rom_path = fresh.rom_path
                    elif name == "executable" and not current:
                        existing.executable = fresh.executable
                    elif name == "working_dir" and not current:
                        existing.working_dir = fresh.working_dir
                    elif name == "arguments" and not current:
                        existing.arguments = list(fresh.arguments)
                    elif name == "description" and not current:
                        existing.description = fresh.description
                    elif name == "emulator" and not current:
                        existing.emulator = fresh.emulator
                    continue
                fresh_val = getattr(fresh, name)
                if name in {"description", "genre"} and not fresh_val:
                    continue
                if name == "year" and fresh_val is None:
                    continue
                setattr(existing, name, fresh_val)

    def systems(self) -> list[tuple[str, str, int]]:
        counts: dict[str, tuple[str, int]] = {}
        for game in self.games:
            label, count = counts.get(game.system_key, (game.system, 0))
            counts[game.system_key] = (label, count + 1)
        return sorted(
            ((key, label, count) for key, (label, count) in counts.items()),
            key=lambda item: (-item[2], item[1]),
        )

    def collections(self) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for name in self.settings.get("custom_collections", []):
            clean = str(name).strip()
            if clean:
                counts.setdefault(clean, 0)
        for game in self.games:
            for name in game.collections:
                clean = str(name).strip()
                if clean:
                    counts[clean] = counts.get(clean, 0) + 1
        return sorted(counts.items(), key=lambda item: (-item[1], item[0].lower()))

    def add_collection(self, name: str) -> str:
        clean = str(name).strip()
        if not clean:
            return ""
        custom = self.settings.setdefault("custom_collections", [])
        if clean not in custom:
            custom.append(clean)
            self.save_settings()
        return clean

    def all_tags(self) -> list[str]:
        tags = {str(tag).strip() for game in self.games for tag in game.tags if str(tag).strip()}
        return sorted(tags, key=str.lower)

    def all_genres(self) -> list[str]:
        import re

        genres: set[str] = set()
        for game in self.games:
            if not game.genre:
                continue
            for part in re.split(r"[,/]", game.genre):
                clean = part.strip()
                if clean:
                    genres.add(clean)
        return sorted(genres, key=str.lower)

    def _archived_games(self) -> list[Game]:
        """Return uninstalled games preserved in playtime_backup.json so stats & history are never lost."""
        raw, _ = _read_json(playtime_file(), {})
        if not isinstance(raw, dict):
            return []
        active_ids = {g.id for g in self.games}
        active_title_keys = {self._title_backup_key(g) for g in self.games}
        archived: list[Game] = []
        seen_tkeys: set[str] = set()
        for gid, entry in raw.items():
            if not isinstance(entry, dict) or str(gid).startswith("by_title::") or gid in active_ids:
                continue
            pt = int(entry.get("playtime_seconds") or 0)
            sess = int(entry.get("sessions") or 0)
            if pt <= 0 and sess <= 0:
                continue
            title = str(entry.get("title") or gid)
            sys_key = str(entry.get("system_key") or "pc")
            g = Game(
                id=str(gid),
                title=title,
                system=str(entry.get("system") or sys_key.upper()),
                system_key=sys_key,
                genre=str(entry.get("genre") or ""),
                playtime_seconds=pt,
                sessions=sess,
                last_played=str(entry.get("last_played") or ""),
                cover=str(entry.get("cover") or ""),
                progress=str(entry.get("progress") or ""),
                achievements_unlocked=int(entry.get("achievements_unlocked") or 0),
                achievements_total=int(entry.get("achievements_total") or 0),
                session_history=list(entry.get("session_history") or []),
            )
            tk = self._title_backup_key(g)
            if tk in active_title_keys or (tk and tk in seen_tkeys):
                continue
            if tk:
                seen_tkeys.add(tk)
            archived.append(g)
        return archived

    def stats(self) -> dict[str, Any]:
        all_games = [*self.games, *self._archived_games()]
        total_seconds = sum(game.playtime_seconds for game in all_games)
        sessions = sum(game.sessions for game in all_games)
        systems: dict[str, int] = {}
        for game in all_games:
            systems[game.system] = systems.get(game.system, 0) + game.playtime_seconds
        most_played = max(all_games, key=lambda game: game.playtime_seconds, default=None)
        last_played = max((game.last_played for game in all_games if game.last_played), default="")
        return {
            "total_seconds": total_seconds,
            "sessions": sessions,
            "games": len(self.games),
            "archived_count": len(all_games) - len(self.games),
            "systems": systems,
            "most_played": most_played if most_played and most_played.playtime_seconds > 0 else None,
            "last_played": last_played,
        }

    def year_stats(self, year: int | None = None) -> dict[str, Any]:
        """Compute exact playtime & habit analytics for a given year (or full history if year is None)."""
        from datetime import datetime
        all_games = [*self.games, *self._archived_games()]
        per_game_sec: dict[str, int] = {}
        day_counts: dict[str, int] = {}
        months = [0] * 12
        time_of_day = {"Mañana": 0, "Tarde": 0, "Noche": 0, "Madrugada": 0}
        longest_session_sec = 0
        longest_session_title = ""
        sessions_count = 0
        used_fallback = False

        for game in all_games:
            history = list(getattr(game, "session_history", []) or [])
            matched_sec = 0
            matched_sess = 0
            for entry in history:
                ended = str(entry.get("ended_at", "") or "")
                dur = max(0, int(entry.get("duration", 0) or 0))
                if dur <= 0:
                    continue
                dt = None
                if ended:
                    try:
                        dt = datetime.fromisoformat(ended)
                    except ValueError:
                        dt = None
                if year is not None and (dt is None or dt.year != year):
                    continue
                matched_sec += dur
                matched_sess += 1
                if dur > longest_session_sec:
                    longest_session_sec = dur
                    longest_session_title = game.title
                if dt is not None:
                    day_key = dt.strftime("%Y-%m-%d")
                    day_counts[day_key] = day_counts.get(day_key, 0) + dur
                    months[dt.month - 1] += dur
                    h = dt.hour
                    if 6 <= h < 14:
                        time_of_day["Mañana"] += dur
                    elif 14 <= h < 21:
                        time_of_day["Tarde"] += dur
                    elif h >= 21:
                        time_of_day["Noche"] += dur
                    else:
                        time_of_day["Madrugada"] += dur

            if matched_sec > 0:
                per_game_sec[game.id] = max(matched_sec, int(game.playtime_seconds) if year is None else matched_sec)
                sessions_count += matched_sess
            elif int(game.playtime_seconds) > 0:
                include_fb = year is None
                if not include_fb and game.last_played:
                    try:
                        include_fb = datetime.fromisoformat(game.last_played).year == year
                    except ValueError:
                        include_fb = False
                if include_fb:
                    used_fallback = True
                    per_game_sec[game.id] = int(game.playtime_seconds)
                    sessions_count += max(1, int(game.sessions or 0))
                    if game.last_played:
                        try:
                            ldt = datetime.fromisoformat(game.last_played)
                            if year is None or ldt.year == year:
                                dk = ldt.strftime("%Y-%m-%d")
                                day_counts[dk] = day_counts.get(dk, 0) + int(game.playtime_seconds)
                                months[ldt.month - 1] += int(game.playtime_seconds)
                        except ValueError:
                            pass

        # If selected year has zero data at all, fall back to full library totals cleanly
        if year is not None and sum(per_game_sec.values()) == 0:
            fb = self.year_stats(year=None)
            fb["using_library_fallback"] = True
            return fb

        game_by_id = {g.id: g for g in all_games}
        ranked = sorted(
            ((game_by_id[gid], sec) for gid, sec in per_game_sec.items() if gid in game_by_id and sec > 0),
            key=lambda item: item[1],
            reverse=True,
        )
        total_seconds = sum(sec for _g, sec in ranked)
        systems: dict[str, int] = {}
        genres: dict[str, int] = {}
        for g, sec in ranked:
            systems[g.system] = systems.get(g.system, 0) + sec
            if g.genre:
                for part in str(g.genre).replace("/", ",").split(","):
                    clean = part.strip()
                    if clean:
                        genres[clean] = genres.get(clean, 0) + sec

        # Calculate max consecutive-day streak
        streak_days = 0
        if day_counts:
            from datetime import date as _date
            sorted_days = sorted(_date.fromisoformat(d) for d in day_counts.keys())
            cur_streak = 1
            best_streak = 1
            for i in range(1, len(sorted_days)):
                if (sorted_days[i] - sorted_days[i - 1]).days == 1:
                    cur_streak += 1
                    best_streak = max(best_streak, cur_streak)
                else:
                    cur_streak = 1
            streak_days = best_streak

        month_names = [
            "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
            "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
        ]
        best_month_idx = max(range(12), key=lambda i: months[i]) if any(months) else -1
        best_month = month_names[best_month_idx] if best_month_idx >= 0 else "—"
        fav_slot = max(time_of_day.items(), key=lambda kv: kv[1])[0] if any(time_of_day.values()) else "Tarde"

        finished_count = sum(1 for g in all_games if g.state == "finished")
        ach_unlocked = sum(int(getattr(g, "achievements_unlocked", 0) or 0) for g in all_games)
        ach_total = sum(int(getattr(g, "achievements_total", 0) or 0) for g in all_games)

        if finished_count >= 5 or (ach_total > 0 and ach_unlocked / max(1, ach_total) > 0.5):
            archetype = "Completista Incansable"
        elif len(systems) >= 3:
            archetype = "Coleccionista Multiverso"
        elif ranked and ranked[0][1] > total_seconds * 0.5:
            archetype = "Fiel Devoto"
        else:
            archetype = "Explorador del Umbral"

        short_games = [g for g in all_games if float(getattr(g, "hltb_main_hours", 0.0) or 0.0) > 0]
        if short_games and total_seconds > 0:
            ref = min(short_games, key=lambda g: float(g.hltb_main_hours))
            times = max(1.0, (total_seconds / 3600.0) / float(ref.hltb_main_hours))
            fun_fact = f"En ese tiempo podrías haber completado {ref.title} unas {times:.1f} veces."
        elif total_seconds >= 3600:
            fun_fact = f"Equivale a {total_seconds // 60} minutos exactos inmerso en tus mundos favoritos."
        else:
            fun_fact = f"Llevas {total_seconds // 60} minutos registrados; cada sesión cuenta para tu crónica."

        return {
            "year": year,
            "total_seconds": total_seconds,
            "total_minutes": total_seconds // 60,
            "games_played": len(ranked),
            "sessions": sessions_count,
            "top_games": ranked[:5],
            "systems": systems,
            "genres": genres,
            "months": months,
            "month_names": month_names,
            "best_month": best_month,
            "day_counts": day_counts,
            "streak_days": streak_days,
            "time_of_day": time_of_day,
            "favorite_slot": fav_slot,
            "longest_session_seconds": longest_session_sec,
            "longest_session_title": longest_session_title,
            "finished_count": finished_count,
            "achievements_unlocked": ach_unlocked,
            "achievements_total": ach_total,
            "archetype": archetype,
            "fun_fact": fun_fact,
            "using_library_fallback": used_fallback,
        }


def format_seconds(seconds: int) -> str:
    seconds = int(seconds)
    if seconds <= 0:
        return "0 min"
    if seconds < 60:
        return "Menos de 1 min"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, remainder = divmod(minutes, 60)
    if remainder == 0:
        return f"{hours} h"
    return f"{hours} h {remainder} min"
