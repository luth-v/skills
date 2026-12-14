"""Mac side of the E2E lane: check out a Linux snapshot and run `make e2e` on it."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
import zipfile

RUN_SECONDS = 2400
WAIT_SECONDS = 570
SUMMARY = re.compile(r"\b\d+ (passed|failed|flaky|skipped|did not run)\b|✘|^\s*\d+\) |Error:")


def git(work, *args, data=None):
    return subprocess.run(["git", "-C", str(work), *args], input=data, stdout=subprocess.PIPE,
                          check=True).stdout


def tracked(work):
    return set(git(work, "ls-files", "-z").split(b"\0")) - {b""}


def checkout(archive, work, tree):
    """Replace the tracked files with the snapshot. Untracked caches such as node_modules stay."""
    work.mkdir(parents=True, exist_ok=True)
    old = set()
    if (work / ".git").exists():
        old = tracked(work)
        shutil.rmtree(work / ".git")
    git(work, "init", "-q")
    with zipfile.ZipFile(archive) as z:
        git(work, "index-pack", "--stdin", data=z.read("tree.pack"))
    git(work, "read-tree", tree)
    for gone in old - tracked(work):
        (work / os.fsdecode(gone)).unlink(missing_ok=True)
    git(work, "checkout-index", "-a", "-f")


def run(archive, job):
    jobdir = archive.parent
    base = Path.home() / ".local/state/cook/checks"
    work = base / "work" / job["repo"]
    base.mkdir(parents=True, exist_ok=True)
    started, code = time.time(), 1
    with open(base / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            checkout(archive, work, job["tree"])
            stamp = base / (job["repo"] + ".lockhash")
            packages = work / "package-lock.json"
            digest = hashlib.sha256(packages.read_bytes()).hexdigest() if packages.exists() else ""
            install = ""
            if digest and not (stamp.exists() and stamp.read_text() == digest
                               and (work / "node_modules").is_dir()):
                stamp.unlink(missing_ok=True)
                install = f'npm ci && printf %s {digest} > "{stamp}" && '
            script = ('source "$HOME/.local/share/mkr-worker/activate.sh" && '
                      '{ docker info >/dev/null 2>&1 || orb start; } && ' + install + 'make e2e')
            child = subprocess.Popen(["bash", "-c", script], cwd=work, start_new_session=True)
            try:
                code = child.wait(timeout=RUN_SECONDS)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
                print(f"Stopped after {RUN_SECONDS}s")
                code = 124
        finally:
            compose = work / "backend/docker-compose.yml"
            if compose.exists():
                subprocess.run(["docker", "compose", "-f", str(compose), "stop"], check=False)
            sys.stdout.flush()
            temp = jobdir / "result.tmp"
            temp.write_text(json.dumps(dict(exit=code, tree=job["tree"],
                                            seconds=round(time.time() - started))))
            temp.replace(jobdir / "result.json")


def start(archive):
    jobdir = archive.parent
    with open(jobdir / "log", "w") as log:
        child = subprocess.Popen([sys.executable, str(archive), "run"], stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=log, start_new_session=True)
    (jobdir / "pid").write_text(str(child.pid))
    print("STARTED")


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait(archive, job):
    jobdir = archive.parent
    result, pid = jobdir / "result.json", int((jobdir / "pid").read_text())
    deadline = time.monotonic() + WAIT_SECONDS
    while not result.exists() and alive(pid) and time.monotonic() < deadline:
        time.sleep(2)
    log = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", (jobdir / "log").read_text(errors="replace")).splitlines()
    if not result.exists() and alive(pid):
        print("RUNNING", log[-1][:200] if log else "")
        return
    done = (json.loads(result.read_text()) if result.exists()
            else dict(exit=125, tree=job["tree"], seconds=0))
    print(f"E2E_RESULT {job['id']} exit={done['exit']} tree={done['tree']} seconds={done['seconds']}")
    lines = [line for line in log if SUMMARY.search(line)][-40:]
    if done["exit"]:
        lines += ["--- log tail"] + log[-60:]
    print("\n".join(line[:300] for line in lines)[-15000:])


def main():
    os.umask(0o077)
    archive = Path(sys.argv[0]).resolve()
    with zipfile.ZipFile(archive) as z:
        job = json.loads(z.read("job.json"))
    op = sys.argv[1]
    if op == "start":
        start(archive)
    elif op == "run":
        run(archive, job)
    elif op == "wait":
        wait(archive, job)
    else:
        raise ValueError("unknown runner operation")


if __name__ == "__main__":
    main()
