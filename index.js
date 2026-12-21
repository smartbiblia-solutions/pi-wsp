import { spawn } from "node:child_process";
import { design } from "./design.js";
import { fileURLToPath } from "node:url";
import { alive, startProgress } from "./progress.js";

const script = fileURLToPath(new URL("./wsp.py", import.meta.url));
const actions = {
  design: "Concevoir un protocole avec Pi · NOM OBJECTIF", 
  model: "Cible des nouvelles tâches · list ou set MODÈLE",
  new: "Créer une tâche · NOM [--model MODÈLE]",
  validate: "Valider le profil et les fichiers de la tâche personnalisée",
  setup: "Installer Codex CLI via npm global si absent, puis WSP-Harness et ses bibliothèques Python dans un environnement isolé",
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
    const progress = startProgress(ctx, "installation");
    progress.set("démarrage");
    let output = "";
    for (const stream of [child.stdout, child.stderr]) {
      stream.setEncoding("utf8");
      stream.on("data", chunk => {
        output = (output + chunk).slice(-4000);
        const steps = output.match(/^WSP> .+$/gm);
        if (steps) progress.set(steps.at(-1).slice(5));
      });
    }
    child.once("error", error => { progress.stop(); reject(error); });
    child.once("close", (code, signal) => {
      progress.stop();
      resolve({code, stdout: output || signal || ""});
    });
  });
}

// prepare, probe and run detach the harness: follow its process (pid printed by pipeline.py) in the status bar,
// with the running step, then show /wsp-status when it ends.
const background = {prepare: "préparation", probe: "probe", run: "pipeline complet"};

export function follow(pi, ctx, action, pid, poll = 3000) {
  const progress = startProgress(ctx, background[action]);
  progress.set("démarrage");
  let busy = false;
  const timer = setInterval(async () => {
    if (busy) return;
    busy = true;
    try {
      if (alive(pid)) {
        const step = await pi.exec("python3", [script, "progress"]);
        progress.set((step.stdout ?? "").trim() || "entre deux étapes");
        return;
      }
      clearInterval(timer);
      const duration = progress.stop();
      const status = await pi.exec("python3", [script, "status"]);
      const output = [status.stdout, status.stderr].filter(Boolean).join("\n").trim();
      ctx.ui.notify("WSP · " + background[action] + " terminé en " + duration + ".\n" + output.slice(-4000),
        /❌|stopped\?|failed/.test(output) ? "error" : "info");
    } catch (err) {
      ctx.ui.notify(String(err), "error");
    } finally {
      busy = false;
    }
  }, poll);
  timer.unref?.();
}

export default function register(pi, {poll = 3000} = {}) {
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
          const pid = Number(output.match(/\(pid (\d+)\)/)?.[1]);
          if (result.code === 0 && action in background && pid) follow(pi, ctx, action, pid, poll);
        } catch (err) {
          ctx.ui.notify(String(err), "error");
        }
      },
    });
  }
}
