"""Run one Cook stage in the provider's own cloud. See ../cloud.md.

The agent gets code and plan through Git (own repos) or a clean two-commit upload (Mekari),
and hands its work back through finish.sh, so no model ever retypes a patch.
"""
import base64
import contextlib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

from worker import check_files, git, require, rev, snapshot

HERE = Path(__file__).resolve().parent.parent
STATE = Path.home() / ".local/state/cook/cloud"
CONFIG = Path.home() / ".config/cook/cloud.json"
SKILLS = Path.home() / ".agents/skills"
WRITES = ("implementation", "fix")
STAGES = WRITES + ("post_review", "adversarial", "checks")
FAMILIES = {"claudeAgent": "claude", "codex": "codex", "antigravity": "antigravity"}
TIMEOUT = 5400
PART = 12000
MAX_PARTS = 40
CODEX_EFFORT = {"low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high"}
QUOTA = re.compile(r"(?i)(?:hit|reached|exceeded) (?:your|the) [^\n]{0,30}limit|usage limit (?:reached|exceeded)|"
                   r"(?:out of|no) (?:credits|quota)\b|quota (?:exceeded|reached|exhausted)")
SECRET = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|"
                    r"(?i:(?:password|api[_-]?key|secret|token)\s*[:=]\s*[^\s<`*]{6,})")
IDENT = {"GIT_AUTHOR_NAME": "cook", "GIT_AUTHOR_EMAIL": "cook@localhost",
         "GIT_COMMITTER_NAME": "cook", "GIT_COMMITTER_EMAIL": "cook@localhost"}

START = """#!/usr/bin/env bash
# Puts the checkout on the exact input Cook sent.
set -euo pipefail
. /tmp/.cook/job.env
git cat-file -e "$BASE^{commit}" 2>/dev/null || git fetch -q --depth=200 origin "$IN" 2>/dev/null || true
git cat-file -e "$BASE^{commit}" 2>/dev/null || git fetch -q --unshallow origin "$IN"
git checkout -q -B "$OUT" "$INPUT"
# Codex machines have no Go, and their /usr/bin/go is a board game.
if [ -n "$GO_VERSION" ] && ! timeout 10 go version </dev/null 2>/dev/null | grep -q '^go version go'; then
  curl -fsSL -m 300 -o /tmp/.cook/go.tgz "https://go.dev/dl/$GO_VERSION.linux-amd64.tar.gz"
  echo "$GO_SHA  /tmp/.cook/go.tgz" | sha256sum -c - >/dev/null
  tar -C /tmp/.cook -xzf /tmp/.cook/go.tgz && rm /tmp/.cook/go.tgz
  ln -sf /tmp/.cook/go/bin/go /tmp/.cook/go/bin/gofmt /usr/local/bin/ 2>/dev/null || true
  echo "Go installed. Run this in every shell: export PATH=/tmp/.cook/go/bin:\\$PATH"
fi
echo "COOK_READY $ID base=$BASE input=$INPUT"
"""

FINISH = """#!/usr/bin/env bash
# Hands the working tree and /tmp/.cook/report.md back to Cook.
set -euo pipefail
. /tmp/.cook/job.env
if [ "${1:-}" = part ]; then
  echo "PART $2"; cat "/tmp/.cook/part.$(printf %03d "$2")"; echo; echo PART_END; exit 0
fi
[ -s /tmp/.cook/report.md ] || { echo "write /tmp/.cook/report.md first" >&2; exit 1; }
cd "$(git rev-parse --show-toplevel)"
git add -A -- .
tree=$(git write-tree)
if [ "$TRANSPORT" = github ]; then
  export GIT_AUTHOR_NAME=cook GIT_AUTHOR_EMAIL=cook@localhost
  export GIT_COMMITTER_NAME=cook GIT_COMMITTER_EMAIL=cook@localhost
  commit=$(git commit-tree "$tree" -p "$INPUT" -F /tmp/.cook/report.md)
  git reset -q --soft "$commit"
  git push -q origin "$OUT"
  echo "COOK_DONE $ID $commit"
else
  d=$(mktemp -d)
  git diff --no-ext-diff --no-textconv --binary --full-index "$INPUT" "$tree" > "$d/patch"
  cp /tmp/.cook/report.md "$d/report.md"
  tar -C "$d" -czf /tmp/.cook/out.tgz patch report.md
  rm -f /tmp/.cook/part.*
  base64 < /tmp/.cook/out.tgz | tr -d '\\n' | split -b PART_SIZE -d -a 3 - /tmp/.cook/part.
  sha=$(sha256sum /tmp/.cook/out.tgz | cut -d' ' -f1)
  echo "COOK_DONE $ID $sha $(ls /tmp/.cook/part.* | wc -l)"
fi
""".replace("PART_SIZE", str(PART))


