# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: Lufox Digital GmbH

"""Tests for skills/retro/scripts/materialize-pr.sh.

Each case runs the real script against a throwaway local remote. Commit
signing goes through a stub ``gpg.program`` and ``gh`` is a stub on PATH that
records its working directory and arguments, so nothing leaves the temp dir.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import fake_uv
from git_env import clean_git_env

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "skills" / "retro" / "scripts" / "materialize-pr.sh"
# The provenance line `finish` requires (patch-workflow.md, PR body template).
PROVENANCE = (
    "Opened by a [lufox-digital/retro-skill]"
    "(https://github.com/lufox-digital/retro-skill) `/retro` run\n"
)
BODY = "## Summary\n\nx\n\n## Came from\n\n" + PROVENANCE
MAIN_ONLY = "+refs/heads/main:refs/remotes/origin/main"

FAKE_GPG = """\
#!/bin/sh
cat >/dev/null
echo '[GNUPG:] SIG_CREATED ' >&2
printf -- '-----BEGIN PGP SIGNATURE-----\\n\\nfake\\n-----END PGP SIGNATURE-----\\n'
"""

# `gh api user` and `gh api user/orgs` answer with the identity the test sets
# (FAKE_GH_LOGIN, FAKE_GH_ORGS); FAKE_GH_FAIL=1 makes them fail. They log
# nothing, so GH_LOG still holds the `gh pr create` call.
FAKE_GH = """\
#!/bin/sh
if [ "$1" = api ]; then
    [ -z "$FAKE_GH_FAIL" ] || exit 1
    shift
    if [ "$1" = --hostname ]; then
        [ "$2" = github.com ] || exit 1
        shift 2
    fi
    case "$1" in
        user) printf '{"login": "%s"}\\n' "${FAKE_GH_LOGIN:-tester}" ;;
        user/orgs) printf '%s\\n' "${FAKE_GH_ORGS:-[]}" ;;
        *) exit 1 ;;
    esac
    exit 0
fi
{ echo "cwd=$(pwd)"; for a in "$@"; do echo "arg=$a"; done; } > "$GH_LOG"
echo "https://github.com/example/demo/pull/1"
"""

# No GitLab host is reachable from a test.
FAKE_GLAB = """\
#!/bin/sh
exit 1
"""

# glab with its own token for git.example, where the runner is acme.
FAKE_GLAB_ACME = """\
#!/bin/sh
case "$*" in
    "config get token --host git.example") echo tok ;;
    "config get token") ;;
    "api user") echo '{"username": "acme"}' ;;
    "api groups?min_access_level=30 --paginate") echo '[]' ;;
    *) exit 1 ;;
