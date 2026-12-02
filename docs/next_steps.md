# O3 黑五 · 小白操作清单（无虚拟环境版）

> 适用对象：第一次接触命令行和 Git 的队员。每步照抄命令，看到红色字才算出错。
> 全程只需要两个窗口：PowerShell（蓝色命令行）和 GitHub 网页。
> 仓库根目录：`C:\Users\15588\Desktop\O3-black-friday-main\O3-black-friday-main`

---

## 阶段 A：准备环境（只做一次）

### A1. 安装 Python 3.12
- 浏览器打开 python.org → Downloads → 下载 Python 3.12
- 安装时**务必勾选 "Add python.exe to PATH"**，然后一路下一步
- 装完关掉 PowerShell 重新打开
- 验证：输入 `python --version`，显示 `Python 3.12.x` 即成功

### A2. 打开 PowerShell 并进入项目目录
- 按 `Win` 键 → 输入 `powershell` → 回车
- 粘贴执行：
```powershell
cd "C:\Users\15588\Desktop\O3-black-friday-main\O3-black-friday-main"
dir
```
- 成功标志：看到 `README.md`、`src`、`scripts`、`tests`、`data`
- 如果 `dir` 只显示一个 `O3-black-friday-main` 文件夹：再执行 `cd O3-black-friday-main`
- 以后每次新开 PowerShell 干活，都要先执行这一条 `cd` 命令

### A3. 安装项目依赖（不建虚拟环境，直接装）
```powershell
python -m pip install -e .
```
- 成功标志：结束没有红色字
- 报「Permission denied」权限错 → 改用：
```powershell
python -m pip install --user -e .
```

### A4. 跑一遍测试，确认代码完好
```powershell
python -m unittest discover -s tests -v
```
- 成功标志：最后一行是 `OK`，中间 34 个测试全是 `ok`

### A5. 安装 Git（如果没有）
- 浏览器打开 git-scm.com 下载安装，一路默认
- 验证：输入 `git --version`，显示版本号即成功

---

## 阶段 B：拿官方数据（✅ 本机已完成，数据已在 data\raw）

官方资料包在本机桌面的 `O3` 文件夹里，已复制到 `data\raw\O3_赢在黑五_资料包` 并体检通过。
如需在新电脑重做，才执行下面三步：

### B1. 解压到约定位置
假设压缩包 `O3_赢在黑五_资料包.zip` 在桌面：
```powershell
New-Item -ItemType Directory -Force data\raw
Expand-Archive -Path "$env:USERPROFILE\Desktop\O3_赢在黑五_资料包.zip" -DestinationPath data\raw
```

### B2. 核对结构（两层都要看）
```powershell
dir "data\raw\O3_赢在黑五_资料包"
dir "data\raw\O3_赢在黑五_资料包\正式盲评包"
```
- 成功标志：
  - 第一层看到：`使用说明.md`、`开发自测包`、`正式盲评包`
  - 第二层看到：`history.csv`、`promo_skus.csv`、`constraints.json`、`check_submission.py`
- 文件夹名字/层级不一样？直接记住实际路径，后面命令里的路径换成你的实际路径即可

### B3. 数据体检
```powershell
python scripts\inspect_data.py --data-root "data\raw\O3_赢在黑五_资料包"
```
- 成功标志：打印的 JSON 里有 `promo_skus: 1000`、7 个 `promo_dates`、开发包预算 735,100、正式包预算 661,600
- 报「数据目录缺少文件」→ 回 B2 核对文件是否齐

