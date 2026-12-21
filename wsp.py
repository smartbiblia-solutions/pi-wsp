"""Local controller for WSP-Harness. Python 3.11+."""
import argparse
import custom
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess as sp
import sys
import tomllib
import venv

HOME = Path(os.environ.get("PI_WSP_HOME", "~/.pi-wsp")).expanduser().resolve()
SRC = HOME / "harness"
BIN = HOME / "venv/bin"
REV = "be98196fec246322dedb87738a337e7d5162dcd9"
URL = "https://github.com/jpacifico/wsp-harness.git"
PROFILES = {"fr": "deepseek15_fr", "math": "qwen35_math"}
CODEX = "0.173.0"  # the version install.sh installs at REV
BASELINE_HIGH = 0.9  # share of practice answers passed by the original model above which /wsp-check warns
STEPS = {
    "prepare": ["download", "setup", "smoke", "--detach"],
    "check": ["check", "--live"],
    "probe": ["probe", "--detach"],
    "run": ["all", "--detach"],
    "status": ["status"], "log": ["log", "--lines", "35"],
    "backup": ["backup"], "restore": ["restore"],
    "archive": ["archive"],
}


def execute(*args, cwd=HOME):
    env = dict(os.environ, PATH=f"{BIN}:{os.environ['PATH']}")
    sp.run(args, cwd=cwd, env=env, check=True)


