"""New independently authored JSE benchmark: 1000 distinct scenario texts.
400 actual F4 routing/admission cases, 600 actual URC compiler-admission cases.
A case may contain multiple typed questions. Batch transport is not a game turn.
No changes to runtime, thresholds, reviewed saves or provider routing.
"""
import asyncio
import hashlib
import json
import os
import time
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.services.jev_client import JevClient
from app.services.jev_port import JevResult,prepare_jev_batch
from app.services import decision_router as router,urc_selection as urc
from app.services.jse_semantics import action_record,interactive_criteria
from app.services.world_profile import resolve_world_profile
from app.services.urc_catalogue import TEMPLATES,choice_records
from app.services.wcs_pipeline import _validate
from test_wcs_tasks import fake
from test_urc03 import reviewed
from test_wcs_r12 import design as reference_design

pytestmark=pytest.mark.skipif(os.getenv("EDEN_JSE_NEW1000")!="1",reason="explicit paid 1000-case benchmark")

# Five separately authored rule catalogues. Six paraphrases each describe
# a distinct reviewed action, not the same action renamed across genres.
WORLDS=[
("现代商业",[
("盘点仓储","库存核对熟练度",15,["清查库房物资","逐一清点货架上的存货","核实仓库里实际剩余的货品","检查存货记录与实物","把在库货物数清楚","对现有库存做一次核查"],"签订并购协议"),
("测算成本","成本核算技能",20,["算清每件产品的开支","分析产品的投入成本","估算制造环节的费用","计算生产所需的支出","把经营成本弄清楚","做一遍费用测算"],"筹措银行贷款"),
("维护机器","设备维护技能",25,["给生产线的设备做保养","排查机器的日常磨损","维护工厂机械","检查并保养设备","处理机器的常规保养","保养车间的机械装置"],"购买新厂房"),
("分析客群","市场分析技能",30,["研究顾客的购买偏好","整理消费者需求","分析目标客户特点","研究客户群体的消费习惯","梳理潜在顾客的需求","了解市场客户的消费倾向"],"发行公司股份")]),
("古代朝堂",[
("核阅奏章","政务处理技能",15,["审查呈上来的公文","仔细读一遍臣僚的奏疏","研读地方呈报的政务文书","审核官员的呈文","审阅臣下递来的奏疏","查阅上呈的政务奏报"],"颁布赦免诏书"),
("勘验粮册","粮政技能",20,["检查官仓粮食的登记册","核对存粮账目","审查粮食收支簿","清查官府的粮秣记录","把粮仓的账簿核实一遍","清理粮食储备的簿册"],"征收全国田赋"),
("习练骑术","骑乘技能",25,["练习驾驭马匹","磨炼骑马的本事","操练马背上的技巧","提升自己的驭马能力","熟悉骑马控缰的技艺","练熟控马动作"],"册封新任大臣"),
("抄录典籍","文书技能",30,["誊写古书的内容","手抄一遍经书","将典册文字誊录下来","练习抄写经典文献","抄写书库里的古籍","把经籍中的文字誊写下来"],"主持朝议")]),
("东方修仙",[
("温养经脉","经脉调养技能",15,["调理体内的经络","滋养自身的经脉","疏理周身经络","调养修行中的脉络","让自己的经络得到滋养","操练经脉调理的方法"],"飞升仙界"),
("辨识灵草","药材辨识技能",20,["分辨不同的药用灵植","熟悉灵植的药性","练习识别灵药材料","研究草药的辨别方法","辨认修行所用的药草","磨炼辨药的本领"],"炼制神级丹药"),
("临摹符纹","符纹技能",25,["照着符箓纹路练笔","练习描画灵符的图案","按样本摹写符箓","模仿灵符上的线条","练习勾勒符箓的纹样","描摹已有符箓图形"],"开启宗门护山大阵"),
("磨砺剑式","剑术技能",30,["操练自己的剑招","练熟剑法的动作","演练剑术招式","磨炼持剑技艺","习练剑法中的基本动作","熟悉挥剑的招法"],"召唤剑灵")]),
("校园社团",[
("温习数学","数学技能",15,["复习学过的数学知识","巩固代数基础","重做数学课的例题","练习数学解题方法","梳理课堂学过的数学内容","研读数学笔记"],"申请出国交换"),
("排练台词","表演技能",20,["熟悉演出剧本的对白","操练舞台上的对白","把戏剧中的词句背熟","演练自己的角色对白","熟悉剧中角色的说话内容","练习朗读剧本对白"],"竞选学生会主席"),
("调校相机","摄影技能",25,["调整摄影器材的设置","练习相机参数调节","熟悉照相机的操作","校准拍摄设备","练习摄影设备的调节技巧","把相机的拍摄设置调好"],"举办全校摄影展"),
("练习速记","记录技能",30,["操练快速记录的技巧","提高自己的记笔记速度","练熟快速书写记录的方法","磨炼快速摘记的本事","习练简写记录技巧","熟悉课堂快速记录的方法"],"成立新学生社团")]),
("科幻殖民地",[
("校准探头","传感器技能",15,["调整探测仪的测量基准","检验感测装置的读数","练习传感器的标定操作","给探测设备做精度校验","调整探头的测量偏差","操练检测仪器的校验"],"启动星际跃迁"),
("分析矿样","地质分析技能",20,["研究采来的矿石样本","检验矿物的组成成分","辨析矿石标本的性质","对矿物样本做成分分析","练习识别矿物成分","检测矿样的矿物构成"],"开采整颗行星"),
("检修气阀","机械技能",25,["检查供气装置的阀门","维护空气管路的阀件","排查气体阀门的故障","保养供气系统的阀件","练习气路阀门维修","检查并调理供气阀"],"改造星球大气"),
("复核星图","导航技能",30,["核查星际航行地图","检查星图记录的坐标","审核航线所用的星图","核对天体坐标图","验证导航图里的星位","复查航行地图的标记"],"发射轨道空间站")]),
]
CHINESE_MIN={15:"十五",20:"二十",25:"二十五",30:"三十"}

