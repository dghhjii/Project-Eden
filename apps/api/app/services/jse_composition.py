"""Explicit ordered combination planning, using only existing U11 admission."""
import re
from hashlib import sha256
from app.services.jse_semantics import enabled
from app.services.ure_recipe_admission import admit_recipe_proposal
from app.services.ure_recipe_consumer import serialize_admitted_recipe
from app.services.ure_recipe_dependencies import build_recipe_dependencies
from app.services.ure_dynamic_recipe import _catalog,player_actor
from app.services.world_profile import resolve_world_profile

PREFIX="组合方案"
# Quote every exact reviewed action. No inferred repeat, target or amount.
_STEP=r"「([^「」\r\n]{1,100})」"
_SEQUENCE=re.compile(rf"组合方案[：:]先{_STEP}(?:，再{_STEP})+")
_STEPS=re.compile(_STEP)


def explicit_plan(text):
    return enabled() and text.strip().startswith((PREFIX+"：",PREFIX+":"))


def plan_view(request, *, saved):
    text=request.player_action.strip().rstrip("。")
    if len(text)>180 or not _SEQUENCE.fullmatch(text):
        return None
    labels=_STEPS.findall(text)
    if not 2<=len(labels)<=12:
        return None
    world,state=request.world,request.world_state
    try:
        actor=player_actor(world)
        package=resolve_world_profile(world.world_bible).rule_package
        if package is None:
            return None
        caps=_catalog(world,state,package,actor)
        ids=[]
        for label in labels:
            # Check the entire reviewed domain for ambiguous names, not just
            # the presently eligible subset.
            matches=[key for key,rule in package.actions.items() if rule.label==label]
            if len(matches)!=1 or matches[0] not in caps:
                return None
            ids.append(matches[0])
        nodes=[{"node_id":f"step_{i}","capability_id":key,"repeat":1}
               for i,key in enumerate(ids)]
        payload={"version":2,"recipe_id":"jse_"+sha256(text.encode()).hexdigest()[:24],
                 "nodes":nodes,"edges":[[a["node_id"],b["node_id"]]
                                         for a,b in zip(nodes,nodes[1:])]}
        admitted=admit_recipe_proposal(payload,source="explicit-player-sequence",registered_capabilities=caps)
        deps=build_recipe_dependencies(world,state,actor_key=actor,
            scope=("saved" if saved else "ephemeral",str(world.id)),capabilities=caps)
        view=serialize_admitted_recipe(admitted)
        view.update(dependency_commitment=deps.commitment(),revision=state.turn_index)
        return view
    except (ValueError,TypeError,KeyError,AttributeError):
        return None