# --- jobs and slots -------------------------------------------------------

@contextlib.contextmanager
def locked(name):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE / (name + ".lock")).open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def save(job):
    path = STATE / (job["id"] + ".json")
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(job, indent=1))
    temp.replace(path)
    return job


def load(key):
    require(re.fullmatch(r"[a-f0-9]{12}", key), "invalid job id")
    return json.loads((STATE / (key + ".json")).read_text())


def busy(jobs, family, limits, now):
    """A job past its deadline no longer holds a slot."""
    live = [j for j in jobs if j["status"] in ("starting", "running") and now < j["deadline"]]
    if len(live) >= limits["total"]:
        return "all cloud slots in use"
    if sum(j["family"] == family for j in live) >= limits["perProvider"]:
        return family + " slots in use"
    return None


def reserve(job, limits, wait):
    end = time.time() + wait
    while True:
        with locked("slots"):
            jobs = [json.loads(p.read_text()) for p in STATE.glob("*.json")]
            reason = busy([j for j in jobs if "family" in j], job["family"], limits, time.time())
            if not reason:
                return save(job)
        if time.time() >= end:
            return None
        time.sleep(20)


# --- where a repo may go --------------------------------------------------

def scope_for(repo, remote, config):
    """The first scope whose folder holds this checkout decides. No match stays local."""
    for name, rule in config["scopes"].items():
        if Path(rule["parent"]).expanduser().resolve() not in repo.parents:
            continue
        if rule["transport"] == "github":
            found = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([^/]+)/([^/]+?)(?:\.git)?/?", remote)
            require(found and found[1] == rule["owner"], "repo owner is not allowed in the cloud")
            return dict(rule, name=name, slug=found[1] + "/" + found[2])
        require(rule["transport"] == "bundle", "unknown transport")
        return dict(rule, name=name, slug=repo.name)
    raise ValueError("folder is not configured for the cloud")


def check_route(scope, stage, family, config):
    require(stage in STAGES, "stage stays local")
    if scope["transport"] == "bundle":
        require(stage in WRITES and family == "claude", "this scope sends only Claude builds and fixes")
    elif family == "antigravity":
        require(scope["slug"] in config.get("antigravityProjects", []), "no Antigravity project for this repo")


def clean_plan(text, workspace):
    """Drop private evidence, refuse secrets, and hide local paths."""
    kept, skip = [], 0
    for line in text.splitlines():
        head = re.match(r"(#+)\s+(.*)", line)
        if head:
            if skip and len(head[1]) <= skip:
                skip = 0
            if not skip and re.match(r"(?i)private evidence\b", head[2]):
                skip = len(head[1])
        if not skip:
            kept.append(line)
    plan = "\n".join(kept) + "\n"
    require(not SECRET.search(plan), "plan looks like it holds a secret")
    require(not re.search(r"(?m)^BASE_DIRTY: yes", plan), "workspace had earlier changes")
    return plan.replace(workspace, "<checkout>").replace(str(Path.home()), "~")


# --- the package the agent reads -------------------------------------------

def commit(tree, parent, message):
    args = ["commit-tree", tree, "-m", message] + (["-p", parent] if parent else [])
    return git(*args, env=dict(os.environ, **IDENT)).decode().strip()


