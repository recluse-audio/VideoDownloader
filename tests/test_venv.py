import os
import subprocess
import unittest

VENV_PYTHON = os.path.join("venv", "bin", "python3")


class TestVenvImports(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(VENV_PYTHON), "venv/ not built")
    def test_venv_loads_curl_cffi_handler_and_ejs(self) -> None:
        command = [VENV_PYTHON, "-c", "import yt_dlp.networking._curlcffi, yt_dlp_ejs"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
