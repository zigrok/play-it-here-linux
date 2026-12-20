from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from steampatch import state
from steampatch.actions import (
    ActionContext,
    InstallFile,
    SetCompatTool,
    SetLaunchEnvironment,
    sha256_bytes,
)
from steampatch.steam import SteamInstall
from steampatch.profiles.anonymous_code import _GameProton


APP_MANIFEST = '''"AppState"
{
	"appid"		"477160"
	"name"		"Human Fall Flat"
	"StateFlags"		"4"
	"installdir"		"Human Fall Flat"
	"buildid"		"26159008"
}
'''

CONFIG_VDF = '''"InstallConfigStore"
{
	"Software"
	{
		"Valve"
		{
			"Steam"
			{
				"AutoUpdateWindowEnabled"		"0"
			}
		}
	}
}
'''

LOCAL_CONFIG = '''"UserLocalConfigStore"
{
	"apps"
	{
	}
	"CompatToolMapping"
	{
		"477160"
		{
			"name"		"proton_experimental"
			"config"		""
			"priority"		"250"
		}
	}
}
'''


class SetCompatToolTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.state_dir = str(Path(tempfile.mkdtemp()) / "state")
        self.env = mock.patch.dict(os.environ, {"STEAMPATCH_STATE_DIR": self.state_dir})
        self.env.start()
        (self.root / "steamapps" / "common" / "Human Fall Flat").mkdir(parents=True)
        (self.root / "steamapps" / "common" / "Human Fall Flat" / "Human.x86_64").write_bytes(
            b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 56
        )
        (self.root / "steamapps" / "appmanifest_477160.acf").write_text(APP_MANIFEST, encoding="utf-8")
        (self.root / "steamapps" / "common" / "Proton - Experimental").mkdir()
        (self.root / "steamapps" / "common" / "Proton - Experimental" / "version").write_text(
            "experimental-test\n", encoding="utf-8"
        )
        (self.root / "config").mkdir()
        (self.root / "config" / "config.vdf").write_text(CONFIG_VDF, encoding="utf-8")
        (self.root / "userdata" / "123" / "config").mkdir(parents=True)
        (self.root / "userdata" / "123" / "config" / "localconfig.vdf").write_text(
            LOCAL_CONFIG, encoding="utf-8"
        )
        self.steam = SteamInstall(str(self.root))
        self.game = self.steam.find_game("477160")

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.root)
        shutil.rmtree(Path(self.state_dir).parent, ignore_errors=True)

    def test_anonymous_code_proton_selection(self):
        common = self.root / "steamapps" / "common"
        stable = common / "Proton 11.0"
        stable.mkdir()
        ctx = ActionContext(steam=self.steam, game=self.game, tx=mock.Mock())
        action = _GameProton()
        self.assertEqual(action.check(ctx).status, "ready")
        self.assertEqual(action.tool_name, "proton_experimental")
        shutil.rmtree(common / "Proton - Experimental")
        self.assertEqual(action.check(ctx).status, "ready")
        action.apply(ctx)
        self.assertEqual(self.steam.compat_tool_for(self.game.appid)["name"], "proton_11")
        self.assertEqual(action.check(ctx).status, "applied")
        stable.rmdir()
        self.assertEqual(action.check(ctx).status, "blocked")

    def test_writes_global_config_and_migrates_localconfig(self):
        tx = state.Transaction(
            appid=self.game.appid,
            game_name=self.game.name,
            profile="human-fall-flat",
            profile_version=1,
        )
        ctx = ActionContext(steam=self.steam, game=self.game, tx=tx)
        action = SetCompatTool("proton_experimental")
        self.assertEqual(action.check(ctx).status, "ready")
        action.apply(ctx)

        self.assertEqual(self.steam.compat_tool_for(477160)["name"], "proton_experimental")
        self.assertIsNone(self.steam.local_compat_tool_for(477160))
        config_text = (self.root / "config" / "config.vdf").read_text(encoding="utf-8")
        self.assertIn('"CompatToolMapping"', config_text)

        tx.save()
        applied = state.applied_transaction(477160)
        applied.revert()
        self.assertEqual((self.root / "config" / "config.vdf").read_text(encoding="utf-8"), CONFIG_VDF)
        self.assertEqual(
            (self.root / "userdata" / "123" / "config" / "localconfig.vdf").read_text(encoding="utf-8"),
            LOCAL_CONFIG,
        )

    def test_check_reports_applied_for_global_mapping(self):
        tx = state.Transaction(appid=477160, game_name="Human Fall Flat", profile="x", profile_version=1)
        ctx = ActionContext(steam=self.steam, game=self.game, tx=tx)
        action = SetCompatTool("proton_experimental")
        action.apply(ctx)
        self.assertEqual(action.check(ctx).status, "applied")

    def test_install_file_roundtrip_and_unknown_file_guard(self):
        source = Path(self.root) / "source.bin"
        payload = b"pinned payload"
        source.write_bytes(payload)
        digest = sha256_bytes(payload)
        tx = state.Transaction(appid=477160, game_name="Human Fall Flat", profile="x", profile_version=1)
        ctx = ActionContext(steam=self.steam, game=self.game, tx=tx)
        action = InstallFile("XAudio2_9.dll", sha256=digest, source_path=str(source))
        self.assertEqual(action.check(ctx).status, "ready")
        action.apply(ctx)
        target = Path(self.game.install_path) / "XAudio2_9.dll"
        self.assertEqual(target.read_bytes(), payload)
        self.assertEqual(action.check(ctx).status, "applied")

        target.write_bytes(b"someone else's dll")
        self.assertEqual(action.check(ctx).status, "blocked")

        tx.save()
        state.applied_transaction(477160).revert()
        self.assertFalse(target.exists())

    def test_set_launch_environment_preserves_other_options(self):
        tx = state.Transaction(appid=477160, game_name="Human Fall Flat", profile="x", profile_version=1)
        ctx = ActionContext(steam=self.steam, game=self.game, tx=tx)
        action = SetLaunchEnvironment("WINEDLLOVERRIDES", "xaudio2_9=n,b")
        self.assertEqual(action.check(ctx).status, "ready")
        action.apply(ctx)
        self.assertEqual(
            self.steam.launch_options_for(477160),
            'WINEDLLOVERRIDES="xaudio2_9=n,b" %command%',
        )
        self.assertEqual(action.check(ctx).status, "applied")

    def test_set_launch_environment_blocks_conflicting_value(self):
        tx = state.Transaction(appid=477160, game_name="Human Fall Flat", profile="x", profile_version=1)
        ctx = ActionContext(steam=self.steam, game=self.game, tx=tx)
        action = SetLaunchEnvironment("WINEDLLOVERRIDES", "xaudio2_9=n,b")
        action.apply(ctx)
        conflicting = SetLaunchEnvironment("WINEDLLOVERRIDES", "mfreadwrite=n,b")
        self.assertEqual(conflicting.check(ctx).status, "blocked")


if __name__ == "__main__":
    unittest.main()
