"""Linux-side transport. Never attach a file to a page or copy a Git config."""
import base64
import gzip
import io
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

from worker import git, rev, root, snapshot, check_files, digest, require

STATE = Path.home() / ".local/state/cook/mac"
CONFIG = Path.home() / ".config/cook/mac.json"
PROTOTYPE_EXTS = {
    ".html", ".htm", ".css", ".js", ".mjs", ".json", ".md", ".txt",
    ".svg", ".png", ".jpg", ".jpeg", ".webp",
}
PROTOTYPE_MAX_BYTES = 16 * 1024 * 1024
STALE_SECONDS = 3600
MAC_MODELS = {
    "codex": {"models": ("gpt-6.3-astra",), "effort": "reasoningEffort", "default": "high"},
    "claudeAgent": {"models": ("claude-opus-5-6", "claude-sonnet-5-6", "claude-opus-5-5", "claude-sonnet-5-5"),
                    "effort": "effort", "default": "medium"},
}


def acquire(lock, key):
    """A forgotten E2E lock expires. A Cook build's never does: its worker holds unpatched work."""
    if lock.exists():
        record = STATE / (lock.read_text() + ".json")
        held = json.loads(record.read_text()) if record.exists() else {}
        require(held.get("kind") == "e2e" and time.time() - held["started"] > STALE_SECONDS,
                "Mac busy")
        lock.unlink()
    with lock.open("x") as f:
        f.write(key)


def close(job):
    subprocess.run(["mac-ab", "done"], env=dict(os.environ, AGENT_BROWSER_SESSION=job["session"]),
                   check=True, stdout=subprocess.DEVNULL)


def send(job, file):
    os.environ["AGENT_BROWSER_SESSION"] = job["session"]
    client = runpy.run_path(shutil.which("mac-ab"))
    def call(op, args):
        reply = client["call"](op, args)
        require(reply.get("code") == 0, f"bridge {op} failed")
        return reply
    size, sha = client["read_upload"](str(file))
    status = json.loads(subprocess.check_output(["mac-ab", "status"]))
    require(status.get("ready") and not status.get("locked"), "bridge unavailable")
    call("open", ["http://127.0.0.1:3773/.well-known/t3/environment"])
    upload = call("put-start", [file.name, str(size), sha])["id"]
    require(re.fullmatch(r"u[0-9]+", upload), "invalid transfer id")
    with file.open("rb") as source:
        while source.tell() < size:
            offset = source.tell()
            chunk = source.read(client["UPLOAD_PART"])
            require(chunk, "short input")
            call("put-part", [upload, str(offset), base64.b64encode(chunk).decode()])
    return {"path": f'.local/share/mac-ab/uploads/{job["session"]}/{upload}/{file.name}',
            "sha": sha}


def tree_pack(tree):
    objects = git("ls-tree", "-rt", "--format=%(objectname)", tree)
    return git("pack-objects", "--stdout", data=tree.encode() + b"\n" + objects)


def package(job, plan, archive):
    tree = job["tree"]
    check_files(tree)
    pack = tree_pack(tree)
    with zipfile.ZipFile(archive, "w") as z:
        z.write(Path(__file__).with_name("worker.py"), "__main__.py")
        z.writestr("tree.pack", pack)
        z.writestr("plan.md", plan)
        z.writestr("job.json", json.dumps(job))
        proto_dir = job.get("prototypeDir")
        if proto_dir:
            base = Path(proto_dir)
            total = 0
            for item in sorted(base.rglob("*")):
                if item.is_symlink() or not item.is_file():
                    continue
                if item.suffix.lower() not in PROTOTYPE_EXTS:
                    continue
                rel = item.relative_to(base)
                if any(part.startswith(".") for part in rel.parts):
                    continue
                size = item.stat().st_size
                total += size
                require(total <= PROTOTYPE_MAX_BYTES, "oversized locked prototype bundle")
                z.write(item, "prototype/" + rel.as_posix())


