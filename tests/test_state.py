from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from steampatch import state


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.state_dir = os.path.join(self.directory, "state")
        self.env = mock.patch.dict(os.environ, {"STEAMPATCH_STATE_DIR": self.state_dir})
        self.env.start()
        self.target = os.path.join(self.directory, "config.vdf")
        with open(self.target, "w", encoding="utf-8") as handle:
            handle.write("original\n")

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.directory)

    def test_snapshot_revert(self):
        tx = state.Transaction(appid=1, game_name="Test", profile="test", profile_version=1)
        tx.snapshot_file(self.target)
        Path(self.target).write_text("changed\n", encoding="utf-8")
        tx.record_action("test-action", "Do something", {"ok": True})
        tx.save()

        loaded = state.applied_transaction(1)
        self.assertIsNotNone(loaded)
        loaded.revert()
        self.assertEqual(Path(self.target).read_text(encoding="utf-8"), "original\n")

    def test_new_file_is_removed_on_revert(self):
        created = os.path.join(self.directory, "new-file")
        tx = state.Transaction(appid=2, game_name="Test", profile="test", profile_version=1)
        tx.snapshot_file(created)
        Path(created).write_text("created\n", encoding="utf-8")
        tx.revert()
        self.assertFalse(os.path.exists(created))

    def test_snapshot_only_once(self):
        tx = state.Transaction(appid=3, game_name="Test", profile="test", profile_version=1)
        first = tx.snapshot_file(self.target)
        second = tx.snapshot_file(self.target)
        self.assertEqual(first, second)

    def test_repeated_fixes_keep_original_backup(self):
        first = state.Transaction(appid=4, game_name="Test", profile="test", profile_version=1)
        first.snapshot_file(self.target)
        Path(self.target).write_text("after first fix\n", encoding="utf-8")
        first.record_action("first", "First change", {})
        first.save()

        second = state.Transaction(appid=4, game_name="Test", profile="test", profile_version=1)
        second.snapshot_file(self.target)
        Path(self.target).write_text("after second fix\n", encoding="utf-8")
        second.record_action("second", "Second change", {})
        second.save()

        loaded = state.applied_transaction(4)
        self.assertIsNotNone(loaded)
        self.assertEqual(len(loaded._actions), 2)
        loaded.revert()
        self.assertEqual(Path(self.target).read_text(encoding="utf-8"), "original\n")


if __name__ == "__main__":
    unittest.main()
