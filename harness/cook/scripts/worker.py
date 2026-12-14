"""Cook worktree snapshots. Only Git objects reachable from the input tree travel."""
import base64
import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

SERVE_SECONDS = 3600


def require(ok, error):
    if not ok:
        raise ValueError(error)


def git(*args, data=None, env=None):
    return subprocess.run(["git", *args], input=data, stdout=subprocess.PIPE,
                          env=env, check=True).stdout


def rev(name):
    return git("rev-parse", "--verify", name).decode().strip()


def snapshot():
    # Preserve the real index, including any split staged/unstaged edits.
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / "index"))
        git("read-tree", git("write-tree").decode().strip(), env=env)
        git("add", "-A", "--", ".", env=env)
        return git("write-tree", env=env).decode().strip()


def check_files(tree):
    for row in git("ls-tree", "-rz", tree).split(b"\0"):
        if not row:
            continue
        mode, path = row.split(b"\t", 1)
        require(not mode.startswith(b"160000"), "submodule needs local execution")
        if mode.startswith(b"120000"):
            target = git("cat-file", "blob", mode.split()[-1].decode())
            require(not os.path.isabs(target) and
                    os.path.normpath(os.path.join(os.path.dirname(path), target)).split(b"/")[0]
                    not in (b"..", b".git"), "external link needs local execution")
        name = path.split(b"/")[-1].lower()
        if name.endswith(b".pem"):
            blob = git("cat-file", "blob", mode.split()[-1].decode())
            require(b"-----BEGIN CERTIFICATE-----" in blob and b"PRIVATE KEY" not in blob,
                    "sensitive filename, keep local")
            continue
        require(not (name in (b".env", b".netrc", b".npmrc", b".git-credentials")
                     or name.endswith((b".key", b".p12"))
                     or (name.startswith(b".env.") and name not in
                         (b".env.example", b".env.sample", b".env.template"))),
                "sensitive filename, keep local")


def root(allow_scratch=False):
    top = Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve()
    require(top == Path.cwd().resolve()
            and (Path(".git").is_file() or (allow_scratch and Path(".git").is_dir())),
            "expected isolated worker checkout")


def has_head():
    return subprocess.run(["git", "rev-parse", "--verify", "HEAD"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def digest(data):
    return hashlib.sha256(data).hexdigest()


def start():
    with zipfile.ZipFile(sys.argv[0]) as z:
        job = json.loads(z.read("job.json"))
        if job.get("scratch"):
            require(not any(Path.cwd().iterdir()), "nonempty scratch directory")
            git("init", "-qb", job["branch"])
        else:
            root()
            require(git("branch", "--show-current").decode().strip() == job["branch"],
                    "wrong worker branch")
            require(not git("status", "--porcelain", "--ignored"), "nonempty worker")
        git("index-pack", "--stdin", data=z.read("tree.pack"))
        tree = job["tree"]
        check_files(tree)
        if job.get("scratch"):
            git("read-tree", "--reset", "-u", tree)
        else:
            # Only the index and files of this disposable worktree change. Its
            # branch stays at the original Mac commit for safe retirement.
            git("read-tree", "-m", "-u", "HEAD", tree)
        require(snapshot() == tree, "input tree mismatch")
        state = Path(sys.argv[0]).resolve().parent
        job["root"] = str(Path.cwd().resolve())
        if not job.get("scratch"):
            job["head"] = rev("HEAD")
        (state / "state.json").write_text(json.dumps(job))
        plan = z.read("plan.md").decode().replace(job["workspace"], str(Path.cwd().resolve()))
        proto_members = [n for n in z.namelist() if n.startswith("prototype/") and not n.endswith("/")]
        if proto_members:
            proto_root = (state / "prototype").resolve()
            for name in proto_members:
                dest = (state / name).resolve()
                require(proto_root in dest.parents, "unsafe prototype path")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(name))
            if job.get("prototypeDir"):
                plan = plan.replace(job["prototypeDir"], str(proto_root))
        (state / "plan.md").write_text(plan)
        print("READY", tree, state / "plan.md")


def patch(job):
    is_scratch = bool(job.get("scratch"))
    root(allow_scratch=is_scratch)
    require(str(Path.cwd().resolve()) == job["root"]
            and git("branch", "--show-current").decode().strip() == job["branch"],
            "worker checkout changed")
    if is_scratch:
        require(not has_head(), "worker committed in scratch checkout")
    else:
        require(rev("HEAD") == job["head"], "worker checkout changed")
    tree = snapshot()
    check_files(tree)
    return git("diff", "--no-ext-diff", "--no-textconv", "--binary", "--full-index",
               "--src-prefix=a/", "--dst-prefix=b/", job["tree"], tree)


def serve(state, token):
    """One patch, on loopback only, behind an unguessable path. Linux reads it through the bridge."""
    body = state / "patch.b64"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/" + token or not body.exists():
                self.send_error(404)
                return
            data = body.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=us-ascii")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 1
    port = state / "serve.port"
    port.with_suffix(".tmp").write_text(str(server.server_port))
    port.with_suffix(".tmp").replace(port)
    deadline = time.monotonic() + SERVE_SECONDS
    while body.exists() and time.monotonic() < deadline:
        server.handle_request()


def finish(job, state):
    data = patch(job)
    encoded = base64.b64encode(gzip.compress(data)).decode()
    require(len(data) <= 4 * 1024**2 and len(encoded) <= 1000000,
            "large patch: retain worker for manual recovery")
    token = secrets.token_hex(16)
    (state / "serve.port").unlink(missing_ok=True)
    (state / "patch.b64").write_text(encoded)
    subprocess.Popen([sys.executable, str(Path(sys.argv[0]).resolve()), "serve", token],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(100):
        if (state / "serve.port").exists():
            print("COOK_READY", job["id"], digest(data), (state / "serve.port").read_text(), token)
            return
        time.sleep(0.1)
    raise ValueError("patch server did not start")


def clean(job, expected, state):
    require(digest(patch(job)) == expected, "uncollected changes on Mac")
    for name in ("patch.b64", "serve.port"):
        (state / name).unlink(missing_ok=True)
    require(not git("diff", "--name-only", "--diff-filter=U"), "conflicts")
    require(not git("ls-files", "--other", "--ignored", "--exclude-standard"),
            "ignored files present, inspect before cleanup")
    if job.get("scratch"):
        cwd = Path.cwd().resolve()
        require(str(cwd) == job["root"], "worker checkout changed")
        for entry in list(cwd.iterdir()):
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        require(not any(cwd.iterdir()), "worker not clean")
        print("CLEAN", job["branch"])
        return
    git("add", "-A", "--", ".")
    require(digest(patch(job)) == expected, "worker changed during cleanup")
    git("restore", "--staged", "--worktree", "--source=HEAD", "--", ".")
    require(not git("status", "--porcelain", "--ignored"), "worker not clean")
    print("CLEAN", job["branch"])


if __name__ == "__main__":
    state = Path(sys.argv[0]).resolve().parent
    if sys.argv[1] == "start":
        start()
    elif sys.argv[1] == "serve":
        serve(state, sys.argv[2])
    else:
        job = json.loads((state / "state.json").read_text())
        if sys.argv[1] == "finish":
            finish(job, state)
        elif sys.argv[1] == "clean":
            clean(job, sys.argv[2], state)
        else:
            raise ValueError("unknown worker operation")
