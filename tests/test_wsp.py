import json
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
        self.last_error = result.stderr
        return result.stdout

    def smoke(self, run, status="ok"):
        # What the detached prepare leaves behind once the harness has finished smoke.
        state = self.root / "runs" / run / "pipeline/state.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"steps": {"smoke": {"status": status}}}))

    def test_check(self):
        self.assertIn("runs/qwen35", self.cfg.read_text())
        self.cli("run", ok=False)
        self.cli("check", ok=False)
        self.assertIn("smoke", self.last_error)
        self.smoke("qwen35", "running")
        self.cli("check", ok=False)
        self.smoke("qwen35")
        self.assertIn("check --live", self.cli("check"))
        out = self.cli("run")
        self.assertIn("all --detach", out)
        self.assertIn(str(self.root / "pipeline") + " log --follow", out)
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
        self.assertIn('guardrails = ["start"]', (self.root / "tasks/cotes/config.toml").read_text())
        self.cli("baseline", ok=False)
        self.assertIn("pas encore disponible", self.last_error)
        self.cli("new", "cotes", ok=False)
        self.cli("validate")
        self.cli("check", ok=False)
        self.cli("prepare")
        self.cli("check", ok=False)  # prepare launched but smoke not finished yet
        self.smoke("custom-cotes")
        self.cli("check")
        self.cli("run")
        folder = self.root / "tasks/cotes"
        test = folder / "test.json"
        test.write_text(test.read_text() + " ")
        self.cli("run", ok=False)
        test.write_text((folder / "practice.json").read_text().replace("practice-", "test-"))
        self.cli("validate", ok=False)
        test.write_text("[]")
        self.cli("validate", ok=False)
        self.assertIn("items vide ou invalide", self.last_error)

    def test_clear_errors(self):
        (self.root / "active").unlink()
        self.cli("status", ok=False)
        self.assertIn("/wsp-init", self.last_error)
        self.cli("init", "fr", ok=False)  # harness config absent: setup not run
        self.assertIn("/wsp-setup", self.last_error)
        self.cli("init", "math")
        self.cfg.write_text(self.cfg.read_text().replace('sandbox = "workspace-write"\n', ""))
        self.cli("check", ok=False)
        self.assertIn("workspace-write", self.last_error)
        self.assertNotIn("Traceback", self.last_error)

    def test_baseline(self):
        self.cli("baseline", ok=False)  # built-in math profile: no starting diagnosis
        self.assertIn("désactivé", self.last_error)
        self.assertEqual(self.cli("baseline-warn").strip(), "")
        start = self.root / "runs/qwen35/wsp/start"
        start.mkdir(parents=True)
        answers = start / "answers.jsonl"
        rows = [{"strict": True, "category": "a"}, {"strict": False, "cut": True, "category": "b"}]
        answers.write_text("\n".join(json.dumps(r) for r in rows))
        out = self.cli("baseline")
        self.assertIn("Réussies 1/2 (50 %)", out)
        self.assertIn("coupées à la limite de tokens 1", out)
        self.assertIn("a 1/1 · b 0/1", out)
        self.assertEqual(self.cli("baseline-warn").strip(), "")
        answers.write_text("\n".join(json.dumps({"strict": i < 9}) for i in range(10)))
        self.assertIn("déjà 90 %", self.cli("baseline-warn"))
        self.assertIn("peu à gagner", self.cli("baseline"))

    def test_launcher(self):
        # ~/.pi-wsp/pipeline passes --config: plain `python pipeline.py` would read the harness's Colab config.toml
        self.assertEqual(self.cli("config-path").strip(), str(self.cfg))
        launcher = self.root / "pipeline"
        self.assertTrue(os.access(launcher, os.X_OK))
        result = sp.run([str(launcher), "log", "--follow"], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["log", "--follow"])  # the stub prints what follows --config CFG
        self.assertIn(f'--config "$cfg"', launcher.read_text())

    def test_finished(self):
        self.cli("finished", ok=False)  # nothing launched yet
        logs = self.root / "runs/qwen35/pipeline/logs"
        logs.mkdir(parents=True)
        (logs / "detached_20261221_100000.out").write_text("✅ smoke: ok\n")
        self.assertIn("status", self.cli("finished"))
        (logs / "detached_20261221_110000.out").write_text("✅ download: ok\n❌ smoke: CUDA out of memory\n")
        self.cli("finished", ok=False)
        self.assertIn("CUDA out of memory", self.last_error)
        self.assertNotIn("/wsp-archive", self.last_error)
        session = self.root / "runs/qwen35/wsp_harness/logs/session_edit_20261221_113000.jsonl"
        session.parent.mkdir(parents=True)
        session.write_text("Reading additional input from stdin...\n"
                           '{"type":"thread.started","thread_id":"t1"}\n'
                           '{"type":"error","message":"You\'ve hit your usage limit. Try again at 6:20 PM."}\n'
                           '{"type":"turn.failed","error":{"message":"You\'ve hit your usage limit. Try again at 6:20 PM."}}\n')
        (logs / "detached_20261221_113000.out").write_text(
            f'Astra session "edit" started (raw log: {session}, limit 240 min)\n'
            "WARNING Codex stopped with code 1\n❌ edit: Astra did not write reports/edit_report.json\n")
        self.cli("finished", ok=False)
        self.assertIn("/wsp-archive", self.last_error)
        self.assertIn("Erreur de Codex (journal de session) : You've hit your usage limit. Try again at 6:20 PM.",
                      self.last_error)
        self.assertIn("Limite d'usage", self.last_error)
        (logs / "detached_20261221_120000.out").write_text(
            "❌ edit: A previous edit session is still in place. Run the `archive` step to start again.\n")
        self.cli("finished", ok=False)
        self.assertIn("/wsp-archive", self.last_error)

    def test_archive(self):
        self.assertEqual(self.cli("archive").split()[-1], "archive")

    def test_codex_prerequisite(self):
        # Codex is installed and logged in by the user: setup stops before install.sh (apt-get, npm -g) without it
        bin_dir = self.root / "fakebin"
        bin_dir.mkdir()

        def tool(name, body):
            (bin_dir / name).write_text("#!/bin/sh\n" + body + "\n")
            (bin_dir / name).chmod(0o755)

        tool("git", "exit 0")
        tool("bwrap", "exit 0")
        env = dict(os.environ, PI_WSP_HOME=str(self.root), PATH=str(bin_dir))
        result = sp.run([sys.executable, SCRIPT, "setup"], text=True, capture_output=True, env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("prérequis", result.stderr)
        self.assertIn("codex login --device-auth", result.stderr)
        check = [sys.executable, "-c", "import wsp; print('\\n'.join(wsp.codex_check()))"]
        tool("codex", 'if [ "$1" = --version ]; then echo "codex-cli 0.179.0"; else echo "Logged in using ChatGPT"; fi')
        out = sp.run(check, text=True, capture_output=True, env=env, cwd=SCRIPT.parent).stdout
        self.assertIn("codex-cli 0.179.0", out)
        self.assertIn("validé avec Codex 0.173.0", out)
        self.assertIn("Logged in using ChatGPT", out)
        tool("codex", 'if [ "$1" = --version ]; then echo "codex-cli 0.173.0"; else echo "Not logged in"; exit 1; fi')
        out = sp.run(check, text=True, capture_output=True, env=env, cwd=SCRIPT.parent).stdout
        self.assertNotIn("validé avec", out)
        self.assertIn("pas connecté", out)

    def test_progress(self):
        self.assertEqual(self.cli("progress").strip(), "")
        lock = self.root / "runs/qwen35/pipeline/lock.json"
        lock.parent.mkdir(parents=True)
        lock.write_text(json.dumps({"pid": os.getpid(), "step": "smoke"}))
        self.assertEqual(self.cli("progress").strip(), "smoke")
        ended = sp.Popen([sys.executable, "-c", "pass"])
        ended.wait()
        lock.write_text(json.dumps({"pid": ended.pid, "step": "smoke"}))
        self.assertEqual(self.cli("progress").strip(), "")

    def test_start_guardrail(self):
        sys.path.insert(0, str(SCRIPT.parent))
        from custom import with_start_guardrail
        base = '[harness]  # note\nbudget_edit = 10\n[harness.trace]\nx = 1\n'
        self.assertIn('[harness]  # note\nguardrails = ["start"]\n', with_start_guardrail(base))
        other = base.replace("budget_edit", 'guardrails = ["ledger"]\nbudget_edit')
        self.assertIn('guardrails = ["ledger", "start"]', with_start_guardrail(other))
        done = with_start_guardrail(base)
        self.assertEqual(with_start_guardrail(done), done)

    def test_design_item(self):
        sys.path.insert(0, str(SCRIPT.parent))
        from custom import design_item
        item = {"lang": "fr", "category": "c", "prompt": "p", "checks": [{"type": "regex", "values": ["a"]}]}
        with self.assertRaisesRegex(ValueError, "non pris en charge"):
            design_item(item, "test", 1)
        with self.assertRaisesRegex(ValueError, "champ manquant lang"):
            design_item({k: v for k, v in item.items() if k != "lang"}, "test", 1)
        item["checks"] = [{"type": "max_words", "value": 5, "extra": 1}]
        self.assertEqual(design_item(item, "test", 1)["checks"], [{"type": "max_words", "value": 5, "part": "answer"}])

    def test_model_preference(self):
        self.assertIn("DeepSeek", self.cli("model", "list").splitlines()[0])
        self.cli("model", "set", "--model", "Qwen/Qwen3.5-0.8B")
        self.cli("model", "set", "--model", "unknown", ok=False)
        self.assertIn("Qwen/Qwen3.5", self.cli("model").splitlines()[0])
        self.assertEqual((self.root / "active").read_text(), "math")
