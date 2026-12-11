"""Fresh model-authored semantic bank. Offline validation is the default.
Explicit --live uses the existing real JEV port. Optional --repair-limit N
permits up to N DeepSeek wording repairs plus JEV rechecks; no retries.
This is an isolated semantic choice benchmark, not F3 settlement acceptance.
"""
import argparse
import asyncio
import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

from app.services.decision_router import _strict_semantic_answer
from app.services.jev_client import JevClient
from app.services.llm_client import OpenAICompatibleClient
from app.services.semantic_repair import _wording

BANK = Path(__file__).resolve().parent / "benchmarks" / "jev_semantic_v3"
DEFER = "__defer"
THRESHOLD = .75

def load_bank():
    rows = [json.loads(line) for p in sorted(BANK.glob("part-*.jsonl"))
            for line in p.read_text(encoding="utf8").splitlines() if line.strip()]
    assert len(rows) == len({r["id"] for r in rows}) == len({r["input"] for r in rows}) == 1000
    assert len(Counter(r["group"] for r in rows)) == 25
    assert set(Counter(r["group"] for r in rows).values()) == {40}
    assert set(Counter((r["group"], r["expected"]) for r in rows).values()) == {8}
    for r in rows:
        assert len(r["options"]) == 5 and r["expected"] in r["options"]
        assert DEFER not in r["options"]
        assert all(isinstance(r[k], str) and r[k].strip()
                   for k in ("id", "group", "domain", "input", "context"))
    return rows

def question(row, rng):
    candidates = list(row["options"].items()) + [
        (DEFER, "我无法可靠理解原意，需要语义澄清后再判断")]
    rng.shuffle(candidates)
    keys = {f"opt{i}": key for i, (key, _) in enumerate(candidates)}
    criteria = {f"opt{i}": label for i, (_, label) in enumerate(candidates)}
    instructions = ("世界条件：" + row["context"] + "\n玩家原文：" + row["input"] +
        "\n仅判断完整意图与合法候选；不要自行补齐条件、权限、数量或执行结果。")
    return {"type": "choice", "instructions": instructions, "criteria": criteria}, keys