### B4. 用官方评测器拿真实分数（本机已有数据，从这里继续）
官方自带 `evaluate_local.py`，2000 次蒙特卡洛给出**开发批真实得分**（参考量级：全原价约 −3.44，全 9 折约 −1.66，全 8 折基线约 −3715.6）：
```powershell
New-Item -ItemType Directory -Force artifacts
python scripts\run_baseline.py --data-dir "data\raw\O3_赢在黑五_资料包\开发自测包" --safe --out submissions\dev_safe.csv
python scripts\check_with_official.py submissions\dev_safe.csv --data-dir "data\raw\O3_赢在黑五_资料包\开发自测包"
cd "data\raw\O3_赢在黑五_资料包\开发自测包"
python evaluate_local.py "..\..\..\..\submissions\dev_safe.csv" --out "..\..\..\..\artifacts\dev_safe_result.json"
cd "..\..\..\.."
```
- 成功标志：`check_with_official` 打印 PASS；`dev_safe_result.json` 里有 `score` 字段（预期约 −3.4）
- 更快调试可用 `--reps 200`，但最终比较策略必须都用默认 2000 次、同环境同配置

> 官方硬性要求（写进最终提交检查）：UTF-8 CSV（允许 BOM）、表头 `sku_id,date,discount`、7000 行、≤2MiB；同一 SKU·日**物理第一条数据行占格**，行序混乱会按「回退格数」扣分；最终 CSV 必须在**正式盲评包目录**下跑 `check_submission.py` 通过。

---

## 阶段 C：关联 GitHub（可与阶段 B 并行）

```powershell
git config --global user.name "你的名字"
git config --global user.email "你的邮箱"
git init
git remote add origin https://github.com/NJU-Mr-Forgettable/O3-black-friday.git
git fetch origin
git checkout -B main origin/main
```
- 验证：`git status` 显示 `On branch main` 且干净（没有红色文件列表）

---

## 阶段 D：拿队友工件（卡点 2，催需求组和弹性组）

### D1. 需要两个文件，要求如下（发消息给队友时直接截图这张表）

| 文件 | 谁出 | 列名 | 行数 |
|---|---|---|---|
| `artifacts\demand.csv` | 需求组 | `sku_id,date,mean[,lower,upper]` | 正好 7000 行 |
| `artifacts\responses.csv` | 弹性组 | `sku_id,date,discount,demand_multiplier` | 折扣限五档，倍率 ≥ 0 |

### D2. 放进项目并快速验证
```powershell
New-Item -ItemType Directory -Force artifacts
# 把队友发来的两个 csv 放进 artifacts 文件夹（拖进去即可），然后执行：
python -c "import csv; r=list(csv.DictReader(open('artifacts/demand.csv', encoding='utf-8-sig'))); print(len(r), r[0])"
python -c "import csv; r=list(csv.DictReader(open('artifacts/responses.csv', encoding='utf-8-sig'))); print(len(r), r[0])"
```
- 成功标志：第一条打印 `7000` 和一行含 `sku_id/date/mean` 的内容
- 行数不对、缺列 → **工件问题**，把报错原样发给对应队友，不是代码问题

---

## 阶段 E：开发包跑出第一个官方试分

### E1. 基线 + 官方检查器
```powershell
python scripts\run_baseline.py --data-dir "data\raw\O3_赢在黑五_资料包\开发自测包" --safe --out submissions\dev_baseline.csv
python scripts\check_with_official.py submissions\dev_baseline.csv --data-dir "data\raw\O3_赢在黑五_资料包\开发自测包"
```
- 成功标志：第一条打印「已生成…7000 行」；第二条跑完无红色报错

### E2. 完整优化链路（真实工件 + 官方检查）
```powershell
python scripts\run_all.py --data-root "data\raw\O3_赢在黑五_资料包" --batch 开发自测包 `
  --demand artifacts\demand.csv --responses artifacts\responses.csv `
  --seed 20261124 --official-check --out submissions\dev_opt.csv
```
- 成功标志（依次出现）：`本地校验：通过` → `官方检查器：通过` → `实验记录：experiments\results.csv`
- 实验记录是**自动写的**，不用手填

### E3. 报错对照表
| 报错 | 含义 | 找谁 |
|---|---|---|
| 缺少 X 个 SKU/日期组合 | demand.csv 没覆盖全 | 需求组 |
| 非法折扣档 / 倍率不能为负 | responses.csv 违规 | 弹性组 |
| 找不到官方检查器 | 批次目录缺 check_submission.py | 回 B2 核对 |
| 补贴预算低于最小合法方案 | 预算参数设太小 | 去掉 `--budget` 重跑 |
| 即使原价也无法满足最低毛利 | 数据里有成本高于原价的 SKU | 记下报错继续，优化器会自动处理 |

