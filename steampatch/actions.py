"""Reusable, reversible actions that game profiles can compose."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import vdf
from .state import Transaction, state_root


@dataclass
class CheckResult:
    status: str  # ready | applied | blocked | unsupported
    message: str


@dataclass
class ActionContext:
    steam: "SteamInstall"  # type: ignore[name-defined]
    game: "SteamGame"  # type: ignore[name-defined]
    tx: Transaction
    dry_run: bool = False
    force: bool = False
    verbose: bool = False

    @property
    def localconfig(self) -> str:
        path = self.steam.localconfig_path
        if path is None:
            raise RuntimeError("could not locate Steam's localconfig.vdf")
        return path

    @property
    def compatconfig(self) -> str:
        path = self.steam.config_vdf_path
        if path is None:
            raise RuntimeError("could not locate Steam's config/config.vdf")
        return path


class Action:
    """Base class for one reversible change."""

    id = "action"
    title = "Action"
    requires_steam_closed = True
    resource = ""

    def check(self, ctx: ActionContext) -> CheckResult:
        raise NotImplementedError

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        raise NotImplementedError

    def describe(self) -> str:
        return self.title


class SetCompatTool(Action):
    """Force a specific Steam Play compatibility tool for the app."""

    id = "set-compat-tool"
    resource = "compat-tool"

    def __init__(self, tool_name: str, priority: int = 250, title: Optional[str] = None):
        self.tool_name = tool_name
        self.priority = priority
        self.title = title or f"Force Steam Play compatibility tool {tool_name}"

    def describe(self) -> str:
        return f"Set CompatToolMapping for the game to {self.tool_name!r} (priority {self.priority})"

    def check(self, ctx: ActionContext) -> CheckResult:
        if ctx.steam.config_vdf_path is None:
            return CheckResult("blocked", "Steam global config (config/config.vdf) was not found")
        current = ctx.steam.compat_tool_for(ctx.game.appid)
        if current and current.get("name") == self.tool_name:
            return CheckResult("applied", f"already forced to {self.tool_name}")
        if not ctx.steam.compat_tool_available(self.tool_name):
            return CheckResult(
                "blocked",
                f"compatibility tool {self.tool_name!r} is not installed",
            )
        detail = f"currently: {current.get('name')}" if current else "currently using the default/native launch"
        return CheckResult("ready", f"would force {self.tool_name} ({detail})")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        ctx.tx.snapshot_file(ctx.compatconfig)
        changed = vdf.set_compat_tool(
            ctx.compatconfig,
            ctx.game.appid,
            self.tool_name,
            self.priority,
            parent_keys=vdf.GLOBAL_COMPAT_PARENT,
        )
        # Older tooling (and earlier versions of steampatch) wrote the mapping
        # to localconfig.vdf, where modern Steam ignores it. Remove that stale
        # entry if it points at the same tool.
        removed_legacy = False
        if ctx.steam.localconfig_path is not None:
            legacy = ctx.steam.local_compat_tool_for(ctx.game.appid)
            if legacy is not None:
                ctx.tx.snapshot_file(ctx.localconfig)
                removed_legacy = vdf.remove_compat_tool(
                    ctx.localconfig,
                    ctx.game.appid,
                    parent_keys=vdf.USER_COMPAT_PARENT,
                )
        with open(ctx.compatconfig, "r", encoding="utf-8", errors="surrogateescape") as handle:
            current = vdf.get_compat_tool(handle.read(), ctx.game.appid)
        if not current or current.get("name") != self.tool_name:
            raise RuntimeError("compat-tool config was written but could not be verified")
        return {
            "changed": changed or removed_legacy,
            "tool": self.tool_name,
            "priority": self.priority,
            "legacy_localconfig_entry_removed": removed_legacy,
        }


class ClearCompatTool(Action):
    """Remove a per-app compatibility-tool override."""

    id = "clear-compat-tool"
    resource = "compat-tool"
    title = "Remove the game's Steam Play compatibility-tool override"

    def check(self, ctx: ActionContext) -> CheckResult:
        if ctx.steam.config_vdf_path is None:
            return CheckResult("blocked", "Steam global config (config/config.vdf) was not found")
        if (
            ctx.steam.compat_tool_for(ctx.game.appid) is None
            and ctx.steam.local_compat_tool_for(ctx.game.appid) is None
        ):
            return CheckResult("applied", "no per-app compatibility-tool override")
        return CheckResult("ready", "would remove the compatibility-tool override")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        changed = False
        ctx.tx.snapshot_file(ctx.compatconfig)
        changed = vdf.remove_compat_tool(
            ctx.compatconfig, ctx.game.appid, parent_keys=vdf.GLOBAL_COMPAT_PARENT
        ) or changed
        if ctx.steam.localconfig_path is not None and ctx.steam.local_compat_tool_for(ctx.game.appid) is not None:
            ctx.tx.snapshot_file(ctx.localconfig)
            changed = vdf.remove_compat_tool(
                ctx.localconfig, ctx.game.appid, parent_keys=vdf.USER_COMPAT_PARENT
            ) or changed
        return {"changed": changed}


class SetLaunchOptions(Action):
    """Set the game's Steam launch options."""

    id = "set-launch-options"
    resource = "launch-options"

    def __init__(self, options: str, title: Optional[str] = None):
        self.options = options
        self.title = title or f"Set launch options to {options!r}"

    def check(self, ctx: ActionContext) -> CheckResult:
        if ctx.steam.localconfig_path is None:
            return CheckResult("blocked", "Steam user config (localconfig.vdf) was not found")
        current = ctx.steam.launch_options_for(ctx.game.appid)
        if current == self.options:
            return CheckResult("applied", "launch options already set")
        return CheckResult("ready", f"would set launch options (currently: {current!r})")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        ctx.tx.snapshot_file(ctx.localconfig)
        vdf.set_launch_options(ctx.localconfig, ctx.game.appid, self.options)
        return {"changed": True, "options": self.options}


