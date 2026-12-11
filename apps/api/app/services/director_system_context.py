"""Bounded director read-side of actually settled native systems.

Reuse the player-known UI2 projection. Never use all-information mode or
treat a read-only fact as admission to execute an action.
"""
from __future__ import annotations
import json

MAX_CONTEXT_CHARACTERS = 10000
SECTIONS=("player","organizations","economy","rights","assets","evolution")

def player_known_system_facts(world,state):
    mechanics=world.world_bible.mechanics
    if not (world.world_bible.entities or state.entity_states or
            any(key.startswith("eden_") for key in mechanics)):
        return None
    from app.services.ui_information import project
    try:
        projection=project(world,state,all_information=False,include_evolution=True)
    except (ValueError,TypeError,KeyError,StopIteration):
        return {"revision":state.turn_index,"status":"unavailable","sections":{}}
    sections={}
    limit=(MAX_CONTEXT_CHARACTERS-512)//len(SECTIONS)
    for key in SECTIONS:
        source=projection.get(key,[])
        groups=[]
        for group in source[:8]:
            # The UI may place a long list of permissions before actual balances.
            # Preserve authoritative amounts and stage/status before descriptive
            # rows; do not change the visibility gate or the value/unit itself.
            ordered=sorted(enumerate(group["rows"]),key=lambda pair:(
                0 if str(pair[1]["label"]).startswith(("账户 · ","资源 · ","实际账户变化","状态","阶段","报价","本人表决","权益")) else 1,
                pair[0]))
            candidate={"id":str(group["id"])[:128],"title":str(group["title"])[:120],
                "rows":[{"label":str(row["label"])[:100],"value":str(row["value"])[:200]} for _,row in ordered[:12]]}
            if len(json.dumps(groups+[candidate],ensure_ascii=False,separators=(",",":")))>limit:
                break
            groups.append(candidate)
        if source:
            sections[key]={"groups":groups,"truncated":len(groups)<len(source) or any(len(g["rows"])>12 for g in source[:len(groups)])}
    return {"revision":state.turn_index,"status":"available","sections":sections} if sections else None


# A suggestion may select only a server-discoverable operation. It is never a
# settlement or a capability token. The next explicit player action remains
# subject to all the existing current-state and consent checks.
INSTITUTION_PREFIXES=("组织 ","组织治理 ","组织关系 ","组织权限 ","组织演化 ","权益 ")
PROPOSAL_PREFIX="native-proposal-"

def player_known_institution_actions(world,state):
    from app.services.oae_organization import CONFIG
    from app.services.urs_rights import CONFIG as RIGHTS
    if CONFIG not in world.world_bible.mechanics and not any(
            RIGHTS in e.components for e in world.world_bible.entities):
        return []
    from app.services.ui_actions import catalogue
    try:
        panel=catalogue(world,state,all_information=False,institutions=True)
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        return []
    # Terms are the same player-authorized detail records that the UI shows.
    # Include the actual parties and quantity instead of expecting the model
    # to infer their meaning from the opaque command. No NPC utility or
    # private signing history is included.
    terms={t["command"]:t for t in panel["terms"]}
    rows=[]
    counts={}
    for item in panel["actions"]:
        command=item["command"]
        group=item["group"]
        if not command.startswith(INSTITUTION_PREFIXES) or counts.get(group,0)>=6:
            continue
        entry={"command":command,"label":item["label"][:140],"group":group}
        if command in terms:
            term=terms[command]
            from app.services.native_intent import rights_alias,rights_trade_aliases
            alias=rights_alias(term)
            if alias and len(alias)<=175:
                entry["natural_language"]=alias
            alternatives=[a for a in rights_trade_aliases(term) if len(a)<=175]
            if alternatives:
                entry["transfer_intents"]=alternatives
            entry["rights_term"]={k:(v[:120] if isinstance(v,str) else v)
                for k in ("name","operation","source","recipient","target","principal","units","cash",
                          "required_count","withdraw","cash_unit") if (v:=term.get(k)) is not None}
        rows.append(entry)
        counts[group]=counts.get(group,0)+1
        if len(rows)>=24:
            break
    return rows

