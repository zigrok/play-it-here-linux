import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from steampatch import profiles, state
from steampatch.actions import ActionContext, sha256_file
from steampatch.profiles import anonymous_code as ac


class ControllerPromptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, {"STEAMPATCH_STATE_DIR": str(self.root / "state")})
        env.start()
        self.addCleanup(env.stop)
        game = Mock(install_path=str(self.root))
        tx = state.Transaction(2291020, "ANONYMOUS;CODE", "anonymous-code", 1)
        self.ctx = ActionContext(Mock(), game, tx)
        self.ctx.steam.game_running.return_value = False
        self.profile = profiles.get(2291020)
        self.action, = self.profile.actions("controller-prompts")
        self.exe = self.root / "game.exe"
        self.exe.write_bytes(b"test game")
        guard = patch.object(ac, "GAME_SHA256", sha256_file(str(self.exe)))
        guard.start()
        self.addCleanup(guard.stop)

    def test_add_on_installs_and_reverts_in_isolation(self):
        self.assertNotIn(self.action.resource, [a.resource for a in self.profile.actions()])
        audio = self.root / "XAudio2_9.dll"
        audio.write_bytes(b"audio")
        target = self.root / "d3d11.dll"
        self.assertEqual(self.action.check(self.ctx).status, "ready")
        self.action.apply(self.ctx)
        self.assertEqual(sha256_file(str(target)), ac.PROMPTS_SHA256)
        self.assertEqual(self.action.check(self.ctx).status, "applied")
        self.ctx.tx.revert()
        self.assertFalse(target.exists())
        self.assertEqual(audio.read_bytes(), b"audio")

    def test_prompt_upgrade_backs_up_only_known_build(self):
        target = self.root / "d3d11.dll"
        target.write_bytes(b"previous prompts")
        with patch.object(ac, "LEGACY_PROMPTS_SHA256", sha256_file(str(target))):
            self.assertEqual(self.action.check(self.ctx).status, "ready")
            self.action.apply(self.ctx)
            self.assertEqual(self.action.check(self.ctx).status, "applied")
            self.ctx.tx.revert()
            self.assertEqual(target.read_bytes(), b"previous prompts")

    def test_unknown_build_and_running_game_block_install(self):
        self.ctx.steam.game_running.return_value = True
        self.assertEqual(self.action.check(self.ctx).status, "blocked")
        self.ctx.steam.game_running.return_value = False
        self.exe.write_bytes(b"updated game")
        self.assertEqual(self.action.check(self.ctx).status, "blocked")

    def test_does_not_replace_other_graphics_mods(self):
        for name in ("D3D11.dll", "d3d11.dll"):
            other = self.root / name
            other.write_bytes(b"another mod")
            self.assertEqual(self.action.check(self.ctx).status, "blocked")
            other.unlink()

    def test_help_preserves_existing_overrides(self):
        _, action, overrides = self.profile.actions("controller-help")
        self.assertEqual(action.check(self.ctx).status, "ready")
        base = 'PROTON_LOG=1 WINEDLLOVERRIDES="xaudio2_9=n,b;mfreadwrite=n,b" %command%'
        expected = base.replace('mfreadwrite=n,b', 'mfreadwrite=n,b;xinput1_4=n,b')
        self.assertEqual(overrides._merged(base), expected)
        self.assertEqual(overrides._merged(expected), expected)
        self.assertEqual(self.profile.actions()[-1]._merged(expected), expected)
        with self.assertRaises(RuntimeError):
            overrides._merged('WINEDLLOVERRIDES="xinput1_4=b" %command%')
        (self.root / "XInput1_4.dll").write_bytes(b"other")
        self.assertEqual(action.check(self.ctx).status, "blocked")

    def test_direct_launch_options(self):
        _, _, script, launch = self.profile.actions("direct-launch")
        self.assertEqual(script.check(self.ctx).status, "ready")
        original = 'WINEDLLOVERRIDES="xaudio2_9=n,b;mfreadwrite=n,b" %command%'
        self.ctx.steam.launch_options_for.return_value = original
        self.assertEqual(launch.check(self.ctx).status, "ready")
        value = launch._merged(original)
        self.assertIn('mfreadwrite=n,b;xinput1_4=n,b" python3 -I ', value)
        self.assertEqual(launch._merged(value), value)
        for custom in ("gamemoderun %command%", "%command% -custom", "%command% %command%"):
            self.assertIsNone(launch._combine(custom))

    def test_display_presets_and_launcher_fallback(self):
        import runpy
        import struct
        wrapper = runpy.run_path(str(ac.ASSET_DIR / "ac-launch.py"))
        game = self.root / "steamapps/common/AC"
        game.mkdir(parents=True)
        (game / "game.exe").touch()
        config = game.parents[1] / ("compatdata/2291020/pfx/drive_c/users/steamuser/"
                                    "Documents/My Games/mages_steam/ANONYMOUS;CODE/config.dat")
        config.parent.mkdir(parents=True)
        config.write_bytes(struct.pack("<44xIII52x", 1280, 720, 0))
        self.assertEqual(wrapper["preset"](game), 2)
        argv = ["proton", "run", str(game / "MAGESgamelauncher.exe"), "-test"]
        with patch.dict(os.environ, AC_LAUNCHER="0"):
            for i, size in enumerate(["1920,1080", "1024,576", "1280,720", "1920,1080"]):
                (game / "ac-display.txt").write_text(str(i))
                self.assertEqual(wrapper["command"](argv), [
                    "proton", "run", str(game / "game.exe"), "--window-size=" + size,
                    "--fullscreen=" + str(int(i == 0)), "-test"])
                self.assertEqual(os.environ["AC_DIRECT"], str(i))
            os.environ["AC_LAUNCHER"] = "1"
            self.assertEqual(wrapper["command"](argv), argv)

    def test_direct_launch_upgrades_footer_and_restores_both_dlls(self):
        graphics, inputs, _, _ = self.profile.actions("direct-launch")
        for action, name in [(graphics, "FOOTER_PROMPTS_SHA256"), (inputs, "FOOTER_INPUT_SHA256")]:
            target = self.root / action.relative_path
            target.write_bytes(b"previous footer")
            with patch.object(ac, name, sha256_file(str(target))):
                self.assertEqual(action.check(self.ctx).status, "ready")
                action.apply(self.ctx)
                self.assertEqual(action.check(self.ctx).status, "applied")
        self.ctx.tx.revert()
        for action in (graphics, inputs):
            self.assertEqual((self.root / action.relative_path).read_bytes(), b"previous footer")

    def test_config_timing_upgrades_queued_input_and_preserves_other_mods(self):
        _, inputs, _, _ = self.profile.actions("direct-launch")
        target = self.root / inputs.relative_path
        target.write_bytes(b"previous queue build")
        with patch.object(ac, "QUEUE_INPUT_SHA256", sha256_file(str(target))):
            self.assertEqual(inputs.check(self.ctx).status, "ready")
            inputs.apply(self.ctx)
            self.assertEqual(inputs.check(self.ctx).status, "applied")
            self.ctx.tx.revert()
            self.assertEqual(target.read_bytes(), b"previous queue build")
        self.assertEqual(inputs.check(self.ctx).status, "blocked")
