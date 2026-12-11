"""JSE01/02 bounded semantic projection, no model-owned state or authority.

The experimental switch is server-owned. Until JSE04, legacy escalation
still exists; this switch alone is not an independent-runtime guarantee.
"""
from __future__ import annotations

import os


def enabled() -> bool:
    return os.getenv("EDEN_JSE_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


def action_record(package, action_id: str) -> dict:
    """Project reviewed labels and actual typed effects; never invent synonyms."""
    rule = package.actions[action_id]

    def attr(key):
        spec = package.attributes.get(key)
        return {"id": key, "label": spec.label if spec else key,
                "unit": spec.unit if spec else None}

    def effect(item):
        return {"role": item.role, "attribute": attr(item.attribute),
                "operation": item.op, "value": item.value}

    def condition(item):
        return {"role": item.role, "attribute": attr(item.attribute),
                "comparison": item.op, "value": item.value}

    record = {"id": action_id, "label": rule.label, "minutes": rule.minutes,
              "target_required": rule.requires_target, "same_location": rule.same_location,
              "conditions": [condition(x) for x in rule.conditions],
              "costs": [effect(x) for x in rule.costs],
              "success_effects": [effect(x) for x in rule.success_effects],
              "failure_effects": [effect(x) for x in rule.failure_effects],
              "success_percent": rule.success_percent,
              "parameters": "fixed reviewed action; no new quantities, targets or timing"}
    work = rule.objective_work
    if work is not None:
        record["work"] = {"kind": work.kind, "output": attr(work.output_attribute),
                          "base_rate": work.base_rate,
                          "inputs": [{"attribute": attr(x.attribute), "amount": x.amount}
                                     for x in work.inputs]}
    return record


def template_record(template) -> dict:
    """Existing finite URC dimension, including the native field identity."""
    return {"template_id": template.id, "family": template.family,
            "scope": template.scope, "field_path": ".".join(template.path),
            "description": template.description,
            "options": [{"id": k, "label": label, "value": value}
                        for k, label, value in template.options]}


# Classification must independently authorize the *intent*, not execution.
INTENT_CRITERIA = {
    "execute": "玩家当前明确要求实际执行一个自身的单步行动；不是询问、计划、假设或叙述",
    "nonexecution": "询问、考虑、计划、条件、否定、叙述、引述他人或不要求当前实际行动",
    "uncertain": "意图不明确或超出单步行动，不能确认执行",
}
