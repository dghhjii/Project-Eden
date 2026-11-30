# 本地运行架构

## 1. 架构决策

Project Eden 是单用户、本机优先的 Windows 应用。玩家通过浏览器访问本机前端；业务逻辑、模型凭证、世界状态和存档由本机 API 管理。Project Eden 不需要云服务器或公开部署。

需要区分两件事：**应用在本机运行，模型可以通过互联网 API 调用**。DeepSeek / Command Gateway 是外部模型服务，不代表 Eden 本身运行在云端。

## 2. 组件

### 浏览器界面 — apps/web

- React + TypeScript：页面、导航、世界创建、对话、选择和自由输入。
- PixiJS 8：2D 舞台、背景氛围与图层。
- Vite 开发服务器绑定 127.0.0.1:5173。
- Vite 将浏览器的 /api/* 请求代理到 127.0.0.1:8000。
- 首页读取本机存档列表，支持继续和删除；每次成功剧情推进后自动保存。
- 默认启用本机 API；API 不可用时，保留确定性本地剧情回退。

### 本机后端 — apps/api

- FastAPI 绑定本机回环地址 127.0.0.1:8000。
- Pydantic 定义世界、剧情场景和存档 API 契约。
- WorldCompiler：将玩家设定或小说资料转成世界草稿。
- StoryDirector：结合世界档案、状态摘要、近期行动与玩家输入生成下一回合。
- SQLite repository：保存世界 JSON、游戏会话、当前场景和玩家行动历史。
- OpenAICompatibleClient：由本机后端向配置的 Command Gateway 发起请求。
- 根目录 .env 由本机 Python 后端读取；密钥不得进入浏览器构建产物或 Git。

### 本机数据层

- 默认数据库：仓库根目录 .eden/data/eden.db。
- SQLite 表：worlds、game_sessions、session_turns。
- SQLite 启用外键约束、WAL 和 busy timeout。
- 数据库路径可通过本机 .env 中的 EDEN_DATABASE_PATH 覆盖；相对路径以仓库根目录为基准。
- 原始小说、导入资料、图片资产、生成素材和备份存放在本机文件目录。
- .eden 已加入 .gitignore，不会随源代码提交。

当前 SQLite 层已支持创建 / 列出 / 读取 / 删除存档和按回合自动保存。World Bible 与动态 WorldState 目前以 JSON 快照保存在 worlds / game_sessions 中；人物、势力、地点、关系和事件尚未拆分为独立关系表，这是当前单用户本地原型的有意数据模型选择，不应误报为已完成的关系表规范化。

## 3. 本地请求流程

1. 用户在浏览器打开 http://127.0.0.1:5173。
2. React 请求同源 /api 路径。
3. Vite 代理到本机 FastAPI。
4. FastAPI 读取 SQLite 中的世界和会话状态。
5. 剧情导演调用本机配置的 Command Gateway；没有凭证时使用确定性回退。
6. 后端校验结构化剧情结果，并在 SQLite 事务中更新当前场景、行动历史和回合计数。
7. 浏览器显示最新场景；刷新或重启后可从存档恢复。

## 4. 主要本机 API

- GET /api/health：服务健康检查。
- POST /api/worlds/compile：构筑世界草稿。
- POST /api/game/turn：无存档模式的剧情回合。
- POST /api/sessions：创建本地游戏存档。
- GET /api/sessions：列出最近存档。
- GET /api/sessions/{session_id}：读取存档。
- POST /api/sessions/{session_id}/turns：生成并持久化一个剧情回合。
- DELETE /api/sessions/{session_id}：删除存档。

## 5. 安全与边界

- 前后端只绑定 127.0.0.1，默认不监听 0.0.0.0。
- 模型 API Key 仅由本机后端读取。
- 不在 React 环境变量、localStorage、浏览器请求参数或 Git 中保存密钥。
- 外部网络只用于调用用户配置的模型网关；世界数据和存档默认留在本机。
- 单用户本机模式不需要登录、租户隔离、云数据库或云端鉴权系统。

## 6. 模型网关配置

后端读取 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL 和可选的 LLM_CHAT_COMPLETIONS_PATH。Base URL、模型 ID 和具体 API 协议必须根据用户实际 Command Gateway 配置核实。当前适配器按 Chat Completions 风格实现，但在完成真实调用验证前，不宣称兼容性已经确认。

## 7. 关键模块边界

- 世界构筑器负责把来源资料变成可编辑、可验证的世界档案。
- 世界状态引擎负责确定性地保存事实、时间、地点、资源、事件和关系。
- NPC 决策层负责基于人物目标、知识边界和记忆提出行动。
- 剧情导演负责将已发生或即将发生的状态转成场景演出，不应自行改写底层事实。
- 演出渲染器只消费结构化场景数据，不解析模型自由文本来决定 UI 结构。

## 8. 通用规则内核演进

参见 [通用低成本 Galgame 技术规格](GENRE_NEUTRAL_ENGINE.md)。以本地规则优先、JEV 结构化决策与升级路由、DeepSeek 按需推理和叙事为目标。首个通用规则模块独立测试，尚未替代本节现有请求流程；接入时复用现有 WorldState 和 SQLite 事务，不建立第二套持久化事实。
