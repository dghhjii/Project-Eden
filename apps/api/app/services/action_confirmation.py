"""Bounded, single-use WP1 confirmation references for existing F8 options.

Only the API may issue a reference after a read-only result. The reference
never grants new authority: resolution must reproduce the original F8
option, including its world, scope, target, and state digest.
"""
from dataclasses import dataclass
from secrets import token_hex
from threading import Lock
from time import monotonic

from app.schemas import StructuredActionSelection

TTL_SECONDS = 300
MAX_OFFERS = 128
_LOCK = Lock()
_OFFERS = {}


@dataclass(frozen=True)
class Offer:
    scope: tuple
    request_id: str | None
    selection: StructuredActionSelection
    expires: float


def issue(option, scope, request_id=None):
    if option is None:
        return None
    now=monotonic()
    token=token_hex(32)
    with _LOCK:
        for key,entry in list(_OFFERS.items()):
            if entry.expires<=now:
                del _OFFERS[key]
        if len(_OFFERS)>=MAX_OFFERS:
            _OFFERS.pop(next(iter(_OFFERS)))
        _OFFERS[token]=Offer(tuple(scope),request_id,option.selection,now+TTL_SECONDS)
    return option.model_copy(update={"selection":option.selection.model_copy(
        update={"option_id":token})})


def resolve(world,state,selection,scope,*,contest_review=None):
    """Return (recognized offer, canonical route). Never fall through on a bad offer."""
    from app.services.structured_actions import resolve_selection
    with _LOCK:
        entry=_OFFERS.get(selection.option_id)
        if entry is None:
            return False,None
        if (entry.expires<=monotonic() or entry.scope!=tuple(scope)
                or selection.action_id!=entry.selection.action_id
                or selection.revision!=entry.selection.revision):
            return True,None
    route=resolve_selection(world,state,entry.selection,scope,
                            contest_review=contest_review,source_entry="natural_language")
    if route is None:
        return True,None
    with _LOCK:
        if _OFFERS.get(selection.option_id)!=entry or entry.expires<=monotonic():
            return True,None
        del _OFFERS[selection.option_id]
    return True,route
