import test from "node:test";
import assert from "node:assert/strict";
import register from "../index.js";

test("Pi valide le profil et respecte une annulation", async () => {
  const commands = {}, calls = [];
  register({
    registerCommand: (key, c) => commands[key] = c.handler,
    exec: async (exe, args) => { calls.push([exe, ...args.slice(1)]); return {code:0}; },
  });
  const ctx = {hasUI:true, ui:{notify(){}, confirm:async () => false}};
  await commands["wsp-run"]("",ctx);
  await commands["wsp-init"]("../fr",ctx);
  await commands["wsp-init"]("math",ctx);
  assert.deepEqual(calls, [["python3","init","math"]]);
});

test("/wsp-check affiche l'avertissement du diagnostic de départ avant confirmation", async () => {
  const commands = {}, calls = [], questions = [];
  let warning = "Le modèle original réussit déjà 95 % des exemples de pratique";
  register({
    registerCommand: (key, c) => commands[key] = c.handler,
    exec: async (exe, args) => {
      calls.push(args.slice(1));
      return {code:0, stdout: args[1] === "baseline-warn" ? warning + "\n" : ""};
    },
  });
  const ctx = {hasUI:true, ui:{notify(){}, confirm:async (_, q) => { questions.push(q); return false; }}};
  await commands["wsp-check"]("", ctx);
  warning = "";
  await commands["wsp-check"]("", ctx);
  await commands["wsp-baseline"]("", ctx);
  assert.match(questions[0], /déjà 95 %[\s\S]*Codex facturable/);
  assert.doesNotMatch(questions[1], /déjà/);
  assert.equal(questions.length, 2);  // baseline needs no confirmation
  assert.deepEqual(calls, [["baseline-warn"], ["baseline-warn"], ["baseline"]]);
});

import { spawn as spawnChild } from "node:child_process";
async function prepareWith(finished) {
  const child = spawnChild(process.execPath, ["-e", "setTimeout(() => {}, 600)"]);
  const commands = {}, statuses = [], widgets = [], messages = [], levels = [];
  const replies = {prepare: {code:0, stdout:`Started in the background (pid ${child.pid}): download setup smoke`},
                   progress: {code:0, stdout:"smoke\n"}, finished};
  register({
    registerCommand: (key, c) => commands[key] = c.handler,
    exec: async (exe, args) => replies[args[1]] ?? {code:0, stdout:""},
  }, {poll: 50});
  const ctx = {hasUI:true, ui:{confirm:async () => true, notify:(m, level) => { messages.push(m); levels.push(level); },
    setStatus:(_, s) => statuses.push(s), setWidget:(_, w) => widgets.push(w)}};
  await commands["wsp-prepare"]("", ctx);
  await new Promise(resolve => child.once("exit", resolve));
  for (let i = 0; i < 60 && !messages.some(m => /terminé|échec/.test(m)); i++) await new Promise(r => setTimeout(r, 50));
  return {statuses, widgets, messages, levels};
}

test("prepare suit le processus détaché au-dessus de l'éditeur puis affiche le statut", async () => {
  const {statuses, widgets, messages, levels} = await prepareWith({code:0, stdout:"smoke ✅ ok"});
  assert.ok(statuses.some(s => s?.includes("préparation · smoke")), statuses.join("\n"));
  assert.ok(widgets.some(w => w?.[0].includes("préparation · smoke")));
  assert.equal(statuses.at(-1), undefined);
  assert.equal(widgets.at(-1), undefined);
  assert.match(messages.at(-1), /préparation terminé en \d+ s\.\nsmoke ✅ ok/);
  assert.equal(levels.at(-1), "info");
});

test("prepare signale en erreur l'échec de l'étape détachée", async () => {
  const {messages, levels} = await prepareWith({code:1, stdout:"download ✅ ok",
    stderr:"Échec de l'étape en arrière-plan (detached.out) :\n❌ smoke: CUDA out of memory"});
  assert.match(messages.at(-1), /préparation en échec après[\s\S]*CUDA out of memory/);
  assert.equal(levels.at(-1), "error");
});

import { elapsed } from "../progress.js";
test("elapsed affiche secondes puis minutes", () => {
  assert.equal(elapsed(42_000), "42 s");
  assert.equal(elapsed(185_000), "3 min 05 s");
});

import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

