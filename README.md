# AutoformBench Harbor Evaluation Environment for PenguinHarness

Air-gapped Harbor `0.23.0` evaluation environment, deterministic task exporter, offline verification checks, and textbook-disjoint RSI split manifests for Meta's **[AutoformBench](https://github.com/facebookresearch/autoformbench)** (all **341** audited Lean 4 mathematical formalization tasks: `230` single-target + `111` multi-target declarations).

- **Upstream pin**: `facebookresearch/autoformbench` @ `af1aa38fd44e019e566bce0b5a168609a886d8e6` (`CC BY-NC 4.0`)
- **Lean & Mathlib**: `leanprover/lean4:v4.32.2`, Mathlib `905b95818eb32af7874a58b427f50c1711a5e96c`
- **Air-gapped verifier**: Separate clean-room container (`network_mode = "no-network"`) running `Comparator`, `lean4export`, `nanoda`, and `landrun`
- **RFC-0001 packages in `penguin-harness-benchmark`**:
  - `packages/autoformbench` — full **341-task** benchmark (230 single-target + 111 multi-target)
  - `packages/autoformbench-q75-54-train` — **27-task** textbook-disjoint RSI training split (`11` textbooks, `Q1:9 / Q2:9 / Q3:9`)
  - `packages/autoformbench-q75-54-test` — **27-task** held-out RSI test split (`10` disjoint textbooks, `Q1:9 / Q2:9 / Q3:9`)

> **License & Provenance**: This adaptation repository (scripts, Dockerfiles, split manifests, and job templates) is licensed under Apache-2.0. Upstream AutoformBench problem workspaces and verifier sources are © Meta Platforms, Inc. and affiliates under **CC BY-NC 4.0**; they are **not** redistributed here and are fetched directly from Meta's pinned commit during local preparation. See [`LICENSE`](LICENSE), [`NOTICE`](NOTICE), and [`SOURCE.md`](SOURCE.md).

---

## 1. Prerequisites