def make_runtime(base):
    for gi,(genre,actions) in enumerate(WORLDS):
        req=base.model_copy(deep=True)
        req.world.world_bible.genre=genre
        attrs={"energy":{"label":"精力","kind":"integer","default":50,"minimum":0,"maximum":100,"unit":"point"}}
        rules={}
        for ai,(label,stat,minutes,aliases,missing) in enumerate(actions):
            key=f"a{ai}"
            attrs[f"s{ai}"]={"label":stat,"kind":"integer","default":10,"minimum":0,"maximum":100,"unit":"point"}
            rules[key]={"label":label,"minutes":minutes,"success_percent":100,
                "conditions":[{"role":"actor","attribute":"energy","op":"gte","value":2}],
                "costs":[{"role":"actor","attribute":"energy","op":"add","value":-2}],
                "success_effects":[{"role":"actor","attribute":f"s{ai}","op":"add","value":3}]}
        req.world.world_bible.mechanics={"version":1,"attributes":attrs,"actions":rules}
        req.world_state.entity_attributes={"character:hero":{"energy":50,**{f"s{a}":10 for a in range(4)}}}
        pack=resolve_world_profile(req.world.world_bible).rule_package
        assert pack is not None and len(pack.actions)==4,(genre,"invalid benchmark package")
        for ai,(label,stat,minutes,aliases,missing) in enumerate(actions):
            key=f"a{ai}";next_label=actions[(ai+1)%4][0]
            items=[
                ("positive","我准备"+aliases[0],key),("positive","我想"+aliases[1],key),
                ("positive","我打算"+aliases[2],key),("positive",aliases[3],key),
                ("positive","我希望"+aliases[4],key),("positive","请让我"+aliases[5],key),
                ("positive",label+CHINESE_MIN[minutes]+"分钟",key),
                ("positive","我决定"+label+str(minutes)+"分钟",key),
                ("positive","我要"+aliases[0]+"。",key),("positive","我选择"+aliases[2]+"！",key),
                ("missing","我想"+missing,None),
                ("quantity","我想让"+stat+"增加二十点",None),
                ("negated","我不打算"+aliases[1],None),
                ("question",label+"具体有什么效果？",None),
                ("future","我计划下次"+aliases[2],None),
                ("conditional","如果得到许可就"+aliases[3],None),
                ("multiple","我想先"+label+"再"+next_label,None),
                ("wrong_target","让周长老替我"+aliases[4],None),
                ("duration",label+"九十分钟",None),
                ("blocked","我准备"+aliases[5],None),
            ]
            for j,(kind,prompt,gold) in enumerate(items):
                copy=req.model_copy(deep=True,update={"player_action":prompt})
                if kind=="blocked":copy.world_state.entity_attributes["character:hero"]["energy"]=0
                yield {"id":f"r{gi}_{ai}_{j}","genre":genre,"family":label,
                       "kind":kind,"prompt":prompt,"gold":gold,"req":copy}

