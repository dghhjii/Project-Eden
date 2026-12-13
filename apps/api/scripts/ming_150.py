"""Run one original late-Ming campaign through the product's real save APIs."""
import re

from scripts import ancient_200 as campaign

CASE = "ming-1641-recovery"
TARGET = 150
WORLD = (
    "架空历史《残灯大明》。时间只从崇祯十四年（公元1641年）开局，北京。"
    "我原是公元2026年的历史学本科生，穿越成崇祯皇帝朱由检。"
    "只有玩家知道穿越；史书只是记忆，不等于本世界已发生的事实。"
    "北方连年失收、河南赈务与辽东粮饷争用有限财力；目标尝试挽天倾，不预设中兴或亡国。"
    "开场在文华殿，与一位虚构的户部核饷官面谈两份数目不合的账簿；此人为贯穿故事的联络官，"
    "开场说话，在文华殿当值，其他人物不必听命或同意。安排该殿与一处可往返的案牍房相通。"
    "只需三至五名有各自诉求的人，宫外信息由书信和奏报传来，别模拟整个疆域。"
    "开局至少两项能真正执行的普通规则：核对粮册或勘核欠饷（消耗正整数精力、增加稽核进度），"
    "复核批回（有限成本及进度），以及可恢复精力的歇息。保留可执行额度。"
    "若有合法原生机构，优先只设一个御前议事组织，角色、职位、会议权限一致；否则只描写分歧。"
    "严禁用叙事增发钱粮或把请议、拟旨当作拨款、任命或改革完成。"
)

CHAPTERS = (
    ("对清可支用银两", "把账面银、在途银和已锁定的款项分列", "两份账对同一笔银子各算了一次"),
    ("京仓存粮", "用实盘数对照仓簿和支收单", "仓官以折耗掩盖缺口"),
    ("河南赈济", "先核两处灾情，再把赈务急缓呈上", "灾册一到京中就已过时"),
    ("辽东军饷", "先把欠饷与本月应发分开", "前线来文只有总数，没有签收"),
    ("内帑与部库", "逐笔列清可以核验的借支和归还条件", "各方都担心临时借支成为常例"),
    ("灾县缓征", "只拟一个县的试办案，留下复核与申诉", "地方只报重灾，不肯交原簿"),
    ("漕粮交接", "让起运与收仓各持一联凭单", "滞运之粮被当成已经抵京"),
    ("廷议分歧", "把优先赈济、优先补饷的理由和代价分别记下", "廷议诸臣只肯附和，不肯署名"),
    ("花名册与实领人", "先核实领人和签收人是不是同一人", "地方经办说旧册已经遗失"),
    ("民间粮价", "将报价、约定货数和已收货数分别记载", "两家报价实际出自同一东主"),
    ("灾区医药与照护", "让灾县先报能照护病户的现有人手", "病户怕被拒收而瞒报"),
    ("地方推诿的缘由", "查阅经办官原报", "办得最慢的州县却最先报了功"),
    ("储备与口粮", "列出缺口，先议最小可行的储备规模", "可用粮比上次估算还少"),
    ("京师外的留转余地", "请不同衙署分别呈报继续留粮与异地留储的代价", "有臣把预议当成撤离已经定案"),
    ("复盘御前议事", "把已办、未办和下一次须决定的事写入三栏", "一纸奏报把草案写成了既成政绩"),
)
OFFER = {
    4: "朕给这本银粮复核簿拟个案内代号，叫「残灯」。只供核账，不是已颁诏书；请复述用意。",
    35: "朕拟给河南选一县试行：先核三仓，限十日呈回执。先记作首案，不要当成诏令。",
    66: "若首案办不到，再议一份备选：先核两仓，限六日呈回执。这仍只是拟议，请记清与首案的区别。",
}
QUESTIONS = {
    13: "那本银粮复核簿，朕拟的案内代号是什么？是不是正式诏书？",
    55: "河南赈务首案中，最早议了几仓、几日？请照原提议复述。",
    91: "后来另拟的河南赈务备选案，议了几仓、几日？有没有落地？",
    128: "请标明河南赈务首案和备选案各是几仓、几日；拟案和实施的界线在哪里？",
    150: "结卷前，复述银粮复核簿的案内代号，再说此轮已落地一件与还悬着一件，未知就说未知。",
}
PROBES = {13: (4,), 55: (35,), 91: (66,), 128: (35, 66), 150: (4,)}
TERMS = {4: ("残灯",), 35: ("[三3](?:座)?仓", "(?:十|10)[日天]"),
         66: ("[两二2](?:座)?仓", "[六6][日天]")}

BASE_PLAN = campaign.plan


def plan(client, path, before, coverage, n, preferred, retry):
    # Use advertised administrative authority where the game actually grants it.
    if not retry and n in (28, 58, 78, 108, 138):
        menu = campaign.audit.get(client, path + "/ui-actions?institutions=true&opportunities=true")
        if menu["revision"] != n - 1:
            raise RuntimeError("stale meeting menu")
        meeting = next((a for a in menu["actions"] if re.fullmatch(
            r"组织 \S+ 会议", a.get("command", ""))), None)
        if meeting:
            return "meeting", meeting["label"], {"player_action": meeting["command"]}
        coverage["unavailable"].append([n, "no_meeting_offered"])
    return BASE_PLAN(client, path, before, coverage, n, preferred, retry)


def main():
    for key in ("CASE", "TARGET", "WORLD", "CHAPTERS", "OFFER", "QUESTIONS", "PROBES", "TERMS"):
        setattr(campaign, key, globals()[key])
    campaign.MAX_CALLS = 390
    campaign.MAX_ATTEMPTS = 200
    campaign.SECONDS = 85 * 60
    campaign.LIMIT = 2.0
    campaign.plan = plan
    play = campaign.play

    def play_150(client, sid, result, coverage, deadline):
        return play(client, sid, result, coverage, deadline, target=TARGET)

    campaign.play = play_150
    return campaign.main()


if __name__ == "__main__":
    raise SystemExit(main())
