"""Steam launch wrapper. Keep the runtime, Proton, overlay and game arguments intact."""
import os
import struct
import sys
from pathlib import Path

SIZES = ("1920,1080", "1024,576", "1280,720", "1920,1080")


def preset(directory):
    try:
        value = (directory / "ac-display.txt").read_bytes()
        if value in (b"0", b"1", b"2", b"3"):
            return int(value)
    except OSError:
        pass
    # Reuse the original launcher's last display choice on first run.
    prefix = directory.parents[1] / "compatdata/2291020/pfx"
    settings = prefix / "drive_c/users/steamuser/Documents/My Games/mages_steam/ANONYMOUS;CODE/config.dat"
    try:
        data = settings.read_bytes()
        if len(data) == 108:
            w, h, full = struct.unpack_from("<III", data, 44)
            if full == 0:
                return SIZES.index(f"{w},{h}", 1)
    except (OSError, ValueError):
        pass
    return 0


def command(argv):
    args = list(argv)
    if os.environ.get("AC_LAUNCHER") == "1":
        return args
    for i, arg in enumerate(args):
        path = Path(arg)
        if path.name.lower() != "magesgamelauncher.exe":
            continue
        game = path.with_name("game.exe")
        if not game.is_file():
            break
        choice = preset(game.resolve().parent)
        args[i:i + 1] = [str(game), "--window-size=" + SIZES[choice],
                         "--fullscreen=" + str(int(choice == 0))]
        os.environ["AC_DIRECT"] = str(choice)
        break
    return args


if __name__ == "__main__":
    args = command(sys.argv[1:])
    os.execvp(args[0], args)