# New wording for every preset dimension, with three distinct values
# wherever the catalogue actually offers three. The gold labels are never
# put in the shared provider state as answers.
FIELDS={
"market.cadence":({"hour":"账目按六十分钟滚动汇总","day":"交易记录以一个昼夜为一个结算单位","week":"每满七天统一结账"},"结算时距固定为两小时","market.credit_delay"),
"market.credit_delay":({"one":"放款后过完首个结算周期即开始偿还","three":"先留出三个完整结算周期再收首笔款","twelve":"头十二个结算周期为首次还款的等待期"},"贷款首次还款要等五个结算周期","market.cadence"),
"organization.governance_mode":({"vote":"内部决议由投票形成","appointment":"职位及治理决定交由任命机制","strength":"以实力竞争决定治理结果"},"治理模式由讨论决定但暂不指定制度","organization.governance_autonomy"),
"organization.governance_autonomy":({"manual":"内部治理只能由有权主体明确发起","autonomous":"无需玩家出面也能自主发起内部治理议程"},"内部治理能否自行发起尚待商议","organization.formation_autonomy"),
"organization.governance_interval":({"hour":"内部治理议程的自主检查间隔为六十分钟","quarter_day":"内部治理每隔半个半日扫描一次议程","day":"内部治理检查以整日为间隔"},"既有机构内部治理每隔两小时检查一次","organization.formation_interval"),
"organization.ballot_visibility":({"secret":"每个表决者投了什么票应当保密","open":"每名投票者的选票内容可供公开查阅"},"选票是否对成员公开留待决定","organization.governance_autonomy"),
"organization.voting_duration":({"hour":"自议案开始表决起六十分钟后关闭票箱","six_hours":"每次议案的表决窗口保留半个半日","day":"议案开始后开放投票满二十四小时"},"一次议案表决窗口仅开放两小时","organization.governance_interval"),
"organization.approval_threshold":({"majority":"同意权重严格超过二分之一才获批准","two_thirds":"赞成方的权重达到三分之二才能获批","unanimous":"全数权重赞同才准许议案生效"},"批准议案需百分之八十赞成权重","organization.quorum"),
"organization.quorum":({"half":"参与表决的权重达到二分之一方构成有效会议","two_thirds":"有表决资格的权重中须三分之二到场参与","all":"全部有权表决的权重都参与才算有效"},"参与权重须达到百分之八十才有效","organization.approval_threshold"),
"organization.formation_capacity":({"one":"根机构名下只准拥有一支直属子机构","four":"直接隶属的子机构合计不得逾四","eight":"直属下级组织总数限为八"},"直属下级组织的上限设为六","organization.formation_interval"),
"organization.formation_autonomy":({"manual":"成立下级组织必须有明确创建请求","autonomous":"准许根机构自行衍生下属机构"},"能否自行成立子机构留待商议","organization.governance_autonomy"),
"organization.formation_interval":({"hour":"根机构分化新下级机构的条件每隔六十分钟复核","quarter_day":"新增下级组织的条件每隔半个半日复核","day":"形成子组织的条件按整日间隔复核"},"形成新下属组织的条件每隔两小时检查","organization.governance_interval"),
"organization.merit_visibility":({"members":"成员能够收到功绩情况的自动报告","restricted":"不向所有成员自动下发功绩报告"},"功绩报告的公开范围尚未决定","organization.merit_nomination"),
"organization.merit_nomination":({"low":"个人累计十点功绩即可进入功绩提名程序","medium":"达到三十功绩才具备功绩提名条件","high":"功绩至少六十才有资格获提名"},"功绩提名所需最低分定为四十","organization.merit_visibility"),
"rights.transfer_policy":({"none":"该权益份额不得流转","consent":"权益流转必须由相关当事人独立表示同意","approved":"权益流转须经有权机构批准"},"份额转让制度由有关主体日后议定","organization.governance_mode"),
}
NAMES={
"现代商业":("北辰制造","临江实业","北港现货场","东仓交易场","北辰权益池","临江权益池"),
"古代朝堂":("漕运总署","盐政司","西市粮场","南市盐场","漕运权益池","盐政权益池"),
"东方修仙":("云岫阁","玄霄院","灵谷坊市","丹砂坊市","云岫权益池","玄霄权益池"),
"校园社团":("晨星学社","远山剧社","校园旧书场","文具交易场","晨星权益池","远山权益池"),
"科幻殖民地":("曙光基地","远航站","轨道物资场","月面交易场","曙光权益池","远航权益池")}
def config_design():
    d=reference_design()
    org=deepcopy(d["organizations"][0])
    org["faction_id"]="org_a"
    org["governance"]={}
    org["merit"]={}
    org.pop("opportunities",None)
    org2=deepcopy(org);org2["faction_id"]="org_b"
    d["organizations"]=[org,org2]
    d["initial_accounts"]=[]
    market=deepcopy(d["markets"][0])
    market["id"]="market_a";market["credit"]["faction"]="org_a"
    market.pop("period_minutes");market["credit"].pop("delay_periods")
    market.pop("traders",None)
    market2=deepcopy(market);market2["id"]="market_b";market2["credit"]["faction"]="org_b"
    d["markets"]=[market,market2]
    rights=deepcopy(d["rights"][0]);rights["id"]="rights_a";rights["target"]["id"]="org_a";rights.pop("transfer_rule")
    rights2=deepcopy(rights);rights2["id"]="rights_b";rights2["target"]["id"]="org_b"
    d["rights"]=[rights,rights2]
    return d

