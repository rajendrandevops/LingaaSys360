"""Explicit local builds only. Never pushes, logs in, starts Docker or deploys."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def source_hash():
    roots = [
        ROOT / "apps/api/app",
        ROOT / "apps/api/migrations/versions",
        ROOT / "apps/web/src",
        ROOT / "apps/web/public",
        HERE,
    ]
    selected = {
        ROOT / "package.json",
        ROOT / "package-lock.json",
        ROOT / ".dockerignore",
        ROOT / "apps/api/alembic.ini",
        ROOT / "apps/web/package.json",
        ROOT / "apps/web/index.html",
        ROOT / "apps/web/vite.config.ts",
    }
    selected.update((ROOT / "apps/web").glob("tsconfig*.json"))
    for root in roots:
        selected.update(
            p
            for p in root.rglob("*")
            if p.is_file()
            and not any(
                part in {"secrets", "backups", "__pycache__", "tests"}
                for part in p.parts
            )
            and not p.name.startswith(".env")
            and p.suffix not in {".pyc", ".zip", ".key", ".pem", ".pfx", ".log"}
        )
    digest = hashlib.sha256()
    for path in sorted(selected):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--registry", required=True, help="Registry/repository prefix; no credentials"
    )
    parser.add_argument("--version", required=True)
    parser.add_argument(
        "--output", type=Path, required=True, help="New external manifest file"
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9./:-]+", args.registry) or not re.fullmatch(
        r"\d+\.\d+\.\d+(?:-[a-z0-9][a-z0-9.-]*)?", args.version
    ):
        raise ValueError("Explicit registry and release version are required")
    output = args.output.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        raise ValueError("Use a new manifest path outside the repository")
    engine_info = subprocess.run(
        ["docker", "info", "--format", "{{.OSType}}"],
        check=True,
        timeout=15,
        capture_output=True,
    )
    if engine_info.stdout.strip() != b"linux":
        raise RuntimeError("A running Linux Docker engine is required")
    pins = dict(
        line.split("=", 1)
        for line in (HERE / "base-images.env").read_text().splitlines()
        if line and not line.startswith("#")
    )
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    fingerprint = source_hash()
    for component in ("backend", "frontend", "proxy"):
        image_name = "api" if component == "backend" else component
        tag = f"{args.registry.rstrip('/')}/{image_name}:{args.version}"
        existing = subprocess.run(
            ["docker", "image", "inspect", tag, "--format", "{{.Id}}"],
            capture_output=True,
            check=False,
        )
        if existing.returncode == 0:
            raise RuntimeError(
                "An image tag already exists; choose a new release version"
            )
    images = []
    for component in ("backend", "frontend", "proxy"):
        image_name = "api" if component == "backend" else component
        tag = f"{args.registry.rstrip('/')}/{image_name}:{args.version}"
        command = [
            "docker",
            "buildx",
            "build",
            "--load",
            "--platform",
            "linux/amd64",
            "--file",
            str(HERE / component / "Dockerfile"),
            "--tag",
            tag,
            "--build-arg",
            f"APP_VERSION={args.version}",
            "--build-arg",
            f"SOURCE_REVISION={revision}",
            "--build-arg",
            f"SOURCE_SHA256={fingerprint}",
        ]
        for key in ("PYTHON_BASE", "NODE_BASE", "NGINX_BASE"):
            command.extend(["--build-arg", f"{key}={pins[key]}"])
        subprocess.run(command + [str(ROOT)], check=True, cwd=ROOT)
        identifier = subprocess.check_output(
            ["docker", "image", "inspect", tag, "--format", "{{.Id}}"], text=True
        ).strip()
        images.append(
            {"tag": tag, "local_image_id": identifier, "registry_manifest_digest": None}
        )
    if source_hash() != fingerprint:
        raise RuntimeError("Build inputs changed; do not publish these images")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(
            {
                "version": args.version,
                "git_head": revision,
                "working_tree_dirty": bool(
                    subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)
                ),
                "source_sha256": fingerprint,
                "images": images,
                "status": "built locally, NOT pushed/deployed; local image IDs are NOT registry digests",
            },
            stream,
            indent=2,
        )
    print(f"Local build manifest: {output}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.SubprocessError:
        print(
            "Local build refused/failed; verify the Linux Docker engine and build output. "
            "No engine startup, push or deployment was attempted.",
            file=sys.stderr,
        )
        raise SystemExit(2) from None
    except (ValueError, RuntimeError) as exc:
        print(f"Local build refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
