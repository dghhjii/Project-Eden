"""R3/R4: explicit continuation, bounded repair, real SQLite ledger, prompt size."""
import json
from copy import deepcopy
from types import SimpleNamespace
import pytest
from app.services import wcs_tasks as wcs, wcs_pipeline as pipeline
from app.database import get_connection
from test_wcs_tasks import fake,start,req


def test_stage_six_malformed_repair_is_retried_without_replaying_prefix(fake,monkeypatch):
    client,calls,_=fake
    original=wcs.OpenAICompatibleClient
    failures=[]
    class Port(original):
        async def complete(self,messages,*,max_tokens):
            result=await super().complete(messages,max_tokens=max_tokens)
            body=json.loads(messages[-1]["content"])
            if "issues" not in body["schema"]["properties"]:
                return result
            failures.append(messages)
            if len(failures)==1:
                output={"issues":[],"repair_stage":4,"repair_fields":{"design":{
                    "actions":{"private_key_not_to_display":{"label":"秘密内容","minutes":"bad"}}}}}
            else:
                output={"issues":[],"repair_stage":2,"repair_fields":{"era":"审核后时代"}}
            return SimpleNamespace(content=json.dumps(output),usage=result.usage,model=result.model)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    t=start(client)
    assert t["status"]=="completed",t["error"]
    assert [c["stage"] for c in t["budget"]["charges"]]==[1,2,3,4,5,6,6,7]
    charge=t["budget"]["charges"][5]
    assert charge["failure_code"]=="schema"
    assert any("minutes" in p and "design" in p for p in charge["error_paths"]),charge
    assert "private_key_not_to_display" not in json.dumps(t,ensure_ascii=False)
    assert "秘密内容" not in json.dumps(t,ensure_ascii=False)
    assert "minutes" in failures[1][0]["content"]
    assert t["budget"]["charged_usd"]==0.0016 and t["budget"]["reserved_usd"]==0
    assert t["stages"][1]["product"]["era"]=="古代"
    assert t["stages"][5]["product"]["repair_fields"]=={"era":"审核后时代"}
    assert all(c["elapsed_ms"]>=0 for c in t["budget"]["charges"])
    draft=client.post("/api/worlds/construction/"+t["task_id"]+"/review",json={}).json()
    assert draft["world"]["world_bible"]["era"]=="审核后时代"
    assert len(calls)==8


def test_explicit_resume_keeps_prefix_and_charges_and_does_not_repeat_completed_task(fake):
    client,calls,options=fake
    options["invalid_stage"]=6
    failed=start(client)
    assert failed["status"]=="failed" and failed["resume_stage"]==6
    assert len(calls)==7
    saved_prefix=deepcopy(failed["stages"][:5])
    charges=deepcopy(failed["budget"]["charges"])
    # Simulate process loss between stages: durable validated prefix and all
    # historical settled charges survive, no provider invocation on GET.
    with get_connection() as db:
        t=wcs._load(db,failed["task_id"])
        t.status="stage_ready"
        t.stages[5]="pending"
        t.owner="0"*32 if wcs.INSTANCE!="0"*32 else "1"*32
        wcs._write(db,t)
    path="/api/worlds/construction/"+failed["task_id"]
    interrupted=client.get(path).json()
    assert interrupted["status"]=="interrupted" and interrupted["resume_stage"]==6
    assert len(calls)==7
    del options["invalid_stage"]
    r=client.post(path+"/resume",json={})
    assert r.status_code==200,r.text
    final=client.get(path).json()
    assert final["status"]=="completed",final["error"]
    assert final["resume_count"]==1 and final["resume_stage"] is None
    assert final["stages"][:5]==saved_prefix
    assert final["budget"]["charges"][:7]==charges
    assert [c["stage"] for c in final["budget"]["charges"]]==[1,2,3,4,5,6,6,6,7]
    assert final["budget"]["charged_usd"]==0.0018
    assert client.post(path+"/resume",json={}).status_code==409
    assert len(calls)==9
    with get_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM game_sessions").fetchone()[0]==0


