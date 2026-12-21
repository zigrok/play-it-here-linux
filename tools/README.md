# Windows helper sources

`mfreadwrite-proxy.c` is the game-local Media Foundation reader shim used by the
ANONYMOUS;CODE profile. It is derived from the MIT-licensed
[`zigrok/play-it-here`](https://github.com/zigrok/play-it-here) project.

The checked-in 32-bit DLL is built from this exact source:

```bash
# Zig provides a portable Windows cross-compiler:
zig cc -target x86-windows-gnu \
  -std=c11 -Wall -Wextra -Werror -O2 -shared \
  mfreadwrite-proxy.c mfreadwrite-proxy.def \
  -lmfplat -lmfuuid -lole32 -luuid -ldxguid \
  -o ../steampatch/assets/anonymous-code/mfreadwrite.dll

sha256sum ../steampatch/assets/anonymous-code/mfreadwrite.dll
```

The ANONYMOUS;CODE profile pins the installed SHA-256 in
`steampatch/profiles/anonymous_code.py`. If you rebuild the DLL, update both
that hash and the documentation before applying the profile. A rebuilt DLL with
a different hash is intentionally rejected rather than silently replacing a
known game file.

The shim's game-layout and worker hooks are guarded against the inspected
`game.exe` hash `df373c4d6e1e050e8ad36bf1842cf7620818da5687a70f9d0bb4daa450a2f4ef`
(build 12151712). On another build, the media reader fixes still run but the
guarded optimization/hook paths should be reviewed before being relied on.

See [THIRD_PARTY.md](../THIRD_PARTY.md) for licenses.

## ANONYMOUS;CODE menu prompts and controller Help

The optional controller-prompts variant uses a 32-bit D3D11 proxy. Build
from the repository root with LLVM-MinGW 20261215 (UCRT), Python 3,
rsvg-convert and ffmpeg on PATH. The generator rasterizes ac-buttons.svg at
8× resolution and averages each 8×8 block using alpha-weighted colors.
The DLL embeds the resulting artwork. Players need no extra dependencies.

```sh
set -e
headers=$(mktemp -d)
root=$PWD
dest=steampatch/assets/anonymous-code
python3 tools/render-buttons.py > "$headers/ac-buttons.h"
python3 tools/render-help.py "$headers"
(cd "$headers" && i686-w64-mingw32-windres "$root/tools/ac-help.rc" -O coff -o help.o)
i686-w64-mingw32-clang -I"$headers" -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--kill-at,--no-insert-timestamp tools/ac-prompts.c tools/ac-prompts.def \
  "$headers/help.o" -ldxguid -o "$dest/d3d11.dll"
i686-w64-mingw32-clang -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--kill-at,--no-insert-timestamp tools/ac-input.c tools/ac-input.def \
  -o "$dest/xinput1_4.dll"
sha256sum "$dest/d3d11.dll" "$dest/xinput1_4.dll"
```

Use Noto Sans for the English Help lettering. Inspect deck.png and xbox.png
in the temporary build directory. The build embeds the run-length encoded
panels as Windows resources. Update PROMPTS_SHA256 and INPUT_SHA256 if the
binaries change. Neither proxy is a general-purpose replacement DLL.

The D3D11 proxy loads Proton's system DXVK. It uses a private copy of the
first unified device's method table to customize CreateTexture2D. A matching
upload temporarily needs 64 MiB for a private copy. With controller-help,
the immediate context also checks shader resource bindings for the cached
Help atlas. It keeps the last Help texture and the original 1920×1080
keyboard panel for switching while the page is open. The panel is updated
only when its input style changes. Other prompts use the style at upload.

The input DLL forwards ordinals 2 and 3 to Proton's system XInput 1.3.
It tracks the last active slot and checks keyboard/mouse timing. The graphics
DLL uses the game's Steam Input v006 interface to resolve that slot, with
manual style overrides available. Test a View tap, a View chord, keyboard
navigation, and a device swap. Confirm that nothing is written to a save slot.

The original upload is used if allocation fails. Each keycap has its own
position and fingerprint. Check the English Config, Help, legal, Tips, Load,
Save and Auto Load screens after changes. Keep other D3D11 proxies separate.

For direct-launch, resource 103 contains transparent sprites for the fourth
Config tab. Inspect display.png with the Help panels. The wrapper supplies
AC_DIRECT with the current preset index. The graphics proxy recognizes the
English Config texture, adds sprites in unused space, then identifies the
current page by its rotating caption. ACConfig handles controller navigation
only while those draws are recent. Check shoulder navigation in both
directions, View and F5, apply and back, then verify the live client size
and the saved preset after restarting. The input proxy runs window changes on
a worker thread to keep synchronous window messages outside the input lock.
Keep LAUNCH_SHA256 in sync with ac-launch.py.

The Config shoulder queue in `ac-tabs.h` uses the caption to acknowledge
native page changes. Send Q/E first so secondary XInput slots do not
wait for a keyboard retry. Retry once with native input after 500 ms. Run
the standalone navigation test from the repository root with a C11 compiler.

```sh
cc -std=c11 -Wall -Wextra -Werror tests/ac-tabs.c -o /tmp/ac-tabs && /tmp/ac-tabs
```

In game, start on Text and tap R1 three times quickly to reach Display.
Apply a window size and cycle back through Voice, Sound and Text with L1.

On entering Config, ac-config-timing.h locates the two loaded functions
from config.nut that assign the outgoing and incoming page countdowns.
It checks the VM layout, source, names, literal tables and both instruction
sequences before shortening either wait. Both counts are in script frames.
An unrecognized layout retains the original timing. Test first entry,
reopening Config, Q/E and rapid shoulder presses, including reversals.

When cycling, Display draws over Sound. Text and Voice can both transition
to and from Sound with one native page command, so each step plays the
game's own effect at the configured volume. View and F5 remain direct
shortcuts. The footer shader ignores vertex tint, so the graphics proxy
scales the Display sprites' alpha in unused atlas space for 150 ms. Check
both directions for a flash of the underlying page, then press B to verify
the page that opened Display is restored.

The Display page has separate mode and size controls. Check that Window Size
dims in fullscreen, left/right changes the focused setting, and returning to
Windowed recalls the chosen size. Run the row navigation test with
`cc -std=c11 -Wall -Wextra -Werror tests/ac-display.c -o /tmp/ac-display && /tmp/ac-display`.
