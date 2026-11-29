#!/usr/bin/env python3
"""Package committed source and provenance without local state or secrets."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tomllib


ROOT = Path(__file__).resolve().parents[1]
CORE_VERSION = r"(?:0|[1-9][0-9]*)"
PRERELEASE_ID = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
TAG_PATTERN = (
    rf"v{CORE_VERSION}\.{CORE_VERSION}\.{CORE_VERSION}"
    rf"(?:-{PRERELEASE_ID}(?:\.{PRERELEASE_ID})*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def resolve_release(version: str, default_branch: str, expected_sha: str | None = None,
                    expected_tag_object: str | None = None) -> dict[str, str]:
    """Resolve an exact tag and prove it is on the fetched default history.

    Callers must fetch origin's heads/tags first. A branch with the same short
    name never substitutes for a missing tag. Annotated tags are peeled to a
    commit, while their ref object is separately frozen for publication.
    """
    if not re.fullmatch(TAG_PATTERN, version):
        raise ValueError("version must be a release tag such as v0.1.0")
    if not isinstance(default_branch, str) or not default_branch:
        raise ValueError("an explicit default branch is required")
    git("check-ref-format", "refs/heads/" + default_branch)
    tag_ref = "refs/tags/" + version
    tag_object = git("rev-parse", "--verify", tag_ref).decode().strip()
    commit = git("rev-parse", "--verify", tag_ref + "^{commit}").decode().strip()
    branch_ref = "refs/remotes/origin/" + default_branch
    branch_commit = git("rev-parse", "--verify", branch_ref + "^{commit}").decode().strip()
    if expected_sha is not None and commit != expected_sha:
        raise ValueError("tag commit changed after resolution")
    if expected_tag_object is not None and tag_object != expected_tag_object:
        raise ValueError("tag reference object changed after resolution")
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", commit, branch_commit],
                              cwd=ROOT, capture_output=True)
    if ancestor.returncode != 0:
        raise ValueError("tag commit must be reachable from origin's default branch")
    project = tomllib.loads(git("show", commit + ":pyproject.toml").decode("utf-8"))
    if project["project"]["version"] != version[1:]:
        raise ValueError("release tag must match tagged pyproject.toml version")
    return {
        "tag": version,
        "tag_ref": tag_ref,
        "tag_object": tag_object,
        "git_commit": commit,
        "default_branch": default_branch,
        "default_branch_commit": branch_commit,
    }


def package(version: str, output_dir: Path, *, default_branch: str = "main",
            expected_sha: str | None = None, expected_tag_object: str | None = None) -> dict[str, str]:
    if git("status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("tracked working tree must be clean before packaging")
    resolved = resolve_release(version, default_branch, expected_sha, expected_tag_object)
    commit = resolved["git_commit"]
    if git("rev-parse", "HEAD").decode().strip() != commit:
        raise ValueError("release tag must point to the checked-out commit")
    output_dir.mkdir(parents=True, exist_ok=True)
    name = f"agent-company-{version}.tar.gz"
    archive = git("archive", "--format=tar", f"--prefix=agent-company-{version}/", commit)
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode="wb", filename="", mtime=0) as writer:
        writer.write(archive)
    blob = compressed.getvalue()
    (output_dir / name).write_bytes(blob)
    manifest = {
        "schema_version": 1,
        "version": version,
        "git_commit": commit,
        "artifact": name,
        "sha256": hashlib.sha256(blob).hexdigest(),
        "size_bytes": len(blob),
        "artifact_type": "source_archive",
        "external_model_connections": "not_included",
        "tag_ref": resolved["tag_ref"],
        "tag_object": resolved["tag_object"],
        "default_branch": resolved["default_branch"],
        "default_branch_commit": resolved["default_branch_commit"],
    }
    manifest_path = output_dir / "release-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    files = [name, manifest_path.name]
    sums = [hashlib.sha256((output_dir / x).read_bytes()).hexdigest() + "  " + x for x in files]
    (output_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    return {"archive": str(output_dir / name), "manifest": str(manifest_path), "checksums": str(output_dir / "SHA256SUMS")}


def main(argv: list[str] | None = None) -> int:
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", default="dist")
    parser.add_argument("--repo", type=Path, default=ROOT, help="source checkout to resolve/package")
    parser.add_argument("--default-branch", default="main", help="fetched origin default branch")
    parser.add_argument("--expected-sha", help="frozen commit from the trusted resolve step")
    parser.add_argument("--expected-tag-object", help="frozen tag ref object from the resolve step")
    parser.add_argument("--resolve-only", action="store_true")
    parser.add_argument("--github-output", type=Path, help="Actions output file for resolved provenance")
    args = parser.parse_args(argv)
    ROOT = args.repo.resolve()
    try:
        resolved = resolve_release(args.version, args.default_branch, args.expected_sha, args.expected_tag_object)
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as stream:
                for key, value in resolved.items():
                    stream.write(f"{key}={value}\n")
        result = resolved if args.resolve_only else package(
            args.version, Path(args.output), default_branch=args.default_branch,
            expected_sha=args.expected_sha, expected_tag_object=args.expected_tag_object,
        )
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"package: {exc}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