def test_stage_attempt_cap_prevents_unbounded_paid_repair(fake):
    client,calls,options=fake
    options["invalid_stage"]=3
    t=start(client)
    assert t["resume_stage"]==3 and len(calls)==4
    path="/api/worlds/construction/"+t["task_id"]
    assert client.post(path+"/resume",json={}).status_code==200
    final=client.get(path).json()
    assert final["status"]=="failed" and final["resume_stage"] is None
    assert [c["stage"] for c in final["budget"]["charges"]]==[1,2,3,3,3]
    assert client.post(path+"/resume",json={}).status_code==409
    assert len(calls)==5


def test_unknown_usage_blocks_automatic_and_manual_resume(fake):
    client,calls,options=fake
    options["usage"]={}
    t=start(client)
    assert t["status"]=="budget_stopped" and t["resume_stage"] is None
    assert t["budget"]["charges"][0]["failure_code"]=="missing_usage"
    assert client.post("/api/worlds/construction/"+t["task_id"]+"/resume",json={}).status_code==409
    assert len(calls)==1


def test_partial_audit_repair_revalidates_downstream_and_never_mutates_raw(fake):
    client,_,_=fake
    t=start(client)
    products={str(row["number"]):row["product"] for row in t["stages"] if row["number"]<7}
    products.pop("6")
    original=deepcopy(products)
    with pytest.raises(ValueError):
        pipeline._validate({**products,"6":{"issues":[],"repair_stage":4,
            "repair_fields":{"factions":[]}}})
    with pytest.raises(ValueError):
        pipeline._validate({**products,"6":{"issues":[],"repair_stage":2,
            "repair_fields":{"unexpected_field":True}}})
    p={**products,"6":{"issues":[],"repair_stage":2,"repair_fields":{"era":"新纪元"}}}
    pipeline._validate(p)
    assert pipeline._effective(p)["2"]["era"]=="新纪元"
    assert products==original


def test_stage_six_can_repair_one_compact_section_without_reauthoring_other_systems(fake,monkeypatch):
    from test_wcs_r12 import design
    from app.services.ame_market import CONFIG as MARKET
    from app.services.oae_organization import CONFIG as OAE
    client,calls,_=fake
    original=design()
    audits=[]
    class Port(wcs.OpenAICompatibleClient):
        async def complete(self,messages,*,max_tokens):
            result=await super().complete(messages,max_tokens=max_tokens)
            raw=json.loads(result.content)
            if "factions" in raw:
                raw["factions"][0].update(id="faction_sect",resources=["raw","goods"])
                raw.update(mechanics={},design=original)
            if "characters" in raw:
                for person in raw["characters"]:
                    person["faction_ids"]=["faction_sect"]
                raw["relationships"][0]["target_id"]="faction_sect"
            if "issues" in raw:
                audits.append(messages)
                markets=deepcopy(original["markets"])
                markets[0]["initial_stock"]=3
                if len(audits)==1:
                    markets[0]["research"]["projects"]=[{
                        "key":"project_one","actor":"private-unapproved-sponsor",
                        "material_per_period":1,"materials_required":3,"yield_bonus_bp":100}]
                raw={"issues":[],"repair_stage":4,"repair_design_fields":{"markets":markets}}
            result.content=json.dumps(raw)
            return result
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    task=start(client)
    assert task["status"]=="completed",task["error"]
    assert [c["stage"] for c in task["budget"]["charges"]]==[1,2,3,4,5,6,6,7]
    assert task["budget"]["charged_usd"]==0.0016 and task["budget"]["reserved_usd"]==0
    assert len(calls)==8 and len(audits)==2
    first=task["budget"]["charges"][5]
    assert first["error_paths"]==["design.markets.0.research.projects.0:wcs_research_sponsorship"]
    assert "wcs_research_sponsorship" in audits[1][0]["content"]
    assert "private-unapproved-sponsor" not in json.dumps([task,audits[1]])
    assert "repair_design_fields" in json.loads(audits[0][-1]["content"])["schema"]["properties"]
    assert "reports_to" in json.loads(calls[3][0][-1]["content"])["review_candidate_contracts"]["reviewed_cross_field_limits"]["organization"]
    assert task["stages"][3]["product"]["design"]==original
    products={str(s["number"]):s["product"] for s in task["stages"]}
    effective=pipeline._effective_raw(products)["4"]["design"]
    expected=deepcopy(original)
    expected["markets"][0]["initial_stock"]=3
    assert effective==expected
    draft=client.post("/api/worlds/construction/"+task["task_id"]+"/review",json={}).json()
    candidates=draft["candidates"]["wcs_proposals"]
    assert candidates["initial_accounts_status"]=="pending_review"
    assert len(candidates["initial_accounts"])==2
    assert not draft["world"].get("initial_accounts") and not draft["world"]["world_bible"]["entities"]
    assert not candidates["local_candidate_issues"],candidates["local_candidate_issues"]
    assert candidates["opening_rule_preview"]["count"]==2 and OAE in candidates["mechanics"]
    market=next(e for e in candidates["entities"] if e["ref"]["id"]=="market_port")
    assert market["components"][MARKET]["data"]["initial_stock"]==3
    assert task["stages"][3]["product"]["design"]==original
    with get_connection() as db:
        assert db.execute("SELECT count(*) FROM game_sessions").fetchone()[0]==0


