# Project Eden

Project Eden 是一个 Windows 本地运行、通过浏览器访问的 AI 原生 Galgame 世界构筑与叙事体验系统。玩家可以输入原创世界观，或导入小说文本；Eden 负责构筑世界、驱动角色与剧情，并以高品质日式视觉小说形式呈现。

## 产品方案

- **运行位置：** Windows 本机，不部署 Eden 云服务器。
- **访问方式：** Chrome / Edge 访问 http://127.0.0.1:5173/。
- **前端：** React + TypeScript + PixiJS 8。
- **后端：** 本机 FastAPI 服务，监听 127.0.0.1:8000。
- **AI：** 本机后端调用用户配置的 Command Gateway / DeepSeek API。
- **界面语言：** 简体中文。
- **数据：** SQLite 和本地文件，默认数据库为 .eden/data/eden.db。
- **美术：** 高品质 16:9 Galgame；V1 静态立绘、无语音。

## Windows 一键启动

1. 安装 Python 3.12+ 和 Node.js 20+（推荐 Node.js 22 LTS）。
2. 双击仓库根目录的 start-eden.bat。
3. 首次运行会自动创建 Python 虚拟环境、安装依赖、准备本机配置并启动前后端。
4. 浏览器打开 http://127.0.0.1:5173/。
5. 双击 stop-eden.bat 安全停止 Eden。

详细说明见 docs/LOCAL_WINDOWS.md。

## 本机存档

Eden 使用 SQLite 在本机保存世界资料和游戏会话。开始故事后会自动创建存档，每次成功推进剧情都会更新存档。回到首页可以继续最近的故事，也可以删除不再需要的存档。

数据库位于 .eden/data/eden.db。关闭浏览器或停止服务不会删除存档。备份前请先停止 Eden，再复制整个 .eden/data 目录。

## 本机模型配置

首次启动会从 .env.example 创建仓库根目录的 .env。将实际 Command Gateway 配置填入：

- LLM_BASE_URL
- LLM_API_KEY
- LLM_MODEL
- LLM_CHAT_COMPLETIONS_PATH

API Key 只保存在本机后端环境文件，不会进入浏览器代码。若未配置模型，仍可体验本地确定性演示剧情，且演示进度同样可以保存。

## 开发模式

前端位于 apps/web，后端位于 apps/api。手动开发命令和架构说明见 docs/ARCHITECTURE.md。

## 当前产品边界

当前版本已具备本地启动器、基础存档、世界圣经、小说 TXT / Markdown 索引首个切片、NPC 长期记忆与关系、世界时钟和日程、NPC 目标 / 计划 / 旅行、第一版势力状态与证据约束行动，以及首个 Galgame 场景图。DeepSeek + 可选 JEV + 确定性规则引擎的分层社会模拟正在开发；正式背景与立绘资产、完整成本统计和产品化仍在开发路线中。

## 文档

- 产品说明：docs/PRODUCT_BRIEF.md
- 本地运行架构：docs/ARCHITECTURE.md
- Windows 启动指南：docs/LOCAL_WINDOWS.md
- AI 成本与缓存策略：docs/AI_COST_AND_CACHE.md
- 开发路线：docs/ROADMAP.md
