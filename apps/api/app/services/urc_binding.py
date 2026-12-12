"""P0: deterministic identity binding for URC draft proposals.

Resolve from all declared policy targets, never just the offered subset.
Names are literal, NFKC-normalized and longest-match, with duplicate names
or multiple explicit identities withheld from automatic configuration.
The binding is a restriction, not evidence that a particular value is wanted.
"""
from __future__ import annotations
import re
import unicodedata


def normalized(value):
    return unicodedata.normalize("NFKC",str(value)).casefold().strip()


def target_binding(task):
    product=task.products["4"]
    design=product.get("design") or {}
    factions={r["id"]:r["name"] for r in product.get("factions",[])}
    from app.services.wcs_reference_binding import Binder
    binder=Binder(task.products)
    canonicals={r["faction_id"]:binder.resolve("faction",r["faction_id"],"design.organizations")
                for r in design.get("organizations",[])}
    by_scope={}
    for scope in ("organizations","markets","rights"):
        key="faction_id" if scope=="organizations" else "id"
        by_scope[scope]=[(r[key],factions.get(canonicals[r[key]],r[key]) if scope=="organizations" else r["name"])
                         for r in design.get(scope,[])]
    # Include named entities without a policy too. An explicitly mentioned
    # unsupported faction may never be mapped to a different legal target.
    identities=[(s,k,n) for s,rows in by_scope.items() for k,n in rows]
    identities.extend(("organizations",k,n) for k,n in factions.items()
                      if k not in set(canonicals.values()))
    def aliases(scope,key,name):
        return {normalized(name),normalized(key),normalized(canonicals.get(key,key) if scope=="organizations" else key)}

    text=normalized(task.request.prompt)
    hits=[]
    for scope,key,name in identities:
        for alias in aliases(scope,key,name):
            if not alias:continue
            pattern=re.escape(alias)
            # IDs and Latin names require literal token boundaries.
            if alias.isascii():
                pattern=r"(?<![a-z0-9_-])"+pattern+r"(?![a-z0-9_-])"
            elif len(alias)<2:
                # Single-character names require explicit quotation.
                pattern=r"[「『“\"]"+pattern+r"[」』”\"]"
            for match in re.finditer(pattern,text):
                hits.append((match.start(),match.end(),scope,key))
    # Discard an overlapping shorter alias, never resolve equal-span collisions.
    resolved={(s,k) for a,b,s,k in hits if not any(
        c<=a and b<=d and d-c>b-a for c,d,_,_ in hits)}
    # A literal target in an explicit scope clause that has no registered
    # match is never inferred from singleton availability. Scope clause grammar
    # deliberately excludes free-form anaphora or model-generated aliases.
    unresolved=False
    explicit=[]
    for match in re.finditer(r"(?P<exclusive>仅|只)?(?:适用于|针对|关于|调整|修改)([^，。；;：:\n]{1,80})[：:]",text):
        a,b=match.span(2)
        # Match the entire scope phrase to a registered literal name or ID,
        # not a name embedded in a longer unregistered identity.
        clause=normalized(match[2]).strip("「」『』“”\" ")
        exact={(s,k) for s,k,n in identities if clause in aliases(s,k,n)}
        if len(exact)!=1:
            unresolved=True
        else:
            explicit.append((bool(match["exclusive"]),next(iter(exact))))
    if explicit:
        targets={target for _,target in explicit}
        if len(targets)!=1:
            unresolved=True
        elif all(exclusive for exclusive,_ in explicit):
            # Exclusive scope can disambiguate a prior roster mention.
            resolved=targets
        elif not resolved<=targets:
            unresolved=True
    return by_scope,frozenset(resolved),unresolved


def permitted(binding,scope,target):
    by_scope,mentioned,unresolved=binding
    if unresolved:
        return False
    matches=by_scope.get(scope,[])
    if sum(key==target for key,_ in matches)!=1:
        return False
    if mentioned:
        return mentioned=={(scope,target)}
    # Only one actual target in the relevant scope; a missing offered
    # candidate does not turn several real targets into one implicit target.
    return len(matches)==1

