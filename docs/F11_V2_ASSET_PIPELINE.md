# F11 V2.0 完整人物立绘素材流水线

> 当前生产策略以 [F11 V2.0 轻量收尾方案](F11_V2_LIGHTWEIGHT_SCOPE.md) 为准。461张已提交人物立绘作为第一版基础；500张人物、60张背景及原计划新增67张均不再是硬性目标。report 命令仅用于了解现状，不构成必须补齐配额的任务。审核状态只能由实际人工检查后更新，不得自动批准。

本工具只处理完整人物立绘，不处理旧版五官、头发、身体或服装零件。

## 输入与输出

- 输入：本地原始人物矩阵图，支持同一性别的 3×3、5×5 矩阵；不规则矩阵使用人工裁切框。
- 年龄：必须按从左到右、从上到下为每格明确提供青年 / 中年 / 老年；工具不猜年龄。
- 输出：512×768、RGBA 透明 PNG，追加到男女独立目录，并更新 V2 manifest 与 provenance。
- 原始矩阵图、预览和临时文件留在本地，不提交到 GitHub。
- 默认 review_status=candidate；只有完成视觉人工审核后才可指定 approved。

## 环境

在仓库根目录运行。需要 Python 3.12 和 Pillow：

```powershell
py -m pip install pillow
```

## 3×3 矩阵

```powershell
py scripts/f11/prepare_full_portraits.py add --source "D:\F11\M12.png" --pack "apps/web/public/assets/eden-pack/full-portraits" --sex male --grid 3x3 --ages "young,young,young,middle,middle,middle,old,old,old"
```

## 5×5 矩阵

```powershell
py scripts/f11/prepare_full_portraits.py add --source "D:\F11\M13.png" --pack "apps/web/public/assets/eden-pack/full-portraits" --sex female --grid 5x5 --ages "young,young,young,young,young,young,young,young,middle,middle,middle,middle,middle,middle,middle,middle,middle,middle,old,old,old,old,old,old,old"
```

年龄标签也可以直接使用中文：青年、中年、老年。

## 不规则矩阵 / 空白格

不规则图片先创建一个 JSON 文件，按人物阅读顺序填写每个人的裁切框：

```json
{
  "boxes": [
    [0, 0, 250, 500],
    [250, 0, 500, 500]
  ]
}
```

执行：

```powershell
py scripts/f11/prepare_full_portraits.py add --source "D:\F11\irregular.png" --pack "apps/web/public/assets/eden-pack/full-portraits" --sex male --grid manual --boxes "D:\F11\boxes.json" --ages "young,middle"
```

规则：
- boxes 和 ages 数量必须一致。
- 空白格或不合格格位用 `--skip "2,7,13"` 跳过；ages 仍按原始所有格位提供。
- 不要把两个人跨格的图片强行自动裁切；使用人工 boxes 或淘汰该格。

## 防重复与稳定编号

- 自动读取现有 manifest，按性别寻找最大编号并只追加新 ID。
- 不覆盖现有文件，不重排或重编号旧 ID。
- 成品 SHA-256 重复时立即拒绝本批，避免同一人物重复入库。
- 每张成品记录原图 SHA-256、裁切框、年龄/性别标注依据、处理方式和成品 SHA-256。

## 验证

每次批量处理后运行：

```powershell
py scripts/f11/prepare_full_portraits.py validate "apps/web/public/assets/eden-pack/full-portraits"
```

验证包括 manifest 结构、唯一 ID / 路径 / SHA-256、PNG 解码、512×768 RGBA、真实透明通道、成品哈希、provenance 一致性和男女目录文件数。

只提交：
- `apps/web/public/assets/eden-pack/full-portraits/male/*.png`
- `apps/web/public/assets/eden-pack/full-portraits/female/*.png`
- `manifest.json`
- `provenance.json`
- `scripts/f11/prepare_full_portraits.py`

不要提交原始矩阵图、boxes 临时文件、审查预览、ZIP 或 7z 源包。


## 素材库存报告（不设固定配额）

运行：

```powershell
py scripts/f11/prepare_full_portraits.py report "apps/web/public/assets/eden-pack/full-portraits"
```

报告会校验并汇总实际素材总数、男女数量、年龄分布和人工审核状态。它不计算“还差多少张”，也不设人物总量、性别或年龄配额；是否补图只依据实际游玩中发现的具体缺口。


## 一次性缩略图总览

为完成F11收尾时的一次整体视觉抽查，可在素材包之外生成只读JPEG缩略图页：

```powershell
py scripts/f11/prepare_full_portraits.py contact-sheet --pack "apps/web/public/assets/eden-pack/full-portraits" --output "D:\F11\contact-sheets"
```

默认每页80张、8列，按女性/男性及青年/中年/老年分组排序。生成文件只写入指定的外部输出目录，不修改PNG、manifest或provenance；输出目录必须为空且不得位于素材包内部。总览用于发现明显裁切、重复或透明边缘问题，不等同于逐张人工批准。

## 已入库素材的人工审核与留痕

新增素材默认是 `candidate`。审核人员完成逐张视觉检查后，使用 JSON 决策文件批量变更状态；`approved` 计入正式可用素材，`reserve` 保留但不计入正式配额，`candidate` 表示仍待审核。审核理由必须由实际审核者填写，工具不会自动批准素材。

示例 `f11-review-decisions.json`：

```json
{
  "decisions": [
    {"id": "f11_f_0001", "status": "approved", "note": "人工视觉审核通过"},
    {"id": "f11_f_0002", "status": "reserve", "note": "保留为备用素材"}
  ]
}
```

在仓库根目录运行：

```powershell
py scripts/f11/prepare_full_portraits.py review --pack "apps/web/public/assets/eden-pack/full-portraits" --decisions "D:\\F11\\f11-review-decisions.json"
py scripts/f11/prepare_full_portraits.py validate "apps/web/public/assets/eden-pack/full-portraits"
```

审核工具先验证整批 ID、状态和理由，再一次性更新 `provenance.json`；保留每次审核状态、理由和 UTC 时间历史。它不会改动 PNG、manifest、稳定 ID 或图片哈希。任何一项无效都会拒绝整批，不产生部分写入。通过 `validate` 输出中的 `review_status` 查看 candidate / approved / reserve 数量。