class SetLaunchEnvironment(Action):
    """Add one environment variable to Steam's launch options.

    This is the Linux/Steam equivalent of a per-process Wine environment: the
    variable is placed before ``%command%`` so Proton and the game inherit it.
    It refuses to replace an existing value for the same variable, which keeps
    unrelated user launch options intact and avoids surprising merges.
    """

    id = "set-launch-environment"
    resource = "launch-options"

    def __init__(self, key: str, value: str, title: Optional[str] = None):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"invalid environment variable name: {key!r}")
        if '"' in value or "\n" in value:
            raise ValueError("launch environment values cannot contain quotes or newlines")
        self.key = key
        self.value = value
        self.title = title or f"Set {key}={value} in Steam launch options"

    def _existing(self, current: Optional[str]) -> Optional[str]:
        if not current:
            return None
        pattern = re.compile(
            r"(?<![\w])" + re.escape(self.key) + r"=(?:\"([^\"]*)\"|'([^']*)'|(\S+))"
        )
        match = pattern.search(current)
        if not match:
            return None
        return next(group for group in match.groups() if group is not None)

    def _merged(self, current: Optional[str]) -> str:
        prefix = f'{self.key}="{self.value}"'
        if not current:
            return f"{prefix} %command%"
        if "%command%" in current:
            return f"{prefix} {current}"
        return f"{prefix} {current} %command%"

    def check(self, ctx: ActionContext) -> CheckResult:
        if ctx.steam.localconfig_path is None:
            return CheckResult("blocked", "Steam user config (localconfig.vdf) was not found")
        current = ctx.steam.launch_options_for(ctx.game.appid)
        existing = self._existing(current)
        if existing == self.value:
            nested = ctx.steam.nested_launch_options_for(ctx.game.appid)
            legacy = ctx.steam.legacy_launch_options_for(ctx.game.appid)
            if nested is not None and legacy is not None:
                return CheckResult(
                    "ready",
                    "would remove a stale top-level LaunchOptions entry",
                )
            return CheckResult("applied", f"{self.key} is already set in launch options")
        if existing is not None:
            return CheckResult(
                "blocked",
                f"{self.key} already has a different value ({existing!r}); merge it manually",
            )
        return CheckResult("ready", f"would add {self.key}={self.value!r} to launch options")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        ctx.tx.snapshot_file(ctx.localconfig)
        current = ctx.steam.launch_options_for(ctx.game.appid)
        merged = self._merged(current)
        vdf.set_launch_options(ctx.localconfig, ctx.game.appid, merged)
        return {"changed": True, "options": merged, "key": self.key, "value": self.value}

    def describe(self) -> str:
        return f"Add {self.key}={self.value!r} before %command% in Steam launch options"


