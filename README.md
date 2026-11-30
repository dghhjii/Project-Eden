# Project Eden

Project Eden 是一款 Windows 本地运行、通过浏览器访问的 AI 原生 Galgame。玩家可以导入小说或输入原创世界设定，进入其中的故事，通过选项和自由行动与人物互动，持续推动剧情。

**当前开发重点：先完善底层框架，再向上构建游戏系统。** Eden 不绑定中世纪或任何单一题材，也不是全世界宏观社会模拟器。奇幻、科幻、现代、校园恋爱、生存冒险等世界应共享同一套通用游戏内核，并按需启用题材规则。

## 当前开发优先级

1. 架构审计与模块边界。
2. 通用世界数据内核。
3. 通用行动与规则执行引擎。
4. 状态转移、事件和持久化运行时。
5. JEV 决策路由与 DeepSeek 升级接口（先使用测试替身）。
6. 人物、关系、物品、任务、组织等上层系统。
7. 剧情与叙事系统。
8. 玩家可玩流程集成与多题材压力测试。
9. **最后阶段：真实模型接入验收。**
10. **最后阶段：视觉系统与正式美术资产完善。**

## Project continuity and architecture

- [Project origin and decisions](docs/PROJECT_HISTORY_AND_DECISIONS.md)
- [Architecture audit](docs/ARCHITECTURE_AUDIT_2026-11-30.md)
- [Foundation-first roadmap](docs/ROADMAP.md)
- [Core gameplay framework](docs/CORE_GAMEPLAY_FRAMEWORK.md)

## Technical architecture

- **运行位置：** Windows 本机，不部署 Eden 云服务器。
- **访问方式：** Chrome / Edge 访问 http://127.0.0.1:5173/。
- **前端：** React + TypeScript + PixiJS 8。
- **后端：** 本机 FastAPI，监听 127.0.0.1:8000。
- **数据：** SQLite 和本地文件，默认数据库 .eden/data/eden.db。
- **界面语言：** 简体中文。
- **模型：** 本机后端可调用用户配置的模型网关；未配置时使用本地确定性回退。

## Windows 一键启动

1. 安装 Python 3.12+ 和 Node.js 20+（推荐 Node.js 22 LTS）。
2. 双击仓库根目录 start-eden.bat。
3. 首次运行会自动创建 Python 虚拟环境、安装依赖、准备本机配置并启动前后端。
4. 浏览器打开 http://127.0.0.1:5173/。
5. 双击 stop-eden.bat 安全停止 Eden。

详细说明见 [docs/LOCAL_WINDOWS.md](docs/LOCAL_WINDOWS.md)。

## 本机存档

Eden 使用 SQLite 在本机保存世界资料和游戏会话。成功推进剧情后自动保存。回到首页可以继续最近的故事，也可以删除不再需要的存档。

数据库位于 .eden/data/eden.db。关闭浏览器或停止服务不会删除存档。备份前可使用应用内的存档备份功能，或按本地运行文档操作。

## 模型配置

首次启动会从 .env.example 创建仓库根目录的 .env。模型设置保留为可选功能。API Key 只保存在本机后端环境文件，不进入浏览器代码或 Git。真实模型服务商验收属于最后阶段；未配置模型时仍可使用本地回退流程。

## Technical documentation

- [Product brief](docs/PRODUCT_BRIEF.md)
- [Core gameplay framework](docs/CORE_GAMEPLAY_FRAMEWORK.md)
- [Local architecture](docs/ARCHITECTURE.md)
- [Genre-neutral rule engine](docs/GENRE_NEUTRAL_ENGINE.md)
- [World state and NPC simulation](docs/WORLD_STATE_ENGINE.md)
- [Scene graph](docs/SCENE_GRAPH.md)
- [Novel source index](docs/NOVEL_SOURCE_INDEX.md)
- [AI cost and cache](docs/AI_COST_AND_CACHE.md)
- [Windows local setup](docs/LOCAL_WINDOWS.md)
