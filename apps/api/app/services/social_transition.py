"""F3 bridge: accept JEV intents without introducing the F4 coordinator."""

from app.compat.legacy_runtime import (
    project_runtime_metadata_to_legacy_state,
    runtime_metadata_from_legacy_state,
)
from app.domain.runtime import SessionRuntimeMetadata
from app.schemas import WorldDefinition, WorldState
from app.services.jev_simulation import propose_jev_social_simulation
from app.services.jev_port import JevDecisionPort
from app.services.event_dispatcher import EventDispatcher
from app.services.state_transition import StateTransitionService
from app.services.routing_telemetry import record


async def run_jev_social_simulation(
    world: WorldDefinition,
    previous_state: WorldState,
    next_state: WorldState,
    turn_index: int,
    *,
    runtime_metadata: SessionRuntimeMetadata | None = None,
    jev_client: JevDecisionPort | None = None,
    dispatcher: EventDispatcher | None = None,
    accepted_npc_claim_events: list[str] | None = None,
) -> tuple[WorldState, list[str]]:
    """Keep proposal generation, authoritative acceptance and runtime projection separate."""
    runtime = (
        runtime_metadata if runtime_metadata is not None
        else runtime_metadata_from_legacy_state(next_state)
    )
    options = {}
    if jev_client is not None:
        options["jev_client"] = jev_client
    if dispatcher is not None:
        options["dispatcher"] = dispatcher
    proposal = await propose_jev_social_simulation(
        world, previous_state, next_state, turn_index, runtime_metadata=runtime, **options,
    )
    if proposal is None:
        record("background_batch", "not_evaluated")
        return next_state, []
    acceptance_options = {"accepted_npc_claim_events": accepted_npc_claim_events} if accepted_npc_claim_events is not None else {}
    state, warnings = StateTransitionService.apply_social_proposal(
        world, next_state, proposal, previous_state=previous_state, **acceptance_options,
    )
    # The evaluation watermark is batch bookkeeping, not success of its actions.
    evaluated = (next_state.last_jev_evaluation_turn < turn_index
                 and state.last_jev_evaluation_turn == turn_index)
    record("background_batch", "accepted" if evaluated else "rejected")
    prior_ids = {event.id for event in next_state.events}
    record("background_events", "retained", sum(
        event.turn_index == turn_index and event.id not in prior_ids for event in state.events
    ))
    return project_runtime_metadata_to_legacy_state(state, runtime), warnings