test("design valide avant activation, refuse les collisions et accepte une annulation", async t => {
  const home = mkdtempSync(join(tmpdir(), "pi-design-"));
  const previous = process.env.PI_WSP_HOME;
  process.env.PI_WSP_HOME = home;
  t.after(() => {
    if (previous === undefined) delete process.env.PI_WSP_HOME;
    else process.env.PI_WSP_HOME = previous;
    rmSync(home, {recursive:true,force:true});
  });
  const src = join(home,"harness");
  for (const dir of ["configs","harness"]) mkdirSync(join(src,dir), {recursive:true});
  writeFileSync(join(src,"harness/_checks.py"),"def validate_item(row): assert row['checks']");
  writeFileSync(join(src,"configs/deepseek15_fr.toml"),`[paths]
root = ""
backup_dir = ""
runs_folder = ""
[models]
target = "deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B"
export_name = ""
[astra]
criterion = ""
forbidden_paths = []
[harness]
budget_edit = 10
practice = ""
practice_builder = ""
[eval]
tasks_test = ""`);
  const generic = readFileSync(join(src,"configs/deepseek15_fr.toml"),"utf8");
  writeFileSync(join(src,"configs/qwen35_math.toml"),generic
    .replace("deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B","Qwen/Qwen3.5-0.8B")
    .replace("[harness]", "[harness]\nchat_template_kwargs = { enable_thinking = true }")
    .replace("[eval]", "[eval]\nmath_sets = ['math500']"));
  let design;
  register({registerCommand: (key,c) => {if(key === "wsp-design") design = c.handler;}});
  let confirm = false, duplicate = false;
  const messages = [], bad = [];
  const ctx = {hasUI:true,model:{id:"mock"},ui:{
    confirm:async()=>confirm,notify:(msg)=>messages.push(msg)
  }, modelRegistry:{complete:async (_,context)=>{
    const text = context.messages[0].content;
    if (text.includes("offset") && bad.length) return {stopReason:"stop",content:[{type:"text",text:bad.shift()}]};
    const plan = {criterion:"Extraire",metric:"90 %",controls:"Contrôle",practice:1,test:1,budget:25};
    const prompt = duplicate || text.includes('"split":"practice"') ? "A" : "B";
    const item = {prompt,category:"cote",lang:"fr",checks:[{type:"one_of",values:["A"]}]};
    return {stopReason:"stop",content:[{type:"text",text:JSON.stringify(text.includes("offset")?{items:[item]}:plan)}]};
  }}};
  const run = () => design("cotes Extraire les cotes",ctx);
  await run();
  assert.equal(existsSync(join(home,"active")), false);
  confirm = true;
  duplicate = true;
  await run();
  assert.equal(existsSync(join(home,"tasks/cotes")), false);
  duplicate = false;
  await run();
  assert.ok(existsSync(join(home,"tasks/cotes/protocole.md")),messages.join("\n"));
  assert.equal(readFileSync(join(home,"active"),"utf8"),"cotes");
  assert.match(readFileSync(join(home,"tasks/cotes/config.toml"),"utf8"),/budget_edit = 25/);
  assert.match(readFileSync(join(home,"tasks/cotes/config.toml"),"utf8"),/guardrails = \["start"\]/);
  await run();
  assert.match(messages.at(-1),/nouveau nom/);
  await design("dc --model qwen Extraire la cote",ctx);
  const config = readFileSync(join(home,"tasks/dc/config.toml"),"utf8");
  assert.match(config,/Qwen3.5-0.8B/);
  assert.match(config,/enable_thinking = true/);
  assert.doesNotMatch(config,/math500|DeepSeek/);
  assert.match(readFileSync(join(home,"tasks/dc/protocole.md"),"utf8"),/Qwen3.5-0.8B/);
  assert.equal(existsSync(join(home,"default-model")),false);
  // A batch that is not JSON is generated again instead of aborting the design.
  bad.push("pas du json");
  await design("reprise Extraire la cote",ctx);
  assert.ok(existsSync(join(home,"tasks/reprise/protocole.md")),messages.join("\n"));
  // An unsupported check is caught per batch, before the controller is called.
  const invalid = JSON.stringify({items:[{prompt:"Z",category:"cote",lang:"fr",checks:[{type:"regex",values:["A"]}]}]});
  bad.push(invalid, invalid);
  await design("invalide Extraire la cote",ctx);
  assert.equal(existsSync(join(home,"tasks/invalide")),false);
  assert.match(messages.at(-1),/invalide ou dupliqué/);
});

import { validItem } from "../design.js";
test("validItem suit les contrôles acceptés par custom.design_item", () => {
  const item = {prompt:"p",lang:"fr",category:"c",checks:[{type:"one_of",values:["A"]}]};
  assert.ok(validItem(item));
  assert.ok(validItem({...item,checks:[{type:"max_words",value:5},{type:"json",keys:["titre"]}]}));
  for (const checks of [[], [{type:"regex",values:["A"]}], [{type:"one_of",values:[]}],
                        [{type:"bullets",count:0}], [{type:"max_words",value:"5"}], [{type:"constructor"}]])
    assert.equal(validItem({...item,checks}), false, JSON.stringify(checks));
  assert.equal(validItem({...item,lang:" "}), false);
  assert.equal(validItem(null), false);
});

import { install } from "../index.js";
test("setup affiche les étapes et efface le statut en cas d’erreur", async t => {
  const dir = mkdtempSync(join(tmpdir(), "pi-setup-"));
  t.after(() => rmSync(dir, {recursive:true,force:true}));
  const file = join(dir,"setup.py");
  writeFileSync(file, 'print("WSP> Test")\nraise SystemExit("test erreur")');
  const events = [];
  const result = await install({ui:{setStatus:(_, msg)=>events.push(msg)}},file);
  assert.ok(events.some(msg => msg?.includes("Test")));
  assert.equal(events.at(-1),undefined);
  assert.equal(result.code,1);
  assert.match(result.stdout,/test erreur/);
});
