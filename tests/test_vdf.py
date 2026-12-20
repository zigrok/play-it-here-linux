from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from steampatch import vdf

SAMPLE = '''
"UserLocalConfigStore"
{
	"Software"
	{
		"Valve"
		{
			"Steam"
			{
				"apps"
				{
					"440"
					{
						"LastPlayed"		"123"
					}
				}
			}
		}
	}
	"apps"
	{
		"477160"
		{
			"LastPlayed"		"456"
		}
	}
}
'''


class VDFParseTests(unittest.TestCase):
    def test_parse_nested(self):
        document = vdf.parse(SAMPLE)
        self.assertEqual(document["UserLocalConfigStore"]["apps"]["477160"]["LastPlayed"], "456")

    def test_parse_escapes_and_comments(self):
        document = vdf.parse(
            '''
            // comment
            "root"
            {
                "quoted"  "a \\"quote\\" and \\\\ slash"
                another   { "unquoted" "value" }
            }
            '''
        )
        self.assertEqual(document["root"]["quoted"], 'a "quote" and \\ slash')
        self.assertEqual(document["root"]["another"]["unquoted"], "value")

    def test_parse_rejects_unbalanced(self):
        with self.assertRaises(vdf.VDFError):
            vdf.parse('"root" { "a" "b"')


class VDFEditTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.path = os.path.join(self.directory, "localconfig.vdf")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(SAMPLE)

    def tearDown(self):
        shutil.rmtree(self.directory)

    def test_set_and_remove_compat_tool(self):
        self.assertTrue(vdf.set_compat_tool(self.path, 477160, "proton_experimental"))
        text = Path(self.path).read_text(encoding="utf-8")
        self.assertEqual(
            vdf.get_compat_tool(text, 477160),
            {"name": "proton_experimental", "config": "", "Priority": "250"},
        )
        document = vdf.parse(text)
        self.assertIn("CompatToolMapping", document["UserLocalConfigStore"])

        self.assertTrue(vdf.remove_compat_tool(self.path, 477160))
        self.assertEqual(Path(self.path).read_text(encoding="utf-8"), SAMPLE)
        self.assertIsNone(vdf.get_compat_tool(Path(self.path).read_text(encoding="utf-8"), 477160))

    def test_set_compat_tool_replaces_existing_entry(self):
        vdf.set_compat_tool(self.path, 477160, "proton_experimental", priority=250)
        vdf.set_compat_tool(self.path, 477160, "proton_8", priority=300)
        text = Path(self.path).read_text(encoding="utf-8")
        self.assertEqual(
            vdf.get_compat_tool(text, 477160),
            {"name": "proton_8", "config": "", "Priority": "300"},
        )
        self.assertEqual(text.count('"477160"\n\t\t{\n\t\t\t"name"'), 1)

    def test_quoted_launch_options_replace_and_remove_entire_value(self):
        initial = 'WINEDLLOVERRIDES="xaudio2_9=n,b;mfreadwrite=n,b" %command%'
        updated = initial.replace('mfreadwrite=n,b', 'mfreadwrite=n,b;xinput1_4=n,b')
        vdf.set_launch_options(self.path, 477160, initial)
        original = Path(self.path).read_text()
        vdf.set_launch_options(self.path, 477160, updated)
        self.assertEqual(Path(self.path).read_text(),
                         original.replace("mfreadwrite=n,b", "mfreadwrite=n,b;xinput1_4=n,b"))
        vdf.remove_launch_options(self.path, 477160)
        self.assertEqual(Path(self.path).read_text(), SAMPLE)

    def test_launch_options_roundtrip(self):
        self.assertTrue(vdf.set_launch_options(self.path, 477160, "PROTON_LOG=1 %command%"))
        text = Path(self.path).read_text(encoding="utf-8")
        self.assertEqual(vdf.get_launch_options(text, 477160), "PROTON_LOG=1 %command%")
        document = vdf.parse(text)
        nested = document["UserLocalConfigStore"]["Software"]["Valve"]["Steam"]["apps"]
        self.assertEqual(nested["477160"]["LaunchOptions"], "PROTON_LOG=1 %command%")
        self.assertNotIn("LaunchOptions", document["UserLocalConfigStore"]["apps"]["477160"])
        self.assertTrue(vdf.remove_launch_options(self.path, 477160))
        self.assertEqual(Path(self.path).read_text(encoding="utf-8"), SAMPLE)

    def test_app_value_roundtrip(self):
        self.assertTrue(vdf.set_app_value(self.path, 477160, "UseSteamControllerConfig", "0"))
        text = Path(self.path).read_text(encoding="utf-8")
        self.assertEqual(vdf.get_app_value(text, 477160, "UseSteamControllerConfig"), "0")
        self.assertTrue(vdf.remove_app_value(self.path, 477160, "UseSteamControllerConfig"))
        self.assertEqual(Path(self.path).read_text(encoding="utf-8"), SAMPLE)

    def test_scalar_values(self):
        path = os.path.join(self.directory, "preferences_TEST.vdf")
        Path(path).write_text(
            '"ControllerPersonalization"\n{\n'
            '\t"name"\t\t"PlayStation 5 Controller"\n'
            '\t"stick_left_deadzone"\t\t"-1"\n'
            '\t"stick_right_deadzone"\t\t"-1"\n'
            "}\n",
            encoding="utf-8",
        )
        self.assertTrue(
            vdf.set_scalar_values(
                path,
                {"stick_left_deadzone": "5000", "stick_right_deadzone": "5000"},
            )
        )
        document = vdf.parse(Path(path).read_text(encoding="utf-8"))
        personalization = document["ControllerPersonalization"]
        self.assertEqual(personalization["stick_left_deadzone"], "5000")
        self.assertEqual(personalization["stick_right_deadzone"], "5000")

    def test_unknown_app_is_untouched(self):
        vdf.set_compat_tool(self.path, 999999, "proton_experimental")
        text = Path(self.path).read_text(encoding="utf-8")
        self.assertIn("999999", text)
        self.assertIsNone(vdf.get_compat_tool(text, 477160))

    def test_global_config_parent_path(self):
        global_sample = '''"InstallConfigStore"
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
        path = os.path.join(self.directory, "config.vdf")
        Path(path).write_text(global_sample, encoding="utf-8")
        self.assertTrue(
            vdf.set_compat_tool(
                path,
                477160,
                "proton_experimental",
                parent_keys=vdf.GLOBAL_COMPAT_PARENT,
            )
        )
        document = vdf.parse(Path(path).read_text(encoding="utf-8"))
        mapping = document["InstallConfigStore"]["Software"]["Valve"]["Steam"]["CompatToolMapping"]
        self.assertEqual(mapping["477160"]["name"], "proton_experimental")
        self.assertTrue(
            vdf.remove_compat_tool(path, 477160, parent_keys=vdf.GLOBAL_COMPAT_PARENT)
        )
        self.assertEqual(Path(path).read_text(encoding="utf-8"), global_sample)


if __name__ == "__main__":
    unittest.main()
