"""Asset lifecycle rules. No Django imports, so these are trivially testable."""

# "assigned" is absent as a target on purpose: the only way in is a check-out,
# which also records who has the asset.
TRANSITIONS = {
    "ordered": {"in_stock"},
    "in_stock": {"active", "in_repair", "lost", "retired"},
    "active": {"in_stock", "in_repair", "lost", "retired"},
    "assigned": {"in_repair", "lost"},
    "in_repair": {"in_stock", "retired"},
    "lost": {"in_stock", "retired"},
    "retired": {"in_stock", "disposed"},
    "disposed": set(),
}


def allowed(status):
    return sorted(TRANSITIONS.get(status, ()))


def can_move(current, target):
    return target in TRANSITIONS.get(current, ())
