"""The end of scripts/deploy.sh against a local bare repo: a depth-1 clone that loses the race to push goes on top of
what won, once, and is never forced."""
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True, capture_output=True, text=True).stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class TestPublish(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = tmp.name
        self.bare = os.path.join(tmp.name, "site.git")
        git("init", "-q", "--bare", "-b", "main", self.bare)
        git("config", "uploadpack.allowFilter", "true", cwd=self.bare)    # (GitHub's does: deploy.sh's clone filters)
        self.url = "file://" + self.bare
        other = self.rival = os.path.join(tmp.name, "rival")
        git("clone", "-q", self.url, other)
        git("checkout", "-q", "-b", "main", cwd=other)
        for i in range(3):       # some history for the depth-1 clone to leave out
            write(os.path.join(other, "lizard/index.html"), f"lizard {i}\n")
            write(os.path.join(other, "gto-solver/index.html"), f"page {i}\n")
            git("add", "-A", cwd=other)
            git("commit", "-q", "-m", f"site {i}", cwd=other)
        git("push", "-q", "origin", "main", cwd=other)
        self.page = "new page\n"
        self.site = os.path.join(tmp.name, "site")
        # as deploy.sh's gh repo clone: the last commit, gto-solver/ checked out, the rest (lizard/) left on the remote
        git("clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", self.url, self.site)
        git("sparse-checkout", "set", "gto-solver", cwd=self.site)
        with open(os.path.join(ROOT, "scripts", "deploy.sh")) as f:
            self.publish = f.read().split('cd "$WORK/site"\n')[-1]

    def rival_pushes(self, path, text):
        write(os.path.join(self.rival, path), text)
        git("add", "-A", cwd=self.rival)
        git("commit", "-q", "-m", "rival", cwd=self.rival)
        git("push", "-q", "origin", "main", cwd=self.rival)

    def deploy(self):
        write(os.path.join(self.site, "gto-solver/index.html"), self.page)
        script = f'set -euo pipefail\nHERE="{ROOT}"\ncd "{self.site}"\n{self.publish}'
        return subprocess.run(["bash", "-c", script], env=ENV, capture_output=True, text=True)

    def remote(self, path):
        return git("show", "main:" + path, cwd=self.bare)

    def test_no_force_anywhere(self):
        self.assertIsNone(re.search(r"git push[^\n]*(-f\b|--force)|\+main", self.publish))

    def test_an_uncontested_push(self):
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("replaying", r.stdout)
        self.assertEqual(self.remote("gto-solver/index.html"), "new page")

    def test_a_lost_race_goes_on_top_of_what_won(self):
        self.rival_pushes("lizard/index.html", "lizard new\n")
        won = git("rev-parse", "main", cwd=self.bare)
        r = self.deploy()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("replaying", r.stdout)
        self.assertEqual(self.remote("gto-solver/index.html"), "new page")
        self.assertEqual(self.remote("lizard/index.html"), "lizard new")
        self.assertEqual(git("rev-parse", "main~1", cwd=self.bare), won)     # nothing of theirs is lost
        self.assertEqual(git("rev-list", "--count", "main", cwd=self.bare), "5")

    # A rival's deploy of gto-solver/ that a rebase takes without a conflict: this page over its worker, built by neither.
    def another_deploy_stops(self, path, text):
        self.rival_pushes(path, text)
        won = git("rev-parse", "main", cwd=self.bare)
        r = self.deploy()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("another deploy changed gto-solver/", r.stderr)
        self.assertIn("nothing was published", r.stderr)
        self.assertEqual(git("rev-parse", "main", cwd=self.bare), won)

    def test_another_deploy_of_a_different_file_stops(self):
        self.another_deploy_stops("gto-solver/worker.js", "their worker\n")

    def test_another_deploy_of_a_different_hunk_stops(self):
        self.rival_pushes("gto-solver/index.html", "top\n" + "".join(f"line {i}\n" for i in range(12)) + "bottom\n")
        git("pull", "-q", "--ff-only", "origin", "main", cwd=self.site)
        self.page = "OURS\n" + "".join(f"line {i}\n" for i in range(12)) + "bottom\n"
        self.another_deploy_stops("gto-solver/index.html", "top\n" + "".join(f"line {i}\n" for i in range(12)) + "THEIRS\n")

    def test_a_conflict_stops_with_nothing_published(self):
        self.rival_pushes("gto-solver/index.html", "their page\n")
        won = git("rev-parse", "main", cwd=self.bare)
        r = self.deploy()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("nothing was published", r.stderr)
        self.assertEqual(git("rev-parse", "main", cwd=self.bare), won)


class TestCleanup(unittest.TestCase):
    """deploy.sh's temporary WORK (the site and library clones, ~0.6 GB) is removed on the way out, done or failed."""

    def run_deploy(self, **env):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        r = subprocess.run([os.path.join(ROOT, "scripts", "deploy.sh")], env=dict(ENV, TMPDIR=tmp.name, DRY_RUN="1", **env),
                           capture_output=True, text=True)
        return r, os.listdir(tmp.name)

    def test_done(self):
        r, left = self.run_deploy(SKIP_CHECKS="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(left, [])

    def test_failed(self):
        r, left = self.run_deploy(PYTHON="false")    # the unit tests fail twice: the deploy stops
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unit tests failed twice", r.stderr)
        self.assertEqual(left, [])


if __name__ == "__main__":
    unittest.main()