def task_text(job):
    stage = job["stage"]
    lines = [
        "# Cook stage: " + stage, "",
        "Work alone in this checkout. No nested agents. Never merge, open a PR, or push any branch yourself;",
        "`finish.sh` is the only way work leaves this machine. Never add credentials or work around missing access.",
        "Follow the repository's own AGENTS.md. Where it names a tool, account or skill this machine lacks, skip that",
        "part and say so in the report. Skip end-to-end and browser runs: Cook runs those on the user's machines.",
        "The user authorised every skill named here. Read `/<skill>` from `/tmp/.cook/skills/<skill>/SKILL.md`.",
        "", "BASE: " + job["base"],
    ]
    if job.get("fixBase"):
        lines.append("FIX_BASE: " + job["fixBase"])
    lines += ["WORKSPACE: this checkout", ""]
    lines += {
        "implementation": [
            "Build `/tmp/.cook/plan.md`. Its scope is the only scope. Run the build, typecheck, lint and unit checks for",
            "what you touch. Report what changed, each check with its real result, and any open question."],
        "fix": [
            "Fix every must-fix finding in `/tmp/.cook/plan.md` (Standards, Spec, Thermo, Adversarial, Local verification),",
            "inside its scope, then rerun the static and unit checks. Report `### Fixed` file by file and `### Leftovers`."],
        "post_review": [
            "Follow `/tmp/.cook/review.md` with `/tmp/.cook/plan.md` as the handoff. Change no code. Write the sections it",
            "asks for to the report instead of the handoff, ending on its `VERDICT:` line."],
        "adversarial": [
            "Follow `/tmp/.cook/adversarial-review.md`. Change no code. The report is its output, ending on its `VERDICT:` line."],
        "checks": [
            "Check what `git diff BASE HEAD` touches, not the whole repository. Change no code. Find the packages, modules",
            "and workspaces it changes, plus every one that depends on them. From the repository's merge gate, run their build,",
            "typecheck, lint and unit checks, and the quick repository-wide ones: format, architecture, generated files and",
            "secrets. Run the whole gate only when the diff changes a lockfile, a toolchain version or shared build or test",
            "config, or when you cannot tell what depends on it. End-to-end checks are excepted. Run independent checks",
            "side by side only as far as the machine keeps up, and rerun a failed test alone on the same commit.",
            "Report each exact command, its exit code and its counts, both results of a rerun, and under `### Out of scope`",
            "each area you left out and why the diff cannot affect it. List every check this machine could not run, for a",
            "missing tool, network or access, under `### Blocked` with the exact error. End on `VERDICT: FAIL` when a check",
            "that ran failed on the code, else `VERDICT: PASS`."],
    }[stage]
    lines += ["", "## Hand back", "", "Write the report to `/tmp/.cook/report.md`, then run `bash /tmp/.cook/finish.sh`."]
    if job["transport"] == "bundle":
        lines += ["It prints `COOK_DONE <id> <sha> <parts>`. For each number from 0 to parts-1, run",
                  "`bash /tmp/.cook/finish.sh part <n>` as its own Bash call and leave the output as it is. Then end your turn."]
    else:
        lines += ["It pushes the result and prints `COOK_DONE`. If the push fails, report the exact error and stop."]
    return "\n".join(lines) + "\n"


def go_release(tree):
    """The newest Go a module in the tree asks for, with the official checksum. Empty when there is none."""
    wanted = []
    for path in git("ls-tree", "-r", "--name-only", tree).decode().splitlines():
        if path == "go.mod" or path.endswith("/go.mod"):
            found = re.search(r"(?m)^go (\d+)\.(\d+)\.(\d+)$", git("cat-file", "blob", f"{tree}:{path}").decode())
            if found:
                wanted.append(tuple(map(int, found.groups())))
    if not wanted:
        return "", ""
    version = "go" + ".".join(map(str, max(wanted)))
    try:
        with urllib.request.urlopen("https://go.dev/dl/?mode=json&include=all", timeout=20) as r:
            files = next(x["files"] for x in json.load(r) if x["version"] == version)
        return version, next(f["sha256"] for f in files if f["filename"] == version + ".linux-amd64.tar.gz")
    except (OSError, ValueError, StopIteration):
        return "", ""


def write_package(folder, job, plan):
    folder.mkdir(parents=True)
    env = {"ID": job["id"], "BASE": job["base"], "INPUT": job["input"], "IN": job["in"],
           "OUT": job["out"], "TRANSPORT": job["transport"]}
    env["GO_VERSION"], env["GO_SHA"] = go_release(job["tree"]) if job["family"] == "codex" else ("", "")
    (folder / "job.env").write_text("".join(f"{k}={shlex.quote(v)}\n" for k, v in env.items()))
    (folder / "start.sh").write_text(START)
    (folder / "finish.sh").write_text(FINISH)
    (folder / "task.md").write_text(task_text(job))
    # The adversarial reviewer stays blind to the plan.
    if job["stage"] not in ("adversarial", "checks"):
        (folder / "plan.md").write_text(plan)
    if job["stage"] in ("post_review", "adversarial"):
        shutil.copy(HERE / "adversarial-review.md", folder)
    if job["stage"] == "post_review":
        shutil.copy(HERE / "review.md", folder)
        for name in ("code-review-matt", "thermo-nuclear-code-quality-review"):
            if (SKILLS / name).is_dir():
                shutil.copytree((SKILLS / name).resolve(), folder / "skills" / name)


