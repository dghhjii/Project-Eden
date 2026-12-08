"""Reviewed factual parent/child edges in the existing entity catalog.

No parsing relationship prose, invented children, or implicit private reads.
Every edge is authored and audited; ancestry queries have bounded depth and
deduplicate identities. Dynamic births/parentage consumers are separate.
"""
from pydantic import Field, StrictBool, StrictStr
from app.domain.entities import DomainModel
from app.services.world_profile import resolve_world_profile

KIND = "kinship"
CONFIG = "eden_npl3_parent_child"
MAX_EDGES = 64


class ParentChild(DomainModel):
    parent_id: StrictStr = Field(min_length=1, max_length=64)
    child_id: StrictStr = Field(min_length=1, max_length=64)
    visible_to_ancestors: StrictBool = False
    ancestor_read_attributes: list[StrictStr] = Field(default_factory=list, max_length=8)


def reviewed_edges(world):
    entities = [e for e in world.world_bible.entities
                if e.ref.kind == KIND or CONFIG in e.components]
    if not entities:
        return ()
    if len(entities) > MAX_EDGES:
        raise ValueError("kinship edge capacity")
    actors = [c.id for c in world.world_bible.characters]
    package = resolve_world_profile(world.world_bible).rule_package
    edges = {}
    children = {}
    for entity in entities:
        if (entity.ref.kind != KIND or set(entity.components) != {CONFIG}
                or entity.components[CONFIG].schema_version != 1 or entity.attribute_schema
                or entity.provenance.source_kind != "creative_addition"
                or not entity.provenance.note.strip()):
            raise ValueError("kinship requires reviewed factual edge")
        edge = ParentChild.model_validate(entity.components[CONFIG].data)
        pair = (edge.parent_id, edge.child_id)
        if (pair in edges or pair[0] == pair[1] or any(actors.count(i) != 1 for i in pair)
                or len(set(edge.ancestor_read_attributes)) != len(edge.ancestor_read_attributes)
                or any(package is None or key not in package.attributes or package.attributes[key].kind != "integer"
                       for key in edge.ancestor_read_attributes)):
            raise ValueError("invalid kinship identity or read grant")
        edges[pair] = edge
        children.setdefault(edge.parent_id, []).append(edge.child_id)

    # Detect cycles over the complete reviewed graph, including edges that
    # are not visible to a specific mechanism holder.
    pending = set(actors)
    while pending:
        leaves = {node for node in pending if not (set(children.get(node, ())) & pending)}
        if not leaves:
            raise ValueError("cyclic reviewed kinship")
        pending -= leaves
    return tuple(edges[key] for key in sorted(edges))


def descendant_permissions(world, owner, *, depth):
    if depth not in (1, 4):
        raise ValueError("unsupported ancestry depth")
    edges = reviewed_edges(world)
    by_parent = {}
    for edge in edges:
        by_parent.setdefault(edge.parent_id, []).append(edge)
    frontier = [(owner, None)]
    result = {}
    # A grant for a distant descendant requires an unbroken reviewed path.
    # Multiple valid paths may confer different explicit permissions; count
    # each descendant only once and union their independently valid grants.
    # Merge equivalent frontier states to avoid exponential path enumeration.
    for level in range(depth):
        next_frontier = {}
        for parent, inherited in frontier:
            for edge in by_parent.get(parent, ()):
                if level and not edge.visible_to_ancestors:
                    continue
                grant = set(edge.ancestor_read_attributes)
                if inherited is not None:
                    grant &= inherited
                result.setdefault(edge.child_id, set()).update(grant)
                next_frontier.setdefault(edge.child_id, set()).update(grant)
        frontier = list(next_frontier.items())
        if not frontier:
            break
    return result
