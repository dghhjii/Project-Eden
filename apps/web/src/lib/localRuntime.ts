import type { Choice, StoryTurn, WorldDefinition } from "../types";

export function createOpeningTurn(world: WorldDefinition): StoryTurn {
  return {
    chapter: "PROLOGUE · THE FIRST SIGNAL",
    narration: world.opening_narration,
    speaker_name: world.protagonist_name,
    speaker_role: world.protagonist_role,
    dialogue: world.opening_line,
    choices: world.choices
  };
}

function choicesFor(intent: string): Choice[] {
  if (intent === "trust") {
    return [
      { id: "follow-light", label: "跟随走廊尽头的蓝色微光", intent: "investigate" },
      { id: "ask-past", label: "问她是否曾见过这颗星球", intent: "ask" },
      { id: "keep-record", label: "先记录眼前发生的一切", intent: "observe" }
    ];
  }
  if (intent === "investigate") {
    return [
      { id: "open-record", label: "打开那份没有编号的档案", intent: "investigate" },
      { id: "protect-lyra", label: "让莉雅退后，自己检查档案", intent: "protect" },
      { id: "read-symbol", label: "辨认封面上不断变化的符号", intent: "observe" }
    ];
  }
  if (intent === "observe") {
    return [
      { id: "touch-map", label: "触碰星图中央的光点", intent: "investigate" },
      { id: "compare-records", label: "调出三百年前的观测记录", intent: "observe" },
      { id: "ask-lyra", label: "询问莉雅为什么如此紧张", intent: "ask" }
    ];
  }
  if (intent === "protect") {
    return [
      { id: "stand-ground", label: "留在原地，等待档案回应", intent: "observe" },
      { id: "leave-room", label: "带莉雅离开档案室", intent: "cautious" },
      { id: "open-together", label: "和莉雅一起打开档案", intent: "trust" }
    ];
  }
  return [
    { id: "follow-thread", label: "沿着光线寻找源头", intent: "investigate" },
    { id: "question-record", label: "追问档案中缺失的部分", intent: "ask" },
    { id: "wait-and-see", label: "暂时不行动，观察变化", intent: "observe" }
  ];
}

export function advanceLocally(
  world: WorldDefinition,
  action: string,
  turnCount: number
): StoryTurn {
  const cleanAction = action.trim().slice(0, 180);
  const normalized = cleanAction.toLowerCase();
  let intent = "neutral";
  let narration = "档案室里的光线轻轻颤动，像是在回应你的决定。";
  let dialogue = "我不知道这是不是正确的选择，但至少现在，我们终于开始接近真相了。";

  if (/相信|相信她|跟随|帮助|一起|保护|陪/.test(cleanAction) || /trust|follow|help/.test(normalized)) {
    intent = "trust";
    narration = "你选择与她并肩。原本沉寂的星图亮起一条细长的蓝色路径，通向档案馆从未开放过的第七层。";
    dialogue = "谢谢你愿意相信我。接下来看到的东西，可能会改变你对这个世界的全部认识。";
  } else if (/拒绝|离开|质疑|警惕|不要|停止/.test(cleanAction) || /leave|refuse|stop|doubt/.test(normalized)) {
    intent = "cautious";
    narration = "你没有立刻靠近。警示灯在墙面上缓慢闪烁，档案封面上的符号却因此变得更加清晰。";
    dialogue = "你比我想象得谨慎。也许这是好事——这座档案馆并不总是欢迎活人。";
  } else if (/观察|检查|星图|记录|查看|研究/.test(cleanAction) || /observe|inspect|map|record|study/.test(normalized)) {
    intent = "observe";
    narration = "你仔细观察那些光点，发现它们并非随机闪烁，而是在重复一个尚未被破译的坐标。";
    dialogue = "等等……这个坐标不在任何星图上。它指向的地方，应该早就不存在了。";
  } else if (/问|询问|为什么|是谁|来历|解释/.test(cleanAction) || /ask|why|who|explain/.test(normalized)) {
    intent = "ask";
    narration = "莉雅沉默片刻。她将手放在档案边缘，像是在确认某段不愿回忆的往事。";
    dialogue = "三百年前，我的导师也见过这道光。第二天，他和那颗星球一起从所有记录中消失了。";
  } else {
    intent = "investigate";
    narration = "你说出的行动让档案产生了新的变化。纸页无风自动，一行陌生文字浮现在空白处。";
    dialogue = "我会记住你刚才的决定。" + "“" + cleanAction + "”" + "——也许它会成为我们找到答案的关键。";
  }

  if (turnCount > 2 && intent === "investigate") {
    narration = "蓝色路径穿过层层书架，尽头是一扇从未出现在建筑图纸上的门。门后传来熟悉的声音。";
    dialogue = "门后面……有人在叫我的名字。可那个人，已经不可能还在这里了。";
  }

  return {
    chapter: "CHAPTER 01 · THE ARCHIVE AWAKENS",
    narration: narration,
    speaker_name: world.protagonist_name,
    speaker_role: world.protagonist_role,
    dialogue: dialogue,
    choices: choicesFor(intent)
  };
}
