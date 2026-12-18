import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import install  # noqa: E402


class InstallTest(unittest.TestCase):
    def test_fill_config_keeps_comments(self):
        text = (ROOT / "config.example.toml").read_text(encoding="utf-8")
        out = install.fill_config(text, "me/plan", r"C:\dev\plan")
        self.assertIn('repo = "me/plan"', out)
        self.assertIn('workdir = "C:/dev/plan"', out)
        self.assertEqual(out.count("#"), text.count("#"))

    def test_valid_repo(self):
        self.assertTrue(install.valid_repo("owner/my-repo.x"))
        for bad in ("owner", "a/b/c", "https://github.com/a/b", ""):
            self.assertFalse(install.valid_repo(bad), bad)

    def test_tool_absolute_path_must_exist(self):
        self.assertEqual(install.tool(sys.executable), sys.executable)
        self.assertIsNone(install.tool(str(ROOT / "nope.exe")))


if __name__ == "__main__":
    unittest.main()