esac
"""


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=clean_git_env(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


class MaterializePrTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name, body in (
            ("fake-gpg", FAKE_GPG),
            ("gh", FAKE_GH),
            ("glab", FAKE_GLAB),
        ):
            path = self.bin / name
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)
        self.gh_log = self.tmp / "gh.log"
        home = self.tmp / "home"
        home.mkdir()
        (home / ".gitconfig").write_text(
            textwrap.dedent(
                f"""\
                [user]
                    name = T
                    email = t@example.com
                [gpg]
                    program = {self.bin / "fake-gpg"}
                [init]
                    defaultBranch = main
                """
            ),
            encoding="utf-8",
        )
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "GH_LOG": str(self.gh_log),
        }
        self.env.pop("MATERIALIZE_PR_ADR_PLAN", None)
        # Remote with one commit on main.
        self.remote = self.tmp / "remote.git"
        subprocess.run(
            ["git", "init", "-q", "--bare", str(self.remote)], check=True, env=self.env
        )
        seed = self.tmp / "seed"
        subprocess.run(
            ["git", "clone", "-q", str(self.remote), str(seed)],
            check=True,
            env=self.env,
            capture_output=True,
        )
        (seed / "README.md").write_text("seed\n", encoding="utf-8")
        for argv in (
            ["add", "README.md"],
            ["commit", "-q", "--no-gpg-sign", "-m", "seed"],
            ["push", "-q", "origin", "main"],
        ):
            subprocess.run(["git", "-C", str(seed), *argv], check=True, env=self.env)

    def _bare_project(
        self, name: str = "project", *, origin_head: bool = False
    ) -> Path:
        """Bare layout; refs/remotes/origin/HEAD only when ``origin_head``."""
        project = self.tmp / name
        project.mkdir()
        bare = project / ".bare"
        subprocess.run(
            ["git", "clone", "-q", "--bare", str(self.remote), str(bare)],
            check=True,
            env=self.env,
        )
        for argv in (
            ["config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*"],
            ["config", "remote.origin.followRemoteHEAD", "never"],
        ):
            subprocess.run(["git", "-C", str(bare), *argv], check=True, env=self.env)
        if origin_head:
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(bare),
                    "symbolic-ref",
                    "refs/remotes/origin/HEAD",
                    "refs/remotes/origin/main",
                ],
                check=True,
                env=self.env,
            )
        return project

    def _run(self, *args: str, cwd: Path | None = None):
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
            env=self.env,
            cwd=cwd or self.tmp,
        )

    def test_start_without_origin_head_falls_back_to_main(self):
        project = self._bare_project()
        result = self._run("start", str(project), "feat/x")
        self.assertEqual(result.returncode, 0, result.stderr)
        worktree = Path(result.stdout.strip())
        self.assertTrue((worktree / "README.md").is_file())

    def test_start_puts_the_worktree_inside_the_bare_project(self):
        """Two projects using the same branch name must not collide."""
        first = self._bare_project("one", origin_head=True)
        second = self._bare_project("two", origin_head=True)
        paths = []
        for project in (first, second):
            result = self._run("start", str(project), "feat/x")
            self.assertEqual(result.returncode, 0, result.stderr)
            paths.append(Path(result.stdout.strip()))
        self.assertEqual(paths, [first / "feat-x", second / "feat-x"])

    def test_finish_opens_the_pr_for_the_worktree_branch(self):
        """gh runs from the caller's cwd, so the branch must be named."""
        project = self._bare_project(origin_head=True)
        started = self._run("start", str(project), "feat/x")
        self.assertEqual(started.returncode, 0, started.stderr)
        worktree = Path(started.stdout.strip())
        self.assertTrue(worktree.is_absolute(), worktree)
        (worktree / "a.txt").write_text("a\n", encoding="utf-8")
        (self.tmp / "body.md").write_text(BODY, encoding="utf-8")
        # Relative to the caller's cwd; gh runs in the worktree, so the script
        # must hand it an absolute path.
        result = self._run("finish", str(worktree), "feat: a", "body.md", "a.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.gh_log.read_text(encoding="utf-8").splitlines()
        # gh reads the base (gh-merge-base) from the checkout it runs in.
        self.assertIn(f"cwd={worktree}", log)
        args = [line[4:] for line in log if line.startswith("arg=")]
        body_arg = args[args.index("--body-file") + 1]
        self.assertEqual(Path(body_arg).read_text(encoding="utf-8"), BODY)
        self.assertIn("--head", args)
        self.assertEqual(args[args.index("--head") + 1], "feat/x")
        # Releasing it to reviewers is the user's step, not the script's.
        self.assertIn("--draft", args)
        self.assertEqual(
            git("-C", str(self.remote), "log", "-1", "--format=%s", "feat/x"), "feat: a"
        )

    def test_a_git_dir_of_the_caller_does_not_redirect_the_commit(self):
        other = self.tmp / "other"
        subprocess.run(["git", "init", "-q", str(other)], check=True, env=self.env)
        project = self._bare_project(origin_head=True)
        self.env["GIT_DIR"] = str(other / ".git")
        started = self._run("start", str(project), "feat/g")
        self.assertEqual(started.returncode, 0, started.stderr)
        worktree = Path(started.stdout.strip())
        (worktree / "a.txt").write_text("a\n", encoding="utf-8")
        (self.tmp / "body.md").write_text(BODY, encoding="utf-8")
        result = self._run("finish", str(worktree), "feat: a", "body.md", "a.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            git("-C", str(self.remote), "log", "-1", "--format=%s", "feat/g"), "feat: a"
        )
        self.assertEqual(git("-C", str(other), "for-each-ref"), "")

    def test_finish_commits_only_the_named_files(self):
        """A file staged in the worktree beforehand must not ride along."""
        project = self._bare_project(origin_head=True)
        started = self._run("start", str(project), "feat/y")
        self.assertEqual(started.returncode, 0, started.stderr)
        worktree = Path(started.stdout.strip())
        (worktree / "a.txt").write_text("a\n", encoding="utf-8")
        (worktree / "unrelated.txt").write_text("secret\n", encoding="utf-8")
        git("-C", str(worktree), "add", "unrelated.txt")
        (self.tmp / "body.md").write_text(BODY, encoding="utf-8")
        result = self._run("finish", str(worktree), "feat: a", "body.md", "a.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        files = git(
            "-C", str(self.remote), "show", "--name-only", "--format=", "feat/y"
        ).split()
        self.assertEqual(files, ["a.txt"])

    def _adr_worktree(self):
        self.env.update(fake_uv.install(self.bin))
        started = self._run("start", str(self._bare_project()), "feat/adr")
        self.assertEqual(started.returncode, 0, started.stderr)
        wt = Path(started.stdout.strip())
        (self.tmp / "body.md").write_text(BODY, encoding="utf-8")
        (wt / "AGENTS.md").write_text("ADRs: yes — `docs/`\n", encoding="utf-8")
        (wt / "docs").mkdir()
        (wt / "docs/AGENTS.md").touch()
        (wt / "src").mkdir()
        (wt / "src/x.py").touch()
        (wt / "docs/ADR-1.md").write_text(
            "# ADR 1\n\nStatus: Proposed\n\nTouches: `src/x.py`\n", encoding="utf-8"
        )
        plan = self.tmp / "private plan.json"
        record = {"path": "docs/ADR-1.md", "title": "ADR 1", "files": ["src/x.py"]}
        plan.write_text(
            json.dumps({"records": [record], "controls": ["README.md"]}),
            encoding="utf-8",
        )
        self.env["MATERIALIZE_PR_ADR_PLAN"] = str(plan)
        return wt

    def test_finish_checks_committed_anchors_before_opening_the_pr(self):
        wt = self._adr_worktree()
        self.env["TMPDIR"] = "."
        hook = self.tmp / "project/.bare/hooks/pre-commit"
        hook.write_text('#!/bin/sh\ntest -z "${MATERIALIZE_PR_ADR_PLAN+set}"\n')
        hook.chmod(0o755)
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ADR anchor verification passed", result.stderr)
        self.assertEqual(
            git("-C", str(wt), "rev-parse", "--abbrev-ref", "@{upstream}"),
            "origin/feat/adr",
        )
        self.assertTrue(
            result.stdout.endswith("https://github.com/example/demo/pull/1\n")
        )
        self.assertNotIn("private plan", self.gh_log.read_text())
        self.assertEqual(fake_uv.unsafe(self.bin), [])
        args = fake_uv.calls(self.bin)[-1][1]
        self.assertFalse(Path(args[args.index("--verify-anchors") + 1]).parent.exists())

    def _assert_narrow_tracking(self, wt):
        for key, value in (
            ("remote.origin.fetch", MAIN_ONLY),
            ("branch.feat/adr.remote", "origin"),
            ("branch.feat/adr.merge", "refs/heads/feat/adr"),
        ):
            self.assertEqual(git("-C", str(wt), "config", "--get-all", key), value)

    def test_verified_push_opens_a_draft_with_a_single_branch_fetch(self):
        wt = self._adr_worktree()
        git("-C", str(wt), "config", "remote.origin.fetch", MAIN_ONLY)
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            git("-C", str(self.remote), "rev-parse", "refs/heads/feat/adr"),
            git("-C", str(wt), "rev-parse", "HEAD"),
        )
        self._assert_narrow_tracking(wt)
        self.assertIn("arg=--draft", self.gh_log.read_text())

    def test_push_cannot_send_a_child_created_after_the_last_branch_check(self):
        wt = self._adr_worktree()
        # Advance HEAD immediately before the real Git process resolves its refspec.
        self.env["REAL_GIT"] = str(shutil.which("git"))
        wrapper = self.bin / "git"
        wrapper.write_text(
            '#!/bin/sh\nset -e\nif [ "$3" = push ]; then\n'
            '  "$REAL_GIT" -C "$2" commit --no-gpg-sign --allow-empty -m unverified\n'
            'fi\nexec "$REAL_GIT" "$@"\n'
        )
        wrapper.chmod(0o755)
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertIn("ADR anchor verification passed", result.stderr)
        self.assertEqual(
            git("-C", str(self.remote), "rev-parse", "refs/heads/feat/adr"),
            git("-C", str(wt), "rev-parse", "HEAD^"),
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertFalse(self.gh_log.exists())

    def test_remote_branch_change_after_push_blocks_draft(self):
        wt = self._adr_worktree()
        hook = self.remote / "hooks/post-receive"
        hook.write_text(
            "#!/bin/sh\ngit update-ref refs/heads/feat/adr refs/heads/main\n"
        )
        hook.chmod(0o755)
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("remote branch changed", result.stderr)
        self.assertFalse(self.gh_log.exists())

    def test_documented_recovery_rechecks_retained_commit_after_plan_fix(self):
        wt = self._adr_worktree()
        git("-C", str(wt), "config", "remote.origin.fetch", MAIN_ONLY)
        plan = Path(self.env["MATERIALIZE_PR_ADR_PLAN"])
        valid = plan.read_bytes()
        plan.write_bytes(b"{")
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        revision = git("-C", str(wt), "rev-parse", "HEAD")
        self.assertIn(revision, result.stderr)
        guide = SCRIPT.parent.parent / "references/patch-workflow.md"
        heading = "### Recover after correcting only the plan"
        section = guide.read_text(encoding="utf-8").split(heading)[1]
        recovery = section.split("```bash\n")[1].split("```")[0]
        self.env.pop("MATERIALIZE_PR_ADR_PLAN")
        self.env.update(
            PY=sys.executable,
            CLAUDE_SKILL_DIR=str(SCRIPT.parent.parent),
            repo=str(wt),
            sha=revision,
            plan=str(plan),
            branch="feat/adr",
            title="adr",
            slug="example/demo",
            body=str(self.tmp / "body.md"),
        )

        def retry():
            with tempfile.TemporaryDirectory() as tmp:
                return subprocess.run(
                    ["bash", "-c", recovery],
                    cwd=wt,
                    env={**self.env, "tmp": tmp},
                    capture_output=True,
                    text=True,
                    check=False,
                )

        self.assertNotEqual(retry().returncode, 0)
        self.assertFalse(self.gh_log.exists())
        self.assertEqual(
            git("-C", str(self.remote), "branch", "--list", "feat/adr"), ""
        )
        plan.write_bytes(valid)
        recovered = retry()
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self._assert_narrow_tracking(wt)
        self.assertEqual(
            git("-C", str(self.remote), "rev-parse", "refs/heads/feat/adr"), revision
        )
        self.assertIn("arg=--draft", self.gh_log.read_text())

    def test_untracked_anchor_and_staged_policy_do_not_allow_a_push(self):
        wt = self._adr_worktree()
        git("-C", str(wt), "add", "docs/AGENTS.md")
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs/ADR-1.md"
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("src/x.py", result.stderr)
        self.assertIn("commit left local", result.stderr)
        self.assertEqual(
            git("-C", str(wt), "diff", "--cached", "--name-only"), "docs/AGENTS.md"
        )
        self.assertEqual(
            git("-C", str(self.remote), "branch", "--list", "feat/adr"), ""
        )
        self.assertFalse(self.gh_log.exists())

    def test_untracked_smudge_rule_cannot_repair_a_bad_committed_anchor(self):
        wt = self._adr_worktree()
        git("-C", str(wt), "config", "filter.example.smudge", "sed s/bad.py/x.py/g")
        (wt / ".gitattributes").write_text("docs/ADR-1.md filter=example\n")
        record = wt / "docs/ADR-1.md"
        record.write_text(record.read_text().replace("src/x.py", "src/bad.py"))
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertIn("src/bad.py", git("-C", str(wt), "show", "HEAD:docs/ADR-1.md"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("commit left local", result.stderr)
        self.assertEqual(
            git("-C", str(self.remote), "branch", "--list", "feat/adr"), ""
        )
        self.assertFalse(self.gh_log.exists())

    def test_snapshot_preserves_binary_paths_and_links_and_refuses_reuse(self):
        wt = self._adr_worktree()
        name = "src/tab\tline\nbreak"
        data = bytes(range(256)) * 4097
        (wt / name).write_bytes(data)
        (wt / "link").symlink_to(name)
        git("-C", str(wt), "add", "src", "link")
        subprocess.run(
            ["git", "commit", "-q", "--no-gpg-sign", "-m", "snapshot fixture"],
            cwd=wt,
            env=self.env,
            check=True,
        )
        private = self.tmp / "private snapshot"
        private.mkdir(mode=0o700)
        tree = private / "tree"
        command = [
            "uv",
            "run",
            str(SCRIPT.with_name("snapshot-commit.py")),
            str(wt),
            git("-C", str(wt), "rev-parse", "HEAD"),
        ]
        env = {**self.env, "GIT_DIR": str(self.remote)}
        subprocess.run(command, cwd=private, env=env, check=True)
        self.assertEqual((tree / "link").readlink(), Path(name))
        self.assertEqual((tree / name).read_bytes(), data)
        (tree / name).write_text("keep")
        again = subprocess.run(
            command, cwd=private, env=env, capture_output=True, check=False
        )
        self.assertNotEqual(again.returncode, 0)
        self.assertEqual((tree / name).read_text(), "keep")

    def test_snapshot_requires_absolute_repo_full_id_and_fixed_output(self):
        helper = str(SCRIPT.with_name("snapshot-commit.py"))
        revision = git("-C", str(self.remote), "rev-parse", "HEAD")
        for args in (
            ["remote.git", revision],
            [str(self.remote), "HEAD"],
            [str(self.remote), revision, "elsewhere"],
        ):
            with self.subTest(args=args):
                result = subprocess.run(
                    ["uv", "run", helper, *args],
                    cwd=self.tmp,
                    env=self.env,
                    capture_output=True,
                    check=False,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.tmp / "tree").exists())
                self.assertFalse((self.tmp / "elsewhere").exists())

    def test_export_ignore_does_not_hide_a_committed_record(self):
        wt = self._adr_worktree()
        (wt / "docs/.gitattributes").write_text("ADR-1.md export-ignore\n")
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ADR anchor verification passed", result.stderr)

    def test_commit_hook_can_invalidate_an_otherwise_valid_record(self):
        wt = self._adr_worktree()
        hook = self.tmp / "project/.bare/hooks/pre-commit"
        hook.write_text(
            "#!/bin/sh\nprintf '# ADR 1\\n\\nStatus: Proposed\\n' > docs/ADR-1.md\n"
            "git add docs/ADR-1.md\n",
            encoding="utf-8",
        )
        hook.chmod(0o755)
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("missing E1 hit", result.stderr)
        self.assertEqual(
            git("-C", str(self.remote), "branch", "--list", "feat/adr"), ""
        )
        self.assertFalse(self.gh_log.exists())

    def test_plan_inside_the_worktree_is_refused_before_staging(self):
        wt = self._adr_worktree()
        self.env["MATERIALIZE_PR_ADR_PLAN"] = str(wt / "README.md")
        result = self._run("finish", str(wt), "adr", "body.md", "AGENTS.md")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("outside the worktree", result.stderr)
        self.assertEqual(git("-C", str(wt), "diff", "--cached", "--name-only"), "")
        self.assertFalse(self.gh_log.exists())

    def test_temporary_plan_cannot_be_staged_with_the_named_directory(self):
        wt = self._adr_worktree()
        self.env["TMPDIR"] = str(wt / "docs")
        result = self._run(
            "finish", str(wt), "adr", "body.md", "AGENTS.md", "docs", "src/x.py"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("TMPDIR outside the worktree", result.stderr)
        self.assertEqual(list((wt / "docs").glob("retro-adr.*")), [])
        self.assertEqual(git("-C", str(wt), "diff", "--cached", "--name-only"), "")
        self.assertFalse(self.gh_log.exists())

    def test_finish_accepts_a_body_with_crlf_line_ends(self):
        """A body written on Windows: its blank line reads as `\\r` to awk."""
        project = self._bare_project(origin_head=True)
        started = self._run("start", str(project), "feat/z")
        self.assertEqual(started.returncode, 0, started.stderr)
        worktree = Path(started.stdout.strip())
        (worktree / "a.txt").write_text("a\n", encoding="utf-8")
        (self.tmp / "body.md").write_bytes(BODY.replace("\n", "\r\n").encode())
        result = self._run("finish", str(worktree), "feat: a", "body.md", "a.txt")
        self.assertEqual(result.returncode, 0, result.stderr)

    def _finish_with_hooks(
        self,
        branch: str,
        hook: str,
        origin_url: str = "",
        project_name: str = "project",
        hooks: str = "1",
    ):
        """Run `finish` in a worktree that has a .pre-commit-config.yaml, with
        `hook` as the body of a stub `pre-commit` on PATH."""
        stub = self.bin / "pre-commit"
        stub.write_text(
            '#!/bin/sh\necho "$*" >> "$PC_LOG"\nn=$(wc -l < "$PC_LOG")\n' + hook,
            encoding="utf-8",
        )
        stub.chmod(0o755)
        self.env["PC_LOG"] = str(self.tmp / "pc.log")
        (self.tmp / "pc.log").unlink(missing_ok=True)
        # Set, never inherited: the test remote is a local path, so "1" opts
        # in and "" leaves the decision to the origin URL.
        self.env["MATERIALIZE_PR_HOOKS"] = hooks
        project = self._bare_project(project_name, origin_head=True)
        started = self._run("start", str(project), branch)
        self.assertEqual(started.returncode, 0, started.stderr)
        worktree = Path(started.stdout.strip())
        if origin_url:
            # The fetch URL names the organisation; pushes still go to the
            # local remote.
            git("-C", str(worktree), "remote", "set-url", "origin", origin_url)
            git(
                "-C",
                str(worktree),
                "remote",
                "set-url",
                "--push",
                "origin",
                str(self.remote),
            )
        (worktree / ".pre-commit-config.yaml").write_text(
            "repos: []\n", encoding="utf-8"
        )
        (worktree / "a.txt").write_text("a\n", encoding="utf-8")
        (self.tmp / "body.md").write_text(BODY, encoding="utf-8")
        result = self._run("finish", str(worktree), "feat: a", "body.md", "a.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = [
            line[4:]
            for line in self.gh_log.read_text(encoding="utf-8").splitlines()
            if line.startswith("arg=")
        ]
        body = Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")
        pc_log = self.tmp / "pc.log"
        calls = (
            pc_log.read_text(encoding="utf-8").splitlines() if pc_log.exists() else []
        )
        self.last_stderr = result.stderr
        return worktree, body, calls

    def test_hooks_of_an_owned_origin_run_without_the_opt_in(self):
        self.env["FAKE_GH_ORGS"] = '[{"login": "lufox-digital"}]'
        urls = (
            "https://github.com/lufox-digital/demo.git",
            "https://github.com/lufox-digital/demo/",
            "git@github.com:lufox-digital/demo.git",
            "ssh://git@github.com/lufox-digital/demo.git",
        )
        for k, url in enumerate(urls):
            with self.subTest(url=url):
                _, _, calls = self._finish_with_hooks(
                    f"feat/hn{k}", "exit 0\n", url, f"project{k}", hooks=""
                )
                self.assertEqual(calls, ["run --files a.txt"])

    def test_hooks_of_a_foreign_origin_do_not_run_without_the_opt_in(self):
        """pre-commit runs the code the target's config names."""
        urls = (
            "",  # the local test remote
            "https://evil.example/netresearch/demo.git",
            "git@github-work:netresearch/demo.git",
            "https://github.com/someone/netresearch.git",
            "https://github.com/netresearch/demo/extra",
            "https://github.com/netresearch/demo.git",  # the old organisation name now belongs to someone else
        )
        for k, url in enumerate(urls):
            with self.subTest(url=url):
                _, body, calls = self._finish_with_hooks(
                    f"feat/h0{k}", "exit 1\n", url, f"foreign{k}", hooks=""
                )
                self.assertEqual(calls, [])
                self.assertEqual(body, BODY)
                # The skip is visible, never silent.
                self.assertIn("pre-commit hooks not run", self.last_stderr)

    def test_ownership_follows_the_runner_not_a_fixed_organisation(self):
        """The trusted owner is whoever the runner's gh identity belongs to."""
        self.env["FAKE_GH_ORGS"] = '[{"login": "acme"}]'
        _, _, calls = self._finish_with_hooks(
            "feat/ho1", "exit 0\n", "https://github.com/acme/demo.git", "own1", hooks=""
        )
        self.assertEqual(calls, ["run --files a.txt"])
        self.env["FAKE_GH_LOGIN"] = "solo"
        _, _, calls = self._finish_with_hooks(
            "feat/ho2", "exit 0\n", "git@github.com:solo/demo.git", "own2", hooks=""
        )
        self.assertEqual(calls, ["run --files a.txt"])
        # lufox-digital is trusted only when the runner belongs to it.
        _, body, calls = self._finish_with_hooks(
            "feat/ho3",
            "exit 1\n",
            "https://github.com/lufox-digital/demo.git",
            "own3",
            hooks="",
        )
        self.assertEqual(calls, [])
        self.assertEqual(body, BODY)

    def test_an_unknown_identity_does_not_run_the_hooks(self):
        """A failed identity lookup is unknown, and unknown is untrusted."""
        cases = (
            ({"FAKE_GH_FAIL": "1"}, "https://github.com/acme/demo.git"),
            # The glab stub fails: the GitLab lookup is unknown.
            ({}, "https://git.example/acme/demo.git"),
            # An SSH host other than github.com may be an alias: untrusted.
            ({}, "git@git.example:acme/demo.git"),
        )
        self.env["FAKE_GH_ORGS"] = '[{"login": "acme"}]'
        for k, (extra, url) in enumerate(cases):
            with self.subTest(url=url, env=extra):
                self.env.update(extra)
                try:
                    _, body, calls = self._finish_with_hooks(
                        f"feat/hu{k}x", "exit 1\n", url, f"unknown{k}", hooks=""
                    )
                finally:
                    for key in extra:
                        self.env.pop(key, None)
                self.assertEqual(calls, [])
                self.assertEqual(body, BODY)
                self.assertIn("pre-commit hooks not run", self.last_stderr)

    def test_an_owned_gitlab_origin_runs_the_hooks_only_over_https(self):
        """ADR-016 decision 4: owned over https; an SSH alias needs the opt-in."""
        glab = self.bin / "glab"
        glab.write_text(FAKE_GLAB_ACME, encoding="utf-8")
        glab.chmod(0o755)
        _, _, calls = self._finish_with_hooks(
            "feat/hg1", "exit 0\n", "https://git.example/acme/demo.git", "gl1", hooks=""
        )
        self.assertEqual(calls, ["run --files a.txt"])
        _, body, calls = self._finish_with_hooks(
            "feat/hg2", "exit 1\n", "git@git.example:acme/demo.git", "gl2", hooks=""
        )
        self.assertEqual(calls, [])
        self.assertEqual(body, BODY)
        self.assertIn("pre-commit hooks not run", self.last_stderr)

    def test_a_credential_in_the_hook_output_is_masked_in_the_body(self):
        token = "ghp_" + "A1b2C3d4E5" * 4
        hook = f'echo "remote: https://x:{token}@github.com/o/r"\nexit 1\n'
        _, body, _ = self._finish_with_hooks("feat/hm", hook)
        self.assertIn("## Pre-commit hooks", body)
        self.assertNotIn(token, body)
        self.assertIn("[REDACTED]", body)

    def test_uv_never_runs_an_interpreter_it_was_not_given(self):
        """start, the eval check and the masking of hook output: a .venv of
        the caller, or the one VIRTUAL_ENV names, must not pick the
        interpreter (skill-repo-skill#518, CWE-427)."""
        self.env.update(fake_uv.install(self.bin))
        token = "ghp_" + "A1b2C3d4E5" * 4
        hook = f'echo "remote: https://x:{token}@github.com/o/r"\nexit 1\n'
        _, body, _ = self._finish_with_hooks("feat/hu", hook)
        self.assertEqual(fake_uv.unsafe(self.bin), [])
        logged = [args for _, args in fake_uv.calls(self.bin)]
        # One lookup in start, one in finish; the only uv run is the eval check.
        self.assertEqual(sum(a[:2] == ["python", "find"] for a in logged), 2)
        runs = [Path(a[3]).name for a in logged if a[:1] == ["run"]]
        self.assertEqual(runs, ["check-eval-samples.py"])
        self.assertNotIn(token, body)
        self.assertIn("[REDACTED]", body)

    def test_the_interpreter_uv_found_runs_the_python_steps(self):
        """The resolved path, not a python3 from PATH, runs the path lookup
        in start and the masking in finish, each isolated with -I, which
        ignores PYTHONUTF8."""
        self.env.update(fake_uv.install(self.bin, interpreter=True))
        token = "ghp_" + "A1b2C3d4E5" * 4
        hook = f'echo "remote: https://x:{token}@github.com/o/r"\nexit 1\n'
        _, body, _ = self._finish_with_hooks("feat/hi", hook)
        self.assertEqual(fake_uv.unsafe(self.bin), [])
        ran = fake_uv.interpreter_calls(self.bin)
        abspath = [a for a in ran if "os.path.abspath" in " ".join(a)]
        masking = [a for a in ran if a and a[-1].endswith("/mask-secrets.py")]
        flags = ["-I", "-X", "utf8", "-c"]
        self.assertEqual([a[:4] for a in abspath], [flags])
        self.assertEqual([a[:4] for a in masking], [flags])
        self.assertNotIn(token, body)
        self.assertIn("[REDACTED]", body)

    def test_a_module_in_the_working_directory_is_not_imported(self):
        """python -c puts the working directory first on sys.path, so a re.py
        there would replace the module mask-secrets.py imports without -I,
        and the hook output would be withheld instead of masked."""
        (self.tmp / "re.py").write_text(
            'raise SystemExit("shadowed re imported")\n', encoding="utf-8"
        )
        token = "ghp_" + "A1b2C3d4E5" * 4
        hook = f'echo "remote: https://x:{token}@github.com/o/r"\nexit 1\n'
        _, body, _ = self._finish_with_hooks("feat/hr", hook)
        self.assertNotIn(token, body)
        self.assertIn("[REDACTED]", body)
        self.assertNotIn("withheld", body)
        self.assertNotIn("shadowed", body)
        self.assertNotIn("shadowed", self.last_stderr)

    def test_finish_runs_the_hooks_on_the_named_files(self):
        _, body, calls = self._finish_with_hooks("feat/h1", "exit 0\n")
        self.assertEqual(calls, ["run --files a.txt"])
        self.assertEqual(body, BODY)

    def test_finish_commits_what_the_fixer_hooks_changed(self):
        # First run: a fixer rewrites the file and fails; second run passes.
        hook = '[ "$n" -eq 1 ] && { echo fixed > a.txt; exit 1; }\nexit 0\n'
        _, body, calls = self._finish_with_hooks("feat/h2", hook)
        self.assertEqual(len(calls), 2)
        self.assertEqual(git("-C", str(self.remote), "show", "feat/h2:a.txt"), "fixed")
        self.assertEqual(body, BODY)

    def test_a_failing_hook_goes_into_the_body_and_the_pr_still_opens(self):
        hook = 'echo "SIM114 Combine if branches"\nexit 1\n'
        _, body, calls = self._finish_with_hooks("feat/h3", hook)
        self.assertEqual(len(calls), 2)
        self.assertTrue(body.startswith(BODY), body)
        self.assertIn("\n## Pre-commit hooks\n", body)
        self.assertIn("SIM114 Combine if branches", body)
        self.assertEqual(
            git("-C", str(self.remote), "log", "-1", "--format=%s", "feat/h3"),
            "feat: a",
        )

    def test_exit_statuses_match_the_header(self):
        """The header's Exit line: 2 for refusals, 1 for a missing argument,
        git's own status for a failing git command - never 0."""
        (self.tmp / "bare.md").write_text("body without the line\n", encoding="utf-8")
        # Naming the repo in passing (an issue link) is not the provenance line.
        (self.tmp / "mention.md").write_text(
            "see https://github.com/lufox-digital/retro-skill/issues/92\n",
            encoding="utf-8",
        )
        # The line itself, but quoted in another section: `## Came from` opens
        # with something else.
        (self.tmp / "elsewhere.md").write_text(
            "## Summary\n\n" + PROVENANCE + "\n## Came from\n\nFinding: B3\n",
            encoding="utf-8",
        )
        # The organisation's former name: the provenance names only the
        # current owner, so a line naming the old one is refused.
        (self.tmp / "old-org.md").write_text(
            BODY.replace("lufox-digital/retro-skill", "netresearch/retro-skill"),
            encoding="utf-8",
        )
        cases = [
            (("bogus",), 2, "usage"),
            (("finish", str(self.tmp), "t", "body.md"), 2, "never -A"),
            (("finish", str(self.tmp), "t", "missing.md", "a.txt"), 2, "body file"),
            (("finish", str(self.tmp), "t", "bare.md", "a.txt"), 2, "provenance"),
            (("finish", str(self.tmp), "t", "mention.md", "a.txt"), 2, "provenance"),
            (("finish", str(self.tmp), "t", "elsewhere.md", "a.txt"), 2, "provenance"),
            (("finish", str(self.tmp), "t", "old-org.md", "a.txt"), 2, "provenance"),
            (("start",), 1, "repo-dir"),
            (("start", str(self.tmp / "no-such-repo"), "feat/x"), 128, "fatal"),
        ]
        for args, status, message in cases:
            with self.subTest(args=args):
                result = self._run(*args)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn(message, result.stderr)
        self.assertFalse(self.gh_log.exists(), "gh must not run on a refusal")


if __name__ == "__main__":
    unittest.main()
