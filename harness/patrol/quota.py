"""Read local usage snapshots only. Exit nonzero to skip scheduled work."""
from datetime import datetime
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


def seat_available(root, seat, now):
    labels = {"claudeAgent_amy": ("amy", "amanah"), "claudeAgent_mkr": ("mkr", "mekari")}
    for path in root.glob("claude:????????.json"):
        entry = json.loads(path.read_text())["snapshot"]
        if not any(tag in entry["label"].lower() for tag in labels[seat]):
            continue
        age = now - datetime.fromisoformat(entry["fetchedAt"]).timestamp()
        if entry.get("error") or not 0 <= age <= 1800:
            continue
        metrics = entry["metrics"]
        return all(0 <= metrics[k]["used"] < 0.9 * metrics[k]["limit"]
                   for k in ("session", "weekly"))
    return False


def main():
    if len(sys.argv) > 1:
        root = Path.home() / ".cache/openusage-omarchy/snapshots"
        try:
            if seat_available(root, sys.argv[1], time.time()):
                return 0
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        print("idle: quota unavailable (project Claude)")
        return 1
    root = Path.home() / ".local/state/omarchy/agents/usage"
    for provider in ("agy", "codex"):
        try:
            if available(root, provider, time.time()):
                continue
        except (OSError, ValueError, KeyError, TypeError):
            pass
        print(f"idle: quota unavailable ({provider})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
