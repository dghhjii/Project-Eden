# Project Eden

Project Eden 是一款 Windows 本地运行、通过浏览器访问的 AI 原生 2D Galgame。玩家可以导入小说或输入原创世界设定，进入其中的故事，通过选项和自由行动与人物互动，持续推动剧情。

**产品定位、架构原则和开发路线以 [项目总方案](docs/PROJECT_MASTER_PLAN.md) 为唯一权威。** 本项目支持任意题材，不是《十字军之王》式全世界宏观模拟器；只模拟与玩家故事相关的人物、地点、事件和有限组织。

## 项目连续性与权威文档

1. [项目总方案（产品 / 架构 / 决策 / 开发路线）](docs/PROJECT_MASTER_PLAN.md)
2. [当前进度与聊天交接状态](docs/PROJECT_STATUS.md)
3. [开发路线](docs/ROADMAP.md)
4. [当前架构审计](docs/ARCHITECTURE_AUDIT_2026-11-30.md)
5. [F0 基础架构契约与模块依赖审计](docs/FOUNDATION_CONTRACTS.md)
6. [历史讨论与决策摘要](docs/PROJECT_HISTORY_AND_DECISIONS.md)
7. [工程规则与强制连续性协议](AGENTS.md)

**新聊天窗口必须先读取上述文档，再检查 GitHub 当前状态，最后从 PROJECT_STATUS.md 记录的下一任务继续。不得凭聊天记忆重新设计项目。**

## 当前开发优先级

自底向上推进：

1. F0 架构契约与依赖审计
2. F1 通用领域 / 数据内核
3. F2 通用行动与规则执行
4. F3 状态、事件和持久化运行时
5. F4 运行时协调与 JEV / DeepSeek 路由接口
6. F5 世界构筑与题材 Profile
7. F6 人物与有限组织系统
8. F7 剧情图谱与叙事一致性
9. F8 玩家可玩流程
10. F9 多题材与长回合验收
11. **F10 真实模型接入验收（最后阶段）**
12. **F11 视觉系统完善（最后阶段）**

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
