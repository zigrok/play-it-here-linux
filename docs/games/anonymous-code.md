# ANONYMOUS;CODE

| Field | Value |
| --- | --- |
| App ID | `2291020` |
| Steam library | `~/.local/share/Steam` |
| Install path | `~/.local/share/Steam/steamapps/common/AC` |
| Build ID tested | `12151712` |
| `game.exe` SHA-256 | `df373c4d6e1e050e8ad36bf1842cf7620818da5687a70f9d0bb4daa450a2f4ef` |
| Profile | `anonymous-code` v1, variants `default`, `audio-only`, `video-only`, `controller-prompts`, `controller-help`, `direct-launch` |
| Runtime | Proton Experimental preferred, Proton 11.0 supported as fallback |

## Symptom

The game starts and plays, but voiced dialogue is silent. Movie playback also
needs the same Media Foundation workaround that the macOS launcher project
(`zigrok/play-it-here`) developed for this exact game build.

This is a Windows game under Proton. There is no native Linux build.

## Evidence and upstream work

The macOS project records two separate fixes:

1. **Voices:** loading a save caused a division-by-zero inside built-in Wine
   XAudio2. Microsoft's game-local x86 XAudio2 Redist 1.2.13, installed beside
   `game.exe` as `XAudio2_9.dll` with a native override, fixed the reported
   voice failure.
2. **Movies:** Wine's Media Foundation source reader omitted
   `MF_MT_MINIMUM_DISPLAY_APERTURE` and produced 1920x1080 NV12 samples while
   the game's converter expected 1920x1088 rows. A game-local
   `mfreadwrite.dll` shim supplies the aperture, pads NV12 frames, moves movies
   to file-backed streams, and guards the game-specific memory-layout hooks.
   The macOS project confirmed the opening movie playing with correct A/V.

The Linux installation is the same game build: build `12151712` and
`game.exe` SHA-256 `df373c4d…`. The shim's guarded layout checks therefore apply.
The macOS project also used a game-local DXVK 1.10.3 and a Vulkan DXGI backend;
Linux Proton already provides DXVK and Vulkan, so this profile does not install
another D3D11 DLL.

## Attempts

| Date | Attempt | Result |
| --- | --- | --- |
| 2026-11-02 | Inspect the existing Linux installation | Game runs as a 32-bit Windows build under Proton Experimental 11.0-100; prefix exists at `compatdata/2291020/pfx`. Voices are missing. |
| 2026-11-02 | Compare with `zigrok/play-it-here` | Same build ID `12151712` and same `game.exe` SHA-256, so the macOS XAudio2 and Media Foundation fixes are applicable. |
| 2026-11-02 | Install Microsoft XAudio2 Redist 1.2.13 (x86) | `steampatch fix 2291020` downloads the pinned NuGet package, verifies SHA-256, extracts `build/native/release/bin/x86/xaudio2_9redist.dll`, installs it as `AC/XAudio2_9.dll`, and verifies the installed hash. |
| 2026-11-02 | Install the game-local `mfreadwrite` shim | The pinned 32-bit DLL (`sha256 40d07c64…`) is installed beside `game.exe`; the source used to build it is under `tools/mfreadwrite-proxy.c`. |
| 2026-11-02 | Enable native DLL overrides | Steam launch options now contain `WINEDLLOVERRIDES="xaudio2_9=n,b;mfreadwrite=n,b" %command%`. The launcher process tree inherits it, so `game.exe` loads the game-local DLLs. |
| 2026-11-02 | Launch through Steam | The MAGES launcher starts under Proton Experimental with the profile applied. **Voices and movie playback still need manual gameplay verification.** |

## Apply

```bash
steampatch fix 2291020 --dry-run
steampatch fix 2291020 --restart-steam
```

`--restart-steam` is required because the profile edits both Steam config and
the game directory. Steam is stopped before the files are added/changed.

Variants:

```bash
# Both fixes (default)
steampatch fix 2291020

# Voices only, if movies already work
steampatch fix 2291020 --variant audio-only

# Movies only, if voices already work
steampatch fix 2291020 --variant video-only
```

## Optional Xbox and Steam Deck prompts

