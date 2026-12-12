"""Check transcript preservation with synthetic story rows only."""
from scripts.f10_story_delivery import inspect, render
from scripts.f10_turn_evidence import story_record, story_manifest_entry


def row(kind,n,request=None):
    return story_record("合成世界",kind,n,{"narration":"未缩短的故事\n下一句。","dialogue":"","choices":[]})|{
        "sha":"a"*40,"run_id":"42","run_attempt":"1","request_id":request}


def technical(committed,status="completed",rows=()):
    return {"status":status,"cases":[{"case":"合成世界","committed":committed,"status":status,
            "turns":[{"outcome":entry["kind"]} for entry in rows if entry["kind"]!="opening"]}],
            "story_source":{"sha":"a"*40,"run_id":"42","run_attempt":"1"},
            "story_manifest":[story_manifest_entry(entry) for entry in rows]}


def test_full_transcript_preserves_text_and_marks_read_only_and_rewind():
    rows=[row("opening",0),row("read_only",0,"query"),row("timeline",0,"anchor")|{"timeline_kind":"anchor"},
          row("committed",1,"action"),row("timeline",0,"rewind")|{"timeline_kind":"rewind"},
          row("committed",1,"another")]
    entries,status=inspect(rows,technical(2,rows=rows))
    assert status["complete"] and status["cases"]["合成世界"]["committed"]==2
    result=render(entries,status)
    assert result.count("未缩短的故事\n下一句。")==6
    assert "回合 0 · 时间线操作" in result and "回合 0 · 只读" in result


def test_missing_turn_or_failed_run_does_not_replace_retained_prose():
    rows=[row("opening",0),row("committed",2,"skipped")]
    entries,status=inspect(rows,technical(1,"findings",rows))
    assert not status["complete"] and not status["structure_verified"]
    assert "未通过完整验收" in render(entries,status)
    assert len(entries)==2



def test_missing_confirmation_side_track_prevents_complete_claim():
    rows=[row("opening",0),row("committed",1,"action")]
    restored=[rows[0], row("read_only",0,"review"), rows[1]]
    report=technical(1,rows=restored)
    report["cases"][0]["turns"]=[{"outcome":"committed","confirmed_preview":True}]
    _,status=inspect(rows,report)
    assert not status["complete"]
    assert inspect(restored,report)[1]["complete"]


def test_different_run_or_forward_timeline_cannot_mask_missing_story():
    rows=[row("opening",0),row("timeline",2,"jump")|{"timeline_kind":"rewind"}]
    assert not inspect(rows,technical(0,rows=rows))[1]["structure_verified"]
    rows=[row("opening",0),row("committed",1,"action")]
    report=technical(1,rows=rows)
    assert not inspect([rows[0],rows[1]|{"run_id":"43"}],report)[1]["complete"]
    assert not inspect([rows[0],rows[1]|{"choices":None}],report)[1]["complete"]
    assert not inspect(rows,report|{"story_manifest":None})[1]["complete"]

def test_missing_corrupt_duplicate_attempts_and_wrong_rewind_fail_closed():
    from copy import deepcopy
    rows=[row("opening",0),row("timeline",0,"anchor")|{"timeline_kind":"anchor"},
          row("committed",1,"action"),row("timeline",0,"rewind")|{"timeline_kind":"rewind"}]
    report=technical(1,rows=rows)
    case=report["cases"][0]
    case["turns"].pop()
    case["post_300_rewind"]={"outcome":"timeline","before":1,"after":0}
    assert inspect(rows,report)[1]["complete"]
    corruptions=[
        lambda report,c: c.pop("turns"),
        lambda report,c: c["turns"].append({}),
        lambda report,c: c["post_300_rewind"].update(after=7),
        lambda report,c: report["cases"].append(c),
    ]
    for corrupt in corruptions:
        bad=deepcopy(report)
        corrupt(bad,bad["cases"][0])
        assert not inspect(rows,bad)[1]["structure_verified"]
    assert not inspect(rows[:1],technical(0,rows=rows[:1]))[1]["complete"]
