"""ANONYMOUS;CODE (app 2291020).

This is the Linux/Proton port of the guarded fixes from zigrok/play-it-here.
The macOS project found two independent problems:

* built-in Wine XAudio2 failed on voiced dialogue; Microsoft's x86 XAudio2
  redistributable installed beside game.exe fixed the voices;
* Wine's Media Foundation source reader omitted movie display metadata and
  produced 1920x1080 NV12 samples while the game's converter expected 1088 rows.
  A game-local mfreadwrite.dll shim supplies the metadata and pads the frames.

On this machine the same game.exe build is installed (build 12151712, sha256
df373c4d...), so the shim's guarded game-layout hooks also match.  Unlike the
macOS runtime, Proton already provides DXVK and the Vulkan DXGI path, so only
the audio and media pieces are installed here.
"""

from __future__ import annotations

import os
import shlex
import re
from pathlib import Path
from typing import List

from ..actions import ActionContext, CheckResult, InstallFile, SetCompatTool, SetLaunchEnvironment, sha256_file
from ..steam import SteamGame
from . import Profile, register

ASSET_DIR = Path(__file__).resolve().parents[1] / "assets" / "anonymous-code"
MEDIA_DLL = ASSET_DIR / "mfreadwrite.dll"
MEDIA_SHA256 = "40d07c64056df497541ceebd37360ada08a59f9cfd729b3b2b357cd2fd3ac623"

XAUDIO_URL = (
    "https://api.nuget.org/v3-flatcontainer/microsoft.xaudio2.redist/1.2.13/"
    "microsoft.xaudio2.redist.1.2.13.nupkg"
)
XAUDIO_ARCHIVE_SHA256 = "bc83d03f6b8615742e583317360336905a104bfa4d30a4d05da65fca424840a2"
XAUDIO_DLL_SHA256 = "df093aaadcb184d58527a83b699beb618714adae9e3174209053be6c7085fc64"
XAUDIO_MEMBER = "build/native/release/bin/x86/xaudio2_9redist.dll"


def _log_paths(game: SteamGame) -> List[str]:
    candidates = [
        os.path.expanduser("~/steam-2291020.log"),
        os.path.join(game.compatdata_path, "gstreamer-1.0"),
    ]
    return [path for path in candidates if os.path.exists(path)]


def _xaudio2() -> InstallFile:
    return InstallFile(
        "XAudio2_9.dll",
        sha256=XAUDIO_DLL_SHA256,
        url=XAUDIO_URL,
        archive_member=XAUDIO_MEMBER,
        download_sha256=XAUDIO_ARCHIVE_SHA256,
        title="Install Microsoft XAudio2 Redist 1.2.13 (x86) for voiced dialogue",
    )


def _media_shim() -> InstallFile:
    return InstallFile(
        "mfreadwrite.dll",
        sha256=MEDIA_SHA256,
        source_path=str(MEDIA_DLL),
        title="Install the game-local mfreadwrite movie compatibility shim",
    )


class _GameProton(SetCompatTool):
    def __init__(self):
        super().__init__(
            "proton_experimental",
            title="Run ANONYMOUS;CODE through Proton Experimental or Proton 11",
        )

    def check(self, ctx: ActionContext) -> CheckResult:
        # Re-evaluate on each preflight, including the one after Steam exits.
        self.tool_name = "proton_experimental"
        if not ctx.steam.compat_tool_available(self.tool_name):
            if not ctx.steam.compat_tool_available("proton_11"):
                return CheckResult("blocked", "Install Proton Experimental or Proton 11")
            self.tool_name = "proton_11"
        return super().check(ctx)