def identify(config):
    root()
    common = Path(git("rev-parse", "--git-common-dir").decode().strip()).resolve()
    repo = common.parent
    work = Path.cwd()
    locations = (repo / ".worktrees", Path.home() / ".t3/worktrees")
    require(common.name == ".git" and any(parent in work.parents for parent in locations)
            and Path(git("rev-parse", "--absolute-git-dir").decode().strip()).resolve().parent
            == common / "worktrees", "outside repository worktrees")
    matches = [name for name, rule in config["scopes"].items()
               if ("parent" in rule and repo.parent == Path(rule["parent"]).resolve())
               or ("repo" in rule and repo == Path(rule["repo"]).resolve())]
    require(len(matches) == 1 and re.fullmatch(r"[a-z0-9-]+", matches[0])
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", repo.name), "outside configured scope")
    return dict(scope=matches[0], repo=str(repo), environmentId=config["environmentId"])


def source_ref(base):
    refs = git("for-each-ref", "--points-at", base, "--format=%(refname:short)",
               "refs/remotes/origin").decode().splitlines()
    default = git("for-each-ref", "--format=%(symref:short)", "refs/remotes/origin/HEAD").decode().strip()
    if default and default in refs:
        return default
    names = [r for r in refs if r not in ("origin", "origin/HEAD")]
    if len(names) == 1:
        return names[0]
    return base


def prepare(job, plan, stage, plan_path=None):
    config = json.loads(CONFIG.read_text())
    job.update(identify(config))
    job["sourceRef"] = source_ref(job["base"])
    require(str(Path.cwd()) == job["workspace"], "workspace mismatch")
    require(rev("HEAD") == job["base"], "wrong base")
    require(stage in ("implementation", "fix"), "local stage")
    require(stage == "fix" or not git("status", "--porcelain"), "dirty input")
    require("WORKSPACE: " + job["workspace"] in plan and not re.search(
        r"(?im)^#+\s*private evidence|^BASE_DIRTY: yes|"
        r"-----BEGIN .*PRIVATE KEY|(?:password|api[_-]?key|token)\s*[:=]\s*\S", plan),
        "handoff must stay local")
    if plan_path and re.search(r"(?im)^#+\s*locked prototype\b", plan):
        proto_dir = Path(plan_path).with_suffix("")
        if proto_dir.is_dir() and not proto_dir.is_symlink():
            job["prototypeDir"] = str(proto_dir.resolve())
    job.update(tree=snapshot(), session="chrome-cook-" + job["id"],
               branch="cook-" + job["id"], index=git("write-tree").decode().strip(),
               scratch=True)
    return job


def mac_selection(provider, model, effort):
    # The Mac has one Claude login, so every Linux claudeAgent_* seat maps to it.
    instance = "claudeAgent" if provider.startswith("claudeAgent") else provider
    rule = MAC_MODELS.get(instance)
    require(rule and model in rule["models"], "model not provisioned on the Mac")
    return {"instanceId": instance, "model": model,
            "options": {rule["effort"]: effort or rule["default"]}}


def read_page(job, port, token):
    require(re.fullmatch(r"[0-9]{2,5}", port) and re.fullmatch(r"[a-f0-9]{32}", token), "bad patch address")
    env = dict(os.environ, AGENT_BROWSER_SESSION=job["session"])
    try:
        subprocess.run(["mac-ab", "open", f"http://127.0.0.1:{port}/{token}"], env=env,
                       check=True, stdout=subprocess.DEVNULL)
        return subprocess.check_output(["mac-ab", "get", "text", "body"], env=env, text=True).strip()
    finally:
        close(job)


def apply(job, sha, encoded):
    root()
    require(str(Path.cwd()) == job["workspace"] and rev("HEAD") == job["base"]
            and snapshot() == job["tree"] and git("write-tree").decode().strip() == job["index"],
            "Linux changed since dispatch")
    require(len(encoded) <= 1000000, "oversized transfer")
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded, validate=True))) as f:
        data = f.read(4 * 1024**2 + 1)
    require(len(data) <= 4 * 1024**2 and digest(data) == sha, "patch checksum mismatch")
    if data:
        git("apply", "--check", "--binary", "-", data=data)
        git("apply", "--binary", "-", data=data)
    return {"sha": sha, "bytes": len(data), "tree": snapshot()}


def launch_spec(job, stage, provider="claudeAgent", model="claude-opus-5-6", effort=None):
    require(stage in ("implementation", "fix"), "local stage")
    selection = mac_selection(provider, model, effort)
    require(job.get("environmentId"), "missing environment")
    home = "$HOME/.local/state/cook/" + job["branch"]
    message = "\n".join([
        "!nopii Cook " + stage + " on the Mac. No nested agents or T3 orchestration tools.",
        "No nested agents and no T3 orchestration tools (delegate_task, task_*, t3_thread_*, create_threads, schedule_task).",
        "Load requested skills with the skill tool or read ~/.agents/skills/<skill>/SKILL.md. Stop if unavailable.",
        "Use only this isolated Scratch directory (initialized as branch " + job["branch"] + "). Before any edits run these commands together:",
        'set -eu; umask 077; d="' + home + '"; mkdir -p "$HOME/.local/state/cook"; mkdir "$d"',
        'cp "$HOME/' + job["path"] + '" "$d/worker.pyz"',
        'echo "' + job["sha"] + '  $d/worker.pyz" | shasum -a 256 -c -',
        'python3 "$d/worker.pyz" start',
        "On any setup failure stop. Read the resulting " + home + "/plan.md and repository instructions.",
        "Read ~/work/mkr/AGENTS.md for Mekari instructions." if job["scope"] == "mkr" else
        "Use the workspace rules in the handoff and the repository instructions.",
        "Linux input " + job["sourceRef"] + " at " + job["base"] + ".",
        "Your checkout is the handoff WORKSPACE. The index is the synced input tree " + job["tree"] +
        ". Do not restore, reset, checkout, commit, push, or edit outside this scratch folder.",
        "Fix must-fix findings only. Report Fixed by file and Leftovers." if stage == "fix" else
        "Implement the handoff scope only. Report any open questions.",
        'Source "$HOME/.local/share/mkr-worker/activate.sh" before checks. Run applicable tests. Clean your generated artifacts only.',
        "Check all changed and untracked files for secrets or unrelated data before export. Stop if any. No publishing.",
        'Then run python3 "' + home + '/worker.pyz" finish once. It serves the patch for Linux to read; never print or retype the patch.',
        "Report test results, changed files, questions and the COOK_READY line exactly as printed. Leave work intact for pickup.",
    ])
    return {
        "environmentId": job["environmentId"],
        "scratch": True,
        "clientRequestId": job["branch"],
        "title": "Cook · " + job["branch"],
        "generateTitle": False,
        "notifyOnCompletion": True,
        "message": message,
        "modelSelection": selection,
    }


