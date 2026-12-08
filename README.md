# Project Eden

Project Eden 是一款 Windows 本地运行、通过浏览器访问的 AI 原生 2D Galgame。玩家可以导入小说或输入原创世界设定，进入其中的故事，通过选项和自由行动与人物互动，持续推动剧情。

**产品定位、架构原则和开发路线以 [项目总方案](docs/PROJECT_MASTER_PLAN.md) 为唯一权威。** 本项目支持任意题材，不是《十字军之王》式全世界宏观模拟器；只模拟与玩家故事相关的人物、地点、事件和有限组织。

## 从哪里开始

**开发聊天接手或恢复：首先读取 [统一开发入口 DEVELOPMENT_ENTRY.md](DEVELOPMENT_ENTRY.md)，然后按其中协议核对 ACTIVE_WORK 和远端候选。**

| 想了解什么 | 应该看哪里 |
| --- | --- |
| Eden 要做成什么、功能属于哪个阶段 | [项目总方案](docs/PROJECT_MASTER_PLAN.md) 定义产品、架构原则与阶段顺序。[路线图](docs/ROADMAP.md) 展开各阶段的交付和验收。 |
| 接手今天的工作 | [统一开发入口](DEVELOPMENT_ENTRY.md) → [动态交接](ACTIVE_WORK.md) → 实际远端分支与验收证据。 |
| 一个游戏回合如何运行、应改哪段代码 | [运行架构与代码地图](docs/ARCHITECTURE.md) 把职责、实现文件和回归测试放在一起。[基础契约](docs/FOUNDATION_CONTRACTS.md) 解释状态所有权和依赖边界。 |
| 核实一个能力是否验收、当时测了哪些路径 | 查 [F3 状态与持久化](docs/F3_ACCEPTANCE_MATRIX.md)、[F4 协调与路由](docs/F4_ACCEPTANCE_MATRIX.md)、[F5 世界构筑](docs/F5_ACCEPTANCE_MATRIX.md)、[F6 人物](docs/F6_ACCEPTANCE_MATRIX.md)的验收矩阵。F7 见 [F7 正式退出矩阵](docs/F7_ACCEPTANCE_MATRIX.md) 与[导演计划 §10](docs/F7_EMERGENT_NARRATIVE_DIRECTOR_PLAN.md)。URE 正式验收见 [URE 执行方案](docs/UNIVERSAL_RESOLUTION_ENGINE_PLAN.md)，NPL 正式验收见 [NPL 执行方案](docs/NARRATIVE_PRIMITIVE_LIBRARY_PLAN.md)，F8 正式验收见 [F8 执行方案](docs/F8_PLAYER_INTEGRATION_PLAN.md)。 |
| 追溯一次设计调整 | 查[历史决策](docs/PROJECT_HISTORY_AND_DECISIONS.md)和相关合并 PR。[2026-11-30 架构审计](docs/ARCHITECTURE_AUDIT_2026-11-30.md)保留当时的基线。 |
| 开始一个开发批次 | 单普通 ChatGPT 聊天开发，GitHub 正式验收，OpenCode 仅按需只读辅助。见 [验收规范](docs/GITHUB_ACCEPTANCE_POLICY.md)。 |

阶段顺序见[总方案 §25](docs/PROJECT_MASTER_PLAN.md#25-总开发顺序)：F8 → URE2 → NPL2 → F9 → F11 → OAE → NPL 3.0 → 世界构筑升级（WCS）→ UI 2.0 → F10。当前任务以 [ACTIVE_WORK](ACTIVE_WORK.md) 和远端事实为准，不根据历史快照重新开始。

## 技术架构

- **运行位置：** Windows 本机，不部署 Eden 云端游戏服务器。
- **访问方式：** Chrome / Edge 访问 http://127.0.0.1:5173/。
- **前端：** React + TypeScript + Vite + PixiJS 8。
- **后端：** 本机 FastAPI + Pydantic，默认监听 127.0.0.1:8000。
- **数据：** SQLite 和本地文件，默认数据库 .eden/data/eden.db。
- **界面语言：** 简体中文。
- **模型：** 本机后端可调用用户配置的模型网关；未配置时保留本地确定性回退。

## Windows 一键启动

1. 安装 Python 3.12+ 和 Node.js 20+（推荐 Node.js 22 LTS）。
2. 双击仓库根目录 start-eden.bat。
3. 首次运行会自动创建 Python 虚拟环境、安装依赖、准备本机配置并启动前后端。
4. 浏览器打开 http://127.0.0.1:5173/。
5. 双击 stop-eden.bat 安全停止 Eden。

详细说明见 [docs/LOCAL_WINDOWS.md](docs/LOCAL_WINDOWS.md)。

## 本机存档与安全

Eden 使用 SQLite 在本机保存世界资料和游戏会话。成功推进剧情后自动保存。关闭浏览器或停止服务不会删除存档。数据库位于 .eden/data/eden.db。

模型 API Key 只保存在本机后端 .env，不进入浏览器、存档或 Git。原著和索引默认本地保存；只有实际放入提示词的片段会发送给配置的外部模型服务商。

## 技术文档

- [产品说明](docs/PRODUCT_BRIEF.md)
- [游戏主体框架](docs/CORE_GAMEPLAY_FRAMEWORK.md)
- [本地架构](docs/ARCHITECTURE.md)
- [通用规则引擎](docs/GENRE_NEUTRAL_ENGINE.md)
- [世界状态与 NPC 模拟](docs/WORLD_STATE_ENGINE.md)
- [小说索引与检索](docs/NOVEL_SOURCE_INDEX.md)
- [AI 成本与缓存](docs/AI_COST_AND_CACHE.md)
- [Galgame 场景图](docs/SCENE_GRAPH.md)
- [Windows 本地运行](docs/LOCAL_WINDOWS.md)