def confirmed_suggestions(world,before,after,choices):
    """Recompute the exact player-known catalogue on both snapshots."""
    proposed=[c for c in choices if c.id.startswith(PROPOSAL_PREFIX)]
    if not proposed:
        return []
    first={a["command"] for a in player_known_institution_actions(world,before)}
    final={a["command"] for a in player_known_institution_actions(world,after)}
    from hashlib import sha256
    from app.schemas import Choice
    accepted=[]
    seen=set()
    for c in proposed:
        if c.label in first and c.label in final and c.label not in seen:
            accepted.append(Choice(id=PROPOSAL_PREFIX+sha256(c.label.encode()).hexdigest()[:16],
                label=c.label,intent="organization"))
            seen.add(c.label)
            if len(accepted)>=3:
                break
    return accepted


# Only accepted retained records. A long-running market must not crowd out
# significant player-known institutional events from the ordinary 8-event window.
MAX_SIGNIFICANT_EVENTS=12
SIGNIFICANT_TURN_WINDOW=30
STALL_TURNS=5

def significant_known_events(world,state,semantics):
    from app.services.opportunity_rules import protagonist
    player=protagonist(world)
    if player is None:
        return []
    by_id={row.event_id:row for row in semantics}
    candidates=[]
    for event in state.events:
        row=by_id.get(event.id)
        if (row is None or player.id not in row.known_by_character_ids
                or event.importance<3 or not 0<=state.turn_index-event.turn_index<=SIGNIFICANT_TURN_WINDOW):
            continue
        candidates.append((event,row))
    candidates.sort(key=lambda pair:(pair[0].turn_index,pair[0].importance,pair[0].id),reverse=True)
    return [{"event_id":event.id,"turn":event.turn_index,"event_type":event.event_type,
             "summary":event.summary[:240],"known_by_character_ids":list(row.known_by_character_ids)}
            for event,row in candidates[:MAX_SIGNIFICANT_EVENTS]]

def stalled_thread_hints(state,threads):
    """Director planning hints, never a new event or proof of player boredom."""
    rows=[]
    for thread in threads:
        if thread.get("state") not in {"developing","stalled","resolving"} or thread.get("child_thread_ids"):
            continue
        progress=thread.get("last_progress_turn")
        created=thread.get("created_turn")
        if type(progress) is not int or type(created) is not int:
            continue
        age=state.turn_index-max(progress,created)
        if age>=STALL_TURNS:
            rows.append({"thread_id":thread["thread_id"],"turns_since_recorded_progress":age,
                         "state":thread["state"],"last_progress_event_id":thread.get("last_progress_event_id")})
    return sorted(rows,key=lambda row:(-row["turns_since_recorded_progress"],row["thread_id"]))[:8]


# F10: voluntary face-to-face reports of retained native lifecycle occurrences.
# A report is a NEW story event, never a rewrite of the source's audience.
REPORT_PREFIX="native-report-"
REPORT_WINDOW=30
MAX_REPORT_CANDIDATES=4

