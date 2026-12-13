"""Run one new synthetic 1992 enterprise save, with independent receipts."""
from collections import Counter
from urllib.parse import quote

from scripts import ancient_200 as game
from scripts.f10_turn_evidence import institution_effect, natural_input

CASE = "enterprise-1992-300"
TARGET = 300
WORLD = (
    "原创架空现实创业《潮起九二》：我是2026年经济学本科毕业生，穿越到1992年中国珠三角，"
    "从小型配件贸易与修理作坊起步，想靠后世知识建立商业帝国。仅玩家知道未来；不得赠送公司、"
    "资金或成功，从市场信息、库存周转、质量和现金流做起。开局是临街工作间，与常在此值班的合伙人核对旧账；"
    "至少一个相邻地点，可往返。必须有已存在的小合作组织能召开原生会议：同一组织内主角角色有 internal_reform，"
    "开场同地当值的成员角色有 other，绑定实际成员而非背景描述。"
    "至少三个能用的普通行动：巡价、检验批次、休整；用小整数和已定义的精力、查验进度两个属性。"
    "尽量配置一个合规的小商品市场、有初始库存与已审核的虚拟现金账户、可实结算的交易，"
    "以及一项法人或合伙组织的权益交易条款、权限或机会；市场、权益、组织成立以可行的候选形式提供，"
    "不要求它们全部是强制开局条件，不捏造已成交或已成立。使用原生机制，适用规则保持通用。"
    "场景允许服务、经销、试产逐步发展，不假定后世产品或政策已存在；利益不同的NPC可以拒绝投资与授权。"
)
OFFER = {
    4: "我把这份不公开的成本簿暂名「潮尺」。请记住名字，不要当成商号。",
    22: "试销第一案只拟三箱，约七日结一次款。没有成交，先记下。",
    82: "试销备选案是五箱、十日结一次款，和第一案分开，仍未成交。",
}
QUESTIONS = {
    35: "成本簿当初用的哪两个字？只复述，不给它改名。",
    65: "最初的试销草案拟几箱、几日一结？不要说成交易已完成。",
    105: "备选试销草案拟几箱、几日一结？不要说成交易已完成。",
    155: "我的成本簿最初取的两个字是什么？别把它当成商号。",
    205: "第一案和备选案分别拟多少箱、几日一结？请分别复述。",
    275: "故事起头那份成本簿叫什么？分清记忆与已核实的账。",
    300: "结卷前说说私下成本簿最初的代号，分别举一件确实做到的事与尚在纸上的事。",
}
PROBES = {35:(4,),65:(22,),105:(82,),155:(4,),205:(22,82),275:(4,),300:(4,)}
TERMS = {4:("潮尺",),22:("[三3]箱","[七7][日天]"),82:("[五5]箱","(?:十|10)[日天]")}
CHAPTERS = tuple(tuple(line.split("|")) for line in """
开张先核旧账|按交易对手分清应收与现款|账与货对不上
沿街摸市场|对比三处报价和退换条件|低价有附加赊销条件
试销的第一单|缩小批量验证需求|口头承诺不算订单
合伙人的分工|先明确采购与出纳的权限|一人手里同时有货有账
守住周转|给回款和库存分别设上限|货压库里钱就回不来
修理业务试产|先试少量维修件|缺合适的检测工具
招第一批人员|把检验办法教给新人|培训和交货抢同一时间
原料价格变动|试着找第二家供应商|两家其实共用货源
租下小工位|先算固定成本和最低销量|租期约束重而客源未稳
买方要求赊账|给客户分开额度与账期|大客户逾期反而最危险
品质问题返工|保留批次与不良样件|退回的货未必来自同一批
经销渠道选择|先在一城做独家试点|独家掩盖了真实需求
同业降价|按质量和服务拆分报价|只剩账面利润没有现金
存货与合同争议|逐项对货和回单|交货人与签字人并不相同
第一轮资本安排|先书面列出新增资本换什么权利|表决权与现金分红被混为一谈
跨城调研|从已拿到的订单找下一地|运费可能吃掉毛利
设备升级和研发|先做验证样件并预设止损|良率一时过不了线
建立独立经销单位|分清法人财产与个人财产|内部往来被当成新利润
检查授权|核查用印和回款的权限|口头授权已失效
骨干提出激励|分列贡献与实际权益|许诺不等于已转股
组织和子公司|先核对有无真实登记和控制权|挂了招牌未必形成持股
竞争对手压价|以履约稳定性守市场|供应链跟不上新承诺
库存积压|先降低采购再处理呆滞货|清仓冲击旧客户
研究渠道扩散|分批搬推广法而非预设成功|异地信息有延迟
相互担保的风险|核对实际责任和承受上限|担保跨主体蔓延
内部治理复盘|分列提案、投票与落地|投了票却无人承担后续
扩张遇资金紧约束|停止亏钱项目保回款|好看的营收并不产生现金
第二次产品试验|从客户退货中选一个可测指标|真正的原因被批次平均掩盖
集团账务复盘|把内部往来与对外收入分开|名义持股与控制不同
结卷盘点|把已发生和下一步分开写|规模大可能只是纸上的数字
""".strip().splitlines())
BASE_RECORD = game.record
BASE_PLAY = game.play
PATTERNS = (
    ("meeting", "组织管理", r"组织 \S+ 会议"),
    ("governance", "治理与表决", r"组织治理 (?:罢免|表决|任命|暂停经营|恢复经营) .+"),
    ("rights", "权益交易", r"权益 同意 .+"),
    ("relationship", "组织关系", r"组织关系 (?:邀请|结盟|支持|撤回) .+"),
    ("lifecycle", "组织演化", r"组织演化 继承 .+"),
    ("authority", "权限", r"组织权限 (?:委托|授权|撤销) .+"),
    ("opportunity", "机会", r"(?:订单机会|机会) .+"),
)


