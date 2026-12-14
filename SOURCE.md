# Source Provenance

| Artifact | Source / Pin |
| --- | --- |
| Upstream AutoformBench repository | `https://github.com/facebookresearch/autoformbench` |
| Upstream commit | `af1aa38fd44e019e566bce0b5a168609a886d8e6` |
| Upstream license | `CC BY-NC 4.0` (Meta Platforms, Inc. and affiliates) |
| Upstream paper | `https://github.com/facebookresearch/autoformbench/blob/main/paper.pdf` |
| Total audited problems | `341` (`230` single-target + `111` multi-target declarations) |
| Lean toolchain | `leanprover/lean4:v4.32.2` |
| Mathlib revision | `905b95818eb32af7874a58b427f50c1711a5e96c` |
| Comparator | `789279735fe44c1c05dc54bb9f46ba4d9b8c7611` |
| lean4export | `4e7915201d3f9f04470d9eae002fa695f7cdc589` |
| nanoda | `68d5ca9db226849b41a6fff59d796ff19d0a8840` |
| landrun | `5ed4a3db3a4ad930d577215c6b9abaa19df7f99f` |
| Target Harbor version | `0.23.0` (upstream task schema `1.4`) |
| Shared PenguinHarness adapter | `https://github.com/Prism-Shadow/penguin-harness-benchmark/tree/main/agents` |

## Locked RSI Split: `AutoformBench Q75-54`

Derived deterministically from the 341-task upstream release:
1. Filter single-target declarations (`target_count == 1`, `230 / 341`) and remove the duplicate `boolean_friedgut_junta_0_1` (`229` unique problems).
2. Restrict to GPT-6 Astra-solved problems in quartiles Q1–Q3 (`added_code_loc <= 487`, covering 75% of solved single-target problems).
3. Partition textbooks with **zero textbook overlap** (`11` train textbooks vs `10` test textbooks), then book-stratified round-robin sample with `sha256("autoformbench-q75-54-v1/" + problem_id)` to yield exactly `27` train (`Q1:9, Q2:9, Q3:9`) + `27` test (`Q1:9, Q2:9, Q3:9`).

Locked file SHA-256 digests (`splits/q75-54/`):
- `train.txt`: `1eb794202a475b9651bb318356485cb2d0d7351f6150051f6a6cb76d8cd1a1f6`
- `test.txt`: `eff160a76129eb46e81c92bb29c6cb30a9de389ce97f97bbfc8d1c2a011ce0cc`
- `split_manifest.csv`: `a42dd41a01f705eeb9baaf1e63914a976a00a475ffaff9536aaf9a80b0534291`
