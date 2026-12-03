# Windows 本地启动与停止

## 首次运行前

启动脚本兼容 Windows PowerShell 5.1（Windows 10 / 11 自带）及 PowerShell 7。请先安装：

- Python 3.12 或更高版本，并确保可以在 PowerShell 中运行 Python。
- Node.js 20 或更高版本，推荐 Node.js 22 LTS（安装时包含 npm）。
- Windows 10 / 11。

## 启动

启动和停止批处理会将控制台切换到 UTF-8；PowerShell 脚本使用 UTF-8 BOM，确保 Windows PowerShell 5.1 正确读取中文提示。

在 Project Eden 仓库根目录双击 start-eden.bat。

首次运行会自动：

1. 检查 Python、Node.js 和 npm 版本。
2. 在仓库根目录创建 .env（如果不存在）。
3. 创建 .venv Python 虚拟环境。
4. 安装后端 requirements.txt 中的依赖。
5. 安装前端 npm 依赖。
6. 启动本机 FastAPI：127.0.0.1:8000。
7. 启动本机 Vite：127.0.0.1:5173。
8. 等待健康检查通过后打开默认浏览器。

浏览器地址为 http://127.0.0.1:5173/。

后续启动会使用依赖文件哈希判断是否需要重新安装，不会每次都重新安装依赖。

## 停止

双击 stop-eden.bat。停止脚本只会终止启动记录中身份校验匹配的 Python / Node 进程。它会核对项目根目录、PID、可执行文件路径、精确进程启动时间和命令行片段；任一信息无法核验时都会拒绝终止。不会按端口号或进程名称误杀其他应用。

如果 PID 已经被 Windows 复用，脚本会跳过该 PID，而不是终止不相关程序。

## 本地存档

游戏存档默认保存在仓库根目录 .eden/data/eden.db。每次成功推进剧情后自动保存；返回首页可继续或删除存档。关闭浏览器、停止 Eden 或重启电脑都不会自动删除存档。

可在首页进入“模型设置”页面，在“存档备份与恢复”区域下载数据库备份，或选择此前下载的 Eden 备份文件恢复。备份包含世界档案、游戏进度、NPC 记忆和小说索引，不包含 .env、API Key 或模型服务商配置。恢复会替换当前全部游戏数据，操作前会要求确认；系统会先校验数据库完整性和版本，不合格的文件不会替换现有数据。备份文件建议保存在项目目录之外的安全位置。

SQLite v8 存档导出会在一致的临时数据库副本上校验 URE 2.0 对抗历史证据；证据不完整或不一致时拒绝生成可恢复备份，不修改原存档、不删除证据、不泄露私有记录。尚未迁移的 v7 及更早存档仍按既有兼容路径原样导出。下载校验不替代恢复时完整的版本、关联及其他存档完整性校验。

可在 .env 中通过 EDEN_DATABASE_PATH 指定自定义数据库路径。相对路径以仓库根目录为基准。

## 模型配置

推荐在浏览器首页点击“模型设置”，填写 Command Gateway 的 Base URL、Model ID、Chat Completions Path 和 API Key。点击保存后，配置会写入本机根目录 .env，并立即对本机后端生效。API Key 不会在任何设置响应中返回，也不会写入浏览器本地存储。

保存后可以主动点击“测试模型连接”。测试会发送一条简短请求，可能产生少量调用费用；不会在页面加载时自动调用模型。

也可以继续手动编辑 .env：

首次启动会从 .env.example 创建仓库根目录的 .env。

使用文本编辑器打开 .env，填写实际 Command Gateway 配置：

- LLM_BASE_URL
- LLM_API_KEY
- LLM_MODEL
- LLM_CHAT_COMPLETIONS_PATH

具体地址、模型标识和协议必须以你实际服务商配置为准。API Key 只保存在本机 .env，不要粘贴到聊天中，也不要提交到 Git。

如果暂时不填写模型配置，Eden 仍可以进入确定性本地演示剧情，且演示进度同样会保存。

## 日志与运行状态

- 进程状态：.eden/processes.json
- 数据库：.eden/data/eden.db
- API 标准输出：.eden/logs/api.stdout.log
- API 错误输出：.eden/logs/api.stderr.log
- 前端标准输出：.eden/logs/web.stdout.log
- 前端错误输出：.eden/logs/web.stderr.log

.eden/、.venv/、node_modules/ 和 .env 均由 .gitignore 排除，不会被正常 Git 提交。

## 常见问题

### 端口 8000 或 5173 被占用

Eden 不会自动结束未知进程。请先确认端口对应程序，再关闭该程序或修改端口配置。当前版本固定使用 8000 和 5173。

### Python 或 Node.js 未找到

安装符合版本要求的运行环境，重新打开终端，再双击 start-eden.bat。

### 依赖安装失败

检查网络和 npm / pip 镜像配置，然后重新启动。依赖安装成功后，后续启动会跳过未变化的依赖。

### 浏览器页面打不开

先查看 .eden/logs 下的日志。运行 stop-eden.bat 后再运行 start-eden.bat。

### API Key 安全

不要把 .env 发给他人，不要把真实 API Key 写入前端变量或源代码。项目的模型请求由本机后端代理，浏览器不直接持有模型凭证。