def lifecycle_report_candidates(world,state,semantics):
    from hashlib import sha256
    from app.services.opportunity_rules import protagonist
    from app.services import oae2_lifecycle as lifecycle
    player=protagonist(world)
    if player is None:
        return []
    try:
        occurrences={lifecycle._event_id(r):r for r in lifecycle.records(state)}
    except (ValueError,TypeError,KeyError):
        return []
    try:
        roots=lifecycle.configured(world)
    except (ValueError,TypeError,KeyError):
        return []
    if not occurrences:
        return []
    evidence={s.event_id:s for s in semantics}
    present={p.character_id for p in state.npc_presence
             if p.location_id==state.current_location_id}
    already_reported={source for event in state.events
        if player.id in event.known_by_character_ids and event.event_type=="story_event"
        and event.id.startswith(f"turn-{event.turn_index}-{REPORT_PREFIX}")
        for source in event.caused_by_event_ids}
    result=[]
    for event in sorted(state.events,key=lambda e:(e.turn_index,e.id),reverse=True):
        record=occurrences.get(event.id)
        row=evidence.get(event.id)
        if (record is None or row is None or event.event_type!="faction_action"
                or event.source_action_id!=event.id or record.turn!=event.turn_index
                or not 0<=state.turn_index-event.turn_index<=REPORT_WINDOW
                or event.id in already_reported or player.id in row.known_by_character_ids
                or record.actor==player.id or record.actor not in present
                or record.actor not in row.known_by_character_ids
                or record.actor not in row.participant_character_ids):
            continue
        # Reuse the reviewed directional trust threshold from the organization
        # policy, not the player's own relationship score or a new LLM call.
        # Zero configured threshold allows neutral actors; explicit hostility
        # still blocks. The director may decline even if the gate admits.
        root=roots.get(record.root)
        if root is None or not report_willing(state,record.actor,player.id,root.min_trust):
            continue
        # Exact native receipt summary, not the private accounts, resource amounts
        # or ballots. No claim about present-day ownership or authority.
        expected={"create":"成立组织：","split":"组织分立：","merge":"组织合并：",
                  "dissolve":"组织解散：","inherit":"组织负责人继任："}[record.operation]+(record.name or record.source)
        if event.summary!=expected:
            continue
        report_id=REPORT_PREFIX+sha256((event.id+"|"+player.id).encode()).hexdigest()[:32]
        result.append({"id":report_id,"summary":"组织情况报告："+expected,
            "location_id":state.current_location_id,"participant_character_ids":[record.actor,player.id],
            "known_by_character_ids":[record.actor,player.id],"caused_by_event_ids":[event.id],
            "importance":3,"inventory_effects":[],"flag_effects":[]})
        if len(result)>=MAX_REPORT_CANDIDATES:
            break
    return result

def report_willing(state,actor,recipient,threshold):
    if actor==recipient:
        return False
    matches=[r for r in state.npc_relationships
             if r.source_character_id==actor and r.target_character_id==recipient]
    if len(matches)>1:
        return False
    if not matches:
        return threshold==0
    r=matches[0]
    return r.trust>=threshold and r.trust+r.respect-r.tension>=threshold

def accepted_report_proposal(proposal,candidates,participants,causes):
    """Only exact, currently co-present candidate; no additional effects."""
    matches=[c for c in candidates if c["id"]==proposal.id]
    if len(matches)!=1:
        return False
    candidate=matches[0]
    return (proposal.model_dump(mode="json")==candidate
            and set(participants)==set(candidate["participant_character_ids"])
            and list(causes)==candidate["caused_by_event_ids"])


def retained_thread_evidence(world,state,semantics,threads):
    """Older evidence only when current thread explicitly retains its identity."""
    from app.services.opportunity_rules import protagonist
    player=protagonist(world)
    if player is None:
        return []
    evidence={s.event_id:s for s in semantics}
    by_id={e.id:e for e in state.events if e.id in evidence}
    result=[]
    for thread in sorted(threads,key=lambda t:(-t.get("last_progress_turn",0),t["thread_id"])):
        if thread.get("state") not in {"developing","stalled","resolving"} or thread.get("child_thread_ids"):
            continue
        ids=list(dict.fromkeys([thread.get("last_progress_event_id",""),*reversed(thread.get("evidence_event_ids",[]))]))
        rows=[]
        for key in ids:
            event=by_id.get(key)
            if event is None or player.id not in evidence[key].known_by_character_ids:
                continue
            rows.append({"event_id":event.id,"turn":event.turn_index,"summary":event.summary[:240],
                         "known_by_character_ids":list(evidence[key].known_by_character_ids)})
            if len(rows)>=3:
                break
        if rows:
            result.append({"thread_id":thread["thread_id"],"retained_evidence":rows})
        if len(result)>=6:
            break
    return result