---

## 阶段 F：调参循环（把开发包试分做高）

每次只改一个变量，跑 E2 的命令（记得换 `--out` 文件名，避免覆盖）：

1. 换种子：`--seed 20261125`、`20261126`……
2. 换预算余量：`--budget-reserve 2000`（更激进）或 `6000`（更保守）
3. 用 Excel 打开 `experiments\results.csv`，比较每一行的 `score` 列
4. **记下分数最高的 seed 和参数组合**，阶段 H 要用

---

## 阶段 G：把代码提交到 GitHub

```powershell
git add scripts src tests experiments/results.csv
git commit -m "test: 开发包基线+优化方案实验记录"
git push -u origin main
```
- push 被拒绝 → 按规范走分支 + PR：
```powershell
git checkout -b chore/evaluation-pipeline
git add scripts src tests experiments/results.csv
git commit -m "chore: 评测与集成工具"
git push -u origin chore/evaluation-pipeline
```
- 然后到 GitHub 仓库网页点 **Compare & pull request** → 按模板勾选验证项 → 请一名队友 Review → 通过后点 **Merge**

---

## 阶段 H：正式包生成最终提交（比赛就交这个 CSV）

```powershell
python scripts\run_all.py --data-root "data\raw\O3_赢在黑五_资料包" --batch 正式盲评包 `
  --demand artifacts\demand.csv --responses artifacts\responses.csv `
  --seed <阶段F记下的种子> --official-check --out submissions\final.csv
```
再加一道双保险：
```powershell
python scripts\check_submission.py submissions\final.csv --data-dir "data\raw\O3_赢在黑五_资料包\正式盲评包" --official
```
**三个成功标志缺一不可**：
1. `本地校验：通过`（7000 行 / 1000 SKU / 7 天 / 档位合法 / 无毛利违规）
2. `官方检查器：通过`
3. 补贴不高于 **657,600**（正式包预算 661,600 减 4,000 安全余量）

---

## 阶段 I：上交比赛 + 收尾

1. 把 `submissions\final.csv` 上传到赛事平台
2. 在 README 补最终方案说明和复现命令，按阶段 G 的 PR 流程合并进 main
3. 防泄数据最后自检：
```powershell
git status
```
- 成功标志：看不到 `data\raw`、`artifacts`、`O3_inspect` 里的任何文件

---

## 常用命令速查

| 做什么 | 命令 |
|---|---|
| 进入项目 | `cd "C:\Users\15588\Desktop\O3-black-friday-main\O3-black-friday-main"` |
| 跑测试 | `python -m unittest discover -s tests -v` |
| 数据体检 | `python scripts\inspect_data.py --data-root "<资料包>"` |
| 生成基线 | `python scripts\run_baseline.py --data-dir "<批次>" --safe --out <输出>` |
| 一键运行 | `python scripts\run_all.py --data-root "<资料包>" --batch <批次> --demand ... --responses ... --seed N --official-check --out <输出>` |
| 检查提交 | `python scripts\check_submission.py <csv> --data-dir "<批次>" [--official]` |
| 压力测试 | `python scripts\stress_test.py [--quick]` |
| 看实验账本 | Excel 打开 `experiments\results.csv` |

## 依赖关系

```
A 环境（可先做）──┐
B 官方数据 ────────┼→ E 开发包试分 → F 调参 → H 最终提交 → I 上交
C Git 关联 ───────┼→ G 提交代码（随时穿插）
D 队友工件 ───────┘
```

## 当前卡点（只差这一样）

1. ☐ 两位队友的工件 CSV（阶段 D）

官方资料包 ✅ 已找到并放入 `data\raw`（桌面 `O3` 文件夹里那份），体检通过。
