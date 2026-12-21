# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

pi-wsp is an extension for the [Pi](https://github.com/earendil-works/pi) coding agent that drives [WSP-Harness](https://github.com/jpacifico/wsp-harness) (Weight-Space Programming experiments: editing LLM weights directly, without gradient training) on a Linux NVIDIA GPU machine. Codex CLI acts as the researcher inside the harness's sandbox. All user-facing text (command descriptions, notifications, error messages, README, skill) is in **French**; keep it that way.

## Commands

```bash
npm test                                   # node --test tests/*.test.js && python3 -m unittest discover -s tests
node --test tests/pi.test.js               # JS tests only
node --test --test-name-pattern="design" tests/pi.test.js   # single JS test
python3 -m unittest discover -s tests      # Python tests only
python3 -m unittest tests.test_wsp.Controller.test_custom   # single Python test (run from repo root)
python3 wsp.py --help                      # list controller actions
```

No build, lint, or dependencies. Tests need Node 24+ and Python 3.11+ (`tomllib`) but no GPU: the harness is faked by writing a stub `harness/pipeline.py`, `configs/*.toml` and `harness/_checks.py` into a temp `PI_WSP_HOME`, and the Pi API is mocked. The Python tests create a `venv/bin/python` symlink, so they assume a POSIX environment.

## Architecture

Two layers, communicating only through subprocess calls to `python3 wsp.py <action> [profile] [--model M]` (stdin carries JSON for `design`):

- **`index.js`**: Pi extension entry (declared in `package.json` under `pi.extensions`). Registers `/wsp` plus one `/wsp-<action>` command per key of the `actions` map. It validates arguments (task names match `^[a-z][a-z0-9-]{0,47}$`), asks for UI confirmation before any action that costs GPU time or Codex quota (everything except `model`, `new`, `validate`, `init`, `status`, `log`, `doctor`), then runs `wsp.py` through `pi.exec`. `setup` instead uses `install()`, which streams output and turns lines prefixed `WSP> ` into the Pi status bar. That prefix is the progress protocol between `wsp.py setup()` and the UI.
- **`progress.js`**: status-bar phase plus timer (`startProgress`), shared by setup, design and `follow()`. `prepare`/`probe`/`run` detach the harness. `index.js` reads the `(pid N)` that `pipeline.py` prints, polls `wsp.py progress` (step name from `<paths.root>/pipeline/lock.json`) until the pid exits, then calls `wsp.py finished`: the harness status, and exit 1 with the end of the latest `pipeline/logs/detached_*.out` if it holds ❌, ⏹ or a traceback. Progress shows in a widget above the editor (`setWidget`) because Pi's `setStatus` is a dim, truncated footer line.
- `pipeline.py` run without `--config` reads the harness's tracked `config.toml` (Colab, `root = "/content"`) and fails. `wsp.py` therefore writes `PI_WSP_HOME/pipeline` (`write_launcher`, on every call), a shell launcher that adds `--config` for the active profile (`wsp.py config-path`). Point users to `~/.pi-wsp/pipeline log --follow`, never to bare `python pipeline.py`. The harness tree must stay unmodified (`setup` checks `git diff`).
- **`design.js`**: `/wsp-design`. Uses the model connected in Pi (`ctx.modelRegistry.complete`) to produce a JSON plan (criterion, metric, controls, practice/test/budget counts, each 1–500), asks for confirmation, then generates practice/test items in batches of at most 10 with prompt deduplication and one retry. It calls `wsp.py design-check` first and `wsp.py design` (JSON on stdin) at the end.
- **`wsp.py`**: controller. `PI_WSP_HOME` (default `~/.pi-wsp`) holds `harness/` (upstream checkout pinned to `REV`), `venv/`, the built-in profiles `fr.toml`/`math.toml`, `tasks/<name>/` for custom tasks, an `active` file with the current profile, `default-model`, and state stamps. `STEPS` maps Pi actions to `pipeline.py` arguments, which run with the venv's Python and `cwd=harness/`.
- **`custom.py`**: custom tasks. `task_template` derives a TOML from upstream `deepseek15_fr.toml` (with the `[models]`/`[harness]` sections swapped in from `qwen35_math.toml` for Qwen). `create` rewrites specific keys by regex; each key must match exactly once, or it fails loudly when upstream configs change. `validate` uses upstream `harness/_checks.validate_item` and returns a digest over the config and both JSON files. `save_design` writes into a temp dir and renames it atomically into `tasks/<name>`.

### Invariants enforced by the controller (don't weaken them)

- Codex CLI is a user prerequisite (installed and logged in); pi-wsp never installs it. `setup` runs `codex_check` before the harness's `install.sh`: that script installs Codex only when `codex` is missing, with `apt-get`/`npm -g` (root) and silenced output, so with Codex present it only runs `pip` in the venv. A version other than `CODEX` (0.173.0) or a missing login only warns.
- `archive` runs the harness step of that name: a failed or finished `edit` session blocks a new one until it is archived. `finished` points to `/wsp-archive` when `edit` failed or the harness output asks for it, and adds Codex's own last error from the session's raw log (`session_error`: the harness itself only logs "Codex stopped with code N").
- Harness pinned to commit `REV`. `setup` refuses any other HEAD or a dirty tree. Changing the pin also means updating the README links.
- `pipeline()` refuses configs where `astra.sandbox != "workspace-write"` or `paths.backup_hf_repo` is set.
- Gating by SHA-256 digest: `run` requires a `<profile>.checked` stamp that matches the current config digest (written by a successful `check`, cleared by `check`/`prepare`/`restore`). For custom tasks, `tasks/<name>/.prepared` freezes the task after `prepare`, and any later change to the config or JSON is rejected; to change a task, create one under a new name.
- `check` and `run` also require `steps.smoke.status == "ok"` in the harness's `<paths.root>/pipeline/state.json` (`smoke_ok`). `prepare` runs in the background, so `.prepared` only means it was started. Python tests simulate smoke with `Controller.smoke()`.
- Baseline: `custom.create` adds the harness guardrail `start` (`with_start_guardrail`), so smoke also has the original model answer the practice set into `<paths.root>/wsp/start/answers.jsonl` (`strict` = passed). `wsp.py baseline` summarises it for `/wsp-baseline`; `baseline-warn` prints a warning at `BASELINE_HIGH` (90 %), which `index.js` puts into the `/wsp-check` confirmation.
- Generated items are validated twice with the same rules: per batch in `design.js` (`validItem`, so a bad batch is retried) and again in `custom.design_item`. Change both together.
- `test.json` is listed in the researcher's `forbidden_paths` and must never be exposed to the researcher.
- `init` never overwrites an existing `fr.toml`/`math.toml`. It only rewrites `/content/` paths under `PI_WSP_HOME/runs` when it first creates the file.
- `os.umask(0o077)`. Only `ValueError`/`OSError`/`KeyError`/`CalledProcessError` become clean exits (`sys.exit(str(err))`), so raise one of these with a French message for user-facing errors.

Supported targets are the `MODELS` aliases in `custom.py` (`deepseek`, `qwen`). The `fr`→DeepSeek and `math`→Qwen built-in profiles come from `PROFILES` in `wsp.py`. `probe` works only with the `fr` profile.

`skills/wsp/SKILL.md` is a Pi skill (declared under `pi.skills`) telling the agent how to monitor and report experiments. It calls `python3 ../../wsp.py`, so keep that relative path valid.
