"""Generate a named experiment using the upstream task grader."""
import hashlib
import json
from pathlib import Path
import re
import sys
import tomllib


def valid(name):
    return bool(re.fullmatch(r"[a-z][a-z0-9-]{0,47}", name))


MODELS = {
    "deepseek": "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B",
    "qwen": "Qwen/Qwen3.5-0.8B",
}


def resolve_model(home, requested=None):
    pref = home / "default-model"
    if requested is None:
        requested = pref.read_text().strip() if pref.exists() else "deepseek"
    for alias, target in MODELS.items():
        if requested.casefold() in (alias, target.casefold()):
            return alias
    raise ValueError("Modèle inconnu. Utiliser /wsp-model list")


def task_template(src, model):
    # Keep the generic edit prompt and tasks evaluation, even for Qwen.
    configs = src / "configs"
    text = (configs / "deepseek15_fr.toml").read_text().split("[probe]")[0]
    if model == "qwen":
        source = (configs / "qwen35_math.toml").read_text()
        for start, end in (("[models]", "[astra]"), ("[harness]", "[eval]")):
            section = source[source.index(start):source.index(end)]
            text = text[:text.index(start)] + section + text[text.index(end):]
    if tomllib.loads(text)["models"]["target"] != MODELS[model]:
        raise ValueError("Modèle incompatible avec la configuration du harness")
    return text


def with_start_guardrail(template):
    """Turn on the harness guardrail "start": during smoke, outside the budget and with no Codex session, the original
    model answers the practice set and the graded answers go to <root>/wsp/start/ (read by /wsp-baseline)."""
    current = tomllib.loads(template)["harness"].get("guardrails")
    if current is None:
        template, n = re.subn(r"^(\[harness\][^\n]*)$", r'\1\nguardrails = ["start"]', template, flags=re.M)
    elif "start" not in current:
        template, n = re.subn(r"^guardrails\s*=.*$", lambda _: "guardrails = " + json.dumps([*current, "start"]),
                              template, flags=re.M)
    else:
        return template
    if n != 1:
        raise ValueError("Section [harness] inattendue dans le modèle TOML")
    return template


def create(home, src, name, design=None, *, model):
    template = task_template(src, model)
    folder = home / "tasks" / name
    task = "Répondre uniquement par la cote indiquée dans la notice ou par ABSENT si elle manque."
    changes = {
        "root": str(home / "runs" / ("custom-" + name)),
        "backup_dir": str(home / "backups" / ("custom-" + name)),
        "runs_folder": name, "export_name": MODELS[model].split("/")[-1] + "-WSP-" + name,
        "criterion": task, "practice_builder": "",
        "practice": str(folder / "practice.json"), "tasks_test": str(folder / "test.json"),
        "forbidden_paths": [str(folder / "test.json"), str(home / "backups") + "/"],
    }
    if "description" in tomllib.loads(template)["models"]:
        changes["description"] = MODELS[model] + " (custom task, thinking enabled)"
    if design:
        changes.update(criterion=design["plan"]["criterion"], budget_edit=design["plan"]["budget"])
    for key, value in changes.items():
        template, n = re.subn(r"^" + key + r"\s*=.*$", lambda _: key + " = " + json.dumps(value),
                              template, flags=re.M)
        if n != 1:
            raise ValueError("Champ du modèle TOML inattendu : " + key)
    template = with_start_guardrail(template)
    tomllib.loads(template)
    if design:
        return save_design(src, folder, template, design)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "config.toml").write_text(template)
    for split, rows in {
        "practice": [("Atlas, cote G42", "G42"), ("Essais, 1982", "ABSENT")],
        "test": [("Poésie, 2019", "ABSENT"), ("Cote B17, Théâtre", "B17")],
    }.items():
        items = [{"id": f"{split}-{i}", "category": "cote", "lang": "fr",
                  "prompt": "Réponds uniquement par la cote ou ABSENT si elle manque. Notice : " + notice,
                  "checks": [{"type": "one_of", "part": "answer", "values": [answer]}]}
                 for i, (notice, answer) in enumerate(rows)]
        (folder / (split + ".json")).write_text(json.dumps(
            {"_note": task, "items": items}, indent=2, ensure_ascii=False) + "\n")
    print("Exemple miniature à personnaliser avant préparation :", folder)