def codex_check():
    """Codex is a prerequisite, installed and logged in by the user. install.sh installs it only when it is missing,
    with apt-get and npm -g (root) and its output silenced: so setup stops before install.sh instead."""
    path = shutil.which("codex")
    if not path:
        raise ValueError("Codex CLI introuvable : c'est un prérequis. Dans un terminal de l'instance :\n"
                         f"  npm install -g @openai/codex@{CODEX}   (avec sudo si npm l'exige)\n"
                         "  codex login --device-auth\n"
                         "puis relancer /wsp-setup.")
    lines = []
    try:
        version = sp.run([path, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, sp.TimeoutExpired):
        version = ""
    lines.append(f"Codex : {version or 'version inconnue'} ({path})")
    if CODEX not in version.split():
        lines.append(f"Attention : le harness est validé avec Codex {CODEX}. Une autre version peut échouer en cours "
                     f"de session. Pour l'aligner : npm install -g @openai/codex@{CODEX}")
    try:
        login = sp.run([path, "login", "status"], capture_output=True, text=True, timeout=60)
        status = " ".join((login.stdout + " " + login.stderr).split())
        connected = login.returncode == 0 and "not logged in" not in status.lower()
    except (OSError, sp.TimeoutExpired):
        status, connected = "", False
    if connected:
        lines.append("Connexion Codex : " + status)
    else:
        lines.append("Attention : Codex n'est pas connecté. Exécuter codex login --device-auth dans un terminal "
                     "de l'instance avant /wsp-check.")
    return lines


def setup():
    print("WSP> Vérification des prérequis (git, bubblewrap, Codex)", flush=True)
    for tool, package in [("git", "git"), ("bwrap", "bubblewrap")]:
        if not shutil.which(tool):
            raise ValueError(f"{tool} introuvable. Installer {package} sur cette instance puis relancer /wsp-setup.")
    codex = codex_check()
    print("\n".join(codex), flush=True)
    print("WSP> Récupération et vérification de WSP-Harness", flush=True)
    if not SRC.exists():
        execute("git", "init", "harness")
    if not (SRC / "pipeline.py").exists():
        execute("git", "fetch", "--depth=1", URL, REV, cwd=SRC)
        execute("git", "checkout", "--detach", REV, cwd=SRC)
    if sp.check_output(["git", "rev-parse", "HEAD"], cwd=SRC, text=True).strip() != REV:
        raise ValueError("Révision inattendue dans " + str(SRC))
    execute("git", "diff", "--exit-code", "HEAD", cwd=SRC)
    print("WSP> Environnement Python isolé", flush=True)
    if not (BIN / "python").exists():
        venv.create(HOME / "venv", with_pip=True)
    print("WSP> Installation Python (PyTorch, vLLM…), plusieurs minutes sans affichage possibles", flush=True)
    execute("bash", "install.sh", cwd=SRC)  # Codex present: install.sh only runs pip in the venv (no root)
    print("\n".join(["Installation terminée.", *codex, "Étape suivante : /wsp-doctor."]))


def init(profile):
    name = PROFILES[profile]
    source = SRC / "configs" / (name + ".toml")
    dest = HOME / (profile + ".toml")
    if not dest.exists():
        if not source.is_file():
            raise ValueError("Exécuter /wsp-setup avant /wsp-init")
        raw = source.read_text()
        paths = tomllib.loads(raw)["paths"]
        raw = raw.replace(json.dumps(paths["backup_dir"]), json.dumps(str(HOME / "backups" / name)))
        raw = raw.replace("/content/", json.dumps(str(HOME / "runs"))[1:-1] + "/")
        if tomllib.loads(raw)["paths"]["root"] != str(HOME / "runs" / Path(paths["root"]).name):
            raise ValueError("Chemin expérimental inattendu")
        with dest.open("x") as f:
            f.write(raw)
    (HOME / "active").write_text(profile)
    print("Profil actif", profile, dest)


def doctor():
    print("Dossier", HOME, "Python", sys.version.split()[0], flush=True)
    failed = []
    for command in ["git --version", "codex --version", "nvidia-smi -L", "bwrap --version",
                    "unshare --user --map-root-user id", "codex login status",
                    f"{BIN}/python"]:
        try:
            if command == str(BIN / "python"):
                execute(command, "-c", "import torch; print(torch.cuda.get_device_name(), torch.cuda.mem_get_info()); assert torch.cuda.is_bf16_supported(including_emulation=False)")
            else:
                execute(*command.split())
        except (OSError, sp.CalledProcessError):
            failed.append(command)
    if failed:
        raise ValueError("À vérifier : " + ", ".join(failed))
    print("Diagnostic local réussi. Vérifier aussi /wsp-check.")


def smoke_ok(settings):
    """True once the harness has recorded a successful smoke step for this profile.
    The detached prepare writes it to <paths.root>/pipeline/state.json."""
    state = Path(settings["paths"]["root"]).expanduser() / "pipeline" / "state.json"
    try:
        return json.loads(state.read_text())["steps"]["smoke"]["status"] == "ok"
    except (OSError, ValueError, KeyError, TypeError):
        return False


def active_config():
    """The active profile, whether it is a custom task, its config path, raw bytes and parsed settings."""
    active = HOME / "active"
    if not active.is_file():
        raise ValueError("Aucun profil actif. Lancer /wsp-init ou /wsp-new")
    profile = active.read_text().strip()
    if not custom.valid(profile):
        raise ValueError("Profil invalide")
    named = profile not in PROFILES
    cfg = HOME / "tasks" / profile / "config.toml" if named else HOME / (profile + ".toml")
    if not cfg.is_file():
        raise ValueError("Configuration absente : " + str(cfg))
    raw = cfg.read_bytes()
    return profile, named, cfg, raw, tomllib.loads(raw.decode())


def start_answers(settings):
    """Graded answers of the original model written by the harness's starting diagnosis (guardrail "start",
    run during smoke) to <paths.root>/wsp/start/answers.jsonl. None until they exist."""
    path = Path(settings["paths"]["root"]).expanduser() / "wsp" / "start" / "answers.jsonl"
    if not path.is_file():
        return path, None
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return path, rows or None


def baseline_warning(rows):
    rate = sum(bool(r.get("strict")) for r in rows) / len(rows)
    if rate >= BASELINE_HIGH:
        return (f"Le modèle original réussit déjà {round(100 * rate)} % des exemples de pratique : "
                "WSP a peu à gagner. Rendre la tâche plus difficile ou en choisir une autre.")
    return ""


def baseline(warn_only=False):
    profile, _, _, _, settings = active_config()
    path, rows = start_answers(settings)
    if warn_only:  # used by Pi before /wsp-check: prints nothing unless the original model already does well
        if rows:
            print(baseline_warning(rows))
        return
    if not rows:
        if "start" not in settings.get("harness", {}).get("guardrails", []):
            raise ValueError("Diagnostic de départ désactivé pour ce profil. Pour une tâche, ajouter "
                             'guardrails = ["start"] dans [harness] avant /wsp-prepare, ou créer une nouvelle tâche.')
        raise ValueError("Diagnostic pas encore disponible. Lancer /wsp-prepare et attendre smoke ok dans /wsp-status")
    n = len(rows)
    passed = sum(bool(r.get("strict")) for r in rows)
    cut = sum(bool(r.get("cut")) for r in rows)
    print(f"Diagnostic de départ · {profile} · modèle original, {n} réponses sur les exemples de pratique")
    print(f"Réussies {passed}/{n} ({round(100 * passed / n)} %) · coupées à la limite de tokens {cut}")
    categories = {}
    for r in rows:
        score = categories.setdefault(r.get("category") or "-", [0, 0])
        score[0] += bool(r.get("strict"))
        score[1] += 1
    if len(categories) > 1:
        print("Par catégorie · " + " · ".join(f"{c} {a}/{b}" for c, (a, b) in sorted(categories.items())))
    print(baseline_warning(rows) or "Le modèle original échoue sur une partie de la tâche : "
          "poursuivre avec /wsp-check puis /wsp-run.")
    print("Détail", path.parent / "digest.md")


def pipeline(action):
    profile, named, cfg, raw, settings = active_config()
    if (settings.get("astra", {}).get("sandbox") != "workspace-write"
            or settings.get("paths", {}).get("backup_hf_repo")):
        raise ValueError("Conserver sandbox workspace-write et backup_hf_repo vide")
    stamp = HOME / (profile + ".checked")
    digest = hashlib.sha256(raw).hexdigest()
    if named and action in ("validate", "prepare", "check", "run"):
        digest = custom.validate(SRC, cfg, settings, raw)
        prepared = cfg.parent / ".prepared"
        if prepared.exists() and prepared.read_text() != digest:
            raise ValueError("Tâche modifiée après préparation. Créer une nouvelle expérience avec /wsp-new")
        if action in ("check", "run") and not prepared.exists():
            raise ValueError("Lancer /wsp-prepare et attendre la fin de smoke")
    if action == "validate":
        print("Configuration vérifiée", cfg, settings["models"].get("target", ""))
        return
    if action in ("check", "run") and not smoke_ok(settings):
        raise ValueError("smoke n'a pas encore réussi. Lancer /wsp-prepare si besoin, "
                         "puis attendre smoke ok dans /wsp-status")
    if action == "run" and (not stamp.exists() or stamp.read_text() != digest):
        raise ValueError("Exécuter /wsp-check avec cette configuration avant /wsp-run")
    if action in ("check", "restore", "prepare"):
        stamp.unlink(missing_ok=True)
    if action == "probe" and profile != "fr":
        raise ValueError("Le profil fr est requis pour probe")
    print(profile, cfg, flush=True)
    execute(BIN / "python", "pipeline.py", "--config", cfg, *STEPS[action], cwd=SRC)
    if named and action == "prepare":
        prepared.write_text(digest)
    if action == "check":
        stamp.write_text(digest)
    if action in ("prepare", "probe", "run", "log"):
        print("\nSuivi en direct dans un terminal (Ctrl+C pour quitter) :\n  "
              + shlex.quote(str(LAUNCHER)) + " log --follow")


# The harness prints "Follow it with: python pipeline.py log --follow", but without --config pipeline.py reads the
# harness's own config.toml (Colab: root = "/content") and fails. This launcher always passes the active profile.
LAUNCHER = HOME / "pipeline"


def write_launcher():
    q = lambda p: shlex.quote(str(p))
    text = ("#!/bin/sh\n"
            "# Généré par pi-wsp : pipeline.py du harness avec la configuration du profil actif.\n"
            "# Exemples : ~/.pi-wsp/pipeline status   ~/.pi-wsp/pipeline log --follow\n"
            f"cfg=$(PI_WSP_HOME={q(HOME)} {q(sys.executable)} {q(Path(__file__).resolve())} config-path) || exit 1\n"
            f'exec {q(BIN / "python")} {q(SRC / "pipeline.py")} --config "$cfg" "$@"\n')
    if not LAUNCHER.is_file() or LAUNCHER.read_text() != text:
        LAUNCHER.write_text(text)
        LAUNCHER.chmod(0o700)


def finished():
    """After a detached step: the harness status, then, if the step failed, the end of its output.
    The detached harness writes its console (✅/❌ lines, tracebacks) to <root>/pipeline/logs/detached_*.out."""
    _, _, cfg, _, settings = active_config()
    execute(BIN / "python", "pipeline.py", "--config", cfg, "status", cwd=SRC)
    outs = sorted((Path(settings["paths"]["root"]).expanduser() / "pipeline" / "logs").glob("detached_*.out"))
    if not outs:
        raise ValueError("Aucune sortie du harness trouvée : voir /wsp-log")
    text = outs[-1].read_text(encoding="utf-8", errors="replace")
    if any(mark in text for mark in ("❌", "⏹", "Traceback")):
        tail = "\n".join(text.splitlines()[-25:])
        hint = ""
        if "`archive`" in tail or "❌ edit" in tail:
            # The harness only logs "Codex stopped with code 1": Codex's own reason is in the session's raw log
            error = session_error(text, settings)
            if error:
                hint += "\n\nErreur de Codex (journal de session) : " + error
                if "usage limit" in error.lower():
                    hint += ("\nLimite d'usage du compte Codex atteinte. Dans un terminal : codex, puis /status, affiche "
                             "les limites restantes et l'heure de réinitialisation. Relancer /wsp-run après cette heure.")
            # a session that used runs stays in place and blocks the next one until the harness step archive moves it
            hint += ("\nPour relancer edit : corriger la cause, puis /wsp-run. Si la session avait utilisé des essais "
                     "(edit n/N avec n > 0 dans le statut), lancer d'abord /wsp-archive (poids d'origine, budget remis à zéro).")
        raise ValueError(f"Échec de l'étape en arrière-plan ({outs[-1]}) :\n{tail}{hint}")


def session_error(text, settings):
    """The last error Codex reported in the raw log of the latest Astra session ("error" or "turn.failed" events).
    The harness names that log in its output ("raw log: …jsonl"), under <root>/wsp_harness/logs."""
    named = re.findall(r"raw log: (\S+?\.jsonl)", text)
    logs = [Path(named[-1])] if named else sorted(
        (Path(settings["paths"]["root"]).expanduser() / "wsp_harness" / "logs").glob("session_*.jsonl"))[-1:]
    message = ""
    for log in logs:
        try:
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            if event.get("type") == "error":
                message = str(event.get("message") or message)
            elif event.get("type") == "turn.failed":
                message = str((event.get("error") or {}).get("message") or message)
    return " ".join(message.split())[:600]


def progress():
    """The step the detached harness is running for the active profile, from its lock file; empty when none."""
    _, _, _, _, settings = active_config()
    lock = Path(settings["paths"]["root"]).expanduser() / "pipeline" / "lock.json"
    try:
        held = json.loads(lock.read_text())
        os.kill(int(held["pid"]), 0)
        print(held["step"])
    except (OSError, ValueError, KeyError, TypeError):
        print("")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["model", "design", "design-check", "setup", "init", "new", "validate", "doctor",
                                           "baseline", "baseline-warn", "progress", "finished", "config-path",
                                           *STEPS])
    parser.add_argument("profile", nargs="?")
    parser.add_argument("--model")
    args = parser.parse_args()
    if args.model and args.action not in ("new", "design-check", "design", "model"):
        parser.error("--model est réservé à la création de tâches")
    os.umask(0o077)
    HOME.mkdir(parents=True, exist_ok=True)
    write_launcher()
    if args.action == "model":
        if args.profile == "set" and args.model:
            alias = custom.resolve_model(HOME, args.model)
            (HOME / "default-model").write_text(alias)
        elif args.profile not in (None, "list") or args.model:
            parser.error("model list ou model set --model NOM")
        current = custom.resolve_model(HOME)
        print("Par défaut pour les nouvelles tâches", custom.MODELS[current])
        for alias, target in custom.MODELS.items():
            print(alias, target)
        return
    if args.action in ("design", "design-check"):
        name = args.profile or ""
        if not custom.valid(name) or name in PROFILES or (HOME / "tasks" / name).exists():
            parser.error("Choisir un nouveau nom, différent de fr et math")
        if not (SRC / "configs/deepseek15_fr.toml").is_file() or not (SRC / "harness/_checks.py").is_file():
            parser.error("Exécuter /wsp-setup avant la conception")
        model = custom.resolve_model(HOME, args.model)
        if args.action == "design-check":
            custom.task_template(SRC, model)
            print(custom.MODELS[model])
        else:
            custom.create(HOME, SRC, name, json.load(sys.stdin), model=model)
            (HOME / "active").write_text(name)
            print("Profil actif", name)
        return
    if args.action in ("init", "new"):
        profile = args.profile or "fr"
        if not custom.valid(profile):
            parser.error("Nom attendu : 1 à 48 caractères minuscules, chiffres et tirets, lettre initiale")
        if profile in PROFILES:
            if args.action == "new":
                parser.error("Choisir un nom autre que fr ou math")
            init(profile)
            return
        if args.action == "new":
            model = custom.resolve_model(HOME, args.model)
            custom.create(HOME, SRC, profile, model=model)
            print("Cible", custom.MODELS[model])
        cfg = HOME / "tasks" / profile / "config.toml"
        if not cfg.is_file():
            parser.error("Profil absent, utiliser /wsp-new " + profile)
        (HOME / "active").write_text(profile)
        print("Profil actif", cfg)
    elif args.action == "setup":
        setup()
    elif args.action == "doctor":
        doctor()
    elif args.action in ("baseline", "baseline-warn"):
        baseline(warn_only=args.action == "baseline-warn")
    elif args.action == "progress":
        progress()
    elif args.action == "finished":
        finished()
    elif args.action == "config-path":
        print(active_config()[2])
    else:
        pipeline(args.action)


if __name__ == "__main__":
    try:
        main()
    except KeyError as err:
        sys.exit("Champ manquant : " + str(err.args[0] if err.args else err))
    except (OSError, ValueError, sp.CalledProcessError) as err:
        sys.exit(str(err))
