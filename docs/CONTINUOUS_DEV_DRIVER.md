# 持续开发驱动（Windows 计划任务）

## 为什么需要它

此前的「接力链」机制（我启动 `Start-Sleep 180`，到点唤醒我再续期）**从原理上无法持续**：

| 中断来源 | 结果 |
|---|---|
| 用户插话提问 | 我专注回答，忘记续期 → 链断 |
| 上下文压缩 | 我忘记续期 → 链断 |
| 我判断「该总结了」 | 主动收尾 → 链断 |

实测证据：2026-12-04 20:57，心跳进程与 pytest 进程都显示「无」，而我在继续开发，
完全没意识到自己已处于「不会被唤醒」状态。

**结论：必须用不依赖 agent 自身的外部定时器。**

## 设计

```
Windows 计划任务 (每 3 分钟)
        │
        ▼
  eden-drive.ps1
        │
        ├─ 1. 读 SQLite: 该会话是否正在运行？(time_updated 在 120s 内)
        │      是 → 跳过本轮，不打扰
        │
        ├─ 2. 检查停止开关: ~/.eden-drive/STOP 存在 → 跳过
        │
        ├─ 3. 检查连续无进展: 连续 5 轮无 commit → 写告警，暂停
        │
        ▼
  opencode run -s <session> --auto "继续"
```

关键点：

- **不依赖 agent 续期**。计划任务由 Windows 服务保证。
- **并发安全**。先用数据库判断会话是否在跑，避免两个 agent 同时改一个仓库。
- **可停止**。创建 `~/.eden-drive/STOP` 文件即暂停，不必删任务。
- **防空转**。连续多轮没有新 commit 则暂停并写告警，避免无限烧额度却不产出。

## 文件

| 路径 | 作用 |
|---|---|
| `~/.eden-drive/eden-drive.ps1` | 驱动脚本 |
| `~/.eden-drive/STATE.json` | 轮次、连续无进展计数 |
| `~/.eden-drive/STOP` | 存在即暂停 |
| `~/.eden-drive/drive.log` | 追加日志 |
| 计划任务 `EdenContinuousDev` | 每 3 分钟触发 |

## 停止

```powershell
# 暂停（保留任务，可随时恢复）
New-Item -ItemType File -Force "$env:USERPROFILE\.eden-drive\STOP"

# 恢复
Remove-Item "$env:USERPROFILE\.eden-drive\STOP"

# 彻底移除
schtasks /delete /tn EdenContinuousDev /f
```