def validate(src, cfg, settings, raw, destination=None):
    sys.path.insert(0, str(src / "harness"))
    from _checks import validate_item
    if not settings["astra"]["criterion"].strip() or settings["harness"]["budget_edit"] < 1:
        raise ValueError("Objectif et budget positif requis")
    digest = hashlib.sha256(raw)
    seen = set()
    for filename, path in [("practice.json", settings["harness"]["practice"]),
                           ("test.json", settings["eval"]["tasks_test"])]:
        if Path(path) != (destination or cfg.parent) / filename:
            raise ValueError("Chemin attendu : " + str(cfg.parent / filename))
        blob = (cfg.parent / filename).read_bytes()
        digest.update(hashlib.sha256(blob).digest())
        data = json.loads(blob)
        rows = data.get("items") if isinstance(data, dict) else None
        if not isinstance(rows, list) or not rows:
            raise ValueError(filename + " : items vide ou invalide")
        for i, row in enumerate(rows):
            try:
                validate_item(row)
                for key in ("lang", "category", "id", "prompt"):
                    if not isinstance(row.get(key), str) or not row[key].strip():
                        raise ValueError
                keys = {("id", row["id"]), ("prompt", " ".join(row["prompt"].casefold().split()))}
                if keys & seen:
                    raise ValueError
                seen.update(keys)
            except (TypeError, ValueError, KeyError, AttributeError):
                raise ValueError(f"{filename}, entrée {i+1} invalide ou dupliquée") from None
        print(filename, len(rows), "exemples")
    return digest.hexdigest()


DESIGN_CHECKS = {"one_of": "values", "contains": "values", "json": "keys",
                 "max_words": "value", "bullets": "count"}


def design_item(item, split, index):
    # design.js validItem applies the same rules per batch; keep both in step.
    missing = [key for key in ("lang", "category", "prompt", "checks") if key not in item]
    if missing:
        raise ValueError(f"{split} {index} : champ manquant {', '.join(missing)}")
    row = {key: item[key] for key in ("lang", "category", "prompt", "checks")}
    row["id"] = f"{split}-{index:04d}"
    if not isinstance(row["checks"], list) or not row["checks"]:
        raise ValueError(f"{split} {index} : checks doit être une liste non vide")
    for check in row["checks"]:
        kind = check.get("type") if isinstance(check, dict) else None
        if kind not in DESIGN_CHECKS:
            raise ValueError(f"{split} {index} : contrôle non pris en charge {kind!r}")
        field = DESIGN_CHECKS[kind]
        if field not in check:
            raise ValueError(f"{kind} attend le champ {field}")
        value = check[field]
        if field in ("values", "keys"):
            if not isinstance(value, list) or not value or not all(isinstance(v, str) and v.strip() for v in value):
                raise ValueError(f"{kind} attend une liste de chaînes non vides")
        elif type(value) is not int or value < 1:
            raise ValueError(f"{kind} attend un entier positif")
        check.clear()
        check.update({"type": kind, field: value, "part": "answer"})
    return row


def save_design(src, folder, template, data):
    import tempfile
    plan = data["plan"]
    if not all(type(plan[k]) is int and 1 <= plan[k] <= 500 for k in ("practice", "test", "budget")):
        raise ValueError("Effectifs ou budget invalides")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp)
        cfg = stage / "config.toml"
        cfg.write_text(template)
        settings = tomllib.loads(template)
        for split in ("practice", "test"):
            items = [design_item(row, split, i) for i, row in enumerate(data[split], 1)]
            if len(items) != plan[split]:
                raise ValueError("Effectif incorrect")
            payload = {"_note": plan["criterion"], "items": items}
            (stage / (split + ".json")).write_text(json.dumps(payload, indent=2, ensure_ascii=False))
        validate(src, cfg, settings, cfg.read_bytes(), destination=folder)
        report = [f"# {folder.name}", settings["models"]["target"], plan["criterion"], "## Mesure", plan["metric"],
                  "## Contrôles", plan["controls"], "## Données synthétiques",
                  f"Pratique {plan['practice']} · Test {plan['test']} · Budget {plan['budget']} passes",
                  "Vérifier les réponses attendues et les quasi-doublons avant préparation."]
        (stage / "protocole.md").write_text("\n\n".join(report) + "\n")
        if folder.exists():
            raise ValueError("Profil existant")
        stage.rename(folder)
    print(folder / "protocole.md")
