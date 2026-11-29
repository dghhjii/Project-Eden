import type { WorldDefinition } from "../types";

export const demoWorld: WorldDefinition = {
  id: "world-astral-archive",
  title: "星海档案馆",
  tagline: "在被遗忘的星球尽头，所有故事都还没有结束。",
  premise: "一座漂浮在星海边缘的档案馆，收藏着所有已经消失的文明。某天，一份本不该存在的档案开始呼唤馆员。",
  setting: "群星纪元。星海档案馆位于现实与记忆的交界处，馆藏会随着访客的选择而改变。馆内的银色星图记录着失落文明的最后一天。",
  protagonist_name: "莉雅",
  protagonist_role: "星海档案馆的见习馆员",
  opening_narration: "午夜零时，档案馆最深处的星图忽然亮起。那颗已经熄灭三百年的蓝色星球，重新出现了微弱的光。",
  opening_line: "你也看见了，对吗？这份档案……它正在写下我们的名字。",
  choices: [
    { id: "ask-archive", label: "询问这份档案的来历", intent: "investigate" },
    { id: "study-map", label: "走近星图，检查异常光点", intent: "observe" },
    { id: "trust-lyra", label: "相信莉雅，跟她一起寻找答案", intent: "trust" }
  ]
};