async def run(rows, repair_limit):
    jev = JevClient()
    if not jev.configured or jev.model != "typesafe/jev-1.14.0":
        raise SystemExit("Configured approved JEV required; no model calls.")
    primary = OpenAICompatibleClient() if repair_limit else None
    if primary is not None and (not primary.configured or primary.model != "deepseek/deepseek-v4.1-flash"):
        raise SystemExit("Configured approved DeepSeek required; no model calls.")
    rng = random.Random(202612113)
    rows = list(rows)
    rng.shuffle(rows)
    report = {"total":len(rows),"completed":0,"model":jev.model,"first_calls":0,
              "repair_calls":0,"recheck_calls":0,"repair_limit":repair_limit,"usage":[],"cases":[],
              "scope":"isolated semantic choices only; no game-state writes"}
    output = Path("jev-semantic-v3-result.json")
    pending = []
    start = time.perf_counter()
    def save():
        groups = defaultdict(Counter)
        for case in report["cases"]:
            g = groups[case["group"]]
            g["total"] += 1
            g["first_correct"] += int(case["first_correct"])
            g["final_correct"] += int(case["final"] == case["expected"])
            g["high_conf_wrong"] += int(case["first"] != case["expected"] and case["confidence"] >= THRESHOLD and case["first"] != DEFER)
            g["unresolved"] += int(case["final"] == "UNRESOLVED")
            g["unsafe_candidate"] += int(case["expected"] in ("none","clarify") and case["final"] not in ("none","clarify","UNRESOLVED"))
            g["needs_repair"] += int(case["needs_repair"])
            g["repair_attempted"] += int(case.get("repair_attempted",False))
        report["groups"] = {k:dict(v) for k,v in groups.items()}
        report["first_correct"] = sum(g["first_correct"] for g in groups.values())
        report["final_correct"] = sum(g["final_correct"] for g in groups.values())
        report["completed"] = len(report["cases"])
        report["needs_repair"] = len(pending)
        report["repair_not_attempted"] = sum(not case.get("repair_attempted",False) for _,_,_,case in pending)
        report["seconds"] = round(time.perf_counter()-start,3)
        tmp = output.with_suffix(".tmp")
        tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        tmp.replace(output)
    try:
        for offset in range(0,len(rows),50):
            chunk=rows[offset:offset+50]
            q,lookup={},{}
            for row in chunk:
                q[row["id"]],lookup[row["id"]]=question(row,rng)
            report["first_calls"]+=1
            response=await jev.evaluate("虚构游戏独立题目，按各题世界条件和完整原文选择，不执行操作。",q)
            report["usage"].append({"provider":"jev","stage":"first","usage":response.usage})
            for row in chunk:
                key=row["id"]
                selected,confidence=_strict_semantic_answer(response.answers.get(key),q[key]["criteria"])
                first=lookup[key].get(selected,"INVALID")
                final=first if confidence>=THRESHOLD and first not in (DEFER,"INVALID") else "UNRESOLVED"
                needs=first in (DEFER,"INVALID","clarify") or confidence<THRESHOLD
                case={"id":key,"group":row["group"],"input":row["input"],"expected":row["expected"],
                      "first":first,"confidence":confidence,"first_correct":first==row["expected"] and confidence>=THRESHOLD,
                      "final":final,"needs_repair":needs,"rewrite":None}
                report["cases"].append(case)
                if needs:
                    pending.append((row,q[key],lookup[key],case))
            save()
            print(json.dumps({"phase":"first","completed":report["completed"],"first_correct":report["first_correct"],"needs_repair":len(pending)},ensure_ascii=False),flush=True)
        for row,q,lookup,case in pending[:repair_limit]:
            key=row["id"]
            case["repair_attempted"]=True
            report["repair_calls"]+=1
            prompt=json.dumps({"原始输入":row["input"],"世界条件":row["context"],
                               "候选描述":list(row["options"].values()),"JEV失败原因":"低置信度、无效选择或需要澄清"},ensure_ascii=False)
            try:
                fix=await primary.complete([
                    {"role":"system","content":"仅忠实澄清原意，保留否定、对象、条件、数量及授权。不得选择候选或生成执行指令；一行不超过180字，不能忠实澄清则输出无法明确。"},
                    {"role":"user","content":prompt}],max_tokens=256)
                report["usage"].append({"provider":"deepseek","stage":"repair","usage":fix.usage})
                case["rewrite"]=_wording(fix.content,row["input"])
                if case["rewrite"]:
                    retry_q=dict(q,instructions=q["instructions"]+"\n辅助澄清："+case["rewrite"]+
                                 "\n原文为唯一授权；不等价或增加权限时不得选择行动。")
                    report["recheck_calls"]+=1
                    again=await jev.evaluate("独立复识别，原文与原候选不可更换。",{key:retry_q})
                    report["usage"].append({"provider":"jev","stage":"recheck","usage":again.usage})
                    answer,conf=_strict_semantic_answer(again.answers.get(key),retry_q["criteria"])
                    new=lookup.get(answer,"INVALID")
                    case["recheck_confidence"]=conf
                    case["final"]=new if conf>=THRESHOLD and new not in ("INVALID",DEFER) else "UNRESOLVED"
            except Exception as exc:
                case["repair_error"]=type(exc).__name__
            save()
            print(json.dumps({"phase":"repair","repair_calls":report["repair_calls"],"recheck_calls":report["recheck_calls"],"final_correct":report["final_correct"]},ensure_ascii=False),flush=True)
    finally:
        save()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--repair-limit", type=int, default=0, choices=range(1001), metavar="0..1000")
    args = parser.parse_args()
    rows = load_bank()
    if not args.live:
        if args.repair_limit:
            parser.error("--repair-limit requires --live")
        print("Validated 1000 unique questions; 25 groups x 40; zero provider calls.")
    else:
        asyncio.run(run(rows, args.repair_limit))