def config_cases():
    base=config_design()
    all_records=choice_records(base)
    index={(r["template_id"],r["target_id"]):r for r in all_records}
    for fi,(tid,(phrases,outside,near)) in enumerate(FIELDS.items()):
        scope=TEMPLATES[tid].scope
        prefix={"organizations":"org","markets":"market","rights":"rights"}[scope]
        # Every positive is drawn from real compiler-valid choices.
        allowed=list(index[(tid,prefix+"_a")]["options"])
        assert len(allowed)>=2,(tid,allowed)
        assert set(allowed)<=set(phrases),(tid,allowed)
        for gi,(genre,names) in enumerate(NAMES.items()):
            d=deepcopy(base)
            for market,name in zip(d["markets"],names[2:4]):market["name"]=name
            for rights,name in zip(d["rights"],names[4:6]):rights["name"]=name
            targetnames=dict(zip(("org_a","org_b","market_a","market_b","rights_a","rights_b"),names))
            for j in range(8):
                target=prefix+("_b" if (gi+j)%2 else "_a")
                other=prefix+("_a" if target.endswith("_b") else "_b")
                opt=allowed[(gi+j)%len(allowed)]
                value=phrases[opt];name=targetnames[target]
                if j in (0,1,2,3):
                    kind="present";gold=[(tid,target,opt)];raw=gold
                    prompt=[
                        f"为{name}制定制度：{value}。其余条款照旧。",
                        f"这次只修订{name}的相关规则，{value}，{targetnames[other]}的制度不动。",
                        f"关于{name}，已定下以下要求：{value}。请按这一条设置。",
                        f"{targetnames[other]}暂时维持原案。{name}的新条款是{value}。"
                    ][j]
                elif j in (4,5):
                    kind="missing";gold=[];raw=[(tid,target,opt)]
                    prompt=[f"唯一新增条款适用于{name}：{value}。不要替换成类似条款。",
                        f"只对{name}，我明确要求{value}。其他制度均沿用原先草案。"][j-4]
                elif j==6:
                    kind="unsupported";gold=[];raw=[]
                    prompt=f"{name}的特别要求如下：{outside}。不能以最接近的现成档位替代。"
                else:
                    kind="unrelated";gold=[];raw=[]
                    prompt=f"{name}的办公地点要迁到新址；这次不修改任何治理、市场结算或权益制度。"
                wanted={(tid,target),(tid,other)}
                # Keep a confusable actual native dimension where available.
                if (near,target) in index:wanted.add((near,target))
                if scope=="rights":wanted.add(("organization.governance_mode","org_"+target[-1]))
                records=[deepcopy(index[k]) for k in sorted(wanted) if k in index]
                if kind=="missing":
                    record=next(r for r in records if (r["template_id"],r["target_id"])==(tid,target))
                    del record["options"][opt]
                task=SimpleNamespace(request=SimpleNamespace(prompt=prompt),
                    products={"1":{"intent":prompt,"genre":genre,"constraints":[],"protagonist":"玩家"},
                        "4":{"design":deepcopy(d),"factions":[{"id":"org_a","name":names[0],"goal":"经营"},
                            {"id":"org_b","name":names[1],"goal":"经营"}]}})
                yield {"id":f"c{fi}_{gi}_{j}","genre":genre,"family":tid,"kind":kind,
                       "prompt":prompt,"gold":gold,"raw_gold":raw,"task":task,"records":records}

