#!/usr/bin/env python3
"""Prepare deterministic Harbor 0.23.0 AutoformBench tasks from pinned upstream sources.

Fetches `facebookresearch/autoformbench` at the pinned commit (or reuses an existing
local checkout), verifies the commit SHA and Q75-54 split digests, runs upstream
`harbor/export.py --all --check`, and stages Harbor tasks for:
  - all           (all 341 audited problems: 230 single-target + 111 multi-target)
  - q75-54        (54 problems: 27 train + 27 test, 0 textbook overlap)
  - q75-54-train  (27 train problems, 11 textbooks)
  - q75-54-test   (27 test problems, 10 disjoint textbooks)
  - --task <id>   (one or more explicit problem IDs)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

UPSTREAM_URL = "https://github.com/facebookresearch/autoformbench.git"
UPSTREAM_COMMIT = "af1aa38fd44e019e566bce0b5a168609a886d8e6"
DEFAULT_AGENT_IMAGE = "autoformbench-agent:lean4.32.2-mathlib-905b9581"

SPLIT_SHA256 = {
    "train.txt": "1eb794202a475b9651bb318356485cb2d0d7351f6150051f6a6cb76d8cd1a1f6",
    "test.txt": "eff160a76129eb46e81c92bb29c6cb30a9de389ce97f97bbfc8d1c2a011ce0cc",
    "split_manifest.csv": "a42dd41a01f705eeb9baaf1e63914a976a00a475ffaff9536aaf9a80b0534291",
}

REPO_ROOT = Path(__file__).resolve().parent.parent
SPLITS_DIR = REPO_ROOT / "splits" / "q75-54"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_split_integrity() -> None:
    for name, expected in SPLIT_SHA256.items():
        p = SPLITS_DIR / name
        if not p.is_file():
            raise FileNotFoundError(f"Missing split file: {p}")
        actual = sha256_file(p)
        if actual != expected:
            raise ValueError(f"SHA-256 mismatch for {p}: got {actual}, expected {expected}")


def ensure_upstream(upstream_dir: Path, *, offline: bool = False) -> Path:
    if (upstream_dir / "MANIFEST.csv").is_file() and (upstream_dir / "harbor" / "export.py").is_file():
        if (upstream_dir / ".git").exists():
            head = subprocess.check_output(
                ["git", "-C", str(upstream_dir), "rev-parse", "HEAD"], text=True
            ).strip()
            if head != UPSTREAM_COMMIT:
                raise RuntimeError(
                    f"Upstream checkout at {upstream_dir} is at {head}, expected {UPSTREAM_COMMIT}"
                )
        return upstream_dir

    if offline:
        raise FileNotFoundError(
            f"Offline mode requested, but upstream AutoformBench checkout not found at {upstream_dir}"
        )

    upstream_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(upstream_dir)], check=True)
    subprocess.run(
        ["git", "-C", str(upstream_dir), "fetch", "--depth", "1", UPSTREAM_URL, UPSTREAM_COMMIT],
        check=True,
    )
    subprocess.run(["git", "-C", str(upstream_dir), "checkout", "-q", "FETCH_HEAD"], check=True)
    return upstream_dir


def load_all_problem_ids(upstream_dir: Path) -> list[str]:
    with (upstream_dir / "MANIFEST.csv").open(encoding="utf-8", newline="") as f:
        return [row["problem_id"].strip() for row in csv.DictReader(f) if row.get("problem_id")]


def resolve_ids(upstream_dir: Path, split: str, explicit_tasks: list[str] | None) -> list[str]:
    all_ids = load_all_problem_ids(upstream_dir)
    all_set = set(all_ids)
    if explicit_tasks:
        missing = [t for t in explicit_tasks if t not in all_set]
        if missing:
            raise ValueError(f"Unknown AutoformBench problem ID(s): {missing}")
        return explicit_tasks

    if split == "all":
        return all_ids
    verify_split_integrity()
    ids: list[str] = []
    if split in ("q75-54", "q75-54-train"):
        ids.extend(
            line.strip()
            for line in (SPLITS_DIR / "train.txt").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    if split in ("q75-54", "q75-54-test"):
        ids.extend(
            line.strip()
            for line in (SPLITS_DIR / "test.txt").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    missing = [t for t in ids if t not in all_set]
    if missing:
        raise ValueError(f"Split references missing problem ID(s): {missing}")
    return ids


def export_upstream_tasks(upstream_dir: Path, problem_ids: list[str], export_all: bool) -> Path:
    canonical_dir = upstream_dir / "harbor" / "tasks"
    if export_all:
        if not canonical_dir.is_dir() or len(list(canonical_dir.iterdir())) < 341:
            subprocess.run(
                [sys.executable, "harbor/export.py", "--all"], cwd=upstream_dir, check=True
            )
        subprocess.run(
            [sys.executable, "harbor/export.py", "--check"], cwd=upstream_dir, check=True
        )
    else:
        missing = [pid for pid in problem_ids if not (canonical_dir / pid / "task.toml").is_file()]
        if missing:
            cmd = [sys.executable, "harbor/export.py"]
            for pid in missing:
                cmd.extend(["--problem", pid])
            subprocess.run(cmd, cwd=upstream_dir, check=True)
    return canonical_dir


def stage_tasks(
    canonical_dir: Path,
    output_dir: Path,
    problem_ids: list[str],
    *,
    agent_image: str,
    agent_timeout_sec: float,
    verifier_timeout_sec: float,
) -> Path:
    tasks_dir = output_dir / "tasks"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    for pid in problem_ids:
        src = canonical_dir / pid
        if not src.is_dir():
            raise FileNotFoundError(f"Exported task directory not found: {src}")
        dst = tasks_dir / pid
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)

        if agent_image != DEFAULT_AGENT_IMAGE:
            df = dst / "environment" / "Dockerfile"
            df_txt = df.read_text(encoding="utf-8")
            df_txt = re.sub(
                r"^ARG AGENT_IMAGE=.*$", f"ARG AGENT_IMAGE={agent_image}", df_txt, flags=re.M
            )
            df.write_text(df_txt, encoding="utf-8")

        # Tune Harbor timeouts while preserving separate no-network verifier and MCP servers.
        toml_p = dst / "task.toml"
        t_txt = toml_p.read_text(encoding="utf-8")
        t_txt = re.sub(
            r"(\[verifier\][\s\S]*?timeout_sec\s*=\s*)[0-9.]+",
            rf"\g<1>{verifier_timeout_sec:.1f}",
            t_txt,
            count=1,
        )
        t_txt = re.sub(
            r"(\[agent\][\s\S]*?timeout_sec\s*=\s*)[0-9.]+",
            rf"\g<1>{agent_timeout_sec:.1f}",
            t_txt,
            count=1,
        )
        toml_p.write_text(t_txt, encoding="utf-8")

    return tasks_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--upstream",
        type=Path,
        default=REPO_ROOT / "upstream" / "autoformbench",
        help="Path to pinned facebookresearch/autoformbench checkout.",
    )
    parser.add_argument(
        "--split",
        choices=("all", "q75-54", "q75-54-train", "q75-54-test"),
        default="all",
        help="Which split to materialize (default: all 341 tasks).",
    )
    parser.add_argument(
        "--task",
        action="append",
        help="Stage specific problem_id(s) instead of a whole split (repeatable).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output root directory (default: generated/<split>).",
    )
    parser.add_argument(
        "--agent-image",
        default=DEFAULT_AGENT_IMAGE,
        help="Base agent Docker image tag written into each task's environment/Dockerfile.",
    )
    parser.add_argument(
        "--agent-timeout-sec",
        type=float,
        default=2700.0,
        help="Outer Harbor [agent].timeout_sec (default: 2700s = 40m solve + 5m cleanup reserve).",
    )
    parser.add_argument(
        "--verifier-timeout-sec",
        type=float,
        default=900.0,
        help="Harbor [verifier].timeout_sec (default: 900s).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Fail instead of fetching from GitHub if --upstream is not already present.",
    )
    args = parser.parse_args()

    upstream_dir = ensure_upstream(args.upstream.resolve(), offline=args.offline)
    ids = resolve_ids(upstream_dir, args.split, args.task)
    canonical_dir = export_upstream_tasks(
        upstream_dir, ids, export_all=(args.split == "all" and not args.task)
    )
    out_dir = (args.output or (REPO_ROOT / "generated" / args.split)).resolve()
    tasks_dir = stage_tasks(
        canonical_dir,
        out_dir,
        ids,
        agent_image=args.agent_image,
        agent_timeout_sec=args.agent_timeout_sec,
        verifier_timeout_sec=args.verifier_timeout_sec,
    )
    print(f"Prepared {len(ids)} AutoformBench Harbor task(s) in {tasks_dir}")


if __name__ == "__main__":
    main()