class ClearLaunchOptions(Action):
    id = "clear-launch-options"
    resource = "launch-options"
    title = "Remove the game's Steam launch options"

    def check(self, ctx: ActionContext) -> CheckResult:
        if ctx.steam.localconfig_path is None:
            return CheckResult("blocked", "Steam user config (localconfig.vdf) was not found")
        if ctx.steam.launch_options_for(ctx.game.appid) in (None, ""):
            return CheckResult("applied", "no launch options set")
        return CheckResult("ready", "would remove launch options")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        ctx.tx.snapshot_file(ctx.localconfig)
        return {"changed": vdf.remove_launch_options(ctx.localconfig, ctx.game.appid)}


class SetSteamInput(Action):
    """Enable or disable Steam Input for one game.

    Steam stores this as ``UseSteamControllerConfig`` (``1`` enabled, ``0``
    disabled) under the app in ``localconfig.vdf``.
    """

    id = "set-steam-input"
    resource = "steam-input"

    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.title = f"{'Enable' if enabled else 'Disable'} Steam Input for this game"

    def check(self, ctx: ActionContext) -> CheckResult:
        if ctx.steam.localconfig_path is None:
            return CheckResult("blocked", "Steam user config (localconfig.vdf) was not found")
        current = ctx.steam.app_value_for(ctx.game.appid, "UseSteamControllerConfig")
        if self.enabled:
            if current in (None, "1", "2"):
                return CheckResult("applied", "Steam Input is already enabled/default")
            return CheckResult("ready", f"would enable Steam Input (currently: {current})")
        if current == "0":
            return CheckResult("applied", "Steam Input is already disabled")
        return CheckResult("ready", f"would disable Steam Input (currently: {current or 'default'})")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        ctx.tx.snapshot_file(ctx.localconfig)
        value = "1" if self.enabled else "0"
        changed = vdf.set_app_value(
            ctx.localconfig, ctx.game.appid, "UseSteamControllerConfig", value
        )
        return {"changed": changed, "UseSteamControllerConfig": value}