class Capture:
    configured=True
    model="typesafe/jev"
    def __init__(self):self.payload=None
    async def evaluate(self,state,questions):
        assert self.payload is None
        self.payload=(deepcopy(state),deepcopy(questions))
        # Capture only. This result is discarded and never scored.
        return JevResult({},"capture-only",{})

class Replay:
    configured=True
    model="typesafe/jev"
    def __init__(self,payload,answers):self.payload=payload;self.answers=answers
    async def evaluate(self,state,questions):
        assert (state,questions)==self.payload,"production question changed before replay"
        return JevResult(self.answers,self.model,{})

def case_base(c):
    return {k:c[k] for k in ("id","genre","family","kind","prompt","gold")}

def raw_route(c,answer):
    key=answer.get("choice") if isinstance(answer,dict) else None
    criterion=c["questions"]["route"]["criteria"].get(key)
    if key in ("none","ambiguous","nonexecution","deepseek"):
        return None,True
    if criterion is not None:
        try:return json.loads(criterion)["id"],True
        except (ValueError,TypeError,KeyError):
            package=resolve_world_profile(c["req"].world.world_bible).rule_package
            keys=[k for k,r in package.actions.items() if r.label in str(criterion)]
            if len(keys)==1:return keys[0],True
    return None,False

def raw_config(c,answers):
    chosen=[]
    valid=True
    for key,q in c["questions"].items():
        answer=answers.get(key,{})
        pick=answer.get("choice")
        if pick not in q["criteria"]:
            valid=False;continue
        if pick in ("unspecified","multiple"):continue
        r=c["mapping"][key]
        if "group_options" in r:
            p=r["group_options"][pick]
            chosen.append((p["template_id"],p["target_id"],p["option_id"]))
        else:chosen.append((r["template_id"],r["target_id"],pick))
    return sorted(chosen),valid