def accepted_visible_receipt_notices(world,before,after,semantics):
    """New, actual accepted report notices only; no old source republishing."""
    from app.services.opportunity_rules import protagonist
    player=protagonist(world)
    if player is None:
        return []
    old_ids={e.id for e in before.events}
    rows={e.event_id:e for e in semantics}
    return [e.summary for e in after.events if e.id not in old_ids
            and e.turn_index==after.turn_index
            and e.id.startswith(f"turn-{e.turn_index}-{REPORT_PREFIX}")
            and e.event_type=="story_event" and e.id in rows
            and player.id in rows[e.id].known_by_character_ids][:1]


# Structured settlement truth: distinguish independently signed/approved,
# executed, failed and withdrawn states. This is a read-only projection
# of validated native journals, not an additional state writer.
def known_settlement_stages(world,state,semantics):
    from app.services.opportunity_rules import protagonist
    from app.services import oae2_opportunity as work, oae2_governance as gov, urs_transactions as rights
    from app.services import urs_investment as investment
    player=protagonist(world)
    if player is None:
        return []
    known={r.event_id:r for r in semantics if player.id in r.known_by_character_ids}
    events={e.id:e for e in state.events if e.id in known
            and e.source_action_id==e.id and 0<=state.turn_index-e.turn_index<=30}
    result=[]
    def bind(key,turn,family,stage,fields):
        event=events.get(key)
        if event is None or event.turn_index!=turn:
            return
        result.append({"event_id":key,"turn":turn,"family":family,"stage":stage,
            "known_by_character_ids":list(known[key].known_by_character_ids),
            "facts":fields})
    try:
        for r in work.records(state):
            key=work.identity(r)
            if key in events and player.id in r.audience:
                # Changes are abstract reviewed resource units, not fiat money.
                fields={"organization_id":r.faction,"project_id":r.opportunity,"actor_id":r.actor}
                if r.stage in {"success","failure"}:
                    fields.update(resource_changes=dict(r.changes),net_evaluation=r.net,merit_change=r.merit)
                bind(key,r.turn,"organization_project",r.stage,fields)
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        pass
    try:
        for r in gov.records(state):
            # Ballots may be secret. Never copy another actor's individual vote.
            key=gov.identity(r)
            if key not in events:
                continue
            if r.kind=="motion":
                bind(key,r.turn,"governance","proposed",{"organization_id":r.faction})
            elif r.kind=="resolution":
                bind(key,r.turn,"governance",r.status,{"organization_id":r.faction,"proposal_id":r.proposal})
            elif r.kind=="ballot" and r.actor==player.id:
                bind(key,r.turn,"governance","own_ballot",{"organization_id":r.faction,"proposal_id":r.proposal,"vote":r.vote})
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        pass
    try:
        entries,_,journals=rights._read(world,state)
        for pool,journal in journals.items():
            _,spec=entries[pool]
            for r in journal:
                key=rights._event_id(pool,r)
                if key not in events:
                    continue
                term=investment.terms(spec,r.quote) if r.quote else spec.terms[r.term]
                stage=r.reset or ("settled" if r.settled else "signed_pending")
                fields={"pool_id":pool,"term_id":r.term,"operation":term.operation}
                if r.settled and not r.reset:
                    fields.update(units=term.units,cash=term.cash,cash_attribute=spec.cash_attribute)
                bind(key,r.turn,"rights",stage,fields)
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        pass
    result.sort(key=lambda r:(-r["turn"],r["family"],r["event_id"]))
    return result[:12]

def current_settlement_notices(world,before,after,semantics):
    old={e.id for e in before.events}
    events={e.id:e for e in after.events}
    notices=[]
    for row in known_settlement_stages(world,after,semantics):
        key=row["event_id"]
        if key in old or row["turn"]!=after.turn_index:
            continue
        # Do not synthesize a balance or a payment from a signature.
        text=events[key].summary
        facts=row["facts"]
        if row["family"]=="rights" and row["stage"]=="settled":
            text+=f"（审核条款：权益单位 {facts['units']}；货款 {facts['cash']}，按存档账户单位。）"
        notices.append(text)
    return notices[:4]