INPUT_SHA256 = "83830d542eeec8ddbe16e459de0d75a7c1f294212ef6f26f2b9aa705e6f2fffc"
FADE_INPUT_SHA256 = "d6083d6af6d068a20482c7b51415bc886d99d7033ce54848618224d5ee5d6297"
FAST_INPUT_SHA256 = "a90aab7ebc3eb611ae708f353312511eac0ed805dc8a91cec59691cc810130f5"
QUEUE_INPUT_SHA256 = "8929ba34bbf8b0687a394a00099e060d330a037a75f22e4997a859ec748a7e27"
LIVE_INPUT_SHA256 = "10d40a0bd9a70c72b2b8d265678920b6530621c7d1dd9911c93180e0919c0d69"
TAB_INPUT_SHA256 = "fb2826989c68ed9b85c78b424a2a6af66f7270796b19a7e861de7b286a5ef508"
FOOTER_INPUT_SHA256 = "239d51b132a203416be90864f48ee211b3647e8fefed2fa42a24178e76bd032f"
PROMPTS_SHA256 = "3d8a2d54a398d5a0980a25620d34e7440a6e7ea9b342ee840d15c73f3556d9d4"
FADE_PROMPTS_SHA256 = "348d89708d4d173709e96a10e69151f9b09cdb921bb14d44c95a0b96ba3a8eb7"
FAST_PROMPTS_SHA256 = "48da00134b5fa5a7ae908fb0634a7e25c6d41a0518f0d2ce4dc994b6c2b07d74"
TAB_PROMPTS_SHA256 = "983b7099d087e9094491122b030ebf1193356bf52b5d4aaabe6000c7a87ff409"
FOOTER_PROMPTS_SHA256 = "6e8597ffe9ef202a3fdde1f6e9718be5eb0a90a6555cdb1521188e015e08dade"
LAUNCH_SHA256 = "0f713354d8f1fc9bc08f66624a8963ac458c15da58249200d3e9acc2c9aa4448"
OLD_INPUT_SHA256 = "e755da856cef3e42c503f5dab101b1dcd83cb82fa6c4d5da703c0068c960ee91"
HELP_SHA256 = "7be04b802a5e6a31cadabd44f1a2ce755d6927efbe3414cec9d0078f98088c64"
SMOOTH_SHA256 = "2b74b43aaf71f378f885e7cec7523aaf443b3414c016acc8ee75da5a7a13c1f0"
LEGACY_PROMPTS_SHA256 = "d82434abdf298870d2bae8491f7a4f0fed3982dd7e891ce95319e79528a478f4"
GAME_SHA256 = "df373c4d6e1e050e8ad36bf1842cf7620818da5687a70f9d0bb4daa450a2f4ef"


class _ControllerPrompts(InstallFile):
    # Proton's native d3d11 override already loads game-local DLLs.
    requires_steam_closed = False

    def __init__(self):
        super().__init__(
            "d3d11.dll",
            sha256=PROMPTS_SHA256,
            source_path=str(ASSET_DIR / "d3d11.dll"),
            title="Show Xbox and Steam Deck button prompts in English menus (DXVK)",
        )

    def check(self, ctx: ActionContext) -> CheckResult:
        root = Path(ctx.game.install_path)
        exe = root / "game.exe"
        if not exe.is_file() or sha256_file(str(exe)) != GAME_SHA256:
            return CheckResult("blocked", "Controller prompts require game.exe from build 12151712")
        if any(p.name.lower() == "d3d11.dll" and p.name != self.relative_path for p in root.iterdir()):
            return CheckResult("blocked", "Another D3D11 override is already installed")
        target = root / self.relative_path
        if target.is_symlink():
            return CheckResult("blocked", "Refusing to replace a linked D3D11 override")
        if target.is_file() and sha256_file(str(target)) in (
            LEGACY_PROMPTS_SHA256, SMOOTH_SHA256, HELP_SHA256, FOOTER_PROMPTS_SHA256, TAB_PROMPTS_SHA256,
            FAST_PROMPTS_SHA256, FADE_PROMPTS_SHA256,
        ):
            if not Path(self.source_path).is_file() or sha256_file(self.source_path) != self.sha256:
                return CheckResult("blocked", "Missing or invalid controller prompt update")
            result = CheckResult("ready", "would upgrade the original controller prompt DLL")
        else:
            result = super().check(ctx)
        if result.status == "ready" and ctx.steam.game_running(ctx.game):
            return CheckResult("blocked", "Close the game and its launcher before installing prompts")
        return result


class _ControllerInput(InstallFile):
    requires_steam_closed = False

    def __init__(self):
        super().__init__(
            "xinput1_4.dll", sha256=INPUT_SHA256,
            source_path=str(ASSET_DIR / "xinput1_4.dll"),
            title="Enable View shortcuts and controller detection",
        )

    def check(self, ctx: ActionContext) -> CheckResult:
        root = Path(ctx.game.install_path)
        for path in root.iterdir():
            if path.name.lower() == self.relative_path and (
                path.is_symlink() or path.name != self.relative_path or not path.is_file()
            ):
                return CheckResult("blocked", "Existing XInput override needs manual review")
        target = root / self.relative_path
        if target.is_file() and sha256_file(str(target)) in (
            OLD_INPUT_SHA256, FOOTER_INPUT_SHA256, TAB_INPUT_SHA256, LIVE_INPUT_SHA256, QUEUE_INPUT_SHA256,
            FAST_INPUT_SHA256, FADE_INPUT_SHA256,
        ):
            if not Path(self.source_path).is_file() or sha256_file(self.source_path) != self.sha256:
                return CheckResult("blocked", "Missing or invalid XInput update")
            result = CheckResult("ready", "would upgrade the controller shortcut DLL")
        else:
            result = super().check(ctx)
        if result.status == "ready" and ctx.steam.game_running(ctx.game):
            return CheckResult("blocked", "Close the game and launcher before installing shortcuts")
        return result