class SetControllerDeadzone(Action):
    """Set Steam Input's left/right stick deadzone for connected controllers.

    This edits the per-controller ``preferences_*.vdf`` files under Steam's
    ``Steam Controller Configs`` directory.  It is device-level, not per-game,
    which is why it is opt-in through a profile variant.
    """

    id = "set-controller-deadzone"
    resource = "controller-deadzone"

    def __init__(self, deadzone: int):
        self.deadzone = deadzone
        self.title = f"Set Steam Input stick deadzone to {deadzone} for connected controllers"

    def _targets(self, ctx: ActionContext):
        # Only PlayStation 5 / DualSense personalization files.
        return [
            preference
            for preference in ctx.steam.controller_preferences()
            if "ps5" in preference.name.casefold()
            or "playstation 5" in preference.name.casefold()
            or "dualsense" in preference.name.casefold()
        ]

    def check(self, ctx: ActionContext) -> CheckResult:
        targets = self._targets(ctx)
        if not targets:
            return CheckResult("blocked", "no DualSense controller preference files found")
        if all(
            preference.left_deadzone == str(self.deadzone)
            and preference.right_deadzone == str(self.deadzone)
            for preference in targets
        ):
            return CheckResult("applied", f"deadzone already {self.deadzone}")
        details = ", ".join(
            f"{preference.name}: L={preference.left_deadzone or '?'} R={preference.right_deadzone or '?'}"
            for preference in targets
        )
        return CheckResult("ready", f"would set deadzone {self.deadzone} ({details})")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        targets = self._targets(ctx)
        changed = []
        for preference in targets:
            ctx.tx.snapshot_file(preference.path)
            if vdf.set_scalar_values(
                preference.path,
                {
                    "stick_left_deadzone": str(self.deadzone),
                    "stick_right_deadzone": str(self.deadzone),
                },
            ):
                changed.append(preference.path)
        return {"changed": bool(changed), "deadzone": self.deadzone, "files": changed}


@dataclass(frozen=True)
class BinaryPatchSpec:
    """One byte patch at an absolute file offset.

    ``expected`` is a safety guard: the patch is refused unless the bytes at
    ``offset`` still match what the profile author observed.  Set it to ``None``
    only when the profile intentionally patches an unknown build.
    """

    offset: int
    replacement: bytes
    expected: Optional[bytes] = None
    note: str = ""


