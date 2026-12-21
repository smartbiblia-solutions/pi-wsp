import { spawnSync } from "node:child_process";
import { startProgress } from "./progress.js";

function controller(script, action, name, data, model) {
  const result = spawnSync("python3", [script, action, name, ...(model ? ["--model", model] : [])], {
    input: data && JSON.stringify(data), encoding: "utf8",
  });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(result.stderr || "Échec de la validation");
  return result.stdout.trim();
}

// Same rules as custom.design_item: an invalid batch is generated again instead of failing after all batches.
const FIELDS = {one_of: "values", contains: "values", json: "keys", max_words: "value", bullets: "count"};
const filled = v => typeof v === "string" && v.trim() !== "";

export function validItem(item) {
  return ["lang", "category", "prompt"].every(k => filled(item?.[k])) &&
    Array.isArray(item.checks) && item.checks.length > 0 &&
    item.checks.every(check => {
      if (!Object.hasOwn(FIELDS, check?.type)) return false;
      const field = FIELDS[check.type], value = check[field];
      return field === "values" || field === "keys"
        ? Array.isArray(value) && value.length > 0 && value.every(filled)
        : Number.isInteger(value) && value >= 1;
    });
}

async function generate(ctx, instruction, data) {
  const response = await ctx.modelRegistry.complete(ctx.model, {
    messages: [{ role: "user", timestamp: Date.now(), content:
      instruction + "\nRéponds uniquement en JSON valide. Données de conception :\n" + JSON.stringify(data) }],
  }, { signal: ctx.signal });
  if (response.stopReason !== "stop") throw new Error(response.errorMessage || "Génération incomplète");
  const text = response.content.filter(x => x.type === "text").map(x => x.text).join("").trim();
  return JSON.parse(text.replace(/^\x60{3}(json)?\s*/i, "").replace(/\x60{3}$/, ""));
}

export async function design(ctx, script, args) {
  let progress = null;
  try {
    if (!ctx.hasUI) throw new Error("Utiliser Pi en mode interactif.");
    const name = args.split(/\s/)[0] || await ctx.ui.input("Nom de la nouvelle tâche");
    if (!name) return;
    if (!/^[a-z][a-z0-9-]{0,47}$/.test(name)) throw new Error("Nom attendu en minuscules, chiffres et tirets.");
    const rest = args.slice(name.length).trim();
    const flag = rest.match(/^--model\s+([^\s]+)(?:\s+|$)/);
    const objective = rest.slice(flag?.[0].length ?? 0);
    if (/(^|\s)--model\b/.test(objective)) throw new Error("Syntaxe : NOM --model MODÈLE OBJECTIF");
    const target = controller(script, "design-check", name, null, flag?.[1]);
    const brief = objective || await ctx.ui.input("Quel comportement mesurer ?");
    if (!brief?.trim()) return;
    if (!ctx.model || !ctx.modelRegistry?.complete) throw new Error("Sélectionner un modèle dans Pi 1.10+.");
    progress = startProgress(ctx, "conception " + name);
    progress.set("plan du protocole par " + ctx.model.id);
    const plan = await generate(ctx, `Conçois une expérience WSP pour ${target}.
Schéma {"criterion":"objectif comportemental précis donné au chercheur sans exemples de test",
"metric":"critère mesurable de réussite et seuil","controls":"contrôles de régression et séparation des corpus",
"practice":12,"test":24,"budget":10}. Respecte les effectifs et passes demandés, sinon ces valeurs.
Utilise des réponses mono-tour vérifiables par one_of, contains, max_words, bullets ou json.
Si impossible, renvoie {"error":"motif"}. Rédige en français.`, brief);
    if (plan?.error) throw new Error(String(plan.error));
    if (!["criterion","metric","controls"].every(k => typeof plan?.[k] === "string" && plan[k].trim()) ||
        !["practice","test","budget"].every(k => Number.isInteger(plan[k]) && plan[k] > 0 && plan[k] <= 500))
      throw new Error("Plan incomplet ou hors limites (1 à 500 par champ numérique).");
    const summary = ["Modèle cible · " + target, plan.criterion, plan.metric, plan.controls,
      plan.practice + " exemples de pratique, " + plan.test + " de test, " + plan.budget + " passes"].join("\n\n");
    progress.stop();
    progress = null;
    if (!await ctx.ui.confirm("Générer les données avec Pi pour " + name + " ?", summary)) return;
    progress = startProgress(ctx, "conception " + name);
    const data = {plan, practice: [], test: []};
    const used = new Set();
    const label = {practice: "exemples de pratique", test: "exemples de test"};
    for (const split of ["practice","test"]) {
      const rows = data[split];
      while (rows.length < plan[split]) {
        const count = Math.min(10, plan[split] - rows.length);
        let accepted = false;
        for (let attempt = 0; attempt < 2 && !accepted; attempt++) {
          progress.set(label[split] + " " + (rows.length + 1) + " à " + (rows.length + count) + " sur " + plan[split] +
            (attempt ? " · second essai" : ""));
          let batch;
          try {
            batch = await generate(ctx, `Génère exactement count cas synthétiques différents pour le lot indiqué.
Varie les formulations et entités. Respecte les proportions demandées, inclue des contrôles.
Pour le test, change aussi les familles de situations. Évite les prompts déjà utilisés.
Schéma {"items":[{"prompt":"consigne autonome et données","lang":"fr","category":"extraction","checks":[{"type":"one_of","values":["réponse"]}]}]}.
Contrôles autorisés : one_of (réponses acceptées) ou contains (tous les fragments) avec values tableau de chaînes,
max_words avec value entier positif, bullets avec count entier positif, json avec keys tableau de clés.
Aucun texte ou champ supplémentaire.`, {target, brief, plan, split, count, offset: rows.length, used:[...used].slice(-60), attempt});
          } catch (error) {
            if (error instanceof SyntaxError) continue; // JSON illisible : nouvel essai
            throw error;
          }
          const items = batch?.items;
          if (!Array.isArray(items) || items.length !== count || !items.every(validItem)) continue;
          const prompts = items.map(x => x.prompt.trim().toLowerCase().replace(/\s+/g," "));
          if (new Set(prompts).size !== count || prompts.some(p => used.has(p))) continue;
          prompts.forEach(p => used.add(p));
          rows.push(...items);
          accepted = true;
        }
        if (!accepted) throw new Error("Lot incomplet, invalide ou dupliqué après deux essais. Aucun profil créé.");
      }
    }
    progress.set("vérification et création de la tâche");
    const result = controller(script, "design", name, data, target);
    const duration = progress.stop();
    progress = null;
    ctx.ui.notify("Tâche " + name + " créée en " + duration + " : " + plan.practice + " exemples de pratique, " +
      plan.test + " de test.\n" + result + "\nRelire le protocole, puis /wsp-prepare.", "info");
  } catch (error) {
    ctx.ui.notify(String(error), "error");
  } finally {
    progress?.stop();
  }
}
