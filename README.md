# Project Eden

Project Eden 是一款 Windows 本地运行、通过浏览器访问的 AI 原生 Galgame。玩家可以导入小说或输入原创世界设定，进入其中的故事，通过选项和自由行动与人物互动，持续推动剧情。

**当前开发重点：先完成游戏主体框架。** Eden 不绑定中世纪或任何单一题材，也不是全世界宏观社会模拟器。奇幻、科幻、现代、校园恋爱、生存冒险等世界应共享同一套通用游戏内核，并按需启用题材规则。

## 当前开发优先级

1. 完整游戏回合闭环：创建世界、确认身份与入口、行动、结算、人物响应、叙事、自动保存和继续。
2. 通用规则内核与行动结算。
3. NPC 人物连续性和相关组织响应。
4. 任务、剧情分支、选择后果和结局。
5. 多题材连续游戏测试和主体框架稳定。
6. **最后阶段：真实模型接入验收。**
7. **最后阶段：视觉系统与正式美术资产完善。**

真实模型客户端、设置和本地回退代码已经存在，但服务商真实调用验证延期。ScenePlan 和基础舞台也已存在，正式立绘、背景和 CG 延期。两者都不应阻塞主体框架。

## 技术架构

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

## 文档入口

- [产品说明](docs/PRODUCT_BRIEF.md)
- [游戏主体框架](docs/CORE_GAMEPLAY_FRAMEWORK.md)
- [开发路线与优先级](docs/ROADMAP.md)
- [本地运行架构](docs/ARCHITECTURE.md)
- [通用规则引擎与跨题材架构](docs/GENRE_NEUTRAL_ENGINE.md)
- [世界状态与 NPC 模拟](docs/WORLD_STATE_ENGINE.md)
- [Galgame Scene Graph](docs/SCENE_GRAPH.md)
- [小说导入与检索](docs/NOVEL_SOURCE_INDEX.md)
- [AI 成本与缓存策略](docs/AI_COST_AND_CACHE.md)
- [Windows 启动指南](docs/LOCAL_WINDOWS.md)
