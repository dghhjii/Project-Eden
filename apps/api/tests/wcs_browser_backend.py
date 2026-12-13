"""WCS04 synthetic model-only fixture for the actual local API and browser.

No real provider, no real player save. Each stage reads the actual prompt envelope.
"""
import asyncio
import json
import socket
import tempfile
from pathlib import Path
from types import SimpleNamespace
import pytest
import uvicorn

CASES={
    "现代企业":("星桥公司","新任经理","陆总监","办公楼","董事会议室","核对经营计划"),
    "古代朝堂":("大梁朝堂","新任县令","沈尚书","衙署","议事堂","查阅政务"),
    "修仙宗门":("青山宗","外门弟子","周长老","宗门大殿","传功室","领取修行任务"),
    "现代校园":("青禾学院","学生会成员","林会长","教学楼","活动室","讨论社团活动"),
    "科幻社会":("远航空间站","维修工程师","许舰长","指挥舱","控制室","检查能源系统"),
}

def products(genre):
    from test_urs_rights import pool,ref
    title,role,speaker,building,room,action=CASES[genre]
    root=genre=="古代朝堂"
    rights=pool("charter",ref("faction","guild"),[(ref("character","hero"),60 if genre=="现代企业" else 1)],
        ["root_authority"] if root else (["ownership","vote"] if genre=="现代企业" else ["use"]),
        "exclusive" if root else ("share" if genre=="现代企业" else "eligibility"))
    org={"eden_oae_organizations":{"version":1,"organizations":{"guild":{"offices":{"manager":{"title":role,"actions":["internal_reform"],"rank":60}},"assignments":{"hero":"manager"}}}}}
    return [
        {"genre":genre,"intent":title+"自主发展","protagonist":role,"constraints":["从"+room+"开始"],"requirements":[
            {"description":"审核组织权益","capability":"rights","required":True},
            {"description":"迁移意识","capability":None,"required":True}],"extraction":{"schema_version":1,"reports":[]}},
        {"title":title,"tagline":role+"的故事","premise":title+"的制度与人物","setting":title+"的日常","genre":genre,"era":genre,"tone":"写实","rules":[{"id":"rule","title":"组织规则","description":"成员依明确权限行动"}]},
        {"locations":[{"id":"world","name":title,"description":"总体空间","location_level":"world"},{"id":"region","name":"所在区域","description":"周边","location_level":"region","parent_location_id":"world"},{"id":"building","name":building,"description":"建筑","location_level":"building","parent_location_id":"region"},{"id":"floor","name":"一层","description":"内部","location_level":"floor","parent_location_id":"building"},{"id":"room","name":room,"description":"实际开局","location_level":"room","parent_location_id":"floor"}]},
        {"factions":[{"id":"guild","name":title,"goal":"维持组织运转"}],"mechanics":org,"entities":[rights.model_dump(mode="json")]},
        {"characters":[{"id":"hero","name":"顾远","role":role},{"id":"mentor","name":speaker,"role":"负责人","simulation_tier":"supporting"}],"relationships":[{"source_kind":"character","source_id":"hero","target_kind":"faction","target_id":"guild","relation_type":"成员"},{"source_kind":"character","source_id":"hero","target_kind":"character","target_id":"mentor","relation_type":"合作"},{"source_kind":"character","source_id":"hero","target_kind":"character","target_id":"missing","relation_type":"友谊"}]},
        {"issues":[]},
        {"player_id":"hero","location_id":"room","speaker_id":"mentor","present_ids":["hero","mentor"],"narration":"顾远抵达"+room+"。","dialogue":speaker+"安排了今天的工作。","choices":[{"id":"work","label":action},{"id":"ask","label":"询问职责"},{"id":"observe","label":"观察环境"}]}
    ]

def main():
    with tempfile.TemporaryDirectory(prefix="eden-wcs-browser-") as directory, pytest.MonkeyPatch.context() as patch:
        patch.setenv("EDEN_DATABASE_PATH",str(Path(directory)/"fixture.sqlite"))
        patch.setenv("EDEN_PRIMARY_INPUT_USD_PER_MILLION","1")
        patch.setenv("EDEN_PRIMARY_OUTPUT_USD_PER_MILLION","2")
        from app import main as api
        from app.services import assistant,wcs_tasks,llm_client
        patch.setenv("JEV_ENABLED","false")
        patch.delenv("LLM_API_KEY",raising=False)
        patch.delenv("JEV_API_KEY",raising=False)
        def no_http(*args,**kwargs):
            raise AssertionError("WCS fixture forbids external HTTP")
        patch.setattr(llm_client.httpx,"AsyncClient",no_http)
        class Port:
            configured=True
            model="synthetic-wcs-browser"
            async def complete(self,messages,*,max_tokens):
                body=json.loads(messages[-1]["content"])
                premise=body["player_premise"]
                genre=next(k for k in CASES if k in premise)
                stage=len(body.get("previous_products",{}))+1
                await asyncio.sleep(0.30)
                usage={"prompt_tokens":120,"completion_tokens":40}
                if "预算中断" in premise and stage==3:
                    usage={}
                return SimpleNamespace(content=json.dumps(products(genre)[stage-1],ensure_ascii=False),usage=usage,model=self.model)
        patch.setattr(wcs_tasks,"OpenAICompatibleClient",Port)
        class AssistantPort:
            configured=True
            model="deepseek/deepseek-v4.1-flash"
            timeout_seconds=30

            async def complete(self,messages,*,max_tokens):
                data=json.loads(messages[-1]["content"])
                if "patch" in data["schema"]["properties"]:
                    answer={"reply":"将稿件改为既有官署并要求可开会。",
                            "patch":{"title":"助手机构小档","meeting_required":True,"weekdays":[0,1,2,3,4,5]}}
                else:
                    selected=next(row["option"] for row in data["context"]["moves"] if row["label"]=="案牍房")
                    answer={"category":"conditions","reply":"当前有直接路线，可确认后前往。",
                            "proposal_intent":"confirm_move","option":selected}
                return SimpleNamespace(content=json.dumps(answer,ensure_ascii=False),
                    usage={"prompt_tokens":500,"completion_tokens":70},model=self.model)
        patch.setattr(assistant,"OpenAICompatibleClient",AssistantPort)

        async def seed_retained(request: wcs_tasks.StartRequest):
            result,created,generation=wcs_tasks.start(request)
            if created:
                await wcs_tasks.run_pipeline(request.task_id,generation)
            return wcs_tasks.get(request.task_id)

        # Seed a historical task using the fake port without re-enabling the
        # retired production routes anywhere, even in this browser fixture.
        api.app.add_api_route("/api/__fixture__/retained-wcs",seed_retained,methods=["POST"])

        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0))
            listener.listen(128)
            print(f"WCS_BROWSER_PORT={listener.getsockname()[1]}",flush=True)
            uvicorn.Server(uvicorn.Config(api.app,log_level="warning",access_log=False)).run(sockets=[listener])

if __name__=="__main__":
    main()
