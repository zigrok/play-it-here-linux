# Human Fall Flat

| Field | Value |
| --- | --- |
| App ID | `477160` |
| Steam library | `~/.local/share/Steam` |
| Install path | `~/.local/share/Steam/steamapps/common/Human Fall Flat` |
| Build ID at diagnosis | `26159008` |
| Installed platform at diagnosis | native Linux (`Human.x86_64`) |
| Profile | `human-fall-flat` v3, default variant `ge-proton-9`; controller fix `ge-proton-9-steam-input` |

## Symptom

The game crashed during play. The reported case was reproducible while picking
up an object. There was no useful in-game error; the process disappeared.

Two different crashes were observed:

1. The **native Linux build** died with a NULL exception.
2. The **Windows build under Proton Experimental 11** showed Unity's crash
   dialog and died in Media Foundation (`MFReadWrite.dll`).

At the first diagnosis there was no `steamapps/compatdata/477160` directory,
which means the game had never run through a compatibility tool.

## Evidence

`~/.config/unity3d/NoBrakesGames/Human/Player.log` ended with:

```text
Unloading 0 unused Assets to reduce memory usage. Loaded Objects now: 19856.
Total: 38.379000 ms (FindLiveObjects: 1.256000 ms CreateObjectMapping: 0.471000 ms MarkObjects: 36.607000 ms  DeleteObjects: 0.045000 ms)

Receiving unhandled NULL exception
#0  0x00773f9a1fb640 in __sigaction
```

Other relevant lines from the same log:

```text
Initialize engine version: 2017.3.1p1 (6c5ba423732e)
Renderer: NVIDIA GeForce GTX 1070/PCIe/SSE2
Version:  4.5.0 NVIDIA 580.178.04
Audio effect Demo Multiband could not be found.
Audio effect Demo Spatializer Reverb could not be found.
```

The audio-plugin warnings are a red herring: they are emitted during normal
startup and do not correlate with the crash.

`steampatch detect 477160` confirmed:

* installed executable: `Human.x86_64` (ELF, x86_64),
* no `Human.exe` and no Windows depot files present,
* no Proton prefix,
* Steam's app metadata lists both `Human.exe` (Windows) and `Human.x86_64`
  (Linux) launch entries.

## Diagnosis

Human Fall Flat's native Linux build was discontinued in 2018. It is an old
Unity 2017.3.1p1 build while the Windows build is maintained. The NULL
exception during gameplay is consistent with the long-standing native crash
reported by the community.

The maintainable fix is to stop using the native binary and run the **Windows
build through Proton**. Steam will download the Windows depot on the first
Proton launch because the compatibility mapping overrides the native platform.

## Attempts

