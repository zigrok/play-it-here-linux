# steampatch

`steampatch` is a small, reversible command-line patcher for Steam games on
Linux. It discovers your Steam libraries, identifies whether a game is running
natively or through Proton, applies a per-game fix profile, and records enough
state to undo every change.

The first supported game is **Human Fall Flat** (app `477160`). Its abandoned
native Linux build crashes during play; the profile switches the game to the
Windows build through Proton. See
[docs/games/human-fall-flat.md](docs/games/human-fall-flat.md) for the full
diagnosis and the record of what was tried.

**ANONYMOUS;CODE** (app `2291020`) is also supported. Its profile ports the
macOS `play-it-here` fixes: Microsoft XAudio2 for voiced dialogue and a
game-local Media Foundation shim for movie playback. See
[docs/games/anonymous-code.md](docs/games/anonymous-code.md).

## Why another patcher?

Most Linux game fixes are one of these:

* a Steam Play / Proton compatibility override,
* a launch option,
* a small config file in the game directory,
* a byte patch to an executable or asset.

`steampatch` treats all of them as composable, reversible actions. Every game
gets a profile; every action is checked before it runs; every modified file is
backed up first. No more "what did I change six months ago?".

## Requirements

* Linux with Steam installed (native, distro package, or Flatpak).
* Python 3.9 or newer.
* Proton is only needed for games whose fix uses it.

No third-party Python packages are required.

## Install

From this repository, no third-party packages or `pip` are required:

```bash
# Run directly from the checkout
./bin/steampatch --help

# Put it on PATH for your user
ln -sfn "$PWD/bin/steampatch" ~/.local/bin/steampatch
steampatch --help
```

Alternatively, install it as a Python package:

```bash
# Recommended if pip is available
python3 -m pip install --user --break-system-packages -e .
# or, if you use pipx:
pipx install --editable .
```

If your shell cannot find `steampatch` after a `--user` install, add
`~/.local/bin` to `PATH`.

## Quick start

```bash
# 1. See what Steam has installed and which games have profiles
steampatch list

# 2. Inspect one game (name or app ID both work)
steampatch info "Human Fall Flat"

# 3. Full diagnosis: native vs Proton, prefixes, tools, logs
steampatch detect 477160

# 4. Preview the fix without touching anything
steampatch fix 477160 --dry-run

# 5. Apply it. Steam must be closed for config edits; this closes and reopens
#    Steam for you after asking for confirmation.
steampatch fix 477160 --restart-steam

# 6. Follow the game's log
steampatch logs 477160 --lines 120

# 7. Undo everything recorded for the game
steampatch revert 477160 --restart-steam
```

For ANONYMOUS;CODE (app `2291020`), the profile installs two pinned DLLs beside
`game.exe` and adds Wine DLL overrides:

```bash
steampatch fix 2291020 --dry-run
steampatch fix 2291020 --restart-steam

# Optional English menu prompts for Xbox and Steam Deck (Proton/DXVK)
steampatch fix 2291020 --variant controller-prompts

# Or include the interactive Help diagram and View shortcuts
steampatch fix 2291020 --variant controller-help --restart-steam

# Or include all controller features and skip the launcher (Config → View or F5)
steampatch fix 2291020 --variant direct-launch --restart-steam
```

## Commands

| Command | What it does |
| --- | --- |
| `list` (`ls`) | List installed games, effective launch mode, size, and whether a profile exists. `--json`, `--sort name\|size\|played`, `--all`. |
| `info <game>` | Install path, build ID, platform, executables, current Proton mapping, profile summary. |
| `detect <game>` (`diagnose`) | Deeper diagnosis: Steam root/libraries, user config, running state, Windows/native files, Proton prefix, installed tools, logs. |
| `fix <game>` (`apply`, `patch`) | Apply the game's profile. Supports `--dry-run`, `--variant`, `--yes`, `--force`, `--restart-steam`. |
| `revert <game>` (`undo`, `restore`) | Restore the backups recorded by the last `fix`. |
| `status [game]` | Show fixes currently recorded by `steampatch`. |
| `profiles` | List supported games, their variants, and the actions they apply. |
| `logs <game>` | Print known logs (native Unity log, Proton Unity log, etc.); `--lines`, `--follow`. |
| `doctor` | Check Steam discovery, user config, writability, Proton tools, and the state directory. |
| `path <game>` | Print only the install directory, for scripts. |

