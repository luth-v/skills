"""Linux side of the E2E lane. The Mac takes one job at a time, shared with Cook builds."""
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time
import zipfile

import transfer
from worker import git, snapshot, check_files, require

MODEL = "claude-haiku-5-5"


def identify(config, workspace):
    os.chdir(workspace)
    top = Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve()
    require(top == Path.cwd().resolve(), "run from the checkout root")
    repo = Path(git("rev-parse", "--git-common-dir").decode().strip()).resolve().parent
    checks = config.get("checks") or {}
    require(str(repo) in checks.get("repos", []), "repo has no Mac E2E lane")
    return repo, checks["projectId"]


def task(job):
    d = "$HOME/.local/state/cook/checks/jobs/" + job["id"]
    return "\n".join([
        "!nopii Run the E2E suite on this Mac. No nested agents and no T3 orchestration tools.",
        "Run only these commands and change nothing else.",
        'set -eu; umask 077; d="' + d + '"; mkdir -p "$d"',
        'cp "$HOME/' + job["path"] + '" "$d/runner.pyz"',
        'echo "' + job["sha"] + '  $d/runner.pyz" | shasum -a 256 -c -',
        'python3 "$d/runner.pyz" start',
        'Then run python3 "' + d + '/runner.pyz" wait with a 600000 ms timeout, again while it prints RUNNING,'
        " until it prints E2E_RESULT.",
        "Do not fix anything and do not run the suite again.",
        "Reply with the E2E_RESULT line exactly as printed. When exit is not 0, add the failing test names and error lines.",
    ])


def prepare(workspace):
    config = json.loads(transfer.CONFIG.read_text())
    repo, project = identify(config, workspace)
    key = secrets.token_hex(8)
    tree = snapshot()
    check_files(tree)
    job = dict(id=key, kind="e2e", started=time.time(), repo=repo.name, tree=tree,
               session="chrome-cook-" + key)
    committed = tree == git("rev-parse", "HEAD^{tree}").decode().strip()
    transfer.STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = transfer.STATE / "active"
    transfer.acquire(lock, key)
    record = transfer.STATE / (key + ".json")
    record.write_text(json.dumps(job))
    try:
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "runner.pyz"
            package(job, archive)
            job.update(transfer.send(job, archive))
        record.write_text(json.dumps(job))
    except BaseException:
        try:
            transfer.close(job)
        finally:
            lock.unlink()
            record.unlink()
        raise
    return {
        "id": key,
        "tree": tree,
        "committed": committed,
        "delegate": {
            "title": "E2E on Mac: " + Path.cwd().name,
            "task": task(job),
            "clientRequestId": "mac-e2e-" + key,
            "target": {"environmentId": config["environmentId"], "providerInstanceId": "claudeAgent",
                       "model": MODEL, "projectId": project},
        },
    }


def package(job, archive):
    with zipfile.ZipFile(archive, "w") as z:
        z.write(Path(__file__).with_name("e2e_runner.py"), "__main__.py")
        z.writestr("tree.pack", transfer.tree_pack(job["tree"]))
        z.writestr("job.json", json.dumps(job))


def release(key):
    record = transfer.STATE / (key + ".json")
    job = json.loads(record.read_text())
    require(job.get("kind") == "e2e", "not an E2E job")
    lock = transfer.STATE / "active"
    try:
        transfer.close(job)
    finally:
        if lock.exists() and lock.read_text() == key:
            lock.unlink()
        record.unlink()


def main():
    os.umask(0o077)
    op, value = sys.argv[1:3]
    if op == "prepare":
        try:
            print(json.dumps(prepare(value)))
        except (Exception, SystemExit) as error:
            print(f"Mac lane unavailable: {error}. Run make e2e here.", file=sys.stderr)
            sys.exit(3)
    elif op == "release":
        release(value)
    else:
        raise ValueError(op)


if __name__ == "__main__":
    main()
