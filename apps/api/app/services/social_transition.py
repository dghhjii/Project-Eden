"""F3 bridge: accept JEV intents without introducing the F4 coordinator."""

from app.compat.legacy_runtime import (
    project_runtime_metadata_to_legacy_state,
    runtime_metadata_from_legacy_state,
)
from app.domain.runtime import SessionRuntimeMetadata
from app.schemas import WorldDefinition, WorldState
from app.services.jev_simulation import propose_jev_social_simulation
from app.services.jev_port import JevDecisionPort
from app.services.state_transition import StateTransitionService


async def run_jev_social_simulation(
    world: WorldDefinition,
    previous_state: WorldState,
    next_state: WorldState,
    turn_index: int,
    *,
    runtime_metadata: SessionRuntimeMetadata | None = None,
    jev_client: JevDecisionPort | None = None,
) -> tuple[WorldState, list[str]]:
    """Keep proposal generation, authoritative acceptance and runtime projection separate."""
    runtime = (
        runtime_metadata if runtime_metadata is not None
        else runtime_metadata_from_legacy_state(next_state)
    )
    # Keep default invocation compatible with existing adapters and fake hooks.
    if jev_client is None:
        proposal = await propose_jev_social_simulation(
            world, previous_state, next_state, turn_index, runtime_metadata=runtime,
        )
    else:
        proposal = await propose_jev_social_simulation(
            world, previous_state, next_state, turn_index, runtime_metadata=runtime,
            jev_client=jev_client,
        )
    if proposal is None:
        return next_state, []
    state, warnings = StateTransitionService.apply_social_proposal(world, next_state, proposal)
    return project_runtime_metadata_to_legacy_state(state, runtime), warnings