# Explicit monetary assertions in ordinary prose are not settlement receipts.
# Preserve negotiation, prices, historical reports and intentions. This is a
# conservative surface-language guard, not a Chinese semantic payment parser.
def monetary_attributes(world):
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return {}
    units={"cny","rmb","yuan","usd","dollar","us-dollar","silver","gold","coin","currency","cash"}
    return {key:spec for key,spec in package.attributes.items()
            if spec.kind=="integer" and
            (key.lower() in {"money","cash","funds","currency","capital"}
             or spec.label in {"资金","启动资金","现金","货币","货款","银两","金币"}
             or str(spec.unit or "").lower() in units)}


_AMOUNT=r"[0-9０-９零〇一二两三四五六七八九十百千万亿点,，.]+"
_CURRENCY=r"(?:元(?!器件|素|件)|块钱|人民币|美元|银两|金币|USD|CNY|RMB)"
_MONEY_WORD=r"(?:现金|现钱|钞票|货款|退款|定金|款项|资金|尾款|钱款)"
_PAYMENT=r"(?:已(?:经)?(?:实际)?(?:支付|收到|收取|扣除|转账|退还|退回|到账|结算|拨付)|(?:支付|收到|收回|退回|退还|扣除|拨付|汇入|转账|收取)了?|(?:货款|退款|定金|尾款|现金|现钱|钱款)[^。！？；\n]{0,32}(?:到账|点清|两清|放进|收进|付清|结清|退回|退还|交付)|(?:推出|推到|递过|交给)[^。！？；\n]{0,24}(?:现金|现钱|钞票|元(?!器件|素|件))|当场(?:点清|付清|结清|交割))"


def unsettled_completed_finance(world,text):
    """A claimed completed monetary transfer requiring a typed local receipt."""
    import re
    if not monetary_attributes(world):
        return False
    for sentence in re.split(r"[。！？；\n]",text or ""):
        if not (re.search(_AMOUNT+r"\s*"+_CURRENCY,sentence,re.I)
                or (re.search(_AMOUNT,sentence) and re.search(_MONEY_WORD,sentence))):
            continue
        # Character statements and conditional terms are not asserted settlements.
        if re.search(r"计划|拟议|拟将|建议|预算|如果|预计|尚未|未能|未支付|未到账|等待|希望|要求|承诺|申请|报价|估算|声称|据称|待确认|条件是",sentence):
            continue
        if re.search(_PAYMENT,sentence):
            return True
    return False


def annotate_unsettled_finance(world,turn):
    """Do not turn even a correctly denominated fictional payment into a receipt.

    Verified local receipts are rendered separately by the coordinator. Character
    dialogue stays subjective. No amount, account or state is changed here.
    """
    import re
    parts=re.split(r"([。！？；\n])",turn.narration)
    changed=False
    for i in range(0,len(parts),2):
        if unsettled_completed_finance(world,parts[i]):
            parts[i]="该笔款项尚须通过本地交易或规则结算确认"
            changed=True
    if not changed and not unsettled_completed_finance(world,turn.dialogue):
        return turn
    note="（人物说法和剧情中的付款描述不等于已结算资金；实际金额以本地回执与账户为准。）"
    return turn.model_copy(update={"narration":("".join(parts)+"\n\n"+note).strip()})


# Narrow diagnostic for invented fiat denominations in a world whose reviewed
# integer accounts have no such unit. Never interpret arbitrary prose as a
# financial transaction, and never infer a conversion from matching numbers.
def unbound_fiat_claims(world,text):
    import re
    from app.services.world_profile import resolve_world_profile
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return ()
    accounts=[spec for key,spec in package.attributes.items()
              if spec.kind=="integer" and (key.lower() in {"money","cash","funds","currency"}
                 or spec.label in {"资金","现金","货币","货款","银两","金币"})]
    if not accounts:
        return ()
    units={str(spec.unit or "").lower() for spec in accounts}
    patterns=((r"(?<![\w])(?:USD|US\$)\s*\d[\d,.]*|\d[\d,.]*\s*(?:万|亿)?美元",{"usd","dollar","us-dollar"}),
              (r"(?<![\w])(?:CNY|RMB)\s*\d[\d,.]*|\d[\d,.]*\s*(?:万|亿)?元(?:人民币)?",{"cny","rmb","yuan"}))
    return tuple(match.group(0) for pattern,accepted in patterns if not units.intersection(accepted)
                 for match in re.finditer(pattern,text or "",flags=re.IGNORECASE))[:8]