def package_tree(tree, folder):
    """The input tree plus .cook/, built without touching the user's index."""
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / "index"))
        git("read-tree", tree, env=env)
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            blob = git("hash-object", "-w", "--stdin", data=path.read_bytes()).decode().strip()
            name = ".cook/" + path.relative_to(folder).as_posix()
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}", env=env)
        return git("write-tree", env=env).decode().strip()


def prompt_for(job):
    source = "HEAD"
    fetch = ""
    if job["transport"] == "github":
        source, fetch = "FETCH_HEAD", f"git fetch -q origin {job['in']} && "
    return (f"Cook {job['stage']} {job['id']}. In the {job['slug']} checkout run: `{fetch}"
            f"rm -rf /tmp/.cook && git archive {source} .cook | tar -x -C /tmp && bash /tmp/.cook/start.sh`. "
            "Then read /tmp/.cook/task.md and carry it out to the end without asking questions.")


# --- terminals ------------------------------------------------------------

def tmux(job, *args, data=None):
    return subprocess.run(["tmux", "-L", "cook-" + job["id"], *args], input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode(errors="replace")


def screen(job):
    return tmux(job, "capture-pane", "-p", "-J")


def choose_yes(job):
    """Move a menu to its Yes line and check it is selected before confirming."""
    for _ in range(4):
        if re.search(r"(?m)^\s*[❯>]\s*(?:\d+\.\s*)?Yes\b", screen(job)):
            tmux(job, "send-keys", "Enter")
            return
        tmux(job, "send-keys", "Down")
        time.sleep(0.4)
    raise ValueError("could not answer the launch prompt")


def until(job, pattern, seconds):
    end = time.time() + seconds
    while time.time() < end:
        text = screen(job)
        found = re.search(pattern, text)
        if found:
            return found
        require(not QUOTA.search(text), "quota")
        require(not re.search(r"(?m)^EXIT [1-9]", text), "launch failed: " + tail(text))
        time.sleep(0.5)
    raise ValueError("launch timed out: " + tail(screen(job)))


def tail(text):
    lines = [line.strip() for line in text.splitlines() if re.search(r"\w", line)]
    return " | ".join(lines[-4:])[-400:]


def command(job, scope):
    model, effort, text = job["model"], job["effort"], prompt_for(job)
    if job["family"] == "claude":
        env = ["env", "-u", "CLAUDE_CONFIG_DIR"]
        if scope.get("claudeConfig"):
            env = ["env", "CLAUDE_CONFIG_DIR=" + str(Path(scope["claudeConfig"]).expanduser())]
        if job["transport"] == "bundle":
            env.append("CCR_FORCE_BUNDLE=1")
        return env + ["claude", "--model", model, "--effort", effort, "--cloud", text]
    if job["family"] == "codex":
        return ["codex", "--cloud", "-m", model]
    return ["agy", "--remote-agent", "--project", job["slug"], "--model", f"{model}-{effort}", "-i", text]


def launch(job, scope, folder):
    line = shlex.join(command(job, scope)) + "; echo EXIT $?; sleep 86400"
    tmux(job, "new-session", "-d", "-x", "200", "-y", "60", "-c", str(folder), line)
    if job["family"] == "claude":
        for _ in range(3):
            found = until(job, r"Trust this folder|Upload this repository|claude\.ai/code/(session_\w+)", 90)
            if found[1]:
                job["session"], job["link"] = found[1], "https://claude.ai/code/" + found[1]
                tmux(job, "kill-server")
                return
            # An upload prompt on a GitHub job means GitHub access is missing. Never upload instead.
            require("Upload" not in found[0] or job["transport"] == "bundle", "Claude has no GitHub access to this repo")
            choose_yes(job)
            time.sleep(1.5)
        raise ValueError("Claude never started: " + tail(screen(job)))
    if job["family"] == "codex":
        # /model is ignored until the cloud machine, not the local folder, is on screen.
        until(job, r"· /workspace", 120)
        # --cloud rejects an effort override, so it is set inside the session. Before the first message
        # that choice would overwrite the user's own default in ~/.codex/config.toml.
        tmux(job, "send-keys", "-l", f"Cook {job['stage']} on {job['slug']}. Reply only: ready")
        time.sleep(0.8)
        tmux(job, "send-keys", "Enter")
        until(job, r"Worked for", 90)
        tmux(job, "send-keys", "-l", "/model")
        time.sleep(0.8)
        tmux(job, "send-keys", "Enter")
        until(job, r"Select Model and Effort", 20)
        tmux(job, "send-keys", "Enter")
        menu = until(job, r"Select Reasoning Level[\s\S]*?(\d)\. %s\b" % CODEX_EFFORT[job["effort"]], 20)
        tmux(job, "send-keys", menu[1])
        until(job, r"(?i)changed to %s %s for this session only" % (re.escape(job["model"]), job["effort"]), 20)
        tmux(job, "send-keys", "-l", prompt_for(job))
        time.sleep(0.8)
        tmux(job, "send-keys", "Enter")
        until(job, r"Cook %s %s[\s\S]*(?:esc to interrupt|Worked for)" % (job["stage"], job["id"]), 60)
        return
    found = until(job, r"Do you trust the contents|esc to cancel", 90)
    if found[0].startswith("Do you"):
        choose_yes(job)
        until(job, r"esc to cancel", 90)


# --- operations -----------------------------------------------------------

def launch_folder(job, workspace):
    """A folder of its own, so a provider never sees unpushed work or a real checkout."""
    folder = STATE / "launch" / (job["scope"] + "-" + job["slug"].replace("/", "-"))
    if job["transport"] == "github":
        if not (folder / ".git").exists():
            subprocess.run(["git", "clone", "-q", "--depth", "1", "https://github.com/" + job["slug"] + ".git",
                            str(folder)], check=True)
        return folder
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    pack = git("pack-objects", "--revs", "--stdout", data=job["package"].encode() + b"\n")
    subprocess.run(["git", "init", "-q", "-b", job["out"]], cwd=folder, check=True)
    subprocess.run(["git", "index-pack", "--stdin"], cwd=folder, input=pack, stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["git", "reset", "-q", "--hard", job["package"]], cwd=folder, check=True)
    return folder


def start(request):
    config = json.loads(CONFIG.read_text())
    workspace = str(Path(request["workspace"]).resolve())
    os.chdir(workspace)
    require(request.get("safe") is True, "parent has not marked the task safe")
    stage, family = request["stage"], FAMILIES.get(request["provider"].split("_")[0])
    require(family, "provider has no cloud")
    require("fable" not in request["model"], "Fable is not used")
    require(re.fullmatch(r"[a-z0-9.-]+", request["model"]) and request["effort"] in CODEX_EFFORT, "invalid model")
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip()).resolve()
    remote = git("remote", "get-url", "origin").decode().strip()
    scope = scope_for(common.parent, re.sub(r"//[^/@]*@", "//", remote), config)
    check_route(scope, stage, family, config)
    if scope["transport"] == "github":
        shown = subprocess.check_output(["gh", "api", "repos/" + scope["slug"], "--jq", ".private"]).strip()
        require(shown == b"true", "public repo: the plan would be published")
    base, head = rev(request["base"] + "^{commit}"), rev("HEAD")
    require(git("merge-base", base, head).decode().strip() == base, "base is not in this branch")
    tree = snapshot()
    check_files(tree)
    plan = ""
    if stage not in ("adversarial", "checks"):
        plan = clean_plan(Path(request["handoff"]).read_text(), workspace)

    key = secrets.token_hex(6)
    job = {"id": key, "status": "starting", "stage": stage, "family": family, "model": request["model"],
           "effort": request["effort"], "scope": scope["name"], "slug": scope["slug"], "transport": scope["transport"],
           "workspace": workspace, "head": head, "tree": tree, "sourceBase": base, "handoff": request.get("handoff"),
           "in": f"cook/{key}-in", "out": f"cook/{key}-out", "started": time.time(),
           "deadline": time.time() + request.get("timeout", TIMEOUT)}
    # A bundle gets the trees only, never the repository's history.
    job["base"] = base if scope["transport"] == "github" else commit(rev(base + "^{tree}"), None, "base")
    parent = job["base"]
    if request.get("fixJob"):
        before = load(request["fixJob"])
        require(before["workspace"] == workspace, "fix job belongs to another workspace")
        parent = job["fixBase"] = commit(before["tree"], parent, "before the fix")
    job["input"] = commit(tree, parent, "cook input " + key)
    limits = config.get("limits", {"perProvider": 2, "total": 6})
    if not reserve(job, limits, request.get("waitSlot", 3600)):
        return {"route": "busy", "reason": "no cloud slot"}
    try:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "cook"
            write_package(folder, job, plan)
            job["package"] = commit(package_tree(tree, folder), job["input"], "cook package " + key)
        save(job)
        if job["transport"] == "github":
            git("push", "-q", "origin", f"{job['package']}:refs/heads/{job['in']}")
        with locked("launch-" + job["scope"] + "-" + job["slug"].replace("/", "-")):
            launch(job, scope, launch_folder(job, workspace))
        job["status"] = "running"
        save(job)
    except Exception as e:
        fail(job, str(e))
        return {"route": "failed", "id": key, "reason": job["reason"]}
    return {"route": "cloud", "id": key, "link": job.get("link"), "stage": stage, "model": job["model"]}