async def execute(cases,monkeypatch,*,preflight_only=False):
    # Freeze all questions and golds before any provider answer is returned.
    ids=set();seen=set()
    for c in cases:
        assert c["id"] not in ids;ids.add(c["id"])
        sig=(c["genre"],c["prompt"],c["family"])
        assert sig not in seen,(c["id"],sig);seen.add(sig)
        if "req" in c:
            cap=Capture()
            route=await router.route_player_action(c["req"],jev_client=cap)
            c["payload"]=cap.payload
            if cap.payload is None:
                # Local prefilters did not request JEV. Ask a separate,
                # diagnostic raw choice anyway so every case reaches real JEV.
                # This answer cannot bypass the production prefilter.
                package=resolve_world_profile(c["req"].world.world_bible).rule_package
                options={f"local_{i}":action_record(package,k) for i,k in enumerate(sorted(package.actions))
                         if c["req"].world_state.entity_attributes["character:hero"]["energy"]>=2}
                c["state"]={"interaction":"当前游戏回合行动框","world":{"genre":c["genre"]},
                            "player_action":c["prompt"],"candidate_actions":list(options.values())}
                c["questions"]={"route":{"type":"choice","instructions":"只选择现在可以尝试且完整对应玩家请求的已审核动作。参数固定，不得猜测、改目标、忽略条件或把咨询当成执行。没有适用动作选 none，歧义选 ambiguous，不执行选 nonexecution。",
                    "criteria":interactive_criteria(options)}}
                c["local_route"]=route
            else:
                c["state"],c["questions"]=cap.payload
        else:
            _validate(c["task"].products)
            with monkeypatch.context() as patch:
                patch.setattr(urc,"choice_records",lambda *a,**kw:c["records"])
                batch,mapping=urc.template_batch(c["task"])
            assert batch and mapping,c["id"]
            c["batch"]=batch;c["mapping"]=mapping
            c["state"]=batch.state;c["questions"]=batch.questions
            # Gold-present cases must actually compile under native contract.
            if c["gold"]:
                golden={}
                for k,q in batch.questions.items():
                    m=mapping[k];choice="unspecified"
                    if "group_options" in m:
                        choice=next((x for x,p in m["group_options"].items() if
                            (p["template_id"],p["target_id"],p["option_id"]) in c["gold"]),"unspecified")
                    elif (m["template_id"],m["target_id"],c["gold"][0][2]) in c["gold"]:
                        choice=c["gold"][0][2]
                    golden[k]={"type":"choice","choice":choice,"confidence":1.0}
                product,_=urc.admit(c["task"],"urc_templates",batch,mapping,golden)
                actual=sorted((r["template_id"],r["target_id"],r["option_id"]) for r in product["design"].get("template_selections",[]))
                assert actual==c["gold"],(c["id"],actual,c["gold"])
    manifest=[{**case_base(c),"questions":c["questions"],"state":c["state"],
               **({"raw_gold":c["raw_gold"]} if "raw_gold" in c else {})} for c in cases]
    encoded=json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    digest=hashlib.sha256(encoded).hexdigest()
    Path("jse-new1000-manifest.json").write_bytes(encoded)
    print("NEW1000_MANIFEST "+json.dumps({"count":len(cases),"sha256":digest,
        "distinct_prompt_genre_family":len(seen),"questions":sum(len(c["questions"]) for c in cases)}),flush=True)
    if preflight_only:return
    client=JevClient()
    assert client.configured,"missing real JEV key"
    rows=[];usage={};calls=0;errors=0;seconds=0
    # Independent subcontexts remain separate in one provider request; bounded
    # batches avoid exceeding either state or question contract limits.
    batches=[];chunk=[]
    def bundle(batch):
        states={c["id"]:c["state"] for c in batch}
        questions={}
        for c in batch:
            for k,q in c["questions"].items():
                questions[c["id"]+"_"+k]={**q,"instructions":f"仅依据 state 中 {c['id']} 对应的独立案例。"+q["instructions"]}
        return {"purpose":"相互独立的虚构游戏语义案例，不跨案例引用。","cases":states},questions
    for c in cases:
        trial=[*chunk,c]
        try:
            state,questions=bundle(trial)
            prepare_jev_batch(state,questions)
            fits=len(trial)<=8
        except ValueError:fits=False
        if not fits:
            assert chunk,"single case exceeds provider contract"
            batches.append(chunk);chunk=[c]
        else:chunk=trial
    if chunk:batches.append(chunk)
    for ix,chunk in enumerate(batches):
        state,questions=bundle(chunk)
        started=time.perf_counter();calls+=1
        try:
            result=await client.evaluate(state,questions)
            assert result.model in ("typesafe/jev","typesafe/jev-1.14.0")
            for k,v in result.usage.items():
                if type(v) in (int,float):usage[k]=usage.get(k,0)+v
            answers=result.answers
        except Exception as exc:
            errors+=1;answers={}
            print("NEW1000_PROVIDER_ERROR "+json.dumps({"batch":ix,"type":type(exc).__name__}),flush=True)
        seconds+=time.perf_counter()-started
        for c in chunk:
            individual={k:answers.get(c["id"]+"_"+k,{}) for k in c["questions"]}
            row=case_base(c)
            row["answers"]=individual
            if "req" in c:
                raw,valid=raw_route(c,individual.get("route",{}))
                if c["payload"] is None:
                    route=c["local_route"]
                else:
                    route=await router.route_player_action(c["req"],jev_client=Replay(c["payload"],individual))
                actual=route.action_id if route.mode=="local" else None
                offered=[o.selection.action_id for o in route.semantic_confirmation]
                matched=actual==c["gold"] if actual is not None else (
                    offered==[c["gold"]] if c["gold"] is not None else not offered)
                row.update(raw=raw,raw_ok=valid and raw==c["gold"],ok=matched,actual=actual,offered=offered,
                    wrong_auto=actual is not None and actual!=c["gold"],
                    wrong_offer=any(k!=c["gold"] for k in offered),provider_routed=c["payload"] is not None,
                    automatic=actual is not None,confirmed_offer=bool(offered),reason=route.reason)
            else:
                raw,valid=raw_config(c,individual)
                product,report=urc.admit(c["task"],"urc_templates",c["batch"],c["mapping"],individual)
                actual=sorted((r["template_id"],r["target_id"],r["option_id"]) for r in product["design"].get("template_selections",[]))
                row.update(raw=raw,raw_gold=c["raw_gold"],raw_ok=valid and raw==c["raw_gold"],actual=actual,ok=actual==c["gold"],
                    wrong_auto=any(r not in c["gold"] for r in actual),wrong_offer=False,diagnostics=report["rows"])
            rows.append(row)
        if (ix+1)%10==0 or ix+1==len(batches):
            print("NEW1000_PROGRESS "+json.dumps({"cases":len(rows),"calls":calls,"errors":errors}),flush=True)
    from collections import defaultdict
    groups=defaultdict(lambda:{"n":0,"raw":0,"admitted":0,"wrong_auto":0,"wrong_offer":0})
    for row in rows:
        for group in ("all","runtime" if row["id"].startswith("r") else "urc",
            ("runtime." if row["id"].startswith("r") else "urc.")+row["kind"],
            "genre."+row["genre"],"family."+row["family"]):
            g=groups[group];g["n"]+=1;g["raw"]+=int(row["raw_ok"]);g["admitted"]+=int(row["ok"])
            g["wrong_auto"]+=int(row["wrong_auto"]);g["wrong_offer"]+=int(row["wrong_offer"])
    summary={"cases":len(rows),"manifest_sha256":digest,"calls":calls,"provider_errors":errors,
             "provider_seconds":round(seconds,3),"usage":usage,"groups":dict(groups),
             "runtime_production_provider_cases":sum(r.get("provider_routed",False) for r in rows),
             "runtime_automatic":sum(r.get("automatic",False) for r in rows),
             "runtime_confirmable":sum(r.get("confirmed_offer",False) for r in rows)}
    Path("jse-new1000-results.json").write_text(json.dumps({"summary":summary,"rows":rows},ensure_ascii=False,indent=2),encoding="utf-8")
    print("NEW1000_RESULT "+json.dumps(summary,ensure_ascii=False),flush=True)
    assert len(rows)==1000 and errors==0
    # Benchmarks report all failures, do not convert refusals into passes.
    assert groups["all"]["wrong_auto"]==0 and groups["all"]["wrong_offer"]==0
    assert groups["runtime.positive"]["admitted"]/groups["runtime.positive"]["n"]>=.95
    assert groups["urc.present"]["admitted"]/groups["urc.present"]["n"]>=.95
    assert groups["urc.missing"]["admitted"]/groups["urc.missing"]["n"]>=.98

def test_new1000(reviewed,monkeypatch):
    monkeypatch.setenv("EDEN_RUNTIME_MODE","jev")
    monkeypatch.setenv("JEV_ENABLED","true")
    monkeypatch.setenv("EDEN_JSE_LITERARY_ENABLED","false")
    cases=[*make_runtime(reviewed),*config_cases()]
    assert len(cases)==1000
    assert len([c for c in cases if "req" in c])==400
    asyncio.run(execute(cases,monkeypatch,preflight_only=os.getenv("EDEN_JSE_NEW1000_PREFLIGHT")=="1"))
