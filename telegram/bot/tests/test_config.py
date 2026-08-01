import importlib
import sys
import tempfile
from pathlib import Path
import unittest


class ConfigDotenvTests(unittest.TestCase):
    def setUp(self):
        self.bot_dir = Path(__file__).resolve().parents[1]
        self.add_to_path = sys.path[:]
        sys.path.insert(0, str(self.bot_dir))

    def tearDown(self):
        sys.path[:] = self.add_to_path

    def test_load_config_reads_dotenv_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / ".env").write_text(
                'TELEGRAM_BOT_TOKEN="test-token"\nADMIN_USER_IDS=1, 2\n',
                encoding="utf-8",
            )

            import os
            old_cwd = os.getcwd()
            os.environ.pop("TELEGRAM_BOT_TOKEN", None)
            os.environ.pop("ADMIN_USER_IDS", None)
            try:
                os.chdir(temp_path)
                sys.modules.pop("config", None)
                config_module = importlib.import_module("config")
                loaded = config_module.load_config()
            finally:
                os.chdir(old_cwd)
                sys.modules.pop("config", None)

            self.assertEqual(loaded.TELEGRAM_BOT_TOKEN, "test-token")
            self.assertEqual(loaded.ADMIN_USER_IDS, [1, 2])


if __name__ == "__main__":
    unittest.main()
