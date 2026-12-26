import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class PveUpdate(unittest.TestCase):
    def invoke(self, ct, status="running", code=0):
        with tempfile.TemporaryDirectory() as folder:
            pct = Path(folder) / "pct"
            pct.write_text("""#!/bin/bash
case "$1" in
  status) echo "status: $STATUS";;
  exec)
    [[ "$2 $3 $4 $5" == "215 -- bash -c" ]] || exit 42
    bash -n -c "$6" || exit 43
    echo "guest output"
    exit "$CODE";;
esac
""")
            pct.chmod(0o755)
            env = dict(os.environ, PATH=folder+":"+os.environ["PATH"], STATUS=status, CODE=str(code))
            return subprocess.run(["bash","deploy/update.sh",ct],env=env,text=True,
                                  stdout=subprocess.PIPE,stderr=subprocess.STDOUT)

    def test_success(self):
        result = self.invoke("215")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("guest output",result.stdout)
        self.assertIn("lokið",result.stdout)

    def test_guest_error(self):
        result = self.invoke("215",code=17)
        self.assertEqual(result.returncode, 17)
        self.assertIn("VILLA",result.stdout)
        self.assertNotIn("lokið",result.stdout)

    def test_invalid_or_stopped(self):
        for result in (self.invoke("bad"), self.invoke("215","stopped")):
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("guest output",result.stdout)