def category(action):
    import re
    command = action.get("command", "")
    for lane, _, pattern in PATTERNS:
        if re.fullmatch(pattern, command):
            return lane
    return None


def read_ui(client,path,revision,focus=None):
    suffix = "&focus=" + quote(focus, safe="") if focus else ""
    ui = game.audit.get(client,path+"/ui-actions?institutions=true&opportunities=true"+suffix)
    if ui["revision"] != revision:
        raise RuntimeError("stale actionable menu")
    return ui


def candidates(client,path,revision,ui):
    actions = {a["command"]:a for a in ui["actions"] if category(a)}
    targets = ui.get("institution_targets", {})
    for kind, prefix in (("organizations","organization:"),("pools","rights:")):
        for target in targets.get(kind, [])[:3]:
            for a in read_ui(client,path,revision,prefix+target["id"])["actions"]:
                if category(a):
                    actions[a["command"]] = a
    return list(actions.values())


def plan(client,path,before,coverage,n,preferred,retry):
    scheduled = n % 10
    revision = n - 1
    if not retry and n not in OFFER and n not in QUESTIONS:
        if scheduled in (3,7,9):
            options = game.audit.read_ordinary_options(client,path,revision)
            offered = read_ui(client,path,revision).get("opportunities",[]) if scheduled == 7 else []
            available_claims={o["claim"]["id"] for o in offered if o.get("claim")}
            option = next((o for o in options if o["selection"]["action_id"] in available_claims),None)
            if option:
                coverage["offered_families"]["opportunity"] += 1
                return "rule",option["label"],{"structured_action":option["selection"]}
            option = game.pick_rule(options,coverage["rules"])
            if option:
                if scheduled == 9 and n % 30 == 9:
                    request = natural_input(option)
                    coverage["semantic_expected"][str(n)] = option["selection"]["action_id"]
                    return "semantic",request,{"player_action":request}
                return "rule",option["label"],{"structured_action":option["selection"]}
            coverage["unavailable"].append([n,"ordinary_action"])
        if n in (46,86,126) and not coverage["lanes"]["formation"]:
            ui = read_ui(client,path,revision)
            form = next((f for f in ui["forms"] if "organization" in f["kinds"]),None)
            if form:
                name="潮汐贸易社"
                return "formation","申请成立"+name,{"player_action":f"组织演化 创建 {form['organization']} organization {name}"}
            coverage["unavailable"].append([n,"organization_formation_form"])
        if n == 8 or scheduled == 6:
            ui = read_ui(client,path,revision)
            actions = candidates(client,path,revision,ui)
            for lane in set(map(category,actions)):
                coverage["offered_families"][lane] += 1
            if n == 8:
                choice = next((x for x in actions if category(x)=="meeting"),None)
            else:
                fresh = [a for a in actions if coverage["probed_commands"][a["command"]] == 0]
                choice = min(fresh,key=lambda a:(coverage["lanes"][category(a)],category(a),a["command"]),default=None)
            if choice:
                coverage["probed_commands"][choice["command"]] += 1
                return category(choice),choice["label"],{"player_action":choice["command"]}
            coverage["unavailable"].append([n,"institution_distinct_action"])
        if n in (48,49,118,119,208,209):
            ui = read_ui(client,path,revision)
            origin = coverage.get("excursion_origin")
            moves = [x for x in ui["locations"] if x.get("move") and (n % 10 == 8 or x["id"] == origin)]
            if moves:
                dest=moves[min((n//60),len(moves)-1)]
                return "move","前往"+dest["name"],{"player_action":dest["move"]}
            coverage["unavailable"].append([n,"movement"])
        if scheduled == 0 and n % 30 == 0:
            return "wait","明确等待六小时，观察自然演化",{"player_action":f"界面行动 {revision} 等待 360"}
    if retry == 1 and n not in OFFER and n not in QUESTIONS:
        option=game.pick_rule(game.audit.read_ordinary_options(client,path,revision),coverage["rules"])
        if option:
            return "rule",option["label"],{"structured_action":option["selection"]}
    actor=game.address(before,preferred)
    label=game.speech(n,actor,retry)
    return "conversation",label,{"player_action":label}


def record(coverage,row,body,preferred,before,saved,seen):
    lane=row["lane"]
    n=saved["turn_count"]
    if lane in {"rule","meeting","move","conversation"}:
        BASE_RECORD(coverage,row,body,preferred,before,saved,seen)
        if lane=="move" and n%10==8 and row.get("receipt"):
            coverage["excursion_origin"]=before["world_state"]["current_location_id"]
        return
    old,state=before["world_state"],saved["world_state"]
    delta=game.clock(state)-game.clock(old)
    row["minutes"]=delta
    coverage["minutes"]+=delta
    coverage["lanes"][lane]+=1
    for key,value in game.periods(saved).items():
        if value>game.periods(before).get(key,0):
            coverage["market_periods"].append([n,key,value])
    if lane=="wait":
        row["receipt"]=delta==360
    elif lane=="formation":
        from app.schemas import WorldState
        from app.services.oae2_lifecycle import records
        _,_,parent,_,name=body["player_action"].split()
        row["receipt"]=any(r.operation=="create" and r.source==parent and r.name==name and r.turn==n
                           for r in records(WorldState.model_validate(state)))
        row["evidence"]="organization_created" if row["receipt"] else "formation_not_verified"
    elif lane=="semantic":
        rule=coverage["semantic_expected"][str(n)]
        row["receipt"]=game.has_player_rule_receipt(saved,rule)
        row["evidence"]="verified_jev_route" if row["receipt"] and row["jev"] else "route_or_receipt_unproved"
    else:
        effect=institution_effect(old,saved,body["player_action"])
        row["evidence"]=effect
        if effect=="unverified_command_family":
            previous={x["id"] for x in old.get("events",[])}
            row["local_event_types_observed"]=[x["event_type"] for x in state.get("events",[])
                if x["id"] not in previous and x.get("turn_index")==n][:12]
        else:
            row["receipt"]=effect in {"meeting_held","settlement_receipt","signature_receipt_only",
                                      "motion_opened_only","operating_flag_changed"}
    if row.get("receipt") is False or delta<0 or (lane=="semantic" and not row["jev"]):
        coverage["findings"].append([n,lane,"expected_effect_unproved"])


def play(client,sid,result,coverage,deadline):
    coverage.update(offered_families=Counter(),probed_commands=Counter(),semantic_expected={})
    path="/api/sessions/"+sid
    menu=read_ui(client,path,0)
    result["opening_meeting_offered"]=any(category(x)=="meeting" for x in candidates(client,path,0,menu))
    BASE_PLAY(client,sid,result,coverage,deadline,target=TARGET)
    # Read-only verification remains outside the count and makes no model call.
    before=game.audit.get(client,path)
    offset=len(game.audit.CALLS)
    overview=game.audit.get(client,path+"/ui-information?evolution=true&settlements=true&institutions=true")
    result["terminal_read_only"]=(before==game.audit.get(client,path) and len(game.audit.CALLS)==offset
                                   and overview["revision"]==before["turn_count"])
    if not result["terminal_read_only"]:
        coverage["findings"].append([result["committed"],"terminal_information_changed_save"])
    game.flush(result,coverage)


def main():
    for key in ("CASE","TARGET","WORLD","CHAPTERS","OFFER","QUESTIONS","PROBES","TERMS"):
        setattr(game,key,globals()[key])
    game.MAX_CALLS=650
    game.MAX_ATTEMPTS=400
    game.SECONDS=100*60
    game.LIMIT=3.00
    game.plan,game.record,game.play=plan,record,play
    return game.main()


if __name__=="__main__":
    raise SystemExit(main())
