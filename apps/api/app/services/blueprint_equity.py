"""Recognize a bounded, reviewable CNY investment opening. No signatures."""
import re

_DIGITS = "零一二三四五六七八九"
_NUMBER = r"(?:[0-9]{1,10}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])"
_AMOUNT = rf"({_NUMBER})(千万|百万|十万|亿|万|千|百|)(?:元人民币|人民币|元)"


def _number(raw):
    if raw.isascii():
        return int(raw)
    raw = raw.replace("两", "二")
    if "十" in raw:
        tens, ones = raw.split("十")
        return _DIGITS.index(tens or "一") * 10 + _DIGITS.index(ones or "零")
    return _DIGITS.index(raw)


def _amount(pair):
    number, unit = pair
    return _number(number) * {"":1, "百":100, "千":1000, "万":10000, "十万":100000,
                            "百万":1000000, "千万":10000000, "亿":100000000}[unit]


def matches(prompt):
    return re.search(r"股权投资|投资.{0,12}(?:股权|入股)|认购新增", prompt)


def carried_cash(prompt):
    """The same explicit source-of-funds recognizer used in preview and recheck."""
    if re.search(r"(?:玩家|主角|我)[^，。；]{0,8}(?:不|没有|未|不能)(?:携带|带着|带|持有现金)", prompt):
        return None
    balances = re.findall(r"(?:^|[，。；：、\s]|我|玩家|主角)(?:玩家[\u4e00-\u9fff]{0,6})?(?:携带|带着|带|持有现金|初始资金为?)" + _AMOUNT, prompt)
    if len(balances) != 1:
        return None
    cash = _amount(balances[0])
    return cash if 0 < cash <= 10**9 else None


def explicit_request(prompt):
    if not matches(prompt) or carried_cash(prompt) is None:
        return False
    # A request to discuss not investing does not require a share pool.
    return not re.search(r"(?:不|无需|不要|暂不)(?:想|愿意|准备|进行|考虑|需要|做)?(?:股权投资|投资|认购)", prompt)


def configure(design, prompt, blueprint):
    if not matches(prompt):
        return ""
    if blueprint.meeting_required:
        return "本次保留会议身份，尚未配置外部投资人。请在审核中核对账户和股权。"
    cash = carried_cash(prompt)
    if cash is None or not explicit_request(prompt):
        return "未识别唯一且明确的玩家投资资金。请在开局写明资金和股权意向，再核对股权条件。"
    design["attributes"]["money"] = dict(label="现金", kind="integer", default=0,
                                         minimum=0, maximum=10**9, unit="CNY")
    design["attributes"]["progress"]["label"] = "尽调进度"
    design["actions"]["inspect"]["label"] = "核对客户回款"
    design["actions"]["organize"]["label"] = "整理股权尽调底稿"
    design["initial_accounts"] = [
        dict(entity_kind="character", entity_id="player", attribute_id="money", value=cash),
        dict(entity_kind="faction", entity_id="office", attribute_id="money", value=0),
    ]
    design["organizations"].append(dict(faction_id="office", members={"guide":"chair"},
        offices={"chair":dict(title="公司代表", actions=["internal_reform","trade"], rank=75)}))
    terms = {}
    original = 100
    note = "尚无认购方案。请明确出资和投后比例，例如“三千万元认购新增二十五份，占投后百分之二十”。"
    offers = re.findall(r"(?:^|[，。；：\s]|是|以|出资)" + _AMOUNT +
                        rf"认购新增({_NUMBER})份[，,]?占投后(?:百分之({_NUMBER})|([0-9]{{1,2}})%)", prompt)
    # Where only a percentage is quoted, normalize to 100 post-issue units.
    simple = re.findall(r"(?:^|[，。；：\s]|以|出资|是)(?:增资|投资)" + _AMOUNT +
                        r"[，,]?(?:占投后|投后持股|获得)(?:百分之(" + _NUMBER + r")|([0-9]{1,2})%)", prompt)
    for number, scale, chinese, digits in simple:
        pct = _number(chinese or digits)
        offers.append((number, scale, str(pct), chinese, digits))
    if len(offers) == 1:
        amount = _amount(offers[0][:2])
        units, percent = _number(offers[0][2]), _number(offers[0][3] or offers[0][4])
        if 0 < amount <= cash and 0 < percent < 100 and units and units * 100 % percent == 0:
            original = units * (100 - percent) // percent
            if original + units <= 10**9:
                terms["rounda"] = dict(operation="issue", recipient=dict(kind="character", id="player"),
                                       units=units, cash=amount, npc_values={"guide":20})
                note = f"候选增资 {amount:,} 元，新增 {units} 份，投后占 {percent}%。各方确认后才结算。"
            else:
                original = 100
    design["rights"] = [dict(id="equity", name=blueprint.organization+"股权",
        target=dict(kind="faction", id="office"), mode="share", rights=["ownership","vote","revenue"],
        holders=[dict(holder=dict(kind="character", id="guide"), units=original)],
        cash_attribute="money", representatives={"office":"chair"}, terms=terms)]
    return (f"玩家现金 {cash:,} 元，尚未持股。拟设{blueprint.organization}初始现金为零，"
            f"{blueprint.guide}为公司代表并持有全部 {original} 份。{note}")
