"""Lightweight rendering-only identities for accepted dynamically activated actors/places."""
from app.schemas import CharacterProfile, WorldLocation
from app.services.npl3_spawn import project_world
from app.services.npl3_mechanism import player
from app.services.ui_actions import _known_locations


def project(world,state,*,all_information=False):
    native_characters={c.id for c in world.world_bible.characters}
    native_locations={l.id for l in world.world_bible.locations}
    projected=project_world(world,state)
    owner=player(projected)
    out={"revision":state.turn_index,"all_information":all_information,"characters":[],"locations":[]}
    if not owner and not all_information:
        return out
    present={p.character_id for p in state.npc_presence if state.current_location_id and p.location_id==state.current_location_id}
    known=present|{r.character_id for r in state.relationships}
    for event in state.events:
        if owner in event.known_by_character_ids:
            known.update(event.participant_character_ids)
            for ref in [event.actor_ref,*event.target_refs]:
                if ref and ref.kind=="character":
                    known.add(ref.id)
    for c in projected.world_bible.characters:
        if c.id in native_characters or not all_information and c.id not in known:
            continue
        visible=all_information or c.id in present
        # Render identity only. The full dossier remains separately filtered.
        profile=CharacterProfile(id=c.id,name=c.name,role=c.role if visible else "",
            appearance=c.appearance if visible else "",goals=c.goals if all_information else [])
        out["characters"].append(profile.model_dump(mode="json"))
    locations=_known_locations(projected,state,owner) if owner else set()
    for l in projected.world_bible.locations:
        if l.id in native_locations or not all_information and l.id not in locations:
            continue
        profile=WorldLocation(id=l.id,name=l.name,
            description=l.description if all_information or l.id==state.current_location_id or l.id in state.explored_location_ids else "")
        out["locations"].append(profile.model_dump(mode="json"))
    return out