def unbound_completed_finance(world,text):
    """Only explicit, non-hypothetical completed payment/settlement assertions."""
    import re
    for sentence in re.split(r"[。！？；\n]",text or ""):
        if not unbound_fiat_claims(world,sentence):
            continue
        if re.search(r"计划|拟|建议|预算|如果|预计|尚未|未能|未支付|等待|希望|要求|承诺|申请|将|待|否认|声称|报价|估算",sentence):
            continue
        if re.search(r"已(?:经)?(?:实际)?(?:支付|转账|拨付|划拨|汇入|收取|到账|结算|发放|扣除|收到)|成功(?:支付|转账|到账|结算)|(?:支付|转账|拨付|货款|资金)[^。！？；]{0,40}(?:到账|已结算|已支付)",sentence):
            return True
    return False

def annotate_unbound_finance(world,turn):
    """Guard only unbound fiat wording, not character intentions or ordinary fiction."""
    claims=unbound_fiat_claims(world,turn.narration+"\n"+turn.dialogue)
    if not claims:
        return turn
    import re
    # Keep hypothetical proposals and subjective character statements as prose.
    # An explicit completed claim in the narrator's voice is not a receipt.
    parts=re.split(r"([。！？；\n])",turn.narration)
    narration="".join("该款项尚无对应的本地货币单位及结算回执" if
                      unbound_completed_finance(world,part) else part for part in parts)
    note="（剧情中的现实货币金额未绑定审核账户单位，不代表实际预算、支付或余额；以本地结算为准。）"
    if note not in narration:
        narration=(narration+"\n\n"+note).strip()
    return turn.model_copy(update={"narration":narration})


def pacing_hints(world,state,history):
    """Bounded diagnostics from accepted presentation and player-owned tasks.

    Repetition is a planning signal, not proof of failure or permission to
    force progress. No private NPC goals, new events or clock writes.
    """
    import re
    from collections import Counter
    from app.services.opportunity_rules import protagonist
    from difflib import SequenceMatcher
    rows=[r for r in history[-8:] if isinstance(r,dict)
          and type(r.get("turn")) is int and 0<=r["turn"]<=state.turn_index]
    def norm(value):
        return re.sub(r"[^\w\u4e00-\u9fff]","",str(value or ""))[:280]
    narratives=[norm(r.get("narration")) for r in rows]
    actions=[norm(r.get("action")) for r in rows]
    actions=[a for a in actions if a]
    repeated_actions=max(Counter(actions).values(),default=0)
    recent=[s for s in narratives[-5:] if len(s)>=20]
    similar=sum(SequenceMatcher(None,recent[-1],s,autojunk=False).ratio()>=0.82
                for s in recent[:-1]) if recent else 0
    unconfirmed=sum("尚未得到确认" in str(r.get("narration",""))
                    or "本轮模型叙事未能生成" in str(r.get("narration",""))
                    for r in rows[-5:])
    player=protagonist(world)
    stalled=[]
    if player is not None:
        for task in state.tasks:
            if (player.id in task.owner_character_ids and task.status in {"open","in_progress","blocked"}
                    and state.turn_index-max(task.created_turn,task.updated_turn)>=5):
                stalled.append({"task_id":task.id,"title":task.title[:100],"status":task.status,
                    "progress":task.progress,"turns_since_update":state.turn_index-max(task.created_turn,task.updated_turn)})
    stalled.sort(key=lambda r:(-r["turns_since_update"],r["task_id"]))
    return {"repeated_action_count":repeated_actions,"similar_recent_scene_count":similar,
            "unconfirmed_recent_count":unconfirmed,"stalled_player_tasks":stalled[:5],
            "stagnation_hint":repeated_actions>=3 or similar>=2 or unconfirmed>=3 or bool(stalled)}