Close the game and launcher. Run this separately from the audio and movie fix.
Steam can stay open.

```bash
./bin/steampatch fix 2291020 --variant controller-prompts
```

Re-run the same command to upgrade the original pixel-style prompts to the
smoothed vector artwork. The installer recognizes the old DLL by SHA-256.

This adds only `AC/d3d11.dll` for the tested Windows build under Proton with
DXVK. Existing graphics mods using that filename block installation. The
proxy draws a D-pad, A/B/Y buttons, shoulder buttons and right-stick hints
over recognized keycaps in English menu footers. It covers Config, Tips,
Save, Load, Auto Load, Help and legal information. The Help keyboard diagram,
other artwork and control bindings stay intact.

The default uses L1/R1 when Proton sets `SteamDeck=1` and LB/RB elsewhere.
It does not track controller swaps or remaps. For an Xbox controller on a
Deck, prepend `AC_PROMPTS=xbox ` to your existing Steam launch options.
Use `AC_PROMPTS=deck ` for Deck labels or `AC_PROMPTS=off ` for original
keyboard hints. Restart the game. Keep the existing DLL overrides and
`%command%` intact. To unload only this graphics proxy, close the game and
move the steampatch-installed `d3d11.dll` out of AC. The regular revert
command restores **all** recorded changes for this game.

## Controller Help and extra shortcuts

Close the game and launcher first. This includes the prompt graphics above.
Install the default audio/movie fix separately if needed.

```bash
./bin/steampatch fix 2291020 --variant controller-help --dry-run
./bin/steampatch fix 2291020 --variant controller-help --restart-steam
```

The extra variant installs a game-local `xinput1_4.dll` and adds
`xinput1_4=n,b` to this game's Wine overrides. Use Proton with DXVK and
a standard Steam Input gamepad layout. The installer recognizes the earlier
steampatch prompt builds and preserves the audio and video overrides.

Open Help from the title menu or from Menu during play. Use a directional
button or a keyboard arrow to switch the displayed guide. The keyboard and
mouse page is the original English artwork. The two controller guides use
Steam Input's reported device type for the active XInput slot. Some devices
and remaps are indistinguishable. In that case force `AC_PROMPTS=deck` or
`AC_PROMPTS=xbox` before the existing launch options. Use `AC_PROMPTS=off`
to disable both custom artwork and shortcuts. Restart after changing flags.

A confirms, B goes back or cancels auto/skip, X toggles Auto, Y opens the
backlog during dialogue, and Menu opens the system menu. Tap View (overlapping
rectangles) for Tips. The new shortcuts use View first, then a second button.

| Hold View and press | Action | Equivalent |
| --- | --- | --- |
| A | Hold to skip | Q |
| B or Y | Hacking trigger when the story allows it | Z or C |
| X | Toggle Skip | E |
| D-pad up/down | Scroll a Tips entry | [ or ] |
| L1 / LB | Toggle fullscreen | F11 |
| R1 / RB | Request a Steam screenshot | Steam screenshot API, F12 fallback |
| Menu for 1.5 seconds | Request exit | Escape |

The game controls when each action is available. No quick-save macro is
assigned. On Proton, the native F11 toggle can hang the game.
Prefer the launcher or Config display setting, especially with unsaved progress.
Steam screenshots require the overlay. The original Help diagram and its
legal screen remain available. Full revert removes all recorded fixes for
this app, including the default profile if installed.

## Direct launch and display settings

Close the game and launcher. Install the default audio/movie fix separately.
This option includes controller Help and needs Python 3 in Steam's environment.

```bash
./bin/steampatch fix 2291020 --variant direct-launch --restart-steam
```

Steam starts the game directly. In English Config, Display is the fourth
tab (monitor icon). Press L1/LB once from Text, or R1/RB once from Voice.
The shoulder buttons cycle through all four tabs. Display fades in and
out and uses the game's tab sound when cycling. Direct launch shortens
the two Config page waits from 16 frames each to one frame each on the
supported build. This changes the loaded menu script only while the game
is running. View also opens Display directly.

