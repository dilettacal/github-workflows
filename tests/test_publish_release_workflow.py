"""Run publish-release.yml's own step scripts in throwaway repositories."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/publish-release.yml").read_text()
CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n- Add a thing.\n\n## [1.1.0] - 2026-10-01\n\n- Old.\n"
# Stub gh: no open PR, and record every call.
GH = '#!/bin/sh\necho "$*" >> "$GH_LOG"\n'


def step(name: str) -> tuple[str, str]:
    """Return (if, run) of the named step; enough YAML for this file's block scalars."""
    block = re.search(rf"^( +)- name: {re.escape(name)}\n(.*?)(?=^\1- |\Z)", WORKFLOW, re.M | re.S)
    assert block, name
    condition = re.search(r"^ +if: (.*)$", block.group(2), re.M)
    run = re.search(r"^( +)run: \|\n(.*)", block.group(2), re.M | re.S)
    lines = run.group(2).splitlines() if run else []
    indent = min(len(line) - len(line.lstrip()) for line in lines if line.strip()) if lines else 0
    return (condition.group(1) if condition else ""), "\n".join(line[indent:] for line in lines)


class PublishReleaseWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.remote = self.tmp / "remote.git"
        self.repo = self.tmp / "repo"
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(GH)
        (bin_dir / "gh").chmod(0o755)
        self.gh_log = self.tmp / "gh.log"
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", GH_LOG=str(self.gh_log), GH_TOKEN="x",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.git("remote", "add", "origin", str(self.remote))
        (self.repo / ".shared-workflows").symlink_to(ROOT)
        (self.repo / ".git/info/exclude").write_text(".shared-workflows\n")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files: dict[str, str], message: str) -> None:
        for name, text in files.items():
            (self.repo / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def run_step(self, name: str, **env: str) -> tuple[subprocess.CompletedProcess, dict[str, str]]:
        output = self.tmp / f"output-{name}"
        output.write_text("")
        result = subprocess.run(["bash", "-c", step(name)[1]], cwd=self.repo, capture_output=True, text=True,
                                env=dict(self.env, GITHUB_OUTPUT=str(output), DEFAULT_BRANCH="main", **env))
        return result, dict(line.split("=", 1) for line in output.read_text().splitlines() if "=" in line)

    def state(self, version: str, prepare_only: bool):
        return self.run_step("Record starting commit and reject existing publication",
                             RELEASE_VERSION=version, PREPARE_ONLY=str(prepare_only).lower())

    def prepare(self, version: str):
        self.git("push", "-q", "origin", "HEAD:main")
        _, state = self.state(version, True)
        subprocess.run(["python3", ".shared-workflows/scripts/release.py", "rollover", "--version", version,
                        "--date", "2026-12-03"], cwd=self.repo, check=True)
        return self.run_step("Update project version and commit release",
                             RELEASE_VERSION=version, STARTING_COMMIT=state["commit"])

    def merged_release(self, version: str) -> None:
        self.commit({"CHANGELOG.md": CHANGELOG.replace("## [Unreleased]\n", f"## [Unreleased]\n\n## [{version}] - 2026-12-03\n"),
                     "VERSION": f"{version}\n"}, f"chore(release): {version} (#7)")

    def test_prepare_only_refuses_merged_untagged_release(self):
        self.merged_release("1.2.0")
        result, output = self.state("1.2.0", True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("never publishes", result.stdout)
        self.assertNotIn("resuming", output)

    def test_prepare_only_refuses_tagged_release(self):
        self.merged_release("1.2.0")
        self.git("tag", "v1.2.0")
        self.commit({"x.txt": "later"}, "feat: later")
        result, output = self.state("1.2.0", True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("already tagged", result.stdout)

    def test_prepare_only_allows_next_version_after_release_commit(self):
        self.merged_release("1.2.0")
        result, output = self.state("1.3.0", True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("resuming", output)

    def test_legacy_callers_still_resume_a_prepared_release(self):
        self.merged_release("1.2.0")
        result, output = self.state("1.2.0", False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(output.get("resuming"), "true")

    def test_publication_step_never_runs_in_prepare_only_mode(self):
        condition, _ = step("Create GitHub Release from changelog notes")
        self.assertEqual(condition, "${{ steps.state.outputs.resuming && !inputs.prepare-only }}")

    def test_version_file_release_commits_only_changelog_and_version(self):
        self.commit({"CHANGELOG.md": CHANGELOG, "VERSION": "1.1.0\n", "notes.txt": "x"}, "feat: base")
        (self.repo / "notes.txt").write_text("unrelated edit")
        result, _ = self.prepare("1.2.0")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD").split(), ["CHANGELOG.md", "VERSION"])
        self.assertEqual(self.git("show", "-s", "--format=%s", "HEAD"), "chore(release): 1.2.0")
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/release/v1.2.0").split()[0], self.git("rev-parse", "HEAD"))
        self.assertIn("pr create --base main --head release/v1.2.0", self.gh_log.read_text())

    @unittest.skipUnless(shutil.which("uv"), "uv not installed")
    def test_uv_project_release_updates_lockfile(self):
        pyproject = '[project]\nname = "demo"\nversion = "1.1.0"\nrequires-python = ">=3.9"\ndependencies = []\n'
        self.commit({"CHANGELOG.md": CHANGELOG, "pyproject.toml": pyproject}, "feat: base")
        subprocess.run(["uv", "lock", "-q"], cwd=self.repo, check=True)
        self.commit({}, "chore: lock")
        result, _ = self.prepare("1.2.0")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD").split(), ["CHANGELOG.md", "pyproject.toml", "uv.lock"])
        self.assertIn('version = "1.2.0"', (self.repo / "uv.lock").read_text())
        subprocess.run(["uv", "lock", "--check", "-q"], cwd=self.repo, check=True)

    def test_failed_lockfile_update_blocks_preparation(self):
        self.commit({"CHANGELOG.md": CHANGELOG, "pyproject.toml": '[project]\nname = "demo"\nversion = "1.1.0"\n',
                     "uv.lock": "version = 1\n"}, "feat: base")
        failing_uv = self.tmp / "bin/uv"
        failing_uv.write_text("#!/bin/sh\necho 'lock failed' >&2\nexit 2\n")
        failing_uv.chmod(0o755)
        result, _ = self.prepare("1.2.0")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/release/v1.2.0"), "")
        self.assertFalse(self.gh_log.exists())

    def test_rerun_reuses_same_release_branch_and_refuses_different_content(self):
        self.commit({"CHANGELOG.md": CHANGELOG, "VERSION": "1.1.0\n"}, "feat: base")
        base = self.git("rev-parse", "HEAD")
        self.assertEqual(self.prepare("1.2.0")[0].returncode, 0)
        first = self.git("rev-parse", "HEAD")
        self.git("reset", "-q", "--hard", base)
        subprocess.run(["sleep", "1"], check=True)  # new commit time, so a different SHA
        result, _ = self.prepare("1.2.0")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotEqual(self.git("rev-parse", "HEAD"), first)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/release/v1.2.0").split()[0], first)
        self.git("reset", "-q", "--hard", base)
        self.commit({"CHANGELOG.md": CHANGELOG.replace("- Add a thing.", "- Add a thing.\n- Another.")}, "feat: more")
        result, _ = self.prepare("1.2.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("different content", result.stdout)

if __name__ == "__main__":
    unittest.main()
