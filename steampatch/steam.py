"""Discovery of Steam libraries, installed games, users, and Proton tools."""

from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from . import vdf

STEAMID64_BASE = 76561197960265728


def candidate_roots() -> List[Path]:
    """Common Steam installation roots, in priority order."""

    roots: List[Path] = []
    configured = os.environ.get("STEAM_ROOT")
    if configured:
        roots.append(Path(configured).expanduser())
    roots.extend(
        [
            Path.home() / ".steam" / "steam",
            Path.home() / ".steam" / "root",
            Path.home() / ".local" / "share" / "Steam",
            Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / "data" / "Steam",
        ]
    )
    seen = set()
    unique: List[Path] = []
    for root in roots:
        try:
            resolved = root.resolve()
        except OSError:
            continue
        if resolved in seen or not (resolved / "steamapps").is_dir():
            continue
        seen.add(resolved)
        unique.append(resolved)
    return unique


def find_root(explicit: Optional[str] = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if not (root / "steamapps").is_dir():
            raise FileNotFoundError(f"{root} does not look like a Steam root (no steamapps directory)")
        return root
    roots = candidate_roots()
    if not roots:
        raise FileNotFoundError(
            "no Steam installation found; set STEAM_ROOT or use --steam-root"
        )
    return roots[0]


def library_paths(root: Path) -> List[Path]:
    """Return every library path from libraryfolders.vdf plus the root itself."""

    libraries = [root]
    vdf_path = root / "steamapps" / "libraryfolders.vdf"
    if vdf_path.exists():
        try:
            document = vdf.load(str(vdf_path))
        except (OSError, vdf.VDFError):
            document = {}
        folders = document.get("libraryfolders", {})
        if isinstance(folders, dict):
            for key, value in folders.items():
                if isinstance(value, dict):
                    path = value.get("path")
                elif isinstance(value, str) and re.fullmatch(r"\d+", key):
                    path = value
                else:
                    continue
                if isinstance(path, str) and path:
                    candidate = Path(path).expanduser()
                    if candidate.is_dir():
                        libraries.append(candidate)
    resolved: List[Path] = []
    seen = set()
    for library in libraries:
        try:
            canonical = library.resolve()
        except OSError:
            continue
        if canonical in seen:
            continue
        seen.add(canonical)
        resolved.append(canonical)
    return resolved


def _state_flags(document: Dict[str, object]) -> int:
    try:
        return int(str(document.get("StateFlags", "0")))
    except ValueError:
        return 0


def _is_elf(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read(4) == b"\x7fELF"
    except OSError:
        return False


@dataclass
class SteamGame:
    appid: int
    name: str
    installdir: str
    library: Path
    manifest_path: Path
    state_flags: int = 0
    build_id: str = ""
    size_on_disk: int = 0
    last_played: int = 0

    @property
    def install_path(self) -> str:
        return str(self.library / "steamapps" / "common" / self.installdir)

    @property
    def installed(self) -> bool:
        return os.path.isdir(self.install_path)

    @property
    def compatdata_path(self) -> str:
        return str(self.library / "steamapps" / "compatdata" / str(self.appid))

    @property
    def proton_prefix(self) -> str:
        return os.path.join(self.compatdata_path, "pfx")

    def executables(self) -> List[str]:
        """Native and Windows executables in the install root."""

        directory = self.install_path
        if not os.path.isdir(directory):
            return []
        found: List[str] = []
        try:
            entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
        except OSError:
            return []
        for entry in entries:
            if not entry.is_file(follow_symlinks=False):
                continue
            name = entry.name
            if name.lower().endswith(".exe"):
                found.append(name)
            elif "." not in name or name.endswith((".x86", ".x86_64", ".sh", ".AppImage")):
                if _is_elf(Path(entry.path)) or name.endswith(".sh"):
                    found.append(name)
        return found

    def platform(self) -> str:
        """Best-effort platform of the installed files: windows, linux, or mixed."""

        executables = self.executables()
        has_windows = any(name.lower().endswith(".exe") for name in executables)
        has_linux = any(not name.lower().endswith(".exe") for name in executables)
        if has_windows and has_linux:
            return "mixed"
        if has_windows:
            return "windows"
        if has_linux:
            return "linux"
        return "unknown"

    def primary_executable(self) -> Optional[str]:
        executables = self.executables()
        candidates = [name for name in executables if name.lower().endswith(".exe")]
        if not candidates:
            candidates = executables
        if not candidates:
            return None
        # Prefer 64-bit and non-x86 builds.
        candidates.sort(key=lambda name: (0 if "64" in name.lower() else 1, name.lower()))
        return candidates[0]


@dataclass(frozen=True)
class CompatToolInfo:
    name: str
    display_name: str
    path: str
    version: str = ""


@dataclass(frozen=True)
class ControllerPreference:
    path: str
    name: str
    left_deadzone: str = ""
    right_deadzone: str = ""


def _compat_tool_name(directory_name: str) -> str:
    lowered = directory_name.lower()
    if lowered == "proton - experimental":
        return "proton_experimental"
    match = re.match(r"proton\s+(\d+)(?:\.(\d+))?", directory_name, re.IGNORECASE)
    if match:
        return f"proton_{match.group(1)}"
    if lowered in ("proton hotfix", "proton - hotfix"):
        return "proton_hotfix"
    return directory_name


def _read_version(path: Path) -> str:
    version_file = path / "version"
    try:
        return version_file.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


class SteamInstall:
    def __init__(self, root: Optional[str] = None):
        self.root = find_root(root)
        self.libraries = library_paths(self.root)
        self._localconfig: Optional[str] = None

    # -- games -------------------------------------------------------------

    def games(self, include_missing: bool = False) -> List[SteamGame]:
        results: List[SteamGame] = []
        seen = set()
        for library in self.libraries:
            steamapps = library / "steamapps"
            if not steamapps.is_dir():
                continue
            for manifest in sorted(steamapps.glob("appmanifest_*.acf")):
                try:
                    document = vdf.load(str(manifest)).get("AppState", {})
                except (OSError, vdf.VDFError):
                    continue
                if not isinstance(document, dict):
                    continue
                try:
                    appid = int(str(document.get("appid", "")))
                except ValueError:
                    continue
                if appid in seen:
                    continue
                seen.add(appid)
                game = SteamGame(
                    appid=appid,
                    name=str(document.get("name", f"App {appid}")),
                    installdir=str(document.get("installdir", "")),
                    library=library,
                    manifest_path=manifest,
                    state_flags=_state_flags(document),
                    build_id=str(document.get("buildid", "")),
                    size_on_disk=int(str(document.get("SizeOnDisk", "0")) or 0),
                    last_played=int(str(document.get("LastPlayed", "0")) or 0),
                )
                if not include_missing and not game.installed:
                    continue
                results.append(game)
        results.sort(key=lambda game: game.name.lower())
        return results

    def find_game(self, query: str) -> SteamGame:
        games = self.games()
        query = query.strip()
        if query.isdigit():
            matches = [game for game in games if game.appid == int(query)]
            if len(matches) == 1:
                return matches[0]
        normalized = query.casefold()
        exact = [game for game in games if game.name.casefold() == normalized]
        if len(exact) == 1:
            return exact[0]
        partial = [game for game in games if normalized in game.name.casefold()]
        if len(partial) == 1:
            return partial[0]
        if not partial:
            raise LookupError(f"no installed Steam game matches {query!r}")
        listing = "\n".join(f"  {game.appid}  {game.name}" for game in partial[:20])
        raise LookupError(f"ambiguous game name {query!r}; matches:\n{listing}")

    # -- user config -------------------------------------------------------

    @property
    def localconfig_path(self) -> Optional[str]:
        if self._localconfig is not None:
            return self._localconfig
        userdata = self.root / "userdata"
        if not userdata.is_dir():
            return None
        candidates = sorted(userdata.glob("*/config/localconfig.vdf"))
        if not candidates:
            return None
        selected = self._active_localconfig(candidates)
        self._localconfig = str(selected)
        return self._localconfig

    def _active_localconfig(self, candidates: List[Path]) -> Path:
        active_account = self._most_recent_account_id()
        if active_account is not None:
            for path in candidates:
                if path.parent.parent.name == str(active_account):
                    return path
        if len(candidates) == 1:
            return candidates[0]
        return max(candidates, key=lambda path: path.stat().st_mtime)

    def _most_recent_account_id(self) -> Optional[int]:
        loginusers = self.root / "config" / "loginusers.vdf"
        if not loginusers.exists():
            return None
        try:
            document = vdf.load(str(loginusers))
        except (OSError, vdf.VDFError):
            return None
        users = document.get("users")
        if not isinstance(users, dict):
            return None
        for steamid, entry in users.items():
            if not isinstance(entry, dict):
                continue
            if str(entry.get("MostRecent", "0")) == "1":
                try:
                    return int(steamid) - STEAMID64_BASE
                except ValueError:
                    return None
        return None

    def _read_localconfig(self) -> str:
        path = self.localconfig_path
        if path is None:
            raise FileNotFoundError("Steam localconfig.vdf not found")
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as handle:
            return handle.read()

    @property
    def config_vdf_path(self) -> Optional[str]:
        """Steam's global config file, which stores the Proton mapping."""

        path = self.root / "config" / "config.vdf"
        return str(path) if path.is_file() else None

    def _read_config_vdf(self) -> str:
        path = self.config_vdf_path
        if path is None:
            raise FileNotFoundError("Steam config.vdf not found")
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as handle:
            return handle.read()

    def compat_tool_for(self, appid: int) -> Optional[Dict[str, str]]:
        """Return the authoritative compat mapping from ``config/config.vdf``.

        Modern Steam stores per-game Steam Play mappings in the global
        ``config/config.vdf``.  Entries in ``localconfig.vdf`` are ignored at
        launch time; use :meth:`local_compat_tool_for` to detect that legacy
        layout.
        """

        try:
            return vdf.get_compat_tool(self._read_config_vdf(), appid)
        except FileNotFoundError:
            return None

    def local_compat_tool_for(self, appid: int) -> Optional[Dict[str, str]]:
        """Read a legacy mapping from localconfig.vdf only."""

        try:
            return vdf.get_compat_tool(self._read_localconfig(), appid)
        except FileNotFoundError:
            return None

    def launch_options_for(self, appid: int) -> Optional[str]:
        try:
            return vdf.get_launch_options(self._read_localconfig(), appid)
        except FileNotFoundError:
            return None

    def legacy_launch_options_for(self, appid: int) -> Optional[str]:
        """Read a stale top-level ``apps`` LaunchOptions entry, if any."""

        try:
            return vdf.get_app_value(
                self._read_localconfig(), appid, "LaunchOptions", parent_keys=("UserLocalConfigStore",)
            )
        except FileNotFoundError:
            return None

    def nested_launch_options_for(self, appid: int) -> Optional[str]:
        """Read LaunchOptions from the current nested apps block."""

        try:
            return vdf.get_app_value(
                self._read_localconfig(),
                appid,
                "LaunchOptions",
                parent_keys=vdf.LOCAL_LAUNCH_PARENT,
            )
        except FileNotFoundError:
            return None

    def app_value_for(self, appid: int, key: str) -> Optional[str]:
        """Read a per-app value (Steam Input, rumble, etc.) from localconfig."""

        try:
            return vdf.get_app_value(self._read_localconfig(), appid, key)
        except FileNotFoundError:
            return None

    def controller_preferences(self) -> List["ControllerPreference"]:
        """Find Steam Input per-controller personalization files."""

        results: List[ControllerPreference] = []
        for library in self.libraries:
            base = library / "steamapps" / "common" / "Steam Controller Configs"
            if not base.is_dir():
                continue
            for path in sorted(base.glob("*/config/preferences_*.vdf")):
                try:
                    document = vdf.load(str(path))
                except (OSError, vdf.VDFError):
                    continue
                personalization = document.get("ControllerPersonalization")
                if not isinstance(personalization, dict):
                    continue
                results.append(
                    ControllerPreference(
                        path=str(path),
                        name=str(personalization.get("name", path.stem)),
                        left_deadzone=str(personalization.get("stick_left_deadzone", "")),
                        right_deadzone=str(personalization.get("stick_right_deadzone", "")),
                    )
                )
        return results

    # -- Proton ------------------------------------------------------------

    def compat_tools(self) -> List[CompatToolInfo]:
        found: List[CompatToolInfo] = []
        seen = set()
        directories: List[Path] = []
        for library in self.libraries:
            directories.extend(sorted((library / "steamapps" / "common").glob("Proton*")))
        for root in (self.root, Path.home() / ".steam" / "root", Path.home() / ".local" / "share" / "Steam"):
            compat = root / "compatibilitytools.d"
            if compat.is_dir():
                directories.extend(sorted(path for path in compat.iterdir() if path.is_dir()))
        for directory in directories:
            if not directory.is_dir():
                continue
            name = _compat_tool_name(directory.name)
            if name in seen:
                continue
            seen.add(name)
            found.append(
                CompatToolInfo(
                    name=name,
                    display_name=directory.name,
                    path=str(directory),
                    version=_read_version(directory),
                )
            )
        found.sort(key=lambda tool: tool.display_name.lower())
        return found

    def compat_tool_available(self, name: str) -> bool:
        return any(tool.name == name for tool in self.compat_tools())

    def find_compat_tool(self, name: str) -> Optional[CompatToolInfo]:
        for tool in self.compat_tools():
            if tool.name == name:
                return tool
        return None

    # -- processes ---------------------------------------------------------

    def steam_running(self) -> bool:
        return _process_matches(lambda cmdline, comm: comm in ("steam", "steamwebhelper") or "/steam" in cmdline)

    def game_running(self, game: SteamGame) -> bool:
        install = os.path.abspath(game.install_path)
        return _process_matches(lambda cmdline, comm: install in cmdline or comm == game.primary_executable())


def _process_matches(predicate) -> bool:
    proc = Path("/proc")
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            comm = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            cmdline = ""
        # Our own process and its parent shell should never count.
        if entry.name == str(os.getpid()):
            continue
        try:
            if predicate(cmdline, comm):
                return True
        except Exception:
            continue
    return False


def executable_arch(path: str) -> str:
    """Read an ELF/PE header and report a human-readable architecture."""

    try:
        with open(path, "rb") as handle:
            header = handle.read(64)
    except OSError:
        return "unknown"
    if header.startswith(b"\x7fELF"):
        if len(header) >= 20:
            little = header[5] == 1
            machine = struct.unpack("<H" if little else ">H", header[18:20])[0]
            return {
                3: "x86",
                62: "x86_64",
                40: "arm",
                183: "aarch64",
            }.get(machine, f"ELF machine {machine}")
        return "ELF"
    if header.startswith(b"MZ"):
        return "Windows PE"
    return "unknown"
