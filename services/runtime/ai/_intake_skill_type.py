"""Deterministic skill_type selection for an intake transform cluster."""


def pick_cluster_skill_type(buildable_op_kinds: list[str], known_skill_types: tuple[str, ...]) -> str:
    if buildable_op_kinds == ["extract"]:
        chosen = "extractor"
    elif "reconcile" in buildable_op_kinds:
        chosen = "reconcile"
    else:
        chosen = "transform"
    if chosen not in known_skill_types:
        return "transform" if "transform" in known_skill_types else (known_skill_types[0] if known_skill_types else "transform")
    return chosen
