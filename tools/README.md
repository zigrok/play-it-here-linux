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