- Linux x86-64 or arm64 host with **Docker + Docker Compose v2**
- [`uv`](https://docs.astral.sh/uv/) (for `uvx --from harbor==0.23.0 harbor ...`), `git`, and `python3 >= 3.11`
- PenguinHarness configured with your target model and API key (see [`penguin-harness-benchmark/README.md`](https://github.com/Prism-Shadow/penguin-harness-benchmark/blob/main/README.md#running-a-task-for-agents))

Check out the shared PenguinHarness Harbor adapter once per experiment and record its commit:

```bash
git clone --branch main --depth 1 --filter=blob:none --sparse \
  https://github.com/Prism-Shadow/penguin-harness-benchmark.git penguin-benchmark-adapter
git -C penguin-benchmark-adapter sparse-checkout set agents
export ADAPTER_DIR="$(git -C penguin-benchmark-adapter rev-parse --show-toplevel)/agents"
git -C "$ADAPTER_DIR" rev-parse HEAD
```

---

## 2. Prepare Locally (`#prepare-locally`)

### Step 2.1 — Fetch pinned upstream and materialize Harbor tasks

```bash
# Export and stage all 341 tasks (230 single-target + 111 multi-target):
python3 scripts/prepare.py --split all

# Or stage the textbook-disjoint Q75-54 RSI splits (27 train + 27 test):
python3 scripts/prepare.py --split q75-54-train
python3 scripts/prepare.py --split q75-54-test

# Or stage one specific problem ID:
python3 scripts/prepare.py --task lie_proposition_12_4 --output generated/single
```

`scripts/prepare.py` verifies the upstream commit (`af1aa38f`), validates the SHA-256 digests of `splits/q75-54/{train.txt,test.txt,split_manifest.csv}`, runs upstream `harbor/export.py`, and sets outer Harbor timeouts (`agent.timeout_sec = 2700`, `verifier.timeout_sec = 900`) while keeping `environment_mode = "separate"`, `network_mode = "no-network"`, and the built-in `lean-repl` and `loogle` MCP servers intact.

### Step 2.2 — Build the Docker images

```bash
bash scripts/build_images.sh
```

This builds:
- `autoformbench-agent:lean4.32.2-mathlib-905b9581` (Lean `v4.32.2`, Mathlib `905b9581`, Lean REPL & Loogle MCP servers)
- `autoformbench-verifier:lean4.32.2-mathlib-905b9581` (`Comparator`, `lean4export`, `nanoda`, `landrun`, `autoform-verify`)

To avoid downloading Node.js and `@prismshadow/penguin-cli` inside every trial container, build a reusable PenguinHarness install bundle once on the host (recommended for no-network tasks):

```bash
mkdir -p bundles
"$ADAPTER_DIR/make_install_bundle.sh" \
  "bundles/penguin-cli-0.2.18-node-24.18.0-linux-$(uname -m).tar.gz" 0.2.18
```

*(Optionally set `WITH_PENGUIN_IMAGE=1 bash scripts/build_images.sh` to bake Node.js and `@prismshadow/penguin-cli` into `autoformbench-penguin-agent:lean4.32.2-mathlib-905b9581` via [`docker/Dockerfile.penguin-agent`](docker/Dockerfile.penguin-agent).)*

---

## 3. Offline Verification Smoke Check (`#offline-smoke-check`)

Run the clean-room verifier and Harbor `0.23.0` `nop` smoke checks across both a **single-target** task (`lie_proposition_12_4`) and a **multi-target** task (`stacks_tag_05Q9_of_saturated`, `target_count = 2`):

```bash
python3 scripts/prepare.py --task lie_proposition_12_4 --task stacks_tag_05Q9_of_saturated --output generated/smoke
python3 scripts/offline_verify_smoke.py \
  --upstream upstream/autoformbench \
  --harbor-tasks-dir generated/smoke/tasks
```

This verifies under `--network=none` that:
1. Pristine `sorry` templates score `0`;
2. Custom-axiom cheats (`axiom myCheat : False`) score `0`;
3. Harbor `0.23.0` executes the separate no-network verifier cleanly (`reward == 0.0`, `exception == None`).

If you have a private verified solution locally, you may also pass `--positive-problem <id> --positive-submission <dir>` to confirm a valid proof scores `1`.

---

## 4. Run Tasks with PenguinHarness (`#running-with-penguinharness`)

AutoformBench tasks run with `network_mode = "no-network"`. Pass `--allow-agent-host` via `agent_host.py` so the Harbor egress-control sidecar allows only the configured model API host during solving while keeping verification strictly air-gapped:

```bash
export PYTHONPATH="${ADAPTER_DIR:?set ADAPTER_DIR to the shared adapter agents directory}"
MODEL="deepseek/deepseek-flash"   # or any configured provider/model_id
BUNDLE="bundles/penguin-cli-0.2.18-node-24.18.0-linux-$(uname -m).tar.gz"

uvx --from harbor==0.23.0 harbor run \
  -p generated/q75-54-test/tasks \
  -i lie_proposition_12_4 \
  -a penguin_agent:PenguinAgent \
  -m "$MODEL" \
  --ak thinking=max \
  --ak penguin_version=0.2.18 \
  --ak run_timeout=2400 \
  --ak max_turns=40 \
  --ak "install_bundle=${BUNDLE}" \
  --allow-agent-host "$(python3 "$ADAPTER_DIR/agent_host.py" -m "$MODEL")" \
  --agent-setup-timeout-multiplier 2.5 \
  -k 1 -n 1 \
  --job-name autoformbench-lie_proposition_12_4-attempt-1 \
  -o jobs/runs -y
```

For batch runs on the full 341-task set or the `Q75-54` 27+27 RSI splits, see [`jobs/job-full-341.yaml`](jobs/job-full-341.yaml), [`jobs/job-q75-54-train.yaml`](jobs/job-q75-54-train.yaml), and [`jobs/job-q75-54-test.yaml`](jobs/job-q75-54-test.yaml).

---

## 5. Grading and Reporting (`#grading-and-reporting`)

- Harbor mounts the submitted `/app/Submission.lean` (and optional `/app/Submission/` helper modules) read-only into a fresh `autoformbench-verifier:lean4.32.2-mathlib-905b9581` container with `--network=none`.
- `autoform-verify` compiles the submission against the pinned Lean `v4.32.2` / Mathlib `905b9581` workspace, runs `Comparator` + `lean4export` + `nanoda` inside `landrun` to verify definitional/statement fidelity and kernel-level proof soundness for **every graded target declaration** (all `target_count` declarations must pass with zero `sorry` and no unauthorized axioms).
- **Case score** = `100 * verifier_result.rewards.reward` (`100` for a verified proof of all targets; `0` otherwise).
- Record infrastructure exceptions (`exception_info != null`), missing rewards, or zero-request runs separately rather than silently dropping them or counting them as `0`.