def test_compact_section_repair_is_exclusive_bounded_and_revalidated():
    from test_wcs_r12 import design
    raw={"4":{"design":design()},"2":{"title":"待审核"}}
    original=deepcopy(raw)
    target={"repair_stage":4,"repair_design_fields":{"actions":design()["actions"]}}
    bad_actions={"work":{"label":"学习","minutes":15,"gains":{"missing_attribute":1}}}
    for change in ({"repair_stage":None},{"repair_stage":2},{"repair":{}},{"repair_fields":{"factions":[]}},
                   *({"repair_design_fields":value} for value in ({},{"template_selections":[]},{"version":1},
                       {"extras":[]},{"markets":[],"rights":[]},{"actions":bad_actions}))):
        with pytest.raises(ValueError):
            pipeline._effective({**raw,"6":{**target,**change}})
    with pytest.raises(ValueError):
        pipeline._effective({"4":{"mechanics":{}},"6":target})
    assert raw==original


def test_market_repair_diagnostics_use_only_recognized_cross_field_codes():
    from pydantic import ValidationError
    from app.services.uwe_evolution import Knowledge,ResearchProject
    from app.services.ame_market import Trader
    knowledge={"materials_required":3,"material_per_period":1,"yield_bonus_bp":100}
    for model,values,expected in (
        (Knowledge,{**knowledge,"source_market":"private"},"wcs_knowledge_identity"),
        (ResearchProject,{**knowledge,"key":"stable","strategic_goal":"private"},"wcs_research_initiative"),
        (Trader,{"faction":"sect","actor":"private","side":"sell","quantity":1,
                 "limit_price":5,"location_id":"hall"},"wcs_trader_representatives"),
    ):
        with pytest.raises(ValidationError) as caught:
            model.model_validate(values)
        assert wcs._error_paths(caught.value)==["$:"+expected]
    unknown=ValidationError.from_exception_data("example",[{
        "type":"value_error","loc":("private_dynamic_key",),"input":"private","ctx":{"error":ValueError("private")}}])
    assert wcs._error_paths(unknown)==["[key]:value_error"]


