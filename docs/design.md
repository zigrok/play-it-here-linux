# Design

`steampatch` separates four concerns:

1. **Discovery** (`steampatch/steam.py`) — find Steam roots, libraries,
   manifests, the active user's `localconfig.vdf`, installed Proton tools, and
   whether Steam or a game is running.
2. **Game knowledge** (`steampatch/profiles/`) — one module per game. A profile
   names actions, log locations, variants, and a documentation page.
3. **Actions** (`steampatch/actions.py`) — reusable, checked, reversible units
   of work: compatibility-tool mappings, launch options, binary patches, and
   text files.
4. **Safety** (`steampatch/state.py`) — snapshots before writes, applied-state
   records, and restoration.

The CLI (`steampatch/cli.py`) only coordinates: resolve game → build plan →
show checks → confirm → stop Steam if needed → apply → save.

## Discovery

Steam roots are tried in this order:

1. `--steam-root` / `STEAM_ROOT`
2. `~/.steam/steam`
3. `~/.steam/root`
4. `~/.local/share/Steam`
5. `~/.var/app/com.valvesoftware.Steam/data/Steam` (Flatpak)

Every root's `steamapps/libraryfolders.vdf` is parsed to find additional
libraries. Games come from `steamapps/appmanifest_*.acf`.

Platform detection looks at the game's root directory:

* `.exe` files → Windows build
* ELF files (`.x86`, `.x86_64`, extensionless binaries, `.sh`) → Linux build
* both → `mixed`

The *effective* launch mode is separate: a per-app entry under
`CompatToolMapping` in Steam's global `config/config.vdf` wins over the
installed platform. Modern Steam ignores compatibility mappings written to
`localconfig.vdf`; `steampatch` detects that legacy layout and can migrate it.

## Profiles

A profile is metadata plus one or more variants:

```python
Profile(
    appid=123,
    slug="my-game",
    title="My Game",
    summary="...",
    doc="docs/games/my-game.md",
    version=1,
    default_variant="default",
    variants={
        "default": lambda: [SetCompatTool("proton_experimental")],
    },
    notes=["..."],
    log_paths=lambda game: [...],
)
```

Variants let one game carry more than one supported route (for example Proton
Experimental vs Proton 8.0) without duplicating the profile.

Profiles are registered by importing their module at the bottom of
`steampatch/profiles/__init__.py`. They must not perform I/O at import time.

## Actions

Every action implements:

```python
check(ctx) -> CheckResult(status, message)
apply(ctx) -> dict            # details recorded in the applied state
requires_steam_closed: bool
```

`status` is one of:

* `ready` — the change is needed and safe to apply
* `applied` — it is already in place; skipped
* `blocked` — a precondition failed; the whole plan stops

Built-in actions:

| Action | Use |
| --- | --- |
| `SetCompatTool(name, priority)` | Force a Proton/compat tool for the app. |
| `ClearCompatTool()` | Remove the per-app override. |
| `SetLaunchOptions(text)` | Set Steam launch options. |
| `SetLaunchEnvironment(key, value)` | Add one env assignment before `%command%` without clobbering unrelated options. |
| `ClearLaunchOptions()` | Remove launch options. |
| `SetSteamInput(enabled)` | Enable/disable Steam Input for one app. |
| `SetControllerDeadzone(value)` | Set Steam Input's per-controller stick deadzone. |
| `InstallFile(...)` | Install a SHA-256-pinned DLL/data file from a bundled asset or URL into the game directory. |
| `BinaryPatch(relative_path, specs)` | Patch bytes, guarded by expected original bytes and backed up. |
| `WriteTextFile(relative_path, content)` | Write a small override/config file inside the install directory. |

A profile should prefer the least invasive action that works. Config edits are
cheaper and more portable than binary patches; binary patches are tied to a
build ID.

## KeyValues editing

Steam config files are KeyValues. `steampatch/vdf.py` parses them into nested
dictionaries for reads, but writes with **targeted text edits** rather than
re-serializing the file. A one-line change stays a one-line change, which makes
backups and manual review practical.

The editor understands:

* quoted and unquoted strings,
* `//` and `/* */` comments,
* escaped quotes and backslashes,
* the `UserLocalConfigStore` wrapper Steam uses in `localconfig.vdf`,
* the `InstallConfigStore → Software → Valve → Steam` path Steam uses for
  compatibility-tool mappings in `config.vdf`,
* the `UserLocalConfigStore → Software → Valve → Steam → apps` path current
  Steam clients use for per-app `LaunchOptions`, with migration from the older
  top-level `apps` layout,
* direct-child lookup, so a nested `apps` block is not confused with the
  top-level one.

## Safety model

* `check` runs before any mutation.
* `Transaction.snapshot_file` copies a file once per run, before the first
  write.
* An apply failure triggers `Transaction.revert()` in the same process.
* On success, the run is persisted to
  `$XDG_STATE_HOME/steampatch/applied/<appid>.json`.
* `revert` replays snapshots in reverse order. Files that did not exist before
  the fix are deleted.
* Steam must be closed for actions that write its config. The CLI can stop and
  restart Steam when `--restart-steam` is passed.

## What is intentionally not implemented

* Downloading or managing Steam's game content. Steam does that.
* Running arbitrary commands during apply. Actions are explicit and checked;
  add a dedicated action first if a game needs something else.
* Silent edits while Steam is running. Steam owns those files and will
  overwrite them.
* Arbitrary DLL injection into a running process. `InstallFile` only places a
  pinned file on disk and the profile opts into a Wine DLL override.
