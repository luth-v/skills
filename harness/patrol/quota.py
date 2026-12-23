"""Read local usage snapshots only. Exit nonzero to skip scheduled work."""
from datetime import datetime
from functools import partial
import json
import sys
import time
from pathlib import Path


def available(root, provider, now):
    snapshot = json.loads((root / (provider + ".json")).read_text())
    age = now - snapshot["limitsFetchedAt"] / 1000
    if not (snapshot["ready"] and not snapshot["limitsStale"] and 0 <= age <= 1800):
        return False
    limits = snapshot["limits"]
    return bool(limits) and all(0 <= item["percent"] < 0.90 for item in limits)


def _rate_limited(path, now):
    """True while the usage reader is backing off, with slack for its next poll."""
    try:
        backoff = json.loads(path.with_name(path.stem + ".backoff.json").read_text())
        return now < datetime.fromisoformat(backoff["until"]).timestamp() + 600
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _cooling_down(cooldowns, seat, now):
    """True while a recorded usage limit is unexpired; an unreadable record counts."""
    if not cooldowns.exists():
        return False
    entry = json.loads(cooldowns.read_text()).get(seat)
    return bool(entry) and now < datetime.fromisoformat(entry["resetsAt"]).timestamp()


def _snapshot_ok(path, now):
    entry = json.loads(path.read_text())["snapshot"]
    age = now - datetime.fromisoformat(entry["fetchedAt"]).timestamp()
    if entry.get("error") or age < 0:
        return False
    if age <= 1800:
        cap = 0.9
    elif age <= 6 * 3600 and _rate_limited(path, now):
        cap = 0.5  # Stale only because usage reads are blocked: want more headroom.
    else:
        return False
    metrics = entry["metrics"]
    keys = [k for k in ("session", "weekly") if k in metrics]
    return "weekly" in metrics and all(
        0 <= metrics[k]["used"] < cap * metrics[k]["limit"] for k in keys
    )


def seat_available(root, seat, now, cooldowns):
    if _cooling_down(cooldowns, seat, now):
        return False
    if seat == "claudeAgent":
        return _snapshot_ok(root / "claude.json", now)
    labels = {"claudeAgent_amy": ("amy", "amanah"), "claudeAgent_mkr": ("mkr", "mekari")}
    for path in root.glob("claude:????????.json"):
        label = json.loads(path.read_text())["snapshot"]["label"].lower()
        if any(tag in label for tag in labels[seat]):
            return _snapshot_ok(path, now)
    return False


def main():
    """Check each named provider (agy, codex) or Claude seat; default agy and codex."""
    home = Path.home()
    for name in sys.argv[1:] or ("agy", "codex"):
        if name in ("agy", "codex"):
            root, label = home / ".local/state/omarchy/agents/usage", name
            check = available
        else:
            label = "Claude" if name == "claudeAgent" else "project Claude"
            root = home / ".cache/openusage-omarchy/snapshots"
            cooldowns = home / ".local/state/claude-quota-cooldown.json"
            check = partial(seat_available, cooldowns=cooldowns)
        try:
            if check(root, name, time.time()):
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        print(f"idle: quota unavailable ({label})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