def recovery_choices(world,state,*,stagnant=False):
    """Current legal recovery/wait choices; no hidden clock advance or resource grants."""
    from app.schemas import Choice,GameTurnRequest
    from app.services.opportunity_rules import protagonist
    from app.services.npl3_life import dead
    from app.services.world_profile import resolve_world_profile
    from app.services.structured_actions import catalogue_page
    from app.services.task_routing import classify_player_task
    player=protagonist(world)
    if player is None or dead(world,state,player.id):
        return []
    package=resolve_world_profile(world.world_bible).rule_package
    choices=[]
    if package is not None:
        values=state.entity_attributes.get("character:"+player.id,{})
        for key in ("energy","stamina","endurance","vigor"):
            spec=package.attributes.get(key)
            value=values.get(key)
            if (spec is None or spec.kind!="integer" or type(value) is not int
                    or spec.minimum is None or spec.maximum is None or spec.maximum<=spec.minimum
                    or (value-spec.minimum)*4>spec.maximum-spec.minimum):
                continue
            # Reuse reviewed ordinary recovery rules, including user-authored
            # ones, but never select arbitrary target, money or high-impact rules.
            for rule_id,rule in package.actions.items():
                if (rule.requires_target or rule.same_location or not 1<=rule.minutes<=60
                        or rule.success_percent!=100 or rule.costs or rule.failure_effects
                        or not rule.success_effects or any(e.attribute!=key or e.role!="actor"
                        or e.op!="add" or type(e.value) is not int or e.value<=0 for e in rule.success_effects)):
                    continue
                try:
                    options,_,_=catalogue_page(world,state,("recovery-preview","detached"),query=rule_id)
                    route=classify_player_task(GameTurnRequest(world=world,world_state=state,player_action=rule.label))
                except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
                    continue
                if (route.route=="local" and route.candidate is not None and route.candidate.action_id==rule_id
                        and any(o.selection.action_id==rule_id for o in options)):
                    choices.append(Choice(id="wcr-recovery-"+rule_id,label=rule.label,intent="recover"))
                    break
            if len(choices)>=2:
                break
    if stagnant:
        from app.services.ui_actions import local_turn
        # Explicit selectable wait; the actual local route owns the clock.
        for minutes in (60,360):
            command=f"界面行动 {state.turn_index} 等待 {minutes}"
            try:
                local_turn(world,state,command)
            except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
                continue
            choices.append(Choice(id=f"wcr-wait-{minutes}",label=command,intent="wait"))
    return choices


def formation_intent_context(world,state,player_action):
    """Show explicit form parameters only for requests about founding/splitting.

    No guessed founding partner, name, ownership or willingness. The current
    server menu is authoritative for offered roots; F3 decides actual creation.
    """
    if not any(word in player_action for word in ("创建","创立","成立","组建","开办","创业","分裂","found","create")):
        return []
    from app.services.oae2_lifecycle import CONFIG
    if CONFIG not in world.world_bible.mechanics:
        return []
    from app.services.native_intent import visible_intent_menu,KINDS
    _,forms=visible_intent_menu(world,state)
    return [{"organization":f["name"],"supported_kinds":[name for name,key in KINDS.items() if key in f["kinds"]],
             "request_format":'我要在'+f["name"]+'创建'+name+'“名称”'}
            for f in forms for name,key in KINDS.items() if key in f["kinds"]][:8]


