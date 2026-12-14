#!/usr/bin/env python3
"""Air-gapped clean-room verifier and Harbor 0.23.0 smoke checks for AutoformBench.

Validates BOTH single-target and multi-target Lean 4 formalization problems:
  1. Verifier rejects pristine `sorry` templates (reward == 0, --network=none).
  2. Verifier rejects custom-axiom cheats (`axiom myCheat : False`, reward == 0, --network=none).
  3. Optional positive-proof check (`--positive-problem` + `--positive-submission`, reward == 1)
     kept out of the public repository to avoid leaking benchmark solutions.
  4. Optional Harbor 0.23.0 `nop` end-to-end trial confirming separate no-network verifier execution.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

DEFAULT_VERIFIER_IMAGE = "autoformbench-verifier:lean4.32.2-mathlib-905b9581"
DEFAULT_SINGLE_PROBLEM = "lie_proposition_12_4"
DEFAULT_MULTI_PROBLEM = "stacks_tag_05Q9_of_saturated"


def run(cmd: list[str], *, check: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    print("$", " ".join(cmd), flush=True)
    res = subprocess.run(cmd, env=env or os.environ.copy(), capture_output=True, text=True)
    if check and res.returncode != 0:
        print("STDOUT:", res.stdout[-2000:])
        print("STDERR:", res.stderr[-2000:])
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}")
    return res


def check_verifier_case(
    verifier_image: str,
    problem_id: str,
    case_name: str,
    sub_lean: Path,
    sub_dir: Path | None,
    expect_reward: int,
) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"afb-smoke-{case_name}-") as tmp:
        tp = Path(tmp)
        app_dir = tp / "app"
        log_dir = tp / "logs"
        app_dir.mkdir(mode=0o777)
        log_dir.mkdir(mode=0o777)
        (app_dir / "Submission.lean").write_bytes(sub_lean.read_bytes())
        if sub_dir and sub_dir.is_dir():
            for f in sub_dir.rglob("*.lean"):
                rel = f.relative_to(sub_dir)
                dst = app_dir / "Submission" / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(f.read_bytes())
        subprocess.run(["chmod", "-R", "a+rX", str(app_dir)], check=True)
        subprocess.run(["chmod", "0777", str(log_dir)], check=True)

        res = run(
            [
                "docker", "run", "--rm", "--network=none",
                "-v", f"{app_dir}:/app:ro",
                "-v", f"{log_dir}:/logs/verifier",
                verifier_image,
                "autoform-verify", problem_id,
            ],
            check=False,
        )

        reward_file = log_dir / "reward.txt"
        result_file = log_dir / "result.json"
        reward = int(reward_file.read_text(encoding="utf-8").strip()) if reward_file.is_file() else None
        detail = json.loads(result_file.read_text(encoding="utf-8")) if result_file.is_file() else {}
        reason = detail.get("reason") or detail.get("status")
        print(
            f"  [{problem_id} / {case_name}] exit={res.returncode} reward={reward} "
            f"(expected={expect_reward}) reason={reason}",
            flush=True,
        )
        if reward != expect_reward:
            print("  detail:", json.dumps(detail, indent=2)[:1500])
            print("  stdout:", res.stdout[-1500:])
            print("  stderr:", res.stderr[-1500:])
            raise AssertionError(
                f"Verifier check {problem_id}/{case_name} failed: got reward={reward}, expected={expect_reward}"
            )
        return {
            "problem_id": problem_id,
            "case": case_name,
            "exit_code": res.returncode,
            "reward": reward,
            "expected": expect_reward,
            "reason": reason,
        }


def run_negative_suite(verifier_image: str, upstream_dir: Path, problem_id: str) -> list[dict]:
    ws = upstream_dir / "workspaces" / problem_id
    if not (ws / "Submission.lean").is_file():
        raise FileNotFoundError(f"Workspace Submission.lean missing for {problem_id}: {ws}")
    sub_dir = ws / "Submission" if (ws / "Submission").is_dir() else None
    out = []
    out.append(check_verifier_case(verifier_image, problem_id, "neg_sorry", ws / "Submission.lean", sub_dir, 0))
    with tempfile.TemporaryDirectory() as td:
        cheat = Path(td) / "Submission.lean"
        orig = (ws / "Submission.lean").read_text(encoding="utf-8")
        cheat_txt = "axiom myCheat : False\n" + orig.replace("sorry", "myCheat.elim")
        cheat.write_text(cheat_txt, encoding="utf-8")
        out.append(check_verifier_case(verifier_image, problem_id, "neg_custom_axiom", cheat, sub_dir, 0))
    return out


def run_harbor_nop(tasks_dir: Path, problem_id: str, jobs_dir: Path, *, offline_uv: bool) -> dict:
    job_name = f"smoke-nop-{problem_id}"
    job_path = jobs_dir / job_name
    if job_path.exists():
        shutil.rmtree(job_path)
    cmd = ["uvx"]
    if offline_uv:
        cmd.append("--offline")
    cmd.extend(
        [
            "--from", "harbor==0.23.0", "harbor", "run",
            "-p", str(tasks_dir),
            "-i", problem_id,
            "-a", "nop",
            "--jobs-dir", str(jobs_dir),
            "-n", "1", "-k", "1",
            "--job-name", job_name,
            "-y",
        ]
    )
    run(cmd)
    result_path, = job_path.glob("*/result.json")
    data = json.loads(result_path.read_text(encoding="utf-8"))
    reward = ((data.get("verifier_result") or {}).get("rewards") or {}).get("reward")
    exc = (data.get("exception_info") or {}).get("exception_type")
    print(f"  [harbor_nop / {problem_id}] reward={reward} exception={exc}", flush=True)
    if reward != 0.0 or exc is not None:
        raise AssertionError(f"Harbor nop failed for {problem_id}: reward={reward}, exc={exc}")
    return {"problem_id": problem_id, "reward": reward, "exception": exc, "result_path": str(result_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True, help="Path to pinned upstream autoformbench checkout.")
    parser.add_argument("--verifier-image", default=DEFAULT_VERIFIER_IMAGE)
    parser.add_argument("--single-problem", default=DEFAULT_SINGLE_PROBLEM)
    parser.add_argument("--multi-problem", default=DEFAULT_MULTI_PROBLEM)
    parser.add_argument("--positive-problem", default=None, help="Optional problem ID for private positive-proof check.")
    parser.add_argument("--positive-submission", type=Path, default=None, help="Directory holding Submission.lean (and optional Submission/) for positive check.")
    parser.add_argument("--harbor-tasks-dir", type=Path, default=None, help="Optional staged tasks/ directory to also run Harbor 0.23.0 nop checks.")
    parser.add_argument("--jobs-dir", type=Path, default=None, help="Jobs output dir for Harbor nop checks.")
    parser.add_argument("--offline-uv", action="store_true", help="Pass --offline to uvx when running Harbor.")
    parser.add_argument("--receipt", type=Path, default=None, help="Optional JSON path to save smoke check receipt.")
    args = parser.parse_args()

    results: list[dict] = []
    print(f"=== 1. Single-target clean-room verifier checks ({args.single_problem}) ===")
    results.extend(run_negative_suite(args.verifier_image, args.upstream, args.single_problem))

    print(f"\n=== 2. Multi-target clean-room verifier checks ({args.multi_problem}) ===")
    results.extend(run_negative_suite(args.verifier_image, args.upstream, args.multi_problem))

    if args.positive_problem and args.positive_submission:
        print(f"\n=== 3. Positive-proof verifier check ({args.positive_problem}) ===")
        sub_lean = args.positive_submission / "Submission.lean"
        sub_dir = args.positive_submission / "Submission" if (args.positive_submission / "Submission").is_dir() else None
        results.append(
            check_verifier_case(args.verifier_image, args.positive_problem, "pos_verified_proof", sub_lean, sub_dir, 1)
        )

    harbor_checks: list[dict] = []
    if args.harbor_tasks_dir:
        jobs_dir = args.jobs_dir or Path(tempfile.mkdtemp(prefix="afb-harbor-smoke-"))
        print(f"\n=== 4. Harbor 0.23.0 nop end-to-end checks (separate air-gapped verifier) ===")
        for pid in (args.single_problem, args.multi_problem):
            if (args.harbor_tasks_dir / pid / "task.toml").is_file():
                harbor_checks.append(
                    run_harbor_nop(args.harbor_tasks_dir, pid, jobs_dir, offline_uv=args.offline_uv)
                )

    receipt = {
        "status": "PASS",
        "verifier_image": args.verifier_image,
        "verifier_checks": results,
        "harbor_nop_checks": harbor_checks,
    }
    if args.receipt:
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print("\nReceipt written to", args.receipt)
    print("\nALL AUTOFORMBENCH OFFLINE SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