def clean_spec(job):
    require(job.get("result"), "not the collected worktree")
    if job.get("macRoot"):
        return {
            "clientRequestId": "clean-" + job["id"],
            "message": (
                '!nopii Linux verified and applied the result. Cleanup only. Run python3 "$HOME/.local/state/cook/cook-'
                + job["id"] + '/worker.pyz" clean ' + job["result"]["sha"]
                + ". On failure preserve everything. On success show git status --porcelain --ignored, verify clean and HEAD is an ancestor of the primary checkout HEAD, then from "
                + shlex.quote(job["macRoot"])
                + " run git worktree remove on your exact worktree (no force), delete only your merged branch with git branch -d "
                + job["branch"]
                + ", remove only this job’s worker.pyz, plan.md, state.json, and prototype/ (if present), and verify removal. No other edits or agents."
            ),
        }
    return {
        "clientRequestId": "clean-" + job["id"],
        "message": (
            '!nopii Linux verified and applied the result. Cleanup only. Run python3 "$HOME/.local/state/cook/cook-'
            + job["id"] + '/worker.pyz" clean ' + job["result"]["sha"]
            + '. On failure preserve everything. On success remove only "$HOME/.local/state/cook/cook-'
            + job["id"] + '" (worker.pyz, plan.md, state.json, and prototype/ if present), verify the scratch directory is empty, and report clean removal. No other edits or agents.'
        ),
    }


def main():
    os.umask(0o077)
    op, key = sys.argv[1:3]
    if op == "inspect":
        os.chdir(key)
        print(json.dumps(identify(json.loads(CONFIG.read_text()))))
        return
    require(re.fullmatch("[a-f0-9]{16}", key), "bad ID")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = STATE / "active"
    record = STATE / (key + ".json")
    if op == "prepare":
        _, _, _, workspace, plan, base, stage, expected = sys.argv
        os.chdir(workspace)
        content = Path(plan).read_text()
        job = prepare(dict(id=key, workspace=workspace, base=base), content, stage, plan_path=plan)
        require(json.loads(expected) == {k: job[k] for k in ("scope", "repo", "environmentId")},
                "source changed")
        acquire(lock, key)
        try:
            with tempfile.TemporaryDirectory() as temp:
                archive = Path(temp) / "worker.pyz"
                package(job, content, archive)
                job.update(send(job, archive))
            mapping = STATE / "projects.json"
            projects = json.loads(mapping.read_text()) if mapping.exists() else {}
            job["project"] = projects.get(job["environmentId"], {}).get(job["repo"])
            record.write_text(json.dumps(job))
            print(json.dumps(job))
        except BaseException:
            try:
                close(job)
            finally:
                lock.unlink()
            raise
        return
    require(lock.read_text() == key, "not the active job")
    job = json.loads(record.read_text())
    if op == "bind":
        target = dict(projectId=sys.argv[3], macRoot=sys.argv[4])
        mapping = STATE / "projects.json"
        projects = json.loads(mapping.read_text()) if mapping.exists() else {}
        entries = projects.setdefault(job["environmentId"], {})
        require(entries.setdefault(job["repo"], target) == target, "project mapping changed")
        require(list(entries.values()).count(target) == 1, "project already assigned")
        temp = mapping.with_suffix(".tmp")
        temp.write_text(json.dumps(projects, indent=2) + "\n")
        temp.replace(mapping)
        job.update(target)
        record.write_text(json.dumps(job))
    elif op == "launch-spec":
        stage = sys.argv[3]
        provider = sys.argv[4] if len(sys.argv) > 4 else "claudeAgent"
        model = sys.argv[5] if len(sys.argv) > 5 else "claude-opus-5-6"
        effort = sys.argv[6] if len(sys.argv) > 6 else None
        print(json.dumps(launch_spec(job, stage, provider, model, effort)))
    elif op == "clean-spec":
        print(json.dumps(clean_spec(job)))
    elif op == "fetch":
        sha, port, token = sys.argv[3:6]
        os.chdir(job["workspace"])
        require("result" not in job, "already applied")
        result = apply(job, sha, read_page(job, port, token))
        job["result"] = result
        record.write_text(json.dumps(job))
        print(json.dumps(result))
    elif op == "close":
        close(job)
    elif op == "release":
        lock.unlink()
    else:
        raise ValueError(op)


if __name__ == "__main__":
    main()
