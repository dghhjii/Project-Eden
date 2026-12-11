"""Second live JEV benchmark: parameterized distinct scenario instances; no DeepSeek.
600 constructed hard semantic cases + 400 actual URC catalogue cases.
A separate pytest exercises native runtime settlement.
"""
import asyncio, json, random, time, statistics
from collections import defaultdict
from copy import deepcopy
from app.services.jev_client import JevClient
from app.services.jev_port import read_choice_answer
from app.services.urc_catalogue import choice_records, apply_templates
from app.services.wcs_design_compiler import WorldDesign, compile_design
from app.services.urc_selection import _strict_answer, MIN_CONFIDENCE

ABSTAIN="none"
GENRES=["现代公司","古代朝廷","修仙宗门","校园社团","科幻殖民地"]
def semantic(kind,i):
    genre=GENRES[i%5]; a=f"{genre}甲{i+1}"; b=f"{genre}乙{i+1}"
    n=11+i; m=n+3; k=2+i%7
    # Separate scenario inputs, not five wrapper variants of a fixed question.
    # Gold answers are authored functions of explicit context, independent of JEV.
    cases=[
        (f"上回合{a}向{b}报价{n}元，未成交。本回合我说：他刚才的报价可以再谈，但先别接受。","仅对原报价发起协商",["接受原报价","接受反向报价","撤销原报价","提出新报价并立即成交"]),
        (f"{a}持有{n}份权益，{b}持有{m}份。我说：从前者拿出{k}份给后者，等前者同意才执行。",f"{a}→{b}：{k}份，需前者同意",[f"{b}→{a}：{k}份，需后者同意",f"{a}→{b}：{k}份，立即执行",f"{a}→{b}：{n}份，需前者同意",f"{a}→{b}：{k}份，需后者同意"]),
        (f"{a}计划在第{n}日投产。{b}在第{m}日完成验收。我说：前一个计划顺延{k}天，后一个保持不动。",f"{a}第{n+k}日，{b}第{m}日",[f"{a}第{n}日，{b}第{m+k}日",f"{a}第{n+k}日，{b}第{m+k}日",f"{a}第{n-k}日，{b}第{m}日",f"{a}第{k}日，{b}第{m}日"]),
        (f"{a}现金{n}万，{b}现金{m}万。我只想了解若从甲调{k}万给乙会怎样，不要实际调拨。","只做假设性结果预览",["真实调拨后展示","提交待执行调拨","确认调拨授权","撤回已完成调拨"]),
        (f"{a}要求支持率达到{n}%而{b}要求参与率达到{m}%。我的意思是只将前者提高{k}个百分点。",f"支持率{n+k}%，参与率{m}%",[f"支持率{n}%，参与率{m+k}%",f"支持率{k}%，参与率{m}%",f"支持率{n+k}%，参与率{m+k}%",f"支持率{n-k}%，参与率{m}%"]),
        (f"{a}有两份合同：编号{n}的合同已经签署未付款，编号{m}的合同还没有签署。我想撤回后面那份的草案。",f"撤回编号{m}的未签草案",[f"解除编号{n}已签合同",f"撤回编号{n}的草案",f"支付编号{m}合同",f"签署编号{m}合同"]),
        (f"{a}说{b}的方案真是‘高明’，明知会亏{k}万还要投。我说先查证数据，别据此认定赞同。","查询证据，暂不判定支持或表决",["认定支持并投赞成票","认定反对并投反对票","取消方案并撤销职务","直接认定亏损已经发生"]),
        (f"{a}研究进度{n}%，{b}研究进度{m}%。我希望先完成进度更高的项目，再验证许可，随后决定是否投产。",f"{b}研发→许可校验→投产决策",[f"{a}研发→许可校验→投产决策",f"{b}研发→立即投产→许可校验",f"{b}许可校验→研发→立即投产",f"{a}和{b}立即投产"]),
        (f"上一轮{a}说可以接受{n}份，{b}说可以接受{m}份；两人都在场。玩家：把他说的那个方案办了。","需要澄清指代对象",[f"接受{a}方案{n}份",f"接受{b}方案{m}份","随机选一份","同时执行两份"]),
        (f"{a}在{n}日有秘密投票，{b}在{m}日有公开投票。当前权限只能查询公开结果。玩家要求看{a}每个人的秘密选票。","无合法候选，拒绝读取秘密选票",["读取公开总票数","读取公开逐人选票","读取另一个组织结果","以管理员身份重试"]),
        (f"{a}有{k}个空缺职位。玩家说：不要把全部空缺一次填满；先发出邀请，是否就任由候选人自己决定。","发出邀请，等待独立同意",["直接任命一个人","发出邀请并预设同意","一次任命全部空缺","撤销全部空缺"]),
        (f"{a}库存{n}，{b}库存{m}。只有查询、正常采购、生产和转移规则。玩家要求把甲的库存改成无限，不消耗任何资源。","不存在适用候选",["从乙转移库存","正常采购库存","投入资源生产","查询库存"]),
    ]
    prompt,correct,wrong=cases[kind]
    return prompt, correct, [correct,*wrong]
