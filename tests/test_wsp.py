import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "wsp.py"


class Controller(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        src = self.root / "harness"
        (src / "configs").mkdir(parents=True)
        (src / "configs/qwen35_math.toml").write_text(
            '[paths]\nroot = "/content/qwen35"\nbackup_dir = "/content/back"\n'
            '[astra]\nsandbox = "workspace-write"\n')
        (src / "pipeline.py").write_text("import sys; print(*sys.argv[3:])")
        (self.root / "venv/bin").mkdir(parents=True)
        (self.root / "venv/bin/python").symlink_to(sys.executable)
        self.cli("init", "math")
        self.cfg = self.root / "math.toml"

    def cli(self, *args, ok=True):
        result = sp.run([sys.executable, SCRIPT, *args], text=True, capture_output=True,
                        env=dict(os.environ, PI_WSP_HOME=str(self.root)))
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def test_check(self):
        self.assertIn("runs/qwen35", self.cfg.read_text())
        self.cli("run", ok=False)
        self.assertIn("check --live", self.cli("check"))
        self.assertIn("all --detach", self.cli("run"))
        self.cfg.write_text(self.cfg.read_text() + "# user change")
        self.cli("init", "math")
        self.assertIn("# user change", self.cfg.read_text())
        self.cli("run", ok=False)

    def test_isolation(self):
        self.cfg.write_text(self.cfg.read_text().replace("workspace-write", "danger-full-access"))
        self.cli("check", ok=False)

    def test_custom(self):
        src = self.root / "harness"
        (src / "harness").mkdir()
        (src / "harness/_checks.py").write_text("def validate_item(row): assert row['checks']")
        (src / "configs/deepseek15_fr.toml").write_text(
            '[paths]\nroot = ""\nbackup_dir = ""\nruns_folder = ""\n[models]\ntarget = "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B"\nexport_name = ""\n'
            '[astra]\nsandbox = "workspace-write"\ncriterion = ""\nforbidden_paths = []\n'
            '[harness]\nbudget_edit = 10\npractice = ""\npractice_builder = ""\n[eval]\ntasks_test = ""')
        self.cli("new", "../test", ok=False)
        self.cli("new", "cotes")
        self.cli("new", "cotes", ok=False)
        self.cli("validate")
        self.cli("prepare")
        self.cli("check")
        self.cli("run")
        folder = self.root / "tasks/cotes"
        test = folder / "test.json"
        test.write_text(test.read_text() + " ")
        self.cli("run", ok=False)
        test.write_text((folder / "practice.json").read_text().replace("practice-", "test-"))
        self.cli("validate", ok=False)

    def test_model_preference(self):
        self.assertIn("DeepSeek", self.cli("model", "list").splitlines()[0])
        self.cli("model", "set", "--model", "Qwen/Qwen3.5-0.8B")
        self.cli("model", "set", "--model", "unknown", ok=False)
        self.assertIn("Qwen/Qwen3.5", self.cli("model").splitlines()[0])
        self.assertEqual((self.root / "active").read_text(), "math")
