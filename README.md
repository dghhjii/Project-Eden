# Project Eden

Project Eden 是一个本地运行的 AI 原生 Galgame 世界构筑与叙事体验系统。玩家可以输入原创世界观，或导入小说文本；Eden 负责构筑世界、驱动角色与剧情，并以高品质日式视觉小说形式呈现。

## 已确定的产品方案

- **运行位置：** Windows 本机，不部署云服务器。
- **访问方式：** 使用 Chrome / Edge 打开本机地址。
- **前端：** React + TypeScript + PixiJS 8。
- **后端：** 本机 FastAPI 服务。
- **AI：** 本机后端调用用户配置的 Command Gateway / DeepSeek API；模型本身不要求下载到电脑。
- **界面语言：** 简体中文。
- **数据：** 本地文件与 SQLite（持久化层按路线图实施）。
- **美术：** 高品质 16:9 Galgame；V1 静态立绘、无语音。

## 运行结构

浏览器访问 `http://127.0.0.1:5173`，Vite 将 `/api` 请求代理到本机 FastAPI（`http://127.0.0.1:8000`）。API 密钥只保存在本机后端环境中，不进入浏览器代码。

## Windows 开发环境启动

### 1. 配置 Python 后端

在仓库根目录打开 PowerShell：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r apps/api/requirements.txt
Copy-Item .env.example .env
```

编辑根目录的 `.env`，填写从 Command Gateway 配置中核实的参数：

```dotenv
LLM_BASE_URL=
LLM_API_KEY=
LLM_MODEL=
LLM_CHAT_COMPLETIONS_PATH=/chat/completions
```

不要把真实 API Key 写入前端变量、代码或 Git 提交。若暂时不填写模型配置，后端仍会使用本地确定性回退逻辑。

启动后端：

```powershell
uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8000 --reload
```

### 2. 启动浏览器前端

另开一个 PowerShell 窗口：

```powershell
cd apps/web
npm install
npm run dev
```

浏览器打开 `http://127.0.0.1:5173`。停止服务时，在对应终端按 `Ctrl+C`。

## 仓库结构

- `apps/web`：中文浏览器界面、Galgame 演出层与交互。
- `apps/api`：世界构筑器、剧情导演、模型网关适配器。
- `docs`：产品需求、架构、成本与缓存策略、开发路线。
- `.github/workflows`：前端构建与后端测试。

## 重要边界

- Project Eden 本身在本机运行；只有调用 DeepSeek / Command Gateway 时需要联网。
- 不需要云服务器、域名、用户账户或云端存档。
- 当前原型尚未完成长篇小说解析、NPC 长期记忆、世界状态模拟、完整存档和正式美术资产流水线。
- 具体 Command Gateway 地址、模型 ID 和 API 协议必须以实际配置为准，不得猜测。
- 后续将补充一键启动脚本，避免用户手动管理两个终端。

## 项目文档

- [产品说明](docs/PRODUCT_BRIEF.md)
- [本地运行架构](docs/ARCHITECTURE.md)
- [AI 成本与缓存策略](docs/AI_COST_AND_CACHE.md)
- [开发路线与优先级](docs/ROADMAP.md)