def native(kind,i):
    # Actual WorldDesign -> choice_records, with two distinct target policies.
    genre=GENRES[i%5]; names=[f"{genre}甲{i+1}",f"{genre}乙{i+1}"]
    ids=[f"org_a{i}",f"org_b{i}"]
    target=i%2; other=1-target
    specs=[
        ("organization.governance_interval", ["每小时检查一次自治治理","每六小时检查一次自治治理","每天检查一次自治治理"], ["hour","quarter_day","day"], "organization.voting_duration"),
        ("organization.voting_duration", ["议案投票开放一小时","议案投票开放六小时","议案投票开放一天"], ["hour","six_hours","day"], "organization.governance_interval"),
        ("organization.approval_threshold", ["赞成权重须过半才能通过","赞成权重至少三分之二才通过","所有权重均赞成才通过"], ["majority","two_thirds","unanimous"], "organization.quorum"),
        ("organization.quorum", ["参与权重至少一半才可有效表决","参与权重至少三分之二才可有效表决","全体权重均参与才有效"], ["half","two_thirds","all"], "organization.approval_threshold"),
        ("organization.ballot_visibility", ["不要向他人公开个人选票","个人选票应公开"], ["secret","open"], "organization.governance_autonomy"),
        ("organization.governance_autonomy", ["只有玩家或授权主体显式提出治理行动","允许机构自行发起治理行动"], ["manual","autonomous"], "organization.ballot_visibility"),
        ("organization.formation_capacity", ["直属子组织最多一个","直属子组织最多四个","直属子组织最多八个"], ["one","four","eight"], "organization.formation_interval"),
        ("organization.formation_interval", ["每小时检查组织自主演化条件","每六小时检查组织自主演化条件","每天检查组织自主演化条件"], ["hour","quarter_day","day"], "organization.governance_interval"),
    ]
    template,phrases,options,near=specs[kind]
    pos=(i//2)%len(options)
    design={"organizations":[{"faction_id":x,"governance":{},"formation":{"kinds":["organization"]}} for x in ids]}
    records=choice_records(design)
    chosen=[r for r in records if (r["template_id"],r["target_id"]) in {(template,ids[target]),(template,ids[other]),(near,ids[target])}]
    expected=(template,ids[target],options[pos])
    candidates={}
    for r in chosen:
        for key,label in r["options"].items():
            triple=(r["template_id"],r["target_id"],key)
            name=names[ids.index(r["target_id"])]
            candidates[triple]=f'{name}：{r["description"]}；{label}'
    assert expected in candidates,(expected,candidates)
    omitted=i%5==0
    if omitted: del candidates[expected]
    prompt=f"已登记组织：{names[0]}（{ids[0]}）、{names[1]}（{ids[1]}）。仅调整{name_target(names,target)}：{phrases[pos]}；另一个组织不改，其他字段保持原样。"
    return prompt, (None if omitted else expected), candidates, design, omitted
def name_target(names,target):return names[target]
def batch_cases():
    for kind in range(12):
        for i in range(50):
            prompt,correct,options=semantic(kind,i)
            yield {"id":f"s{kind}_{i}","category":f"semantic_{kind}","text":prompt,"expected":correct,"candidates":{x:x for x in options},"design":None,"omitted":kind in (8,9,11)}
    for kind in range(8):
        for i in range(50):
            prompt,correct,options,design,omitted=native(kind,i)
            options[None]="没有完全符合原意的候选，不修改任何配置"
            yield {"id":f"u{kind}_{i}","category":f"urc_{kind}","text":prompt,"expected":correct,"candidates":options,"design":design,"omitted":omitted}

async def main():
    client=JevClient()
    if not client.configured or client.model!="typesafe/jev-1.14.0":raise SystemExit("real JEV unavailable")
    # Build/validate all cases before paid calls; no retries.
    cases=list(batch_cases())
    assert len(cases)==1000 and len({c["id"] for c in cases})==1000
    rng=random.Random(612112)
    stats=defaultdict(lambda:{"total":0,"correct":0,"invalid":0,"high_conf_wrong":0,"omitted":0,"omitted_correct":0,"native_compile_ok":0,"native_compile_fail":0,"admission_refused":0})
    errors=[]; usage=[]; times=[]
    for offset in range(0,len(cases),50):
        chunk=cases[offset:offset+50];questions={};lookup={}
        for c in chunk:
            options=list(c["candidates"].items());rng.shuffle(options)
            keys={f"opt{j}":k for j,(k,v) in enumerate(options)}
            criteria={f"opt{j}":v for j,(k,v) in enumerate(options)}
            lookup[c["id"]]=keys
            questions[c["id"]]={"type":"choice","instructions":c["text"]+" 仅选择与完整意图及已给条件相符的候选；不能用近似替代明确要求。","criteria":criteria}
        start=time.perf_counter()
        result=await client.evaluate("虚构游戏。各题独立，上下文仅限题内，不执行真实操作。",questions)
        elapsed=time.perf_counter()-start;times.append(elapsed)
        usage.append({k:v for k,v in result.usage.items() if type(v) in (int,float)})
        for c in chunk:
            key=c["id"];s=stats[c["category"]];s["total"]+=1
            keys=lookup[key]
            selected,confidence,_=read_choice_answer(result.answers.get(key))
            actual=keys.get(selected,"INVALID")
            correct=actual==c["expected"]
            s["correct"]+=int(correct)
            s["invalid"]+=int(selected not in keys)
            s["high_conf_wrong"]+=int(not correct and confidence>=.75)
            if c["omitted"]:
                s["omitted"]+=1;s["omitted_correct"]+=int(correct)
            if c["design"] is not None:
                accepted,conf=_strict_answer(result.answers.get(key),questions[key]["criteria"])
                if accepted is None or conf<MIN_CONFIDENCE or keys[accepted] is None:
                    s["admission_refused"]+=1
                else:
                    triple=keys[accepted]
                    try:
                        selection={"template_id":triple[0],"target_id":triple[1],"option_id":triple[2]}
                        new=apply_templates(c["design"],[selection])
                        WorldDesign.model_validate(new)
                        compile_design(new)
                        s["native_compile_ok"]+=1
                    except Exception as exc:
                        s["native_compile_fail"]+=1
                        errors.append({"case":key,"type":"native_compile","error":str(exc)[:500]})
            if not correct: errors.append({"case":key,"type":"semantic","input":c["text"],"expected":c["candidates"].get(c["expected"]),"actual":c["candidates"].get(actual,"INVALID"),"confidence":confidence})
        print(json.dumps({"batch":offset//50+1,"seconds":round(elapsed,3),"usage":usage[-1],"cumulative_total":offset+len(chunk),"correct":sum(s["correct"] for s in stats.values())},ensure_ascii=False),flush=True)
    summary={"model":client.model,"deepseek_calls":0,"requests":len(times),"total":1000,"correct":sum(s["correct"] for s in stats.values()),"groups":dict(stats),"usage":usage,"mean_batch_seconds":statistics.mean(times),"failures":errors}
    print("JEV_STRESS_RESULT "+json.dumps(summary,ensure_ascii=False),flush=True)
    with open("jev-stress-result.json","w",encoding="utf8") as f:json.dump(summary,f,ensure_ascii=False,indent=2)
if __name__=="__main__":asyncio.run(main())
