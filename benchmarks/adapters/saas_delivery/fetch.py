# benchmarks.adapters.saas_delivery.fetch — the starting project, pinned.
#
# Every real task starts from one commit of a public project (REVISION). It is
# fetched once into the gitignored cache, as the Polyglot adapter does with its
# dataset, and each workspace is made from the cached Git objects.
#
#   PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery.fetch

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SOURCE_REPOSITORY = "https://github.com/fastapi/full-stack-fastapi-template.git"

_HERE = Path(__file__).resolve().parent
REVISION_FILE = _HERE / "REVISION"
CACHE_ROOT = _HERE.parents[1] / ".cache" / "saas-delivery"

# The operator's Git settings (name, signing, hooks) stay out of a workspace,
# and with a fixed author and date every workspace is the same commit.
_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    **{f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER") for key, value in (
        ("NAME", "Project"), ("EMAIL", "project@example.com"), ("DATE", "2026-01-01T00:00:00Z"))},
}


class FetchError(RuntimeError):
    """Git failed, or the starting project is not the pinned one."""


def pinned_revision() -> str:
    return REVISION_FILE.read_text(encoding="utf-8").strip()


def ensure_cached() -> Path:
    """The bare repository that holds the pinned commit; fetched if missing."""
    revision = pinned_revision()
    cache = CACHE_ROOT / revision
    if not cache.is_dir():
        partial = cache.with_name(f"{revision}.{os.getpid()}.partial")
        partial.mkdir(parents=True)
        run_git("init", "--quiet", "--bare", cwd=partial)
        run_git("fetch", "--quiet", "--depth", "1", SOURCE_REPOSITORY, revision, cwd=partial)
        partial.rename(cache)
    return cache


def make_workspace(target: Path, revision: str) -> None:
    """The starting project in ``target``: one commit, no remote (FR-8)."""
    if revision != pinned_revision():
        raise FetchError(f"the task starts from {revision}, the pinned commit is {pinned_revision()}")
    cache = ensure_cached()
    run_git("init", "--quiet", "--initial-branch", "main", cwd=target)
    # A fetch by commit id checks every object against it, so a damaged cache
    # is noticed here. It copies them: no machine has the cache.
    run_git("fetch", "--quiet", "--depth", "1", str(cache), revision, cwd=target)
    run_git("checkout", "--quiet", "FETCH_HEAD", "--", ".", cwd=target)
    # Links into an environment that is not installed yet lead nowhere, and
    # the runner's copy of the workspace stops at them.
    for link in [path for path in target.rglob("*") if path.is_symlink() and not path.exists()]:
        link.unlink()
    run_git("add", "--all", cwd=target)
    run_git("commit", "--quiet", "--message", "Starting state", cwd=target)
    (target / ".git" / "FETCH_HEAD").unlink()
    (target / ".git" / "shallow").unlink(missing_ok=True)
    run_git("reflog", "expire", "--expire=now", "--all", cwd=target)
    run_git("gc", "--quiet", "--prune=now", cwd=target)


def run_git(*args: str, cwd: Path) -> str:
    """Run git as nobody in particular: without the caller's settings."""
    # Without the GIT_* variables a caller may have: they name another repository.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    try:
        done = subprocess.run(["git", *args], cwd=cwd, env={**env, **_GIT_ENV},
                              capture_output=True, text=True, check=False)
    except OSError as exc:
        raise FetchError(f"git could not be run: {exc}") from exc
    if done.returncode != 0:
        raise FetchError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout.strip()


if __name__ == "__main__":
    try:
        print(ensure_cached())
    except FetchError as error:
        sys.exit(str(error))
