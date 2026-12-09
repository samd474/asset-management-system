"""Decisions made during a sync, kept apart from the database code that acts on them."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone

NEVER = datetime(1970, 1, 1, tzinfo=timezone.utc)


def dedupe_devices(devices, ambiguous_within=timedelta(days=7)):
    """Collapse records sharing a serial to the one that checked in most recently.

    Re-imaging a machine leaves its old Intune record behind, so duplicates are
    normal. Two that are *both* recently active are not: those are returned as
    ambiguous (kept, loser) pairs for a person to look at.
    """
    groups, winners, ambiguous = defaultdict(list), [], []
    for device in devices:
        if device["serial"]:
            groups[device["serial"]].append(device)
        else:
            winners.append(device)
    for group in groups.values():
        group.sort(key=lambda d: (d["last_sync_at"] or NEVER, d["intune_id"]), reverse=True)
        best = group[0]
        winners.append(best)
        for other in group[1:]:
            if best["last_sync_at"] and other["last_sync_at"] \
                    and best["last_sync_at"] - other["last_sync_at"] <= ambiguous_within:
                ambiguous.append((best, other))
    return winners, ambiguous


def safe_to_mark_missing(known, missing, limit=0.3, floor=10):
    """Circuit breaker: refuse to mark a large share of the estate missing at once.

    A lost permission or a changed filter looks just like a mass deletion.
    """
    return missing < floor or missing <= known * limit


def csv_safe(value):
    """Stop spreadsheet apps running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
