#!/usr/bin/env python3
"""Props Placement & Stagehand Crew State Machine (props-stagehand-crew module).

Validates prop & wireless mic transitions across timeline steps:
  - Enforces zero teleportation (a prop cannot jump zones without a crew/actor move).
  - Enforces zero cross-wing jumps (backstage_left <-> backstage_right requires an
    explicit offstage crossover or on-stage carry, never instant cross-wing swap).
  - Generates per-crew Stagehand Mobile Cues with configurable advance lead_steps.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

VALID_ZONES = (
    "backstage_left",
    "stage_left",
    "center",
    "stage_right",
    "backstage_right",
)

LEFT_ZONES = {"backstage_left", "stage_left"}
RIGHT_ZONES = {"backstage_right", "stage_right"}


@dataclass
class PropTransitionError:
    step_id: str
    prop_id: str
    reason: str


def validate_prop_transitions(
    initial_presets: dict[str, str],
    timeline: list[dict[str, Any]],
) -> list[PropTransitionError]:
    """Validate that every prop move across `timeline` obeys physical stage rules."""
    errors: list[PropTransitionError] = []
    positions = dict(initial_presets)

    for prop_id, zone in positions.items():
        if zone not in VALID_ZONES:
            errors.append(PropTransitionError("PRESET", prop_id, f"Invalid zone '{zone}'"))

    for step in timeline:
        step_id = str(step.get("id", "?"))
        for move in step.get("prop_moves", []):
            prop_id = str(move.get("prop_id", ""))
            to_zone = str(move.get("to_zone", ""))
            carrier = str(move.get("carrier", "")).strip()

            if prop_id not in positions:
                errors.append(
                    PropTransitionError(step_id, prop_id, "Prop appeared without initial preset")
                )
                continue
            if to_zone not in VALID_ZONES:
                errors.append(PropTransitionError(step_id, prop_id, f"Invalid target '{to_zone}'"))
                continue

            from_zone = positions[prop_id]
            if from_zone != to_zone and not carrier:
                errors.append(
                    PropTransitionError(
                        step_id,
                        prop_id,
                        f"Teleportation: moved {from_zone} -> {to_zone} without carrier/crew",
                    )
                )

            # Backstage left <-> backstage right instant jump without passing on-stage
            if (from_zone == "backstage_left" and to_zone == "backstage_right") or (
                from_zone == "backstage_right" and to_zone == "backstage_left"
            ):
                if not move.get("crossover_ok", False):
                    errors.append(
                        PropTransitionError(
                            step_id,
                            prop_id,
                            f"Cross-wing jump: {from_zone} -> {to_zone} without crossover_ok",
                        )
                    )

            positions[prop_id] = to_zone

    return errors


def build_stagehand_cues(
    initial_presets: dict[str, str],
    timeline: list[dict[str, Any]],
    lead_steps: int = 2,
) -> list[dict[str, Any]]:
    """Generate advance-warning Stagehand Mobile Cues for each prop_move."""
    cues: list[dict[str, Any]] = []
    positions = dict(initial_presets)

    for idx, step in enumerate(timeline):
        for move in step.get("prop_moves", []):
            prop_id = str(move.get("prop_id", ""))
            from_zone = positions.get(prop_id, "unknown")
            to_zone = str(move.get("to_zone", ""))
            warn_idx = max(0, idx - lead_steps)
            warn_step = timeline[warn_idx]
            cues.append(
                {
                    "target_step_idx": idx,
                    "target_step_id": step.get("id", f"S{idx + 1}"),
                    "warn_step_idx": warn_idx,
                    "warn_step_id": warn_step.get("id", f"S{warn_idx + 1}"),
                    "crew": move.get("carrier", "Stagehand"),
                    "prop_id": prop_id,
                    "prop_name": move.get("prop_name", prop_id),
                    "from_zone": from_zone,
                    "to_zone": to_zone,
                    "note": move.get("note", ""),
                }
            )
            positions[prop_id] = to_zone

    return cues
