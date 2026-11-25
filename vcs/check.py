"""Check real Git working trees via the public engine CLI."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

engine, git = sys.argv[1:]
with tempfile.TemporaryDirectory(dir=".") as temp:
    folder = Path(temp).resolve()
    root = folder / "design workspace"
    root.mkdir()
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Design fixture", GIT_AUTHOR_EMAIL="design@example.invalid",
               GIT_COMMITTER_NAME="Design fixture", GIT_COMMITTER_EMAIL="design@example.invalid")

    def vcs(action, *args, repo=root, expected=0, **overrides):
        result = subprocess.run([engine, "vcs", action, repo, *args], env={**env, **overrides},
                                text=True, capture_output=True, timeout=15)
        if result.returncode != expected:
            raise RuntimeError(f"{action}: {result.returncode}, {result.stdout}, {result.stderr}")
        return result.stdout

    vcs("init")
    vcs("init", expected=65)
    part = root / "支架 [A].step"
    part.write_text("revision one\n")
    vcs("stage", part.name)
    assert "revision one" in vcs("diff", "--staged")
    vcs("unstage", part.name)
    assert vcs("diff", "--staged") == ""
    assert part.read_text() == "revision one\n"
    vcs("stage", part.name)
    vcs("commit", "Initial CAD model")
    assert "Initial CAD model" in vcs("history")
    assert "## main" in vcs("status", GIT_DIR="/missing/other/.git", GIT_WORK_TREE="/missing/other")
    vcs("branch", "design")
    vcs("switch", "design")
    part.write_text("revision two\n")
    assert "+revision two" in vcs("diff")
    vcs("stage", part.name)
    vcs("commit", "Update CAD model")
    assert "* design" in vcs("branches")
    vcs("switch", "main")
    assert part.read_text() == "revision one\n"
    sub = root / "nested"
    sub.mkdir()
    vcs("status", repo=sub, expected=65)
    vcs("stage", "../outside", expected=65)
    linked = folder / "design worktree"
    subprocess.run([git, "-C", root, "worktree", "add", linked, "design"], env=env,
                   capture_output=True, check=True, timeout=15)
    assert "Update CAD model" in vcs("history", repo=linked)
    assert (linked / part.name).read_text() == "revision two\n"
    (linked / part.name).write_text("design worktree only\n")
    vcs("stage", part.name, repo=linked, GIT_INDEX_FILE=str(root / ".git" / "index"))
    assert "design worktree only" in vcs("diff", "--staged", repo=linked)
    assert vcs("diff", "--staged") == ""
