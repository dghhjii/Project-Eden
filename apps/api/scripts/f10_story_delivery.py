"""Validate a synthetic F10 story archive and render the complete visible story.

This never generates narrative, grades prose or contacts a provider. Invoke
with the archived JSONL and sanitized evidence report after a real run.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import re
from pathlib import Path
from typing import Iterable

if __package__:
    from .f10_turn_evidence import story_manifest_entry
else:
    from f10_turn_evidence import story_manifest_entry

KINDS={"opening","committed","read_only","preview","not_executed","rejected","timeline"}


def inspect(records: Iterable[dict], technical):
    if not isinstance(technical,dict):
        technical={}
    raw_cases=technical.get("cases")
    summaries={}
    issues=[]
    if not isinstance(raw_cases,list):
        issues.append("missing technical case summaries")
    else:
        for summary in raw_cases:
            if not isinstance(summary,dict) or not isinstance(summary.get("case"),str) or not summary["case"]:
                issues.append("invalid technical case summary")
                continue
            if summary["case"] in summaries:
                issues.append("duplicate technical case summary")
                continue
            summaries[summary["case"]]=summary
    cases={}
    identifiers=set()
    source=technical.get("story_source")
    expected_manifest=technical.get("story_manifest")
    source_ok=(isinstance(source,dict) and isinstance(source.get("sha"),str)
               and re.fullmatch(r"[a-f0-9]{40}",source["sha"])
               and all(isinstance(source.get(k),str) and re.fullmatch(r"[0-9]+",source[k])
                       for k in ("run_id","run_attempt")))
    if not isinstance(expected_manifest,list):
        expected_manifest=None
    manifest=[]
    rendered=[]
    for line,row in enumerate(records,1):
        if (not isinstance(row,dict) or row.get("version")!=1 or not isinstance(row.get("case"),str)
                or not isinstance(row.get("kind"),str) or row.get("kind") not in KINDS
                or type(row.get("revision")) is not int or row["revision"]<0):
            issues.append(f"L{line}: invalid story record")
            continue
        case,kind,revision=row["case"],row["kind"],row["revision"]
        if not source_ok or any(row.get(k)!=source[k] for k in ("sha","run_id","run_attempt")):
            issues.append(f"L{line}: archive source or run does not match technical evidence")
        choices=row.get("choices")
        if (not isinstance(choices,list) or any(not isinstance(c,dict) or not isinstance(c.get("label"),str) for c in choices)
                or (kind in ("opening","committed") and not all(isinstance(row.get(k),str) for k in ("narration","dialogue")))):
            issues.append(f"L{line}: player-visible story payload is incomplete")
            continue
        manifest.append(story_manifest_entry(row))
        previous=cases.get(case)
        if kind=="opening":
            if previous is not None:
                issues.append(f"L{line}: duplicate opening for {case}")
                continue
            previous={"revision":revision,"kinds":Counter(),"anchors":set(),"trail":[]}
            cases[case]=previous
        elif previous is None:
            issues.append(f"L{line}: record has no opening for {case}")
            continue
        else:
            request=row.get("request_id")
            identity=(case,request) if type(request) is str else None
            if not request or identity is None or identity in identifiers:
                issues.append(f"L{line}: missing or repeated request identity")
            else:
                identifiers.add(identity)
            if kind=="committed" and revision!=previous["revision"]+1:
                issues.append(f"L{line}: no consecutive accepted turn")
            if kind not in ("committed","timeline") and revision!=previous["revision"]:
                issues.append(f"L{line}: non-committed request changed revision")
            if kind=="timeline":
                operation=row.get("timeline_kind")
                if operation=="anchor" and revision==previous["revision"]:
                    previous["anchors"].add(revision)
                elif not (operation=="rewind" and revision<previous["revision"] and revision in previous["anchors"]):
                    issues.append(f"L{line}: invalid anchor or rewind destination")
        previous["trail"].append((kind,row.get("timeline_kind"),previous["revision"],revision))
        if kind in ("opening","committed","timeline"):
            previous["revision"]=revision
        previous["kinds"][kind]+=1
        rendered.append(row)
    if not source_ok or expected_manifest is None or manifest!=expected_manifest:
        issues.append("technical identity or ordered archive digests do not match")
    if not cases:
        issues.append("no archived opening")
    for case,entry in cases.items():
        report=summaries.get(case,{})
        committed=report.get("committed")
        if type(committed) is not int or committed<1 or committed!=entry["kinds"]["committed"]:
            issues.append(f"{case}: archived accepted turns do not match technical evidence")
        if not isinstance(report.get("turns"),list) or not report["turns"]:
            issues.append(f"{case}: missing technical attempts")
            continue
        expected=["opening"]
        for attempt in report["turns"]:
            outcome=attempt.get("outcome") if isinstance(attempt,dict) else None
            if not isinstance(outcome,str) or outcome not in (KINDS-{"opening"})|{"uncovered","unknown","invalid"}:
                issues.append(f"{case}: invalid technical attempt")
                continue
            if "confirmed_preview" in attempt and type(attempt["confirmed_preview"]) is not bool:
                issues.append(f"{case}: invalid confirmation marker")
            if attempt.get("confirmed_preview") is True:
                expected.append("read_only")
            if outcome in KINDS:
                expected.append(outcome)
        rewind=report.get("post_300_rewind")
        if isinstance(rewind,dict) and rewind.get("outcome")=="timeline":
            expected.append("timeline")
            if entry["trail"][-1]!=("timeline","rewind",rewind.get("before"),rewind.get("after")):
                issues.append(f"{case}: post-run rewind does not match its recorded endpoints")
        if expected!=[row[0] for row in entry["trail"]]:
            issues.append(f"{case}: story dispositions are missing or disagree with the run")
    issues.extend(f"{case}: technical report has no story opening" for case in summaries.keys()-cases.keys())
    finished=technical.get("status")=="completed" and all(summaries.get(case,{}).get("status")=="completed" for case in cases)
    return rendered,{"complete":bool(rendered) and not issues and finished,"structure_verified":bool(rendered) and not issues,
                      "run_finished":finished,"sha":source["sha"] if source_ok else None,
                      "cases":{case:dict(entry["kinds"]) for case,entry in cases.items()},"issues":issues}


def render(records,status):
    title="实游剧情档案" if status["complete"] else "实游剧情档案（已留存部分，未通过完整验收）"
    lines=["# "+title,"","此为合成世界的实际游玩记录。不把查询、待确认、拒绝或回溯算成已经完成的行动。",""]
    labels={"opening":"开局","committed":"已提交","read_only":"只读","preview":"待核对",
            "not_executed":"未执行","rejected":"拒绝","timeline":"时间线操作"}
    for row in records:
        lines.extend([f"## {row['case']} · 回合 {row['revision']} · {labels[row['kind']]}",""])
        for key,text in (("chapter","章节"),("player_input","玩家"),("narration","旁白"),("dialogue",row.get("speaker") or "对白")):
            value=row.get(key)
            if isinstance(value,str) and value:
                lines.extend([f"**{text}**","",value,""])
        for choice in row.get("choices",[]):
            label=choice.get("label") if isinstance(choice,dict) else None
            if isinstance(label,str) and label and not label.startswith(("制度确认 ","机制 确认 ")):
                lines.append("- 可选："+label)
        lines.append("")
    return "\n".join(lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("story",type=Path)
    parser.add_argument("technical",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    records=[]
    parse_issues=[]
    try:
        technical=json.loads(args.technical.read_text(encoding="utf-8"))
    except (OSError,ValueError):
        technical={}
        parse_issues.append("technical report is missing or unreadable")
    try:
        with args.story.open(encoding="utf-8") as stream:
            for n,line in enumerate(stream,1):
                try:
                    records.append(json.loads(line))
                except ValueError:
                    parse_issues.append(f"L{n}: malformed archive line")
                    break
    except (OSError,ValueError):
        parse_issues.append("story archive is missing or unreadable")
    entries,status=inspect(records,technical)
    if parse_issues:
        status["issues"].extend(parse_issues)
        status.update(complete=False,structure_verified=False)
    args.out.mkdir(parents=True,exist_ok=True)
    (args.out/"story.md").write_text(render(entries,status),encoding="utf-8")
    (args.out/"story-index.json").write_text(json.dumps(status,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return 0 if status["complete"] else 1


if __name__=="__main__":
    raise SystemExit(main())
