"""Deterministic archetype selection for an intake transform cluster."""


def pick_cluster_agent_type(buildable_op_kinds: list[str], known_agent_types: tuple[str, ...]) -> str:
    if buildable_op_kinds == ["extract"]:
        chosen = "extractor"
    elif "reconcile" in buildable_op_kinds:
        chosen = "reconcile"
    else:
        chosen = "transform"
    if chosen not in known_agent_types:
        return "transform" if "transform" in known_agent_types else (known_agent_types[0] if known_agent_types else "transform")
    return chosen