def fail(job, reason):
    job.update(status="failed", reason=reason[:500], quota=reason == "quota", screen=screen(job)[-4000:])
    tmux(job, "kill-server")
    save(job)


def remote_sha(job, branch):
    os.chdir(job["workspace"])
    return git("ls-remote", "origin", "refs/heads/" + branch).decode().split("\t")[0]


def events(job, limit, pages):
    """Tool output read back verbatim. Only the account that owns the session can read it."""
    config = json.loads(CONFIG.read_text())["scopes"][job["scope"]]
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(Path(config["claudeConfig"]).expanduser()))
    ask = (f"Load mcp__claude-code-remote__list_events with ToolSearch and call it for session {job['session']} with "
           f"limit {limit}. Then page back with before_id set to the previous page's first id, same limit, until you have "
           f"made {pages} calls or there are no more pages. Reply only DONE.")
    out = subprocess.run(["claude", "-p", ask, "--model", "claude-haiku-5-5", "--allowedTools",
                          "ToolSearch,mcp__claude-code-remote__list_events", "--output-format", "stream-json", "--verbose"],
                         env=env, cwd=STATE, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=300).stdout
    return tool_text(out.decode(errors="replace"))


def tool_text(stream):
    text = []
    for line in stream.splitlines():
        try:
            content = json.loads(line).get("message", {}).get("content")
        except (ValueError, AttributeError):
            continue
        for item in content if isinstance(content, list) else []:
            if item.get("type") == "tool_result":
                body = item["content"]
                text.append(body if isinstance(body, str) else "\n".join(i.get("text", "") for i in body))
    return "\n".join(text)