| Date | Attempt | Result |
| --- | --- | --- |
| 2026-10-30 | Identify the running build | Native `Human.x86_64`; no `compatdata/477160`; `Player.log` ends in `Receiving unhandled NULL exception`. |
| 2026-10-30 | Tune the native build (audio plugins, graphics) | Not pursued. The warnings do not match the crash site and the native build is unmaintained. |
| 2026-10-30 | Binary-patch `Human.x86_64` | Not pursued. No trustworthy offset or upstream fix exists; a blind NOP against a 2018 Unity build is more likely to break saves than fix the crash. |
| 2026-10-30 | Force Proton (community recommendation) | Selected. ProtonDB reports success with Proton 8.0-5; many reports confirm the Windows build works under Proton. Only Proton Experimental was installed on this machine, so the `experimental` variant was chosen first. |
| 2026-10-30 | First `steampatch fix 477160 --restart-steam` | Applied a mapping to `localconfig.vdf`. Steam backed it up and preserved it, but launched `Human.x86` anyway (confirmed in `console_log.txt` at 14:21 and 14:23). The native session happened to run without a crash; the mapping was not actually in effect. |
| 2026-10-30 | Re-check Steam's launch log and mapping location | Steam reads per-app compatibility mappings from `config/config.vdf` (`InstallConfigStore → Software → Valve → Steam → CompatToolMapping`), not `localconfig.vdf`. The tool was corrected to write and migrate there. Legacy `localconfig.vdf` entries are now detected and removed. |
| 2026-10-30 | Corrected mapping + relaunch | Applied to `config/config.vdf`, removed the legacy entry, and relaunched. Steam switched the installed files to the Windows depot (`Human.exe`, downloading ~2.29 GB), created `compatdata/477160/pfx`, and launched `Human.exe` through Proton Experimental (`console_log.txt` shows `Proton - Experimental/proton ... Human.exe`). |
| 2026-10-30 | Proton Experimental 11 gameplay | Ran, then crashed with Unity's Windows error dialog. `Crashes/Crash_2026-10-30_143358/error.log` says `MFReadWrite.dll caused an Access Violation (0xc0000005)`, with the stack in `mfreadwrite → rtworkq`. This is a known Proton 11 / Experimental 11 Media Foundation regression during video playback, not the original native crash. |
| 2026-10-30 | Try stable Proton 9.0 through Steam | `steam steam://install/2805730` requires a click in the Steam UI, and SteamCMD reports `No subscription` for anonymous installs. Not used. |
| 2026-10-30 | Install GE-Proton10-34 locally | Downloaded the official GE-Proton10-34 release, verified its SHA-512, extracted it to `~/.local/share/Steam/compatibilitytools.d/GE-Proton10-34`, and pointed app 477160 at it. `console_log.txt` confirms the launch uses `compatibilitytools.d/GE-Proton10-34/proton`. |
| 2026-10-30 | GE-Proton10-34 gameplay | Crashed again after about 11 minutes while loading the `Push` scene. New report `Crash_2026-10-30_160802/error.log`: access violation writing to an unknown module, stack still `mfreadwrite → rtworkq`. GE-Proton10 is therefore not old enough to avoid this title's media/thread race. |
| 2026-10-30 | Install GE-Proton9-27 locally | Downloaded the official GE-Proton9-27 release (Proton 9 base), verified SHA-512, extracted it, and switched app 477160 to it. `console_log.txt` confirms `compatibilitytools.d/GE-Proton9-27/proton`. This matches ProtonDB's Proton 9 recommendation. |
| 2026-10-30 | Two DualSense controllers keep moving | Raw `/dev/input/js*` readings showed both left sticks returning slightly off-center at rest (~2% of range), not broken. Tried a no-Steam-Input experiment (now removed): disable Steam Input for app 477160 and add `SDL_JOYSTICK_DEADZONE=6000`. |
| 2026-10-30 | Disabling Steam Input | Controllers stopped working entirely. Human Fall Flat needs Steam Input in this Proton setup, so the no-Steam-Input variant was reverted. The accompanying `SDL_JOYSTICK_DEADZONE` launch option was also written to the wrong Steam config block and was not applied; the tool now writes the nested launch-options location. |
| 2026-10-30 | Steam Input + per-controller deadzone | Re-enabled Steam Input for app 477160, removed the SDL launch option, and set `stick_left_deadzone` / `stick_right_deadzone` to `5000` in both DualSense personalization files. Controllers are detected again. **Verification ongoing.** |

### Status: GE-Proton9-27 + controller deadzone applied

Three separate failures were observed:

1. **Native Linux build** — `Receiving unhandled NULL exception` in
   `~/.config/unity3d/NoBrakesGames/Human/Player.log`.
2. **Windows build on Proton Experimental 11** — `MFReadWrite.dll` access
   violation, crash report `Crash_2026-10-30_143358`.
3. **Windows build on GE-Proton10-34** — same Media Foundation stack, crash
   report `Crash_2026-10-30_160802`, while loading `Push`.

The current profile default is **GE-Proton9-27**, a Proton 9 base. The active
controller variant keeps Steam Input on and writes:

```text
"UseSteamControllerConfig"  "1"
"stick_left_deadzone"       "5000"
"stick_right_deadzone"      "5000"
```

and points the game at:

```text
"CompatToolMapping" → "477160" → "name" = "GE-Proton9-27"
```

`steampatch info 477160` reports:

```text
Installed platform:      windows
Configured launch:       Proton (GE-Proton9-27)
Proton prefix:           .../steamapps/compatdata/477160/pfx
Executables:             Human.exe — Windows PE
```

No game files are modified by the profile; Steam itself replaced the native
depot with the Windows depot because the compatibility mapping selected the
Windows launch target.

To verify the crash fix:

1. Play through the `Push` scene and the object-pickup point that used to crash.
2. The Windows/Proton log is at
   `~/.local/share/Steam/steamapps/compatdata/477160/pfx/drive_c/users/steamuser/AppData/LocalLow/NoBrakesGames/Human/output_log.txt`
   (Unity 2017 writes `output_log.txt` on Windows). `steampatch logs 477160`
   picks the newest known log, so it follows the active build automatically.
3. If a new crash appears, check
   `steampatch logs 477160 --lines 200`,
   `steampatch status 477160`, and the newest folder under
   `.../AppData/LocalLow/NoBrakesGames/Human/Crashes/`.

If GE-Proton9-27 still crashes, install Proton 9.0 from Steam and switch:

```bash
steampatch fix 477160 --variant proton-9 --restart-steam
```

### Controller fix details

Both DualSense controllers were tested at rest through the Linux joystick API:

```text
js1  left stick: x=774   y=-259   (of ±32767)
js3  left stick: x=258   y=516
```

That is normal center offset, not a broken stick, but it is large enough for a
game with a tiny deadzone to keep moving.

**What did not work:** a no-Steam-Input experiment (now removed) disabled Steam
Input for app 477160 and added `SDL_JOYSTICK_DEADZONE=6000`. The controllers
stopped working entirely under this Proton setup.

**What is applied now:** the `ge-proton-9-steam-input` variant keeps Steam
Input enabled, removes the SDL launch option, and sets Steam Input's per-stick
deadzone to `5000` in both DualSense personalization files:

```text
.../Steam Controller Configs/<account>/config/preferences_DS<serial>.vdf
"stick_left_deadzone"   "5000"
"stick_right_deadzone"  "5000"
```

These preference files are per-controller, so the deadzone applies to every
game that uses Steam Input with these controllers, not just Human Fall Flat.

If movement is still sticky, raise `5000` to `8000` or `10000` through
`steampatch fix 477160 --variant ge-proton-9-steam-input` after adjusting the
value in the profile, or use Steam's controller calibration UI. If the sticks
feel too sluggish near center, lower it to `4000`.

### Reproducing the GE-Proton install

The current fix uses GE-Proton9-27. GE-Proton10-34 is also installed on this
machine but did not avoid the crash.

```bash
mkdir -p ~/.local/share/Steam/compatibilitytools.d
cd /tmp
curl -L -o GE-Proton9-27.tar.gz \
  https://github.com/GloriousEggroll/proton-ge-custom/releases/download/GE-Proton9-27/GE-Proton9-27.tar.gz
curl -L -o GE-Proton9-27.sha512sum \
  https://github.com/GloriousEggroll/proton-ge-custom/releases/download/GE-Proton9-27/GE-Proton9-27.sha512sum
sha512sum -c GE-Proton9-27.sha512sum
tar xzf GE-Proton9-27.tar.gz -C ~/.local/share/Steam/compatibilitytools.d/
# restart Steam, then:
steampatch fix 477160 --variant ge-proton-9-steam-input --restart-steam
```

## Apply

```bash
steampatch fix 477160 --dry-run
steampatch fix 477160 --restart-steam
```

`--restart-steam` is needed because Steam rewrites its config files when it
exits. `steampatch` asks for confirmation before stopping Steam.

## Revert

```bash
steampatch revert 477160 --restart-steam
```

This restores `config/config.vdf` (and `localconfig.vdf` if the migration
removed a legacy entry) from the snapshots taken before the fix. Steam returns
to launching the native Linux build. The downloaded Proton prefix is left in
place (Steam manages it; remove `steamapps/compatdata/477160` manually only if
you want to discard the Windows save/config data).

## Side effects and notes

* **Saves/progress.** The Windows build stores its config and saves inside the
  Proton prefix, not in `~/.config/unity3d/NoBrakesGames/Human`. Steam Cloud may
  synchronize some progress, but do not assume native and Proton progress are
  identical. Back up both locations before switching if progress matters.
* **Download.** The Windows depot is not installed by default for the native
  Linux build. The first Proton launch downloads it (about 2.3 GB compressed
  in this case) and Steam replaces the native depot files with `Human.exe`.
* **Multiplayer.** Proton players and native/Windows players use the same
  Steam matchmaking; the Windows build under Proton is the better-supported
  path.
* **Anti-cheat.** Human Fall Flat does not use a kernel anti-cheat, so Proton is
  not blocked.
* **Future game updates.** A compatibility mapping survives game updates. If a
  future build changes the executable name, `steampatch detect` will show it.
