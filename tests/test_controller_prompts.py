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
