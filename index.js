import { spawn } from "node:child_process";
import { design } from "./design.js";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("./wsp.py", import.meta.url));
const actions = {
  design: "Concevoir un protocole avec Pi · NOM OBJECTIF", 
  model: "Cible des nouvelles tâches · list ou set MODÈLE",
  new: "Créer une tâche · NOM [--model MODÈLE]",
  validate: "Valider le profil et les fichiers de la tâche personnalisée",
  setup: "Installer WSP-Harness et ses bibliothèques Python dans un environnement isolé, puis Codex CLI via npm global si absent",
  init: "Sélectionner un profil sans écraser ses réglages (fr, math ou nom)",
  doctor: "Vérifier GPU, BF16, authentification et isolation Linux",
  prepare: "Télécharger le modèle et préparer les tests GPU en arrière-plan",
  baseline: "Afficher le score du modèle original sur les exemples de pratique (après smoke)",
  check: "Tester le sandbox avec une session Codex facturable",
  probe: "Mesurer le comportement en français sur GPU",
  run: "Lancer ou reprendre le pipeline complet (GPU et quota Codex)",
  status: "Afficher les étapes du profil actif",
  log: "Afficher les 35 dernières lignes du journal",
  backup: "Sauvegarder avec le harness sur le stockage configuré",
  restore: "Restaurer la sauvegarde et modifier les fichiers de travail",
};

export function install(ctx, file) {
  return new Promise((resolve, reject) => {
    const child = spawn("python3", ["-u", file, "setup"], {stdio: ["ignore", "pipe", "pipe"]});
    const start = Date.now();
    let phase = "Démarrage";
    let output = "";
    const render = () => ctx.ui.setStatus("pi-wsp", "WSP · " + phase + " · " +
      Math.floor((Date.now() - start) / 1000) + " s");
    const timer = setInterval(render, 1000);
    render();
    for (const stream of [child.stdout, child.stderr]) {
      stream.setEncoding("utf8");
      stream.on("data", chunk => {
        output = (output + chunk).slice(-4000);
        const steps = output.match(/^WSP> .+$/gm);
        if (steps) phase = steps.at(-1).slice(5);
        render();
      });
    }
    child.once("error", reject);
    child.once("close", (code, signal) => {
      clearInterval(timer);
      ctx.ui.setStatus("pi-wsp", undefined);
      resolve({code, stdout: output || signal || ""});
    });
  });
}

export default function register(pi) {
  pi.registerCommand("wsp", {
    description: "Afficher les commandes du laboratoire",
    async handler(_, ctx) {
      ctx.ui.notify(Object.entries(actions).map(([k,v]) => "/wsp-" + k + " · " + v).join("\n"), "info");
    },
  });
  for (const [action, description] of Object.entries(actions)) {
    pi.registerCommand("wsp-" + action, {
      description,
      async handler(args, ctx) {
        if (action === "design") return design(ctx, script, args.trim());
        const parts = args.trim() ? args.trim().split(/\s+/) : [];
        const [name, flag, value] = parts;
        const validName = /^[a-z][a-z0-9-]{0,47}$/.test(name ?? "");
        let params = parts;
        let valid = !parts.length;
        if (action === "model") {
          valid = !parts.length || (name === "list" && parts.length === 1);
          if (name === "set" && parts.length === 2) {
            params = ["set", "--model", flag];
            valid = true;
          }
        } else if (action === "new") {
          valid = validName && (parts.length === 1 || (flag === "--model" && !!value && parts.length === 3));
        } else if (action === "init" && parts.length === 1) valid = validName;
        if (!valid) return ctx.ui.notify(description, "error");
        try {
          if (!["model", "new", "validate", "init", "status", "log", "doctor", "baseline"].includes(action)) {
            let question = description + " ?";
            if (action === "check") {
              // Warn before a billable session when the original model already passes the practice set.
              const warning = await pi.exec("python3", [script, "baseline-warn"]).catch(() => null);
              const text = warning?.code === 0 ? (warning.stdout ?? "").trim() : "";
              if (text) question = text + "\n\n" + question;
            }
            if (!ctx.hasUI || !await ctx.ui.confirm("pi-wsp", question)) return;
          }
          ctx.ui.notify(description + "…", "info");
          const result = action === "setup" ? await install(ctx, script) : await pi.exec("python3", [script, action, ...params]);
          const output = [result.stdout, result.stderr].filter(Boolean).join("\n").trim();
          ctx.ui.notify(output.slice(-4000) || "Code de sortie " + result.code, result.code === 0 ? "info" : "error");
        } catch (err) {
          ctx.ui.notify(String(err), "error");
        }
      },
    });
  }
}
