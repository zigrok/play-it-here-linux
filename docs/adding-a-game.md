# Adding a game profile

This walkthrough adds support for a new game. The example uses a fictional
`appid` and a Proton override; the same steps apply to binary patches and
config files.

## 1. Gather the facts

```bash
steampatch list
steampatch info <appid-or-name>
steampatch detect <appid-or-name>
```

Write down:

* app ID, install path, build ID,
* whether the installed files are native Linux, Windows, or both,
* whether a Proton prefix already exists,
* the crash symptom and the log that proves it.

Do not guess. A profile is a claim about a specific build; record the build ID
in the documentation.

## 2. Create the profile module

Add `steampatch/profiles/my_game.py`:

```python
from __future__ import annotations

import os

from ..actions import SetCompatTool, SetLaunchOptions
from ..steam import SteamGame
from . import Profile, register


def _log_paths(game: SteamGame) -> list[str]:
    paths = [
        # Native Unity log (company/product names come from ProjectSettings).
        os.path.expanduser("~/.config/unity3d/Studio/Product/Player.log"),
        # Windows Unity log inside the Proton prefix.
        os.path.join(
            game.proton_prefix,
            "drive_c/users/steamuser/AppData/LocalLow/Studio/Product/Player.log",
        ),
    ]
    return [path for path in paths if os.path.exists(path)]


register(
    Profile(
        appid=123456,
        slug="my-game",
        title="My Game",
        summary="Native build crashes on level load; use Proton Experimental.",
        doc="docs/games/my-game.md",
        version=1,
        default_variant="experimental",
        variants={
            "experimental": lambda: [SetCompatTool("proton_experimental")],
            "proton-8": lambda: [SetCompatTool("proton_8")],
        },
        notes=[
            "Changes only app 123456.",
            "First Proton launch may download the Windows depot.",
        ],
        log_paths=_log_paths,
    )
)
```

Then import it in `steampatch/profiles/__init__.py`:

```python
from . import human_fall_flat  # noqa: E402,F401
from . import my_game  # noqa: E402,F401
```

## 3. Choose the least invasive action

### Proton / Steam Play

```python
SetCompatTool("proton_experimental", priority=250)
SetCompatTool("proton_8", priority=250)
```

Tool names follow Steam's internal names: `proton_experimental`, `proton_8`,
`proton_9`, `proton_hotfix`, or the folder name of a custom tool in
`compatibilitytools.d`. `steampatch detect` lists the names it found.

### Launch options

```python
SetLaunchOptions("PROTON_LOG=1 %command%")
SetLaunchOptions("-dx11 %command%")
```

`SetLaunchOptions` replaces the whole value. There is currently no append
action; include the full desired command line.

### Binary patch

Binary patches are for fixes that cannot be expressed as a Steam setting. They
are tied to a build. Always set `expected` so the tool refuses to patch a
different build:

```python
from ..actions import BinaryPatch, BinaryPatchSpec

def _patch() -> list:
    return [
        BinaryPatch(
            "Game/bin/Game.x86_64",
            [
                BinaryPatchSpec(
                    offset=0x1234,
                    expected=bytes.fromhex("0f 84 90 00 00 00"),
                    replacement=bytes.fromhex("90 90 90 90 90 90"),
                    note="NOP the unconditional jump that skips the level loader",
                )
            ],
            title="Fix level-load crash",
        )
    ]
```

Find offsets with your normal reverse-engineering tools (`objdump`, `gdb`,
`rizin`, `Ghidra`). Record:

* the exact build ID from `steampatch info`,
* how the offset was found,
* the original and replacement bytes,
* what the patch does,
* whether it was verified in play.

Patching an executable invalidates Steam's file validation. A later
`steampatch revert` restores the snapshot; Steam's "Verify integrity of game
files" is the fallback.

### Launch environment variables

Use `SetLaunchEnvironment` instead of replacing the whole launch-option string
when a game needs one environment assignment:

```python
SetLaunchEnvironment("WINEDLLOVERRIDES", "xaudio2_9=n,b")
```

It inserts the assignment before `%command%` and refuses to overwrite a
different existing value for the same variable. This keeps unrelated user
options (MangoHud, `PROTON_LOG`, game arguments) intact.

### Installing a pinned DLL or file

`InstallFile` copies a SHA-256-pinned file into the game directory from either a
bundled asset or a URL. For NuGet archives, use `archive_member` to select the
file and `download_sha256` to verify the archive:

```python
InstallFile(
    "XAudio2_9.dll",
    sha256="df093aaadcb184d58527a83b699beb618714adae9e3174209053be6c7085fc64",
    url="https://api.nuget.org/v3-flatcontainer/microsoft.xaudio2.redist/1.2.13/"
        "microsoft.xaudio2.redist.1.2.13.nupkg",
    archive_member="build/native/release/bin/x86/xaudio2_9redist.dll",
    download_sha256="bc83d03f6b8615742e583317360336905a104bfa4d30a4d05da65fca424840a2",
)
```

An existing destination with a different hash blocks the plan. Record where the
binary came from, why it is needed, and its license in the game page and
`THIRD_PARTY.md`. For a bundled binary, add it under `steampatch/assets/<game>/`
and include the build source/command in `tools/README.md`.

### Config file inside the game directory

```python
WriteTextFile("config/override.cfg", "[Graphics]\nvsync=false\n")
```

Use this only when the game reads an external file. Existing files are backed
up; files created by the action are deleted on revert.

## 4. Write the game's documentation page

Create `docs/games/my-game.md` with:

* app ID, install path, build ID tested,
* exact symptom and reproduction steps,
* evidence (log lines, error messages),
* what was diagnosed,
* attempts in order, including failed attempts,
* the fix that worked (or "pending verification" if it has not been played),
* how to revert,
* side effects (save location, download size, anti-cheat, multiplayer).

The point is that the next person does not repeat the investigation.

## 5. Test

```bash
python3 -m unittest discover -v
steampatch profiles
steampatch detect <appid>
steampatch fix <appid> --dry-run
```

Then apply with `--restart-steam`, launch the game, and verify the symptom is
gone. Update the documentation with the result. If the fix fails, run
`steampatch revert <appid> --restart-steam` and document that too.

## 6. Add a test when behavior is non-trivial

Pure profile metadata rarely needs a test. New actions or new parsing behavior
should get one under `tests/`. Keep tests hermetic: use temporary directories
and fake Steam roots, never the user's real `~/.local/share/Steam`.

## Checklist

- [ ] Profile registered and visible in `steampatch profiles`.
- [ ] Actions are checked and reversible.
- [ ] Build ID recorded.
- [ ] Documentation page lists the symptom, attempts, and result.
- [ ] `steampatch fix <appid> --dry-run` is clean.
- [ ] `steampatch revert <appid> --dry-run` shows the expected files.
- [ ] Tests pass.