def ordinary_intent_candidates(world,state,*,preflight_ids=None):
    """Existing reviewed ordinary labels, no capability token or hidden target."""
    from app.schemas import GameTurnRequest
    from app.services.world_profile import resolve_world_profile
    from app.services.task_routing import classify_player_task
    from app.services.structured_actions import catalogue_page
    from app.services.opportunity_rules import is_opportunity_rule
    package=resolve_world_profile(world.world_bible).rule_package
    if package is None:
        return []
    rows=[]
    try:
        keys=set()
        if preflight_ids is None:
            for page in range(min(4,(len(package.actions)+15)//16)):
                ordinary,_,_=catalogue_page(world,state,("director-preview","detached"),page=page)
                keys.update(o.selection.action_id for o in ordinary if o.target is None)
        else:
            keys=set(preflight_ids)
        for key in sorted(keys):
            rule=package.actions.get(key)
            if (rule is None or rule.requires_target or rule.same_location
                    or is_opportunity_rule(world,key)):
                continue
            eligibility=classify_player_task(GameTurnRequest(world=world,world_state=state,player_action=rule.label))
            if (eligibility.route!="local" or eligibility.candidate is None
                    or eligibility.candidate.action_id!=key):
                continue
            rows.append({"label":rule.label,"minutes":rule.minutes,"action_id":key})
            if len(rows)>=24:
                return rows
    except (ValueError,TypeError,KeyError,StopIteration,AttributeError):
        return []
    return rows


def confirmed_ordinary_suggestions(world,before,after,choices):
    proposed=[c for c in choices if c.id.startswith("ordinary-proposal-")]
    if not proposed:
        return []
    first={r["label"]:r["action_id"] for r in ordinary_intent_candidates(world,before)}
    last={r["label"]:r["action_id"] for r in ordinary_intent_candidates(world,after)}
    from app.schemas import Choice
    from hashlib import sha256
    accepted=[]
    seen=set()
    for c in proposed:
        if c.label in first and first[c.label]==last.get(c.label) and c.label not in seen:
            accepted.append(Choice(id="ordinary-proposal-"+sha256(c.label.encode()).hexdigest()[:16],
                                   label=c.label,intent="action"))
            seen.add(c.label)
            if len(accepted)>=3:
                break
    return accepted


def continuity_milestones(world,state,semantics):
    """Small read-only index of completed player work, and actor-owned native work.

    Completed task state remains authoritative even after its event is pruned.
    Native projects are private director planning information; their audience
    remains exactly the retained receipt audience. Never use these rows as a
    source event, an entitlement, or a claim of completed payment.
    """
    from app.services.opportunity_rules import protagonist
    from app.services.oae_operations import clock
    from app.services.oae_organization import policies
    from app.services import oae2_opportunity as work,oae2_order_opportunity as orders
    player=protagonist(world)
    if player is None:
        return {}
    known={r.event_id for r in semantics if player.id in r.known_by_character_ids}
    completed=sorted((t for t in state.tasks if player.id in t.owner_character_ids
                      and t.status in {"completed","cancelled"}),
                     key=lambda t:(-t.updated_turn,t.id))[:12]
    done=[{"task_id":t.id,"title":t.title[:100],"status":t.status,
           "progress":t.progress,"updated_turn":t.updated_turn,
           "event_id":next((key for key in reversed(t.related_event_ids) if key in known),None)} for t in completed]
    active=[]
    if not any(row.ref.kind in {work.KIND,orders.KIND} for row in state.entity_states):
        return {"completed_player_tasks":done,"active_native_projects":active}
    try:
        configured=policies(world)
        now=clock(state)
        for module,family,field,key_field in ((work,"work","opportunities","opportunity"),(orders,"order","order_opportunities","contract")):
            starts,ends=module.history(state)
            for key,r in starts.items():
                if key in ends or r.faction not in configured:
                    continue
                rule=getattr(configured[r.faction],field).get(getattr(r,key_field))
                if rule is None:
                    continue
                active.append({"actor_id":r.actor,"organization_id":r.faction,
                               "family":family,"project_id":key,"stage":"started",
                               "minutes_until_eligible":max(0,r.minute+rule.minutes-now),
                               "known_by_character_ids":r.audience,
                               "player_knows":key in known and player.id in r.audience})
    except (ValueError,TypeError,KeyError,AttributeError,StopIteration):
        active=[]
    active.sort(key=lambda row:(row["minutes_until_eligible"],row["actor_id"],row["project_id"]))
    return {"completed_player_tasks":done,"active_native_projects":active[:12]}
