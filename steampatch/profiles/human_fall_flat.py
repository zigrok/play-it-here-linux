"""Human Fall Flat (app 477160).

The native Linux build is abandoned and crashes with a NULL exception during
play.  Running the Windows build through Proton is the community-supported
route.  This profile only changes Steam's per-app compatibility mapping; it
does not modify game files.
"""

from __future__ import annotations

import os

from ..actions import (
    ClearLaunchOptions,
    SetCompatTool,
    SetControllerDeadzone,
    SetSteamInput,
)
from ..steam import SteamGame
from . import Profile, register


def _log_paths(game: SteamGame) -> List[str]:
    proton_data = os.path.join(
        game.proton_prefix,
        "drive_c",
        "users",
        "steamuser",
        "AppData",
        "LocalLow",
        "NoBrakesGames",
        "Human",
    )
    candidates = [
        # Native Unity log.
        os.path.expanduser("~/.config/unity3d/NoBrakesGames/Human/Player.log"),
        # Windows build under Proton. Older Unity versions use output_log.txt.
        os.path.join(proton_data, "output_log.txt"),
        os.path.join(proton_data, "Player.log"),
    ]
    existing = [path for path in candidates if os.path.exists(path)]
    return sorted(existing, key=lambda path: os.path.getmtime(path), reverse=True)


register(
    Profile(
        appid=477160,
        slug="human-fall-flat",
        title="Human Fall Flat",
        summary=(
            "Native Linux build crashes with a NULL exception; Proton 11 and GE-Proton10 "
            "still crash in Media Foundation. Use GE-Proton9-27 (Proton 9 base), "
            "the version range recommended for this game."
        ),
        doc="docs/games/human-fall-flat.md",
        version=3,
        default_variant="ge-proton-9",
        variants={
            "ge-proton-9": lambda: [
                SetCompatTool("GE-Proton9-27", title="Run Human Fall Flat through GE-Proton9-27")
            ],
            "ge-proton-9-steam-input": lambda: [
                SetCompatTool("GE-Proton9-27", title="Run Human Fall Flat through GE-Proton9-27"),
                SetSteamInput(True),
                ClearLaunchOptions(),
                SetControllerDeadzone(5000),
            ],
            "ge-proton-10": lambda: [
                SetCompatTool("GE-Proton10-34", title="Run Human Fall Flat through GE-Proton10-34")
            ],
            "experimental": lambda: [
                SetCompatTool("proton_experimental", title="Run Human Fall Flat through Proton Experimental")
            ],
            "proton-10": lambda: [
                SetCompatTool("proton_10", title="Run Human Fall Flat through Proton 10.0")
            ],
            "proton-9": lambda: [
                SetCompatTool("proton_9", title="Run Human Fall Flat through Proton 9.0")
            ],
            "proton-8": lambda: [
                SetCompatTool("proton_8", title="Run Human Fall Flat through Proton 8.0")
            ],
        },
        notes=[
            "This changes Steam's compatibility-tool mapping for app 477160 only.",
            "Default: GE-Proton9-27 (Proton 9 base), installed under compatibilitytools.d. Proton 11/Experimental and GE-Proton10-34 still hit an MFReadWrite crash when loading scenes.",
            "The first launch through Proton may download the Windows depot (roughly 2.3 GB).",
            "The Windows save/config location lives under the Proton prefix, so native and Proton progress may not be shared.",
            "If GE-Proton9-27 is missing, install Proton 9.0 from Steam and run `steampatch fix 477160 --variant proton-9`.",
            "Controller drift/stuck movement: `ge-proton-9-steam-input` keeps Steam Input enabled, clears launch options, and sets the DualSense deadzone to 5000 via Steam's controller preferences. The earlier no-Steam-Input variant was removed after it made the controllers stop working.",
        ],
        log_paths=_log_paths,
    )
)
