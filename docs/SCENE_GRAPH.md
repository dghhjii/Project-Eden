# AI-Directed Galgame Scene Graph

> 更新时间：2026-11-30。  
> 当前定位：主体框架所需的最小场景数据与渲染接口。正式视觉资产和高级演出延期到最终阶段 ROADMAP F11。产品 / 架构总纲见 [PROJECT_MASTER_PLAN.md](PROJECT_MASTER_PLAN.md)，当前进度见 [PROJECT_STATUS.md](PROJECT_STATUS.md)。

## 产品约束

Project Eden 的主体框架必须能用基础舞台清楚呈现地点、人物、旁白、对白和行动选项。当前阶段不要求高品质背景、完整角色立绘、CG 或复杂镜头。没有素材时必须使用明确的中性占位，不得错误复用其他人物的图片。

## ScenePlan 数据契约

每个 StoryTurn 可以包含 ScenePlan：

- background_location_id：当前 WorldBible 中的地点 ID。
- mood：mystery、warm、tension、somber 或 serene。
- transition：cut、fade 或 dissolve。
- characters：最多三名角色；每名角色使用 WorldBible character ID、left / center / right 槽位、expression 和 emphasis。

旧存档缺少 scene 字段时，使用默认空 ScenePlan，保持兼容。

## AI 演出导演与后端验证

StoryDirector 根据 WorldBible、WorldState、近期原文证据和玩家行动提出叙事与 ScenePlan。

后端在返回前进行规范化：

- 未知地点替换为当前有效地点或第一个有效地点。
- 删除未知人物。
- 删除重复人物和重复槽位。
- 当前发言人物存在时设置为强调人物。
- 当前发言人物在 WorldBible 中存在但未进入场景时，加入可用槽位；槽位已满时替换一个非强调人物。
- 不接受任意图片 URL、本机路径或模型生成的资产路径。

模型是场景导演，不是可信的素材加载器。素材只能由本机资产清单解析。

## 当前最小渲染器

React SceneStage 当前负责：

- 显示当前地点。
- 按 mood 显示基础氛围渐变。
- 使用 PixiJS 绘制氛围背景。
- 在 left / center / right 槽位显示静态人物素材或中性占位。
- 突出当前发言人物。
- 执行 cut / fade / dissolve 场景转场。

素材通过本地 asset manifest 解析。目前只有莉雅的一份静态 SVG 角色素材；其他人物使用中性占位，不会错误复用莉雅立绘。

expression 字段已经保留并作为数据属性暴露，未来可由资产清单映射到表情差分；当前素材没有表情变体。

F11 角色立绘工作已登记为 **F11-VIS-01**，采用模块化、分层素材组合方式。详细方案见 [VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md](VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md)。该方案属于 F11，当前只记录设计，不改变 ScenePlan 契约，也不代表模块化素材或组合器已经实现。

## 当前阶段要求

- 保持 ScenePlan 数据契约稳定，确保剧情回合可以表达当前场景。
- 保证没有素材时，人物姓名、对白、旁白和行动选项仍然清楚可用。
- 不为缺失的美术资产伪造图片或随机使用其他角色立绘。
- 不因 ScenePlan 或素材缺失阻塞状态更新、存档和剧情推进。
- 视觉占位必须轻量、稳定，不在当前阶段引入复杂渲染依赖。

## 延期到 F11 的视觉工作

- 正式环境背景和地点差分。
- 更多人物立绘、表情差分和角色资产管理。
- CG、前景层、镜头构图模板和复杂多人物场景。
- 更丰富的转场、动效和视觉反馈。
- 统一美术风格和完整 16:9 视觉质量验收。

## 非目标

在 F0–F10 当前阶段，不开发正式视觉系统实现。F11 将按 F11-VIS-01 与 [VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md](VISUAL_SYSTEM_MODULAR_PORTRAIT_PLAN.md) 实施模块化立绘生产；本文件不提前启动该实现。V1 不以 Live2D、骨骼动画、语音、音乐或视频为必要条件。