def done_line(job, text):
    return re.search(r"(?m)^\s*COOK_DONE %s ([a-f0-9]{64}) (\d+)\s*$" % job["id"], text)


def unpack(text, sha, count):
    require(0 < count <= MAX_PARTS, "result too large, open the session")
    parts = {int(m[1]): re.sub(r"\s", "", m[2]) for m in
             re.finditer(r"(?m)^\s*PART (\d+)\s*\n([A-Za-z0-9+/=\s]+?)\n\s*PART_END", text)}
    require(all(n in parts for n in range(count)), "missing result parts")
    data = base64.b64decode("".join(parts[n] for n in range(count)), validate=True)
    require(hashlib.sha256(data).hexdigest() == sha, "result checksum mismatch")
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        return t.extractfile("patch").read(), t.extractfile("report.md").read().decode()


def wait(key):
    job = load(key)
    require(job["status"] in ("running", "done"), "job is " + job["status"])
    pause = 30 if job["transport"] == "github" else 120
    while job["status"] == "running":
        try:
            if job["transport"] == "github":
                job["result"] = remote_sha(job, job["out"])
            else:
                found = done_line(job, events(job, 10, 1))
                if found:
                    text = events(job, 5, int(found[2]) // 2 + 4)
                    patch, report = unpack(text, found[1], int(found[2]))
                    (STATE / (key + ".patch")).write_bytes(patch)
                    (STATE / (key + ".md")).write_text(report)
                    job["result"] = found[1]
        except (subprocess.SubprocessError, ValueError) as e:
            job["lastError"] = str(e)[:300]     # A dropped connection or half-printed result: look again.
        if job.get("result"):
            job["status"] = "done"
            tmux(job, "kill-server")
            save(job)
        elif job["family"] != "claude" and QUOTA.search(screen(job)):
            fail(job, "quota")
        elif time.time() > job["deadline"]:
            fail(job, "timed out. " + job.get("lastError", ""))
        else:
            time.sleep(pause)
    return {k: job.get(k) for k in ("id", "status", "stage", "reason", "quota", "result", "link")}


def collect(key):
    job = load(key)
    require(job["status"] == "done", "job is " + job["status"])
    os.chdir(job["workspace"])
    report_path = STATE / (key + ".md")
    if job["transport"] == "github":
        git("fetch", "-q", "origin", "refs/heads/" + job["out"])
        require(rev("FETCH_HEAD") == job["result"], "result branch moved")
        require(git("rev-list", "--parents", "-n1", job["result"]).decode().split()[1:] == [job["input"]],
                "result is not built on the input")
        report_path.write_bytes(git("log", "-1", "--format=%B", job["result"]))
        patch = git("diff", "--no-ext-diff", "--no-textconv", "--binary", "--full-index", job["input"], job["result"])
    else:
        patch = (STATE / (key + ".patch")).read_bytes()
    out = {"id": key, "report": str(report_path), "tree": job["tree"], "bytes": len(patch)}
    if job["stage"] not in WRITES:
        # A reviewer or checker never changes code.
        require(not patch, "read-only stage changed files: discard this result")
    elif not job.get("applied"):
        require(rev("HEAD") == job["head"] and snapshot() == job["tree"], "workspace changed since dispatch")
        if patch:
            git("apply", "--check", "--binary", "-", data=patch)
            git("apply", "--binary", "-", data=patch)
        out["tree"] = snapshot()
        check_files(out["tree"])
        job["applied"] = out["tree"]
    save(job)
    return out


def clean(key):
    """Removes only this job's branches, and only while they hold what this job put there."""
    job = load(key)
    require(job["status"] in ("done", "failed"), "job is " + job["status"])
    require(job["status"] == "failed" or job["stage"] not in WRITES or job.get("applied"), "result not collected")
    tmux(job, "kill-server")
    kept = []
    if job["transport"] == "github":
        for branch, known in ((job["in"], job.get("package")), (job["out"], job.get("result"))):
            sha = remote_sha(job, branch)
            if sha and sha == known:
                git("push", "-q", f"--force-with-lease=refs/heads/{branch}:{sha}", "origin", ":refs/heads/" + branch)
            elif sha:
                kept.append(branch)
    else:
        shutil.rmtree(STATE / "launch" / (job["scope"] + "-" + job["slug"]), ignore_errors=True)
    job["cleaned"] = True
    save(job)
    return {"id": key, "keptBranches": kept, "session": job.get("link"),
            "deleteSession": job["transport"] == "bundle"}


def runs():
    path = STATE / "runs.txt"
    return path.read_text().split("\n")[:-1] if path.exists() else []


def record(handoff):
    """One successful cloud run per handoff. Five on own repos make cloud the default for auto."""
    with locked("runs"):
        if handoff not in runs():
            with (STATE / "runs.txt").open("a") as f:
                f.write(handoff + "\n")
    return mode()


def mode():
    need = json.loads(CONFIG.read_text()).get("defaultAfterRuns", 5)
    return {"auto": "cloud" if len(runs()) >= need else "mac", "runs": len(runs()), "needed": need}


def main():
    sys.stdout.reconfigure(line_buffering=True)
    op, args = sys.argv[1], sys.argv[2:]
    if op == "start":
        try:
            result = start(json.loads(args[0]))
        except (ValueError, OSError, KeyError, subprocess.SubprocessError) as e:
            result = {"route": "local", "reason": str(e)}
    else:
        result = {"wait": wait, "collect": collect, "clean": clean, "record": record, "mode": mode}[op](*args)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
