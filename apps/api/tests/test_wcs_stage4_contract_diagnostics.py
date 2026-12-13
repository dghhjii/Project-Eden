"""The Stage 4 retry sees bounded contract paths, not model/source values."""
import copy
import json
from types import SimpleNamespace

import pytest

from app.services import wcs_pipeline as pipeline, wcs_tasks as wcs

SECRET = "confidential_raw_value_never_echo"
ORG = {"faction_id":"shop","offices":{"chair":{"title":"负责人","actions":["internal_reform"]}}}
POOL = {"id":"pool","name":SECRET,"target":{"kind":"faction","id":"shop"},
        "mode":"share","rights":["ownership"],
        "holders":[{"holder":{"kind":"character","id":"owner"},"units":2}]}

@pytest.mark.parametrize("design,expected",[
    ({"organizations":[ORG|{"formation":{"kinds":["organization"],"rights":["ownership"]}}]},
     "design.organizations.0.formation:wcs_formation_mandate"),
    ({"organizations":[ORG|{"parent_id":""}]}, "design.organizations.0.parent_id:string_too_short"),
    ({"organizations":[ORG,ORG]}, "design.organizations.1:unique_faction_id_required"),
    ({"rights":[POOL|{"mode":"exclusive"}]}, "design.rights.0:wcs_rights_exclusive_units"),
    ({"rights":[POOL|{"holders":POOL["holders"]*2}]}, "design.rights.0:wcs_rights_duplicate_holder"),
    ({"actions":{SECRET:{"label":"核账","minutes":15,"gains":{SECRET:1}}}},
     "design.actions.[key]:use_declared_integer_attributes"),
    ({"template_selections":[{"target_id":SECRET,"template_id":"nonexistent","option_id":"medium"}]},
     "design.template_selections:unknown_template"),
])
def test_contracts_remain_rejected_and_point_to_safe_path(design,expected):
    payload={"factions":[],"design":copy.deepcopy(design)}
    task=SimpleNamespace(products={})
    with pytest.raises(ValueError) as rejection:
        pipeline.accept(task,4,payload)
    paths=wcs._error_paths(rejection.value)
    assert paths==[expected]
    assert SECRET not in json.dumps(paths)
    assert task.products=={} and payload["design"]==design
