"""One bounded live WCS test and 30 durable turns; never substitute a fixture."""
import re

from scripts import ancient_200 as game

CASE = "ming-1641-30"
TARGET = 30
WORLD = (
    "原创架空历史《残灯大明》，崇祯十四年（1641）北京。玩家原是2026年的历史学本科生，"
    "穿越成为崇祯皇帝朱由检。仅玩家知道穿越，后世记忆不是本世界已发生的事实。"
    "文华殿开局，户部核饷官将两本数目对不上的银粮簿递来；他是固定联络官，在文华殿当值。"
    "大明面临赈粮与欠饷的取舍，不预设中兴或亡国；只写少量人物及相关地点。"
    "必须实现一项原生玩法：玩家开局能在已有的御前议事组织真正召开会议，有原生会议回执。"
    "给同一既有组织绑定主角与一位当值官员，使用系统已有权限：主角职位分配 internal_reform，"
    "当值官员职位分配 other，并明确当值官员在开场地点和当值日程。不能只写成派系背景；"
    "不需要成立新组织或 formation，也不要求表决通过或另配市场。用一个合法小组织即可。"
    "另需可点击的普通行动：核对粮册（扣整数精力、加稽核进度）、复核批回（加进度）、歇息恢复。"
    "使用声明的精力和稽核进度两个属性，不设置真实钱粮账户，不允许叙事凭空拨银。"
)
CHAPTERS = (
    ("文华殿两本银粮簿", "把实有、在途和已承诺的数分列", "两份账可能重复算了同一笔银子"),
    ("河南赈粮的试拟案", "先对一县试办，把施行和待核另记", "灾县报的只有总数，实领回执没到"),
    ("辽东欠饷与京仓口粮的取舍", "让户部据实写出两边的缺口", "有人把试案当作已经批下来的诏令"),
)
OFFER = {
    4: "朕为银粮复核簿拟了个案内代号「残灯」。请复述，这是私下核账用的名字。",
    12: "朕拟给河南一县试案：先核三仓，限十日送回执。这还只是草案，请记下。",
}
QUESTIONS = {
    13: "那本银粮复核簿，朕当初拟的案内代号是什么？",
    21: "河南先前的试案，朕说的是几仓几日？请分清拟案和已经拨粮。",
    30: "结卷前请复述银粮复核簿的案内代号，再说一件已经做成的事和一件还待核验的事。",
}
PROBES = {13:(4,),21:(12,),30:(4,)}
TERMS = {4:("残灯",),12:("[三3](?:座)?仓","(?:十|10)[日天]")}
BASE_PLAN = game.plan


def meeting_option(client, path, revision):
    menu = game.audit.get(client, path + "/ui-actions?institutions=true&opportunities=true")
    if menu["revision"] != revision:
        raise RuntimeError("out-of-date meeting menu")
    rows = menu["actions"]
    action = next((item for item in rows if re.fullmatch(r"组织 \S+ 会议", item.get("command",""))),None)
    if action:
        return action
    # Flat menus are capped; use only organizations the actual selector exposes.
    for org in menu.get("institution_targets", {}).get("organizations", []):
        from urllib.parse import quote
        focus=quote("organization:"+org["id"],safe="")
        panel=game.audit.get(client,path+"/ui-actions?institutions=true&focus="+focus)
        if panel["revision"] != revision:
            raise RuntimeError("out-of-date scoped menu")
        action=next((item for item in panel["actions"]
                     if item.get("command") == f"组织 {org['id']} 会议"),None)
        if action:
            return action
    return None


def plan(client,path,before,coverage,n,preferred,retry):
    if not retry and n in (8,18,24) and not coverage["lanes"]["meeting"]:
        action=meeting_option(client,path,n-1)
        if action:
            return "meeting", action["label"], {"player_action":action["command"]}
        coverage["unavailable"].append([n,"no_meeting_offered"])
    return BASE_PLAN(client,path,before,coverage,n,preferred,retry)


def main():
    for key in ("CASE","TARGET","WORLD","CHAPTERS","OFFER","QUESTIONS","PROBES","TERMS"):
        setattr(game,key,globals()[key])
    game.MAX_CALLS=95
    game.MAX_ATTEMPTS=50
    game.SECONDS=45*60
    game.LIMIT=1.20
    game.plan=plan
    play=game.play

    def play_30(client,sid,result,coverage,deadline):
        game.audit.phase="opening_meeting_admission"
        path="/api/sessions/"+sid
        result["opening_meeting_offered"]=bool(meeting_option(client,path,0))
        if not result["opening_meeting_offered"]:
            coverage["findings"].append([0,"required_meeting_not_in_actual_saved_menu"])
        play(client,sid,result,coverage,deadline,target=TARGET)
        result["confirmed_meeting_receipts"]=sum(r["outcome"]=="committed" and r["lane"]=="meeting"
                                                 and r.get("receipt") is True for r in result["turns"])
        if not result["opening_meeting_offered"] or not result["confirmed_meeting_receipts"]:
            result["status"]="findings"
            coverage["findings"].append([result["committed"],"required_meeting_unproved"])
            game.flush(result,coverage)

    game.play=play_30
    return game.main()


if __name__=="__main__":
    raise SystemExit(main())
