"""Check both versions through the actual add-on handler with an empty, temporary web root."""
from pathlib import Path
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_panel_cache as panel

BASE = "4fbeba7d49c0c7955bc973117200925ff8765704"
ROOT = Path(__file__).resolve().parents[2]


def source(rel, version):
    name = "ytm_cookie_sync/" + rel
    if version == "0.4.6":
        return subprocess.check_output(["git", "show", BASE + ":" + name], cwd=ROOT).decode()
    return (ROOT / name).read_text(encoding="utf-8")


class Roundtrip(unittest.TestCase):
    def test_handler_and_ingress(self):
        lab = panel.PanelCacheTests()
        self.addCleanup(lab.doCleanups)
        lab.setUp()
        self.assertEqual(source("config.yaml", "0.4.7").replace("0.4.7", "0.4.6"),
                         source("config.yaml", "0.4.6"))
        for route, port, base in lab.ways:
            client = panel.BrowserCache(port)
            for version in ("0.4.6", "0.4.7", "0.4.6"):
                with self.subTest(route=route, version=version):
                    config = source("config.yaml", version)
                    entry = re.search(r'^ingress_entry: "([^"]+)"', config, re.M)[1]
                    self.assertEqual(entry, "index.html?v=" + version)
                    text = source("rootfs/app/index.html", version)
                    lab.install(text, age=123000 if version == "0.4.6" else 12000)
                    body, code = client.get(base + entry)
                    self.assertIn(code, (200, 304))
                    self.assertEqual(body.decode().replace("\r\n", "\n"), text)
                    self.assertEqual('id="v_help"' in text, version == "0.4.7")
                    print("PASS", route, version, code)


if __name__ == "__main__":
    unittest.main()