Global options: `--steam-root PATH`, `--no-color`, `-v/--verbose`, `--version`.

Run `steampatch <command> --help` for command-specific help.

## How changes are kept safe

1. **Preflight checks.** Each action reports `ready`, `applied`, or `blocked`
   before anything is written. A blocked action stops the whole plan.
2. **Steam must be closed.** Steam rewrites `localconfig.vdf` on exit, so config
   edits made while it is running can be lost. `--restart-steam` shuts Steam
   down gracefully, applies the change, and starts it again.
3. **Backups before writes.** Every file touched is copied to
   `~/.local/state/steampatch/backups/<appid>/<timestamp>/` before the first
   modification. The applied run is recorded in
   `~/.local/state/steampatch/applied/<appid>.json`.
4. **Automatic rollback.** If an action fails mid-apply, the files changed in
   that run are restored before the command exits.
5. **Explicit revert.** `steampatch revert <game>` restores all recorded
   snapshots and deletes files that did not exist before.
6. **Build guards for binary patches.** Profiles can require the original bytes
   at each offset. A version mismatch stops the patch unless `--force` is used.

State lives under `$XDG_STATE_HOME/steampatch` (default
`~/.local/state/steampatch`). Set `STEAMPATCH_STATE_DIR` to move it.

## Supported games

| Game | App ID | Fix | Documentation |
| --- | --- | --- | --- |
| Human Fall Flat | 477160 | Windows build via GE-Proton9-27, optional DualSense deadzone/Steam Input fix | [docs/games/human-fall-flat.md](docs/games/human-fall-flat.md) |
| ANONYMOUS;CODE | 2291020 | Microsoft XAudio2 for voices + game-local Media Foundation shim for movies | [docs/games/anonymous-code.md](docs/games/anonymous-code.md) |

## Adding support for another game

Profiles are ordinary Python modules under `steampatch/profiles/`. A profile
lists actions such as `SetCompatTool`, `SetLaunchOptions`,
`SetLaunchEnvironment`, `InstallFile`, `BinaryPatch`, or `WriteTextFile`, plus
documentation and log locations.

See [docs/adding-a-game.md](docs/adding-a-game.md) for a complete walkthrough,
and [docs/design.md](docs/design.md) for the architecture.

## Troubleshooting

**"no Steam installation found"** — pass `--steam-root ~/.local/share/Steam`
(or `~/.var/app/com.valvesoftware.Steam/data/Steam` for Flatpak) or set
`STEAM_ROOT`.

**"Steam is running"** — close Steam, or use `--restart-steam`. The latter asks
for confirmation unless `--yes` is also passed.

**The fix was applied but the game still crashes** — run
`steampatch logs <game> --lines 200`. For Proton issues, enable a Proton log
with the `SetLaunchOptions` action or Steam's own launch options
(`PROTON_LOG=1 %command%`), then inspect `~/steam-<appid>.log`.

**Steam downloaded nothing after switching to Proton** — launch the game once.
Steam fetches the Windows depot as part of the first Proton launch.

**A controller keeps moving after the stick is released** — check the raw
center values first (`/dev/input/js*`). Small offsets are normal; games with a
tiny deadzone amplify them. Use a profile variant with `SDL_JOYSTICK_DEADZONE`
or increase the per-stick deadzone in Steam Input.

**I want to start over** — `steampatch status`, then
`steampatch revert <game> --restart-steam`.

## Development

```bash
python3 -m unittest discover -v
```

The test suite covers the KeyValues parser, in-place config editing, Steam
discovery, backups, and revert semantics.

## License

MIT for original code and documentation. See [LICENSE](LICENSE) and
[THIRD_PARTY.md](THIRD_PARTY.md) for bundled tools and downloaded components.
