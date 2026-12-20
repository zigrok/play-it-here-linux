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
## ANONYMOUS;CODE menu prompts

The optional controller-prompts variant uses a 32-bit D3D11 proxy. Build
from the repository root with LLVM-MinGW 20261215 (UCRT), Python 3,
rsvg-convert and ffmpeg on PATH. The generator rasterizes ac-buttons.svg at
8× resolution and averages each 8×8 block using alpha-weighted colors.
The DLL embeds the resulting artwork. Players need no extra dependencies.

```sh
headers=$(mktemp -d)
python3 tools/render-buttons.py > "$headers/ac-buttons.h" &&
i686-w64-mingw32-clang -I"$headers" -O2 -Wall -Wextra -Werror -shared -s \
  -Wl,--kill-at,--no-insert-timestamp tools/ac-prompts.c tools/ac-prompts.def \
  -ldxguid -o steampatch/assets/anonymous-code/d3d11.dll
sha256sum steampatch/assets/anonymous-code/d3d11.dll
```

Update PROMPTS_SHA256 if the binary changes. This proxy only exports the
entry point imported by this game. It loads Proton's system D3D11 and uses
a private copy of the first unified DXVK device's method table to customize
CreateTexture2D. A matching upload temporarily needs 64 MiB for a private copy.
The original upload is used if allocation fails. Each keycap has its own
position and fingerprint. Check the English Config, Help, legal, Tips, Load,
Save and Auto Load screens after changes. Keep other D3D11 proxies separate.