Use D-pad left/right on **Screen Mode** to choose Fullscreen or Windowed.
Windowed enables **Window Size**. Press down to select that row, then
left/right to choose 1024×576, 1280×720 or 1920×1080. The first switch
from fullscreen defaults to 1280×720 unless a window size was selected
earlier in the session. Press **A** to apply and save immediately or
**B** to go back without applying pending changes. On keyboard, F5 opens
Display, F6 cycles the four presets, F7 applies and F8 returns.

Live fullscreen uses a borderless window on the current monitor. The patch
resizes the game window without switching the desktop resolution. Oversized
window presets scale down to fit the work area, so 1920×1080 and 1280×720
can look identical on a Deck. If resizing or saving fails, the patch tries
to restore the previous window and keeps the previous preference.

The wrapper reads the launcher's saved display setting on first use and
defaults to fullscreen if unavailable. Saving writes `ac-display.txt` beside
`game.exe`. This local preference survives revert. Remove it to resume using
the launcher preference. To access the original launcher, including gamepad
assignments, prepend `AC_LAUNCHER=1 ` to the existing Steam launch options.
Remove that prefix to resume direct launch. Disabling prompts also hides
Display. If moving the game to a different library, update the absolute
path to `ac-launch.py` in launch options.

## What the default variant installs

* `AC/XAudio2_9.dll` — Microsoft XAudio2 Redist 1.2.13, x86
  (`sha256 df093aaa…`).
* `AC/mfreadwrite.dll` — the game-local Media Foundation shim
  (`sha256 40d07c64…`).
* `WINEDLLOVERRIDES="xaudio2_9=n,b;mfreadwrite=n,b"` in Steam launch options.
* `CompatToolMapping` for app 2291020 pinned to `proton_experimental` if installed, otherwise `proton_11` (Steam Deck with Proton 11.0).

No game executable, save, or movie file is modified. The two DLLs are added
beside `game.exe`; a revert removes them if they did not exist before.

## Revert

```bash
steampatch revert 2291020 --restart-steam
```

This removes the two added DLLs and the launch-option override, and restores
the previous `config/config.vdf`. The original game files and saves are
untouched.

## Verify

1. Start the game from Steam and load an existing save.
2. Play several voiced lines. The original failure was a division-by-zero in
   built-in XAudio2 on save load; the Microsoft DLL is the tested replacement.
3. Play or skip through a movie. The opening and prologue movies are the
   originally failing cases. `op_en.mzv` contains its `moov` box near the start;
   other movies have it at the end, so test more than one.
4. Save to an **empty** slot and reload. This was an explicit macOS regression
   check.

If a movie or voice fails, enable a Proton log:

```bash
# Add PROTON_LOG=1 to launch options alongside the DLL overrides, then:
ls -l ~/steam-2291020.log
```

The shim logs reader creation, sample padding, spooling, and dead-space
warnings to the Proton log. A line like `ac-media: ... padding=0` is healthy;
`FAIL`/exception lines are not.

## Caveats

* **Steam updates can overwrite the added DLLs.** Re-run `steampatch fix 2291020`
  after a game update; unknown replaced files block rather than being silently
  overwritten.
* **The shim is game-build specific.** Its guarded memory-layout and worker
  hooks apply to the inspected `game.exe` hash above; on a different build the
  file-backed reader still works but the guarded optimization refuses to run.
* **Audio/video are not fully certified.** The macOS project confirmed several
  voiced lines and the opening movie, not a full playthrough. Treat this as a
  targeted fix with manual verification.
* **GStreamer.** This Linux host has GStreamer 1.24.2 installed; Proton's
  runtime supplies its own media stack. If movies fail with a missing plugin,
  install the matching GStreamer plugin set for the runtime rather than
  copying macOS GStreamer binaries.
* **Save location.** The prefix maps Documents to the host; saves are under
  `compatdata/2291020/pfx/drive_c/users/steamuser/Documents/My Games/mages_steam/ANONYMOUS;CODE/`.

## Attribution

The Media Foundation shim and the XAudio2/movie findings come from
[`zigrok/play-it-here`](https://github.com/zigrok/play-it-here) (MIT). See
[THIRD_PARTY.md](../../THIRD_PARTY.md) for the Microsoft XAudio2 redistributable
and other components.