def test_compact_schema_preserves_title_property_and_bounds(fake):
    from app.services.ame_market import Market
    from app.services.urs_rights import RightsPool
    from app.services.oae_organization import OrganizationPolicies
    from app.services.oae2_lifecycle import LifecyclePolicy
    client,calls,_=fake
    start(client)
    stage4=json.loads(calls[3][0][-1]["content"])
    actual=stage4["schema"]
    assert "title" in pipeline.compact_schema(pipeline.Foundation.model_json_schema())["properties"]
    assert actual["$defs"]["MarketDesign"]["properties"]["period_minutes"]["minimum"]==15
    old_schema=pipeline.Institutions.model_json_schema()
    # Compare just schema payload bytes with the earlier duplicate native
    # schema strategy, not a claim about live tokenizer latency.
    old= len(json.dumps(old_schema))+sum(len(json.dumps(m.model_json_schema())) for m in (Market,RightsPool,OrganizationPolicies,LifecyclePolicy))
    new=len(json.dumps(actual))+len(json.dumps(stage4["review_candidate_contracts"]))
    assert new<old
    checks=stage4["review_candidate_contracts"]["reviewed_cross_field_limits"]
    assert all(marker in checks["research"] for marker in ("faction","actor","cash_per_period","strategic_goal"))
    assert all(marker in checks["trader"] for marker in ("actor","alternates","report_to","location_id","unit_value"))
    assert "同一势力成员身份" in checks["organization"]
    stage6=next(json.loads(rows[-1]["content"]) for rows in (row[0] for row in calls)
                if "issues" in json.loads(rows[-1]["content"])["schema"]["properties"])
    assert stage6["review_candidate_contracts"]["reviewed_cross_field_limits"]==checks
    stage7=json.loads(calls[-1][0][-1]["content"])
    assert set(stage7["previous_products"]["4"])=={"factions","conflicts"}
    assert set(stage7["previous_products"]["6"])=={"issues"}


def test_stage_four_teaches_unsigned_compact_actions_and_repairs_with_safe_code(fake,monkeypatch):
    from app.services.wcs_design_compiler import WorldDesign, compile_design
    client,calls,_=fake
    original=wcs.OpenAICompatibleClient
    stages=[]
    class Port(original):
        async def complete(self,messages,*,max_tokens):
            result=await super().complete(messages,max_tokens=max_tokens)
            prompt=json.loads(messages[-1]["content"])
            if "design" not in prompt["schema"]["properties"]:
                return result
            contracts=prompt["review_candidate_contracts"]
            assert "ordinary_rule_example" not in contracts
            action_schema=prompt["schema"]["$defs"]["OrdinaryDesign"]["properties"]
            for key in ("costs","gains"):
                amounts=action_schema[key]["additionalProperties"]
                assert (amounts["minimum"],amounts["maximum"])==(1,20)
            raw=contracts["compact_ordinary_action_example"]
            design=WorldDesign.model_validate(raw)
            compiled,*_=compile_design(design)
            assert compiled["actions"]["practice"]["costs"][0]["value"]==-1
            candidate=json.loads(result.content)
            candidate.update(mechanics={},design=deepcopy(raw))
            if not stages:
                candidate["design"]["actions"]["private_bad_key"]=dict(
                    label="合成额度冲突",minutes=2,costs={"energy":20},gains={"skill":1})
            else:
                assert "design.actions.[key]:wcs_action_effect_budget" in messages[0]["content"]
                assert "private_bad_key" not in messages[0]["content"]
            stages.append(True)
            return SimpleNamespace(content=json.dumps(candidate),usage=result.usage,model=result.model)
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    task=start(client)
    assert task["status"]=="completed",task["error"]
    assert len(stages)==2
    assert [row["stage"] for row in task["budget"]["charges"]]==[1,2,3,4,4,5,6,7]
    assert "private_bad_key" not in json.dumps(task,ensure_ascii=False)


@pytest.mark.parametrize("costs,gains,expected",[
    ({"energy":0},{}, "greater_than_equal"),
    ({"energy":-1},{}, "greater_than_equal"),
    ({},{"skill":21}, "less_than_equal"),
    ({"energy":20},{"skill":1}, "wcs_action_effect_budget"),
    ({},{}, "wcs_action_no_effect"),
    ({"energy":19},{"skill":1}, None),
])
def test_compact_action_amounts_preserve_original_strict_boundary(costs,gains,expected):
    from pydantic import ValidationError
    from app.services.wcs_design_compiler import OrdinaryDesign
    data={"label":"测试","minutes":3,"costs":costs,"gains":gains}
    if expected is None:
        assert OrdinaryDesign.model_validate(data).costs==costs
    else:
        with pytest.raises(ValidationError) as raised:
            OrdinaryDesign.model_validate(data)
        assert {err["type"] for err in raised.value.errors()}=={expected}


