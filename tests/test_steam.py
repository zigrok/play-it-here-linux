from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from steampatch.steam import SteamInstall


APP_MANIFEST = '''"AppState"
{
	"appid"		"477160"
	"name"		"Human Fall Flat"
	"StateFlags"		"4"
	"installdir"		"Human Fall Flat"
	"buildid"		"26159008"
	"SizeOnDisk"		"1831985863"
	"LastPlayed"		"1793379393"
}
'''

LOCAL_CONFIG = '''"UserLocalConfigStore"
{
	"apps"
	{
	}
}
'''


class SteamDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "steamapps" / "common" / "Human Fall Flat").mkdir(parents=True)
        (self.root / "steamapps" / "common" / "Human Fall Flat" / "Human.x86_64").write_bytes(
            b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 56
        )
        (self.root / "steamapps" / "appmanifest_477160.acf").write_text(APP_MANIFEST, encoding="utf-8")
        (self.root / "steamapps" / "libraryfolders.vdf").write_text(
            '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % self.root,
            encoding="utf-8",
        )
        (self.root / "userdata" / "123" / "config").mkdir(parents=True)
        (self.root / "userdata" / "123" / "config" / "localconfig.vdf").write_text(
            LOCAL_CONFIG, encoding="utf-8"
        )

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_discovers_game_and_platform(self):
        steam = SteamInstall(str(self.root))
        games = steam.games()
        self.assertEqual(len(games), 1)
        game = steam.find_game("human fall")
        self.assertEqual(game.appid, 477160)
        self.assertEqual(game.platform(), "linux")
        self.assertEqual(game.primary_executable(), "Human.x86_64")
        self.assertTrue(game.installed)

    def test_finds_localconfig(self):
        steam = SteamInstall(str(self.root))
        self.assertTrue(steam.localconfig_path.endswith(os.path.join("123", "config", "localconfig.vdf")))

    def test_ambiguous_name_raises(self):
        steam = SteamInstall(str(self.root))
        (self.root / "steamapps" / "common" / "Human Fall Flat 2").mkdir()
        manifest = APP_MANIFEST.replace('"477160"', '"999999"', 1).replace("Human Fall Flat", "Human Fall Flat 2")
        (self.root / "steamapps" / "appmanifest_999999.acf").write_text(manifest, encoding="utf-8")
        with self.assertRaises(LookupError):
            steam.find_game("human")


if __name__ == "__main__":
    unittest.main()