class _GameOverrides(SetLaunchEnvironment):
    """Merge only known ANONYMOUS;CODE overrides, preserving other options."""

    def _combine(self, current):
        if current and current.count(f"{self.key}=") > 1:
            return None
        existing = self._existing(current)
        if not existing:
            return None if existing == "" else super()._merged(current)
        allowed = {"xaudio2_9=n,b", "mfreadwrite=n,b", "xinput1_4=n,b"}
        parts = existing.split(";")
        if not set(parts) <= allowed:
            return None
        for item in self.value.split(";"):
            if item not in parts:
                parts.append(item)
        combined = ";".join(parts)
        if combined == existing:
            return current
        for quote in ('"', "'", ""):
            old = f"{self.key}={quote}{existing}{quote}"
            if old in current:
                return current.replace(old, f'{self.key}="{combined}"', 1)
        return None

    def check(self, ctx: ActionContext) -> CheckResult:
        if ctx.steam.localconfig_path is None:
            return super().check(ctx)
        current = ctx.steam.launch_options_for(ctx.game.appid)
        merged = self._combine(current)
        if merged is None:
            return CheckResult("blocked", "Unrecognized WINEDLLOVERRIDES, merge manually")
        if merged == current:
            return CheckResult("applied", f"Already enabled: {self.value}")
        return CheckResult("ready", f"Would enable {self.value} and preserve existing fixes")

    def _merged(self, current):
        merged = self._combine(current)
        if merged is None:
            raise RuntimeError("Steam DLL overrides changed during apply")
        return merged


class _DirectLaunch(_GameOverrides):
    def __init__(self):
        super().__init__("WINEDLLOVERRIDES", "xinput1_4=n,b",
                         title="Skip the desktop launcher and enable Config display options")

    def check(self, ctx):
        script = Path(ctx.game.install_path) / "ac-launch.py"
        if script.is_symlink() or not re.fullmatch(r"[\w /.+()-]+", str(script)):
            return CheckResult("blocked", "Unsupported launch script path")
        self.wrapper = f"python3 -I {shlex.quote(str(script))} %command%"
        if ctx.steam.localconfig_path is None:
            return super().check(ctx)
        current = ctx.steam.launch_options_for(ctx.game.appid)
        merged = self._combine(current)
        if merged is None:
            return CheckResult("blocked", "Review custom launch options before enabling direct launch")
        if merged == current:
            return CheckResult("applied", "Direct launch already enabled")
        return CheckResult("ready", "Would enable direct launch and preserve existing DLL overrides")

    def _combine(self, current):
        merged = super()._combine(current)
        if not merged or merged.count("%command%") != 1 or not merged.endswith("%command%"):
            return None
        suffix = self.wrapper if merged.endswith(self.wrapper) else "%command%"
        prefix = merged[:-len(suffix)]
        # Only insert after simple environment assignments, never inside another command.
        if not re.fullmatch(r'(?:[A-Za-z_]\w*=(?:"[\w.,;=/-]+"|[\w.,=/-]+) +)*', prefix):
            return None
        return prefix + self.wrapper


def _dll_overrides(value: str) -> SetLaunchEnvironment:
    return _GameOverrides(
        "WINEDLLOVERRIDES",
        value,
        title=f"Enable native DLL overrides: {value}",
    )


register(
    Profile(
        appid=2291020,
        slug="anonymous-code",
        title="ANONYMOUS;CODE",
        summary=(
            "Voiced dialogue needs Microsoft XAudio2; movie playback needs a "
            "game-local Media Foundation reader shim."
        ),
        doc="docs/games/anonymous-code.md",
        version=1,
        default_variant="default",
        variants={
            "direct-launch": lambda: [
                _ControllerPrompts(), _ControllerInput(),
                InstallFile("ac-launch.py", sha256=LAUNCH_SHA256,
                            source_path=str(ASSET_DIR / "ac-launch.py")),
                _DirectLaunch(),
            ],
            "controller-help": lambda: [
                _ControllerPrompts(), _ControllerInput(), _dll_overrides("xinput1_4=n,b"),
            ],
            "controller-prompts": lambda: [_ControllerPrompts()],
            "default": lambda: [
                _GameProton(),
                _xaudio2(),
                _media_shim(),
                _dll_overrides("xaudio2_9=n,b;mfreadwrite=n,b"),
            ],
            "audio-only": lambda: [
                _GameProton(),
                _xaudio2(),
                _dll_overrides("xaudio2_9=n,b"),
            ],
            "video-only": lambda: [
                _GameProton(),
                _media_shim(),
                _dll_overrides("mfreadwrite=n,b"),
            ],
        },
        notes=[
            "Only app 2291020 is changed; no other Proton game is affected.",
            "The two DLLs are added beside game.exe and loaded through Steam launch options.",
            "Steam updates can replace added game files. Re-run `steampatch fix 2291020` after an update.",
            "The mfreadwrite shim is specific to the supported game build and refuses unrecognized memory layouts where applicable.",
            "First apply downloads the Microsoft XAudio2 Redist archive from NuGet and verifies its SHA-256.",
        ],
        log_paths=_log_paths,
    )
)