def test_priced_stage_four_schema_error_then_unpriced_503_stops(fake,monkeypatch):
    import httpx
    client,_,_=fake
    original=wcs.OpenAICompatibleClient
    stage_four=[]
    calls=[]
    class Port(original):
        async def complete(self,messages,*,max_tokens):
            prompt=json.loads(messages[-1]["content"])
            schema=prompt["schema"]["properties"]
            calls.append(set(schema))
            if "design" not in schema:
                return await super().complete(messages,max_tokens=max_tokens)
            stage_four.append(messages)
            if len(stage_four)==1:
                base=await super().complete(messages,max_tokens=max_tokens)
                bad=json.loads(base.content)
                bad.update(mechanics={},design={"actions":{
                    "undeclared_effect_fixture":{"label":"合成测试","minutes":3}
                }})
                return SimpleNamespace(content=json.dumps(bad),usage=base.usage,model=base.model)
            assert len(stage_four)==2
            request=httpx.Request("POST","https://example.invalid/mock-provider")
            response=httpx.Response(503,request=request)
            response.raise_for_status()
    monkeypatch.setattr(wcs,"OpenAICompatibleClient",Port)
    task=start(client)
    assert task["status"]=="budget_stopped"
    assert [row["status"] for row in task["stages"]]==[
        "completed","completed","completed","budget_stopped","pending","pending","pending"
    ]
    assert task["stages"][3]["product"] is None
    charges=task["budget"]["charges"]
    assert [row["stage"] for row in charges]==[1,2,3,4,4]
    assert charges[-2]["failure_code"]=="schema" and charges[-2]["source"]=="reported_usage"
    assert charges[-1]["failure_code"]=="http_503"
    assert charges[-1]["source"]=="conservative_reserve" and charges[-1]["charged"]==charges[-1]["reserved"]
    assert "wcs_action_no_effect" in stage_four[1][0]["content"]
    assert "undeclared_effect_fixture" not in stage_four[1][0]["content"]
    assert len(calls)==5


def test_opportunity_preflight_guides_existing_repair_without_extra_call(fake, monkeypatch):
    from test_wcs_r12 import design
    client, calls, _ = fake
    good = design()
    bad = deepcopy(good)
    rule = bad["organizations"][0]["opportunities"]["work"]
    rule["inputs"] = {"undeclared": 1}
    rule["demand"] = {"goods": 1}
    findings = []

    class Port(wcs.OpenAICompatibleClient):
        async def complete(self, messages, *, max_tokens):
            reply = await super().complete(messages, max_tokens=max_tokens)
            raw = json.loads(reply.content)
            if "factions" in raw:
                raw["factions"][0].update(id="faction_sect", resources=["raw", "goods"])
                raw.update(mechanics={}, design=bad)
            if "characters" in raw:
                for person in raw["characters"]:
                    person["faction_ids"] = ["faction_sect"]
                raw["relationships"][0]["target_id"] = "faction_sect"
            if "issues" in raw:
                findings.extend(json.loads(messages[-1]["content"])["local_candidate_issues"])
                raw = {"issues": [], "repair_stage": 4,
                       "repair_design_fields": {"organizations": good["organizations"]}}
            reply.content = json.dumps(raw)
            return reply

    monkeypatch.setattr(wcs, "OpenAICompatibleClient", Port)
    task = start(client)
    assert task["status"] == "completed" and len(calls) == 7
    assert all(any(key in issue for issue in findings)
               for key in ("faction.resources", "values", "demand"))
    review = client.post("/api/worlds/construction/"+task["task_id"]+"/review", json={})
    assert not review.json()["candidates"]["wcs_proposals"]["local_candidate_issues"]
