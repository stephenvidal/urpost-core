"""deploy/vps/autodeploy.sh against fake docker and curl and a real git remote: staging deploys `deploy`, proves it,
and production takes only what staging proved (or what a person promoted), never stepping back by itself."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy/vps/autodeploy.sh"
REPO = "ghcr.io/stephenvidal/urpost-core"

pytestmark = pytest.mark.skipif(not shutil.which("git") or not shutil.which("flock"), reason="needs git and flock")

# docker: answers what the script asks. Busy projects (a file per project in $FAKE/busy) say "a broadcast is live".
DOCKER = r'''#!/usr/bin/env bash
echo "docker $*" >> "$FAKE/calls"
case "$1" in
  ps)
    proj=$(printf '%s\n' "$@" | sed -n 's/^label=com.docker.compose.project=//p')
    [ -e "$FAKE/up-$proj" ] && echo "c-$proj" ; exit 0 ;;
  exec)
    c=$2; proj=${c#c-}
    if [ "$4" = -m ] && [ "$6" = quiet ] && [ -e "$FAKE/busy/$proj" ]; then echo "a broadcast is live (#1)"; exit 1; fi
    exit 0 ;;
  inspect)
    case "$3" in *Health*) echo healthy ;; *RestartCount*) echo 0 ;; esac; exit 0 ;;
  pull|image|run) exit 0 ;;
  images) exit 0 ;;
  volume) exit 1 ;;
  compose)
    proj=$3
    case " $* " in
      *" config --services"*) printf 'front\ncore\n' ;;
      *" up -d"*) touch "$FAKE/up-$proj"; envf=$5; grep '^URPOST_IMAGE=' "$envf" | tail -n1 | sed 's|.*:||' > "$FAKE/build-$proj" ;;
      *" stop"*) rm -f "$FAKE/up-$proj" ;;
      *" start"*) touch "$FAKE/up-$proj" ;;
    esac
    exit 0 ;;
esac
exit 0
'''
# curl: /api/health answers with the build the stack on that port runs (or $FAKE/wrong-build when it exists).
CURL = r'''#!/usr/bin/env bash
url=${@: -1}
port=$(printf '%s' "$url" | sed -n 's|http://127.0.0.1:\([0-9]*\)/.*|\1|p')
proj=urpost-core; [ "$port" = 8292 ] && proj=urpost-core-staging
case "$url" in
  */api/health) b=$(cat "$FAKE/build-$proj" 2>/dev/null); [ -e "$FAKE/wrong-build" ] && b=oops
                printf '{"ok": true, "build": "%s", "environment": "x"}' "$b" ;;
esac
exit 0
'''


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class Host:
    def __init__(self, tmp: Path):
        self.tmp, self.fake = tmp, tmp / "fake"
        (self.fake / "busy").mkdir(parents=True)
        bin_ = tmp / "bin"
        bin_.mkdir()
        for name, body in (("docker", DOCKER), ("curl", CURL)):
            (bin_ / name).write_text(body)
            (bin_ / name).chmod(0o755)
        self.origin = tmp / "origin.git"
        work = tmp / "work"
        subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
        git(work, "config", "user.email", "t@t"); git(work, "config", "user.name", "t")
        self.work, self.commits = work, []
        self.commit()
        subprocess.run(["git", "clone", "-q", "--bare", str(work), str(self.origin)], check=True)
        git(work, "remote", "add", "origin", str(self.origin))
        self.roots = {}
        for stack in ("production", "staging"):
            root = tmp / stack
            root.mkdir()
            subprocess.run(["git", "clone", "-q", str(self.origin), str(root / "src")], check=True)
            self.roots[stack] = root
        self.env_base = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "FAKE": str(self.fake),
                         "URPOST_CORE_ROOT": str(tmp / "production"), "URPOST_CORE_STAGING_ROOT": str(tmp / "staging"),
                         "AUTODEPLOY_HUB_VIEWER": str(tmp / "no-hub"), "AUTODEPLOY_HOST_LOCK": str(tmp / "lock"),
                         "AUTODEPLOY_WAIT_HEALTHY": "1"}

    def commit(self):
        n = len(self.commits)
        (self.work / "f").write_text(str(n))
        git(self.work, "add", "f"); git(self.work, "commit", "-q", "-m", f"c{n}")
        self.commits.append(git(self.work, "rev-parse", "HEAD"))
        return self.commits[-1]

    def release(self, sha):
        """CI passed on main: push main and move `deploy`."""
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "push", "-q", "-f", "origin", f"{sha}:refs/heads/deploy")

    def install(self, stack, running=None):
        port = {"production": 8291, "staging": 8292}[stack]
        (self.roots[stack] / "private.env").write_text(f"URPOST_IMAGE={REPO}:{running or 'none'}\nURPOST_CORE_PORT={port}\n")

    def running(self, stack):
        env = (self.roots[stack] / "private.env").read_text()
        return [l.split(":", 2)[-1] for l in env.splitlines() if l.startswith("URPOST_IMAGE=")][-1]

    def run(self, stack="production", *args, **env):
        e = {**self.env_base, "AUTODEPLOY_STACK": stack, **{k: str(v) for k, v in env.items()}}
        return subprocess.run(["bash", str(SCRIPT), *args], env=e, capture_output=True, text=True)

    def state(self, stack):
        return self.roots[stack] / "autodeploy"


@pytest.fixture()
def host(tmp_path):
    return Host(tmp_path)


def test_without_staging_production_follows_deploy_as_before(host):
    host.install("production")
    sha = host.commits[0]
    host.release(sha)
    r = host.run("production")
    assert r.returncode == 0, r.stdout + r.stderr
    assert host.running("production") == sha
    assert '"deployed"' in (host.state("production") / "last.json").read_text()


def test_production_waits_for_staging_to_prove_a_commit(host):
    host.install("production", "none"); host.install("staging")
    sha = host.commits[0]
    host.release(sha)
    assert host.run("production").returncode == 0 and host.running("production") == "none"  # nothing proven yet
    assert host.run("staging", AUTODEPLOY_PROVE_MIN=30).returncode == 0
    assert host.running("staging") == sha
    assert host.run("staging", AUTODEPLOY_PROVE_MIN=30).returncode == 0
    assert not (host.state("staging") / "proven").exists()  # healthy, but not for 30 minutes yet
    assert host.run("production").returncode == 0 and host.running("production") == "none"
    r = host.run("staging", AUTODEPLOY_PROVE_MIN=0)
    assert "proven " + sha in r.stdout
    assert host.run("production").returncode == 0 and host.running("production") == sha


def test_a_failed_smoke_check_rolls_back_and_proves_nothing(host):
    host.install("staging", "none")
    sha = host.commits[0]
    host.release(sha)
    (host.fake / "wrong-build").touch()
    r = host.run("staging")
    assert r.returncode == 1 and "reports build oops" in r.stdout + r.stderr
    assert host.running("staging") == "none" and (host.state("staging") / f"failed-{sha}").exists()
    assert not (host.state("staging") / "proven").exists()


def test_production_never_steps_back_by_itself_but_a_promotion_may(host):
    old = host.commits[0]
    new = host.commit()
    host.release(new)
    host.install("production", new); host.install("staging", old)
    host.state("staging").mkdir()
    (host.state("staging") / "proven").write_text(old)
    r = host.run("production")
    assert "older than" in r.stdout and host.running("production") == new
    assert host.run("production", "promote", old).returncode == 0
    assert host.run("production").returncode == 0 and host.running("production") == old
    assert not (host.state("production") / "promote").exists()


def test_manual_mode_takes_only_promotions(host):
    host.install("production", "none"); host.install("staging")
    sha = host.commits[0]
    host.release(sha)
    host.state("staging").mkdir()
    (host.state("staging") / "proven").write_text(sha)
    assert host.run("production", AUTODEPLOY_PROMOTE="manual").returncode == 0 and host.running("production") == "none"
    host.run("production", "promote", sha)
    assert host.run("production", AUTODEPLOY_PROMOTE="manual").returncode == 0 and host.running("production") == sha


def test_staging_steps_aside_while_production_is_busy_and_comes_back(host):
    host.install("production", "none"); host.install("staging")
    sha = host.commits[0]
    host.release(sha)
    host.run("staging")
    assert (host.fake / "up-urpost-core-staging").exists()
    (host.fake / "up-urpost-core").touch(); (host.fake / "busy" / "urpost-core").touch()
    r = host.run("staging")
    assert "staging stopped" in r.stdout and not (host.fake / "up-urpost-core-staging").exists()
    (host.fake / "busy" / "urpost-core").unlink()
    r = host.run("staging")
    assert "started again" in r.stdout and (host.fake / "up-urpost-core-staging").exists()


def test_a_busy_production_holds_its_own_deploy_but_a_staging_rehearsal_does_not(host):
    host.install("production", "none")
    sha = host.commits[0]
    host.release(sha)
    (host.fake / "up-urpost-core-staging").touch(); (host.fake / "busy" / "urpost-core-staging").touch()
    assert host.run("production").returncode == 0 and host.running("production") == sha
    newer = host.commit(); host.release(newer)
    (host.fake / "busy" / "urpost-core").touch()
    r = host.run("production")
    assert "waits for a quiet time" in r.stdout and host.running("production") == sha


def test_status_lists_both_stacks(host):
    host.install("production", "abc"); host.install("staging", "def")
    out = host.run("production", "status").stdout
    assert "running abc" in out and "running def" in out