class BinaryPatch(Action):
    """Patch bytes in a game file, with an automatic backup.

    Profiles use this when a game needs a real binary fix rather than a Steam
    setting.  Offsets are build-specific; keep one action per known build and
    document the build id in the game's page under ``docs/games``.
    """

    id = "binary-patch"

    def __init__(self, relative_path: str, patches: Sequence[BinaryPatchSpec], title: Optional[str] = None):
        if not patches:
            raise ValueError("BinaryPatch needs at least one patch")
        self.relative_path = relative_path
        self.patches = list(patches)
        self.title = title or f"Patch {relative_path} ({len(self.patches)} location(s))"
        self.resource = f"file:{relative_path}"

    def describe(self) -> str:
        return f"Patch {self.relative_path} at " + ", ".join(f"0x{p.offset:x}" for p in self.patches)

    def _path(self, ctx: ActionContext) -> str:
        return os.path.join(ctx.game.install_path, self.relative_path)

    def _read(self, ctx: ActionContext) -> bytes:
        with open(self._path(ctx), "rb") as handle:
            return handle.read()

    def _states(self, data: bytes) -> List[str]:
        states = []
        for patch in self.patches:
            end = patch.offset + len(patch.replacement)
            current = data[patch.offset:end]
            if current == patch.replacement:
                states.append("applied")
            elif patch.expected is not None and current != patch.expected:
                states.append("mismatch")
            else:
                states.append("ready")
        return states

    def check(self, ctx: ActionContext) -> CheckResult:
        path = self._path(ctx)
        if not os.path.isfile(path):
            return CheckResult("blocked", f"file not found: {path}")
        try:
            data = self._read(ctx)
        except OSError as error:
            return CheckResult("blocked", f"cannot read {path}: {error}")
        states = self._states(data)
        if all(state == "applied" for state in states):
            return CheckResult("applied", "all patches are already applied")
        if "mismatch" in states and not ctx.force:
            return CheckResult(
                "blocked",
                "file does not match the supported build; re-run with --force only if you know the offset is still valid",
            )
        for patch in self.patches:
            if patch.offset < 0 or patch.offset + len(patch.replacement) > len(data):
                return CheckResult("blocked", f"patch offset 0x{patch.offset:x} is outside {path}")
        if "ready" in states:
            return CheckResult("ready", f"would patch {self.relative_path} ({len(self.patches)} location(s))")
        return CheckResult("blocked", "patch state is inconsistent")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        path = self._path(ctx)
        ctx.tx.snapshot_file(path)
        with open(path, "rb") as handle:
            data = bytearray(handle.read())
        applied = []
        for patch in self.patches:
            end = patch.offset + len(patch.replacement)
            current = bytes(data[patch.offset:end])
            if current == patch.replacement:
                applied.append({"offset": patch.offset, "changed": False})
                continue
            if patch.expected is not None and current != patch.expected and not ctx.force:
                raise RuntimeError(
                    f"refusing to patch 0x{patch.offset:x}: expected {patch.expected.hex()} but found {current.hex()}"
                )
            data[patch.offset:end] = patch.replacement
            applied.append(
                {
                    "offset": patch.offset,
                    "changed": True,
                    "before": current.hex(),
                    "after": patch.replacement.hex(),
                    "note": patch.note,
                }
            )
        mode = stat.S_IMODE(os.stat(path).st_mode)
        with open(path, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(path, mode)
        return {"changed": any(item["changed"] for item in applied), "patches": applied}


class InstallFile(Action):
    """Install a pinned DLL or data file into the game directory.

    The installed bytes are always checksum-verified.  ``source_path`` can point
    at a file shipped with steampatch; ``url`` downloads it into a local cache.
    For NuGet-style archives, ``archive_member`` selects the file to extract and
    ``download_sha256`` verifies the archive itself.

    An existing destination with a different checksum blocks the plan rather
    than overwriting an unknown file.  Revert removes a file that did not exist
    before, or restores the saved original.
    """

    id = "install-file"

    def __init__(
        self,
        relative_path: str,
        sha256: str,
        source_path: Optional[str] = None,
        url: Optional[str] = None,
        archive_member: Optional[str] = None,
        download_sha256: Optional[str] = None,
        title: Optional[str] = None,
    ):
        if bool(source_path) == bool(url):
            raise ValueError("InstallFile needs exactly one of source_path or url")
        if archive_member and not url:
            raise ValueError("archive_member requires a downloaded archive URL")
        self.relative_path = relative_path
        self.sha256 = sha256.lower()
        self.source_path = str(Path(source_path).expanduser().resolve()) if source_path else None
        self.url = url
        self.archive_member = archive_member
        self.download_sha256 = (download_sha256 or sha256).lower()
        self.title = title or f"Install {relative_path}"
        self.resource = f"file:{relative_path}"

    def describe(self) -> str:
        origin = self.url or self.source_path
        return f"Install {self.relative_path} from {origin} (sha256 {self.sha256[:12]}…)"

    def _target(self, ctx: ActionContext) -> str:
        return os.path.join(ctx.game.install_path, self.relative_path)

    def _cache_path(self) -> Path:
        name = os.path.basename(self.url.split("?", 1)[0]) if self.url else "asset"
        return state_root() / "cache" / name

    def _installed_bytes(self) -> bytes:
        if self.source_path is not None:
            with open(self.source_path, "rb") as handle:
                data = handle.read()
            return self._maybe_extract(data, self.source_path)
        cache = self._cache_path()
        if not cache.exists():
            raise FileNotFoundError(f"cached download is missing: {cache}")
        digest = sha256_bytes(cache.read_bytes())
        if digest != self.download_sha256:
            raise RuntimeError(
                f"cached archive {cache} has sha256 {digest}, expected {self.download_sha256}"
            )
        with open(cache, "rb") as handle:
            data = handle.read()
        return self._maybe_extract(data, str(cache))

    def _maybe_extract(self, data: bytes, label: str) -> bytes:
        if not self.archive_member:
            return data
        with tempfile.TemporaryDirectory(prefix="steampatch-") as directory:
            archive = Path(directory) / "archive.zip"
            archive.write_bytes(data)
            with zipfile.ZipFile(archive) as bundle:
                try:
                    member = bundle.read(self.archive_member)
                except KeyError as error:
                    raise RuntimeError(
                        f"{label} does not contain {self.archive_member!r}"
                    ) from error
                return member

    def check(self, ctx: ActionContext) -> CheckResult:
        target = self._target(ctx)
        if os.path.isfile(target):
            digest = sha256_file(target)
            if digest == self.sha256:
                return CheckResult("applied", f"{self.relative_path} is already installed")
            return CheckResult(
                "blocked",
                f"{target} exists with sha256 {digest[:12]}…; expected {self.sha256[:12]}…",
            )
        if self.source_path is not None and not os.path.isfile(self.source_path):
            return CheckResult("blocked", f"bundled source file is missing: {self.source_path}")
        if self.source_path is not None and not self.archive_member:
            digest = sha256_file(self.source_path)
            if digest != self.sha256:
                return CheckResult(
                    "blocked",
                    f"bundled source has sha256 {digest[:12]}…; expected {self.sha256[:12]}…",
                )
        if self.url is not None and self._cache_path().exists():
            digest = sha256_file(str(self._cache_path()))
            if digest != self.download_sha256:
                return CheckResult(
                    "blocked",
                    f"cached download has sha256 {digest[:12]}…; expected {self.download_sha256[:12]}…",
                )
        if self.url is not None and not self._cache_path().exists():
            return CheckResult("ready", f"would download and install {self.relative_path}")
        return CheckResult("ready", f"would install {self.relative_path}")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        if self.url is not None:
            cache = self._cache_path()
            if not cache.exists():
                cache.parent.mkdir(parents=True, exist_ok=True)
                temporary = cache.with_suffix(cache.suffix + ".part")
                _download(self.url, temporary)
                digest = sha256_file(str(temporary))
                if digest != self.download_sha256:
                    temporary.unlink(missing_ok=True)
                    raise RuntimeError(
                        f"downloaded {self.url} has sha256 {digest}, expected {self.download_sha256}"
                    )
                os.replace(temporary, cache)
        data = self._installed_bytes()
        digest = sha256_bytes(data)
        if digest != self.sha256:
            raise RuntimeError(
                f"source for {self.relative_path} has sha256 {digest}, expected {self.sha256}"
            )
        target = self._target(ctx)
        ctx.tx.snapshot_file(target)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix=".steampatch-", dir=os.path.dirname(target))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o644)
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return {
            "changed": True,
            "path": target,
            "sha256": digest,
            "source": self.url or self.source_path,
            "archive_member": self.archive_member,
        }


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "steampatch/0.1"})
    with urllib.request.urlopen(request, timeout=60) as response, open(destination, "wb") as handle:
        shutil.copyfileobj(response, handle)
        handle.flush()
        os.fsync(handle.fileno())


class WriteTextFile(Action):
    """Write a small text/config file inside the game directory.

    Missing files are removed again on revert; existing files are restored from
    the transaction backup.  This is handy for games that read an override file
    from their install directory.
    """

    id = "write-text-file"

    def __init__(self, relative_path: str, content: str, title: Optional[str] = None):
        self.relative_path = relative_path
        self.content = content
        self.title = title or f"Write {relative_path}"
        self.resource = f"file:{relative_path}"

    def _path(self, ctx: ActionContext) -> str:
        return os.path.join(ctx.game.install_path, self.relative_path)

    def check(self, ctx: ActionContext) -> CheckResult:
        path = self._path(ctx)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as handle:
                    if handle.read() == self.content:
                        return CheckResult("applied", f"{self.relative_path} already has the expected contents")
            except OSError as error:
                return CheckResult("blocked", f"cannot read {path}: {error}")
        return CheckResult("ready", f"would write {self.relative_path}")

    def apply(self, ctx: ActionContext) -> Dict[str, object]:
        path = self._path(ctx)
        ctx.tx.snapshot_file(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(self.content)
            handle.flush()
            os.fsync(handle.fileno())
        return {"changed": True, "path": path}
