import type { WorldDefinition } from "../types";

const provenance = {
  source_kind: "creative_addition" as const,
  source_excerpt: "",
  note: "Project Eden 内置演示世界设定。"
};

export const demoWorld: WorldDefinition = {
  id: "world-astral-archive",
  title: "星海档案馆",
  tagline: "在被遗忘的星球尽头，所有故事都还没有结束。",
  premise: "一座漂浮在星海边缘的档案馆，收藏着所有已经消失的文明。某天，一份本不该存在的档案开始呼唤馆员。",
  setting: "群星纪元。星海档案馆位于现实与记忆的交界处，馆藏会随着访客的选择而改变。馆内的银色星图记录着失落文明的最后一天。",
  protagonist_name: "莉雅",
  protagonist_role: "星海档案馆的见习馆员",
  opening_narration: "清晨八时，档案馆最深处的星图忽然亮起。那颗已经熄灭三百年的蓝色星球，重新出现了微弱的光。",
  opening_line: "你也看见了，对吗？这份档案……它正在写下我们的名字。",
  choices: [
    { id: "ask-archive", label: "询问这份档案的来历", intent: "investigate" },
    { id: "study-map", label: "走近星图，检查异常光点", intent: "observe" },
    { id: "trust-lyra", label: "相信莉雅，跟她一起寻找答案", intent: "trust" }
  ],
  world_bible: {
    genre: "星际奇幻 / 悬疑",
    era: "群星纪元",
    tone: "神秘、克制、带有史诗感",
    central_premise: "档案馆保存着已消失文明的记忆，而一份不应存在的档案正在改写现实。",
    rules: [
      {
        id: "memory-record",
        title: "记忆可被档案保存",
        category: "世界机制",
        description: "档案馆能够保存文明及其成员的记忆记录。",
        consequence: "档案一旦被修改，相关记录与现实之间可能出现偏差。",
        provenance
      }
    ],
    history: [
      {
        id: "blue-planet-loss",
        time_label: "三百年前",
        title: "蓝色星球熄灭",
        description: "一颗蓝色星球从星图中消失，相关记录被封存。",
        participants: ["星海档案馆"],
        impact: "它的重新出现成为故事的起点。",
        provenance
      }
    ],
    locations: [
      {
        id: "astral-archive",
        name: "星海档案馆",
        description: "漂浮在现实与记忆交界处的巨大档案馆。",
        atmosphere: "静谧、空旷，远处有星图微光。",
        key_features: ["银色星图", "中央接待台"],
        provenance
      },
      {
        id: "archive-reading-hall",
        name: "星图阅览厅",
        description: "保存着各个文明星图与历史记录的环形阅览空间。",
        atmosphere: "安静，只有星图投影缓慢旋转。",
        key_features: ["环形书架", "星图终端"],
        provenance
      },
      {
        id: "archive-observatory",
        name: "封存观测台",
        description: "位于档案馆深处，用于观察失落星球的异常信号。",
        atmosphere: "幽暗，蓝色星光映在玻璃穹顶。",
        key_features: ["观测穹顶", "旧式信号接收器"],
        provenance
      }
    ],
    factions: [
      {
        id: "archive-keepers",
        name: "档案馆守护者",
        goal: "保存失落文明的最后记录。",
        leader: "尚未明确",
        methods: "管理、封存和校验档案。",
        resources: ["星图", "文明档案"],
        relations: ["与失落文明的记录存在复杂联系"],
        provenance
      }
    ],
    characters: [
      {
        id: "lyra",
        name: "莉雅",
        role: "星海档案馆的见习馆员",
        appearance: "银白长发，蓝紫色眼睛，穿着深色馆员制服。",
        personality: ["认真", "敏锐", "对未知保持好奇"],
        motivation: "查明蓝色星球重新出现的原因。",
        secret: "她的导师曾调查过同一异常。",
        knowledge_boundaries: ["不知道封存档案的全部内容", "不能预知玩家尚未采取的行动"],
        relationships: ["与失踪的导师存在未解联系"],
        goals: [
          {
            id: "find-missing-mentor",
            title: "查明导师失踪真相",
            description: "追查导师最后一次调查蓝色星球异常时留下的线索。",
            success_condition: "找到导师失踪的直接证据并确认其去向。",
            priority: 5,
            provenance
          },
          {
            id: "trace-blue-planet",
            title: "追踪蓝色星球信号",
            description: "核对星图、观测记录与异常信号出现的时间。",
            success_condition: "确认蓝色星球重新出现的原因。",
            priority: 4,
            provenance
          }
        ],
        daily_schedule: [
          { id: "morning-desk", start_minute: 480, end_minute: 720, location_id: "astral-archive", activity: "整理访客档案与接待来访者", weekdays: [] },
          { id: "afternoon-reading", start_minute: 720, end_minute: 1080, location_id: "archive-reading-hall", activity: "核对失落文明的星图记录", weekdays: [] },
          { id: "evening-watch", start_minute: 1080, end_minute: 1440, location_id: "archive-observatory", activity: "观测蓝色星球的异常信号", weekdays: [] }
        ],
        provenance
      },
      {
        id: "mira",
        name: "米拉",
        role: "档案管理员",
        appearance: "深蓝短发，佩戴银色单片镜，制服袖口别着旧式档案徽章。",
        personality: ["谨慎", "逻辑严密", "不轻易相信未经核实的传闻"],
        motivation: "核实蓝色星球重新出现是否与档案被修改有关。",
        secret: "她曾私下保留一份被删除的星图副本。",
        knowledge_boundaries: ["只知道自己经手和亲眼核验的档案内容", "不知道莉雅导师失踪的全部经过"],
        relationships: ["与莉雅是同事，但对异常档案的处理方式存在分歧"],
        goals: [
          {
            id: "audit-altered-records",
            title: "查明档案篡改者",
            description: "调查访客记录和星图副本的修改痕迹。",
            success_condition: "确认档案被篡改的时间、方式和责任人。",
            priority: 5,
            provenance
          },
          {
            id: "protect-hidden-copy",
            title: "保护被删除的星图副本",
            description: "避免自己私下保留的星图副本落入不可信任的人手中。",
            success_condition: "找到安全保存副本的方法。",
            priority: 3,
            provenance
          }
        ],
        daily_schedule: [
          { id: "morning-audit", start_minute: 480, end_minute: 720, location_id: "astral-archive", activity: "核对访客记录与异常档案", weekdays: [] },
          { id: "afternoon-catalogue", start_minute: 720, end_minute: 1080, location_id: "archive-reading-hall", activity: "整理失落文明的目录", weekdays: [] },
          { id: "evening-seal", start_minute: 1080, end_minute: 1200, location_id: "astral-archive", activity: "检查封存档案的访问记录", weekdays: [] }
        ],
        provenance
      }
    ],
    conflicts: [
      {
        id: "archive-rewrite",
        title: "档案与现实的冲突",
        description: "档案记录开始改变，而现实是否会随之改变尚不明确。",
        sides: ["档案馆守护者", "未知的档案修改者"],
        stakes: "失落文明是否能够重新回到现实。",
        provenance
      }
    ],
    story_hooks: [
      {
        id: "unknown-file",
        title: "不存在的档案",
        description: "一份本不该存在的档案正在呼唤馆员。",
        entry_point: "检查档案封面与最初出现的异常符号。",
        provenance
      },
      {
        id: "missing-mentor",
        title: "失踪的导师",
        description: "莉雅的导师曾见过同样的蓝色光芒。",
        entry_point: "询问莉雅关于导师最后一次调查的细节。",
        provenance
      },
      {
        id: "sealed-seventh-floor",
        title: "封存的第七层",
        description: "一条新出现的星图路径指向未开放区域。",
        entry_point: "寻找开启第七层的条件。",
        provenance
      }
    ],
    unresolved_questions: [
      "蓝色星球为何在三百年前消失？",
      "是谁在修改档案？",
      "莉雅的导师是否仍然存在？"
    ]
  }
};
