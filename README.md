# ff-schedule

电影节排片优化器 / Film Festival Schedule Optimizer

帮你在 10 天 800+ 场放映中，自动排出最优观影计划。支持优先级、通勤时间、多方案对比、日历导出。

---

## 目录

- [核心功能](#核心功能)
- [快速开始](#快速开始)
- [安装](#安装)
- [数据准备](#数据准备)
  - [排片表 Excel](#1-排片表-excel)
  - [片单 watchlist.yaml](#2-片单-watchlistyaml)
  - [可用时间 availability.yaml](#3-可用时间-availabilityyaml)
  - [豆瓣匹配 match.json（可选）](#4-豆瓣匹配-matchjson可选)
  - [通勤数据（可选）](#5-通勤数据可选)
- [使用方法](#使用方法)
  - [查看影片列表](#查看影片列表)
  - [查看影院列表](#查看影院列表)
  - [生成排片方案](#生成排片方案)
  - [快捷运行脚本](#快捷运行脚本)
- [输出说明](#输出说明)
- [高德地图 API 配置](#高德地图-api-配置)
- [算法说明](#算法说明)
- [项目结构](#项目结构)
- [常见问题](#常见问题)

---

## 核心功能

- **ILP 精确求解** — 基于整数线性规划（PuLP/CBC），全局最优，非贪心近似
- **优先级系统** — P1（随缘）到 P5（必看），P5 可突破工作日限制
- **多方案生成** — 最大覆盖 / 优先级优先 / 周末优先 / 省钱 / 映后活动，5 种策略一键对比
- **通勤安全** — 高德地图 API 查询真实通勤时间（晚高峰），确保跨影院转场可行
- **多时段可用性** — 同一天可配置多个时段（如白天 P5 可请假、晚上确定可用）
- **多格式输出** — 简明文本 / Markdown 报告 / iCal 日历文件，直接导入手机日历

---

## 快速开始

```bash
# 1. 克隆项目
git clone <repo-url> && cd ff-schedule

# 2. 安装依赖（使用 uv）
uv sync

# 3. 运行优化（使用已有数据）
uv run python run_optimize.py
```

输出文件在 `output/` 目录：
- `schedule.txt` — 简明文本方案
- `schedule.md` — Markdown 详细报告
- `plan_A.ics` ~ `plan_E.ics` — 日历文件

---

## 安装

### 环境要求

- Python >= 3.10
- 推荐使用 [uv](https://docs.astral.sh/uv/) 管理依赖

### 使用 uv（推荐）

```bash
uv sync
```

### 使用 pip

```bash
pip install -e .
```

### 依赖列表

| 包 | 用途 |
|---|---|
| openpyxl | 解析 Excel 排片表 |
| pyyaml | 读取 YAML 配置文件 |
| pulp | ILP 求解器（内含 CBC） |
| python-dotenv | 加载 .env 环境变量 |
| requests | 高德地图 API 请求 |

---

## 数据准备

### 1. 排片表 Excel

将电影节官方排片表（`.xlsx`）放入 `data/` 目录。程序会自动发现该目录下的 xlsx 文件。

**要求格式**：Excel 中需包含以下列（列名可在前 10 行中任意一行）：

| 必需列 | 说明 |
|--------|------|
| 单元 | 展映单元名称 |
| 影片中文名 | 影片名 |
| 片长(分钟) | 数字 |
| 放映时间 | `YYYY-MM-DD HH:MM` 或 datetime |
| 影院 | 影院名称 |

| 可选列 | 说明 |
|--------|------|
| 影片英文名 | 英文片名 |
| 年份 | 出品年份 |
| 影厅 | 具体影厅 |
| 票价(元) | 数字 |
| 活动信息 | 映后交流等 |

### 2. 片单 watchlist.yaml

定义你想看的影片及优先级。

```yaml
watchlist:
  - title: "飞越疯人院 4K"
    priority: 5              # P5=必看，可突破工作日限制
    notes: "经典，必看大银幕"

  - title: "绝美之城"
    priority: 4              # P4=很想看

  - title: "机器人总动员"
    priority: 3              # P3=比较想看
    preferred_cinemas:       # 可选：偏好影院
      - "英皇电影城（英皇集团中心IMAX店）"

  - title: "来自伦敦的男人"
    priority: 2              # P2=想看

  - title: "甘草披萨 4K"
    priority: 1              # P1=随缘
```

**优先级说明**：

| 等级 | 含义 | ILP 权重 |
|------|------|----------|
| P5 | 必看（可突破不可用时段） | 200 |
| P4 | 很想看 | 100 |
| P3 | 比较想看 | 50 |
| P2 | 想看 | 25 |
| P1 | 随缘 | 10 |

**影片名匹配规则**（按优先级）：
1. 精确匹配 `title_cn` 或 `title_en`
2. 归一化匹配（全角→半角，去空格标点）
3. 子串匹配（"撒旦探戈" 可匹配 "撒旦探戈 4K"）

可使用 `list-films` 命令查看排片表中的准确片名。

### 3. 可用时间 availability.yaml

定义每天的可用状态和时段。

```yaml
availability:
  days:
    # 周末：全天可用（默认 09:00-23:00）
    - date: "2026-04-18"
      status: available

    # 工作日晚上：只有晚上有空
    - date: "2026-04-17"
      status: partial
      hours: "21:00-24:00"

    # 工作日：只有P5才值得请假
    - date: "2026-04-20"
      status: unavailable_unless_p5
      hours: "18:00-23:00"

    # 完全不可用（P5也不行）
    - date: "2026-04-22"
      status: unavailable

    # 多时段：同一天不同时段不同状态
    - date: "2026-04-24"
      slots:
        - status: partial
          hours: "21:00-24:00"           # 晚上确定可用
        - status: unavailable_unless_p5
          hours: "14:00-21:00"           # 下午只有P5才请假

settings:
  min_gap_minutes: 10              # 同影院连场最小缓冲（分钟）
  commute_safe_gap_minutes: 90     # 间隔>=此值，跳过通勤检查
  commute_buffer_minutes: 15       # 间隔-通勤>=此值才可行
  # max_budget: 3000               # 可选：总预算上限
```

**状态说明**：

| 状态 | 含义 | P1-P4 | P5 |
|------|------|-------|-----|
| `available` | 全天可用 | 可排 | 可排 |
| `partial` | 指定时段可用 | 时段内可排 | 时段内可排 |
| `unavailable_unless_p5` | 默认不可用 | 不排 | 可排（标记为P5豁免） |
| `unavailable` | 完全不可用 | 不排 | 不排 |

未列出的日期视为 `unavailable`。

### 4. 豆瓣匹配 match.json（可选）

如果你的片单来自豆瓣片单，可以生成一个匹配 JSON 文件，将豆瓣片名精确映射到排片表片名。

```json
{
  "meta": {
    "total_in_doulist": 58,
    "matched_in_schedule": 57
  },
  "mapping": {
    "飞越疯人院": {
      "schedule_title": "飞越疯人院 4K",
      "douban_id": "1292224",
      "want_index": 5,
      "douban_rating": "9.1",
      "match_method": "cn_exact"
    }
  },
  "not_in_schedule": [
    {"douban_title": "脸庞，村庄"}
  ]
}
```

使用方式：通过 `--match-json` 参数指定，会优先使用 `schedule_title` 进行匹配，准确率更高。

### 5. 通勤数据（可选）

通勤数据决定跨影院转场是否可行。有三种模式：

#### 模式 1：高德地图 API（推荐）

自动查询真实公共交通时间，使用周五 18:30 晚高峰数据，结果最保守。结果会缓存到 `~/.amap_cache.json`。

```bash
# 通过环境变量
export AMAP_API_KEY=你的密钥
uv run ff-schedule optimize ...

# 或通过 .env 文件
echo "AMAP_API_KEY=你的密钥" > .env

# 或通过命令行参数
uv run ff-schedule optimize --amap-key 你的密钥 ...
```

API Key 申请方法见[高德地图 API 配置](#高德地图-api-配置)。

#### 模式 2：手动 CSV

适合无网络环境或想手动控制通勤数据的情况。

```csv
from_cinema,to_cinema,minutes
英皇电影城（英皇集团中心IMAX店）,百丽宫影城（国贸商城店）,12
百丽宫影城（国贸商城店）,英皇电影城（英皇集团中心IMAX店）,12
中国电影资料馆艺术影院,英皇电影城（英皇集团中心IMAX店）,35
```

```bash
uv run ff-schedule optimize --commute examples/commute_times.csv ...
```

#### 模式 3：默认模式（安全策略）

不提供任何通勤数据时，采用安全策略：
- 同影院：0 分钟通勤
- 不同影院 + 间隔 < 90 分钟：**视为不可行**，直接排除
- 不同影院 + 间隔 >= 90 分钟：自动放行

这保证了"除非同影院连场，否则间隔时间都在一个半小时以上"。

---

## 使用方法

### 查看影片列表

```bash
# 列出所有影片
uv run ff-schedule list-films

# 按单元过滤
uv run ff-schedule list-films --section "赫尔佐格"

# 搜索关键词
uv run ff-schedule list-films --search "4K"
```

### 查看影院列表

```bash
uv run ff-schedule list-cinemas
```

输出影院及其下属影厅的层级结构。

### 生成排片方案

```bash
uv run ff-schedule optimize \
  --watchlist data/watchlist_bjiff16.yaml \
  --availability examples/availability.yaml \
  --match-json data/bjiff_16th_match.json \
  --plans 5 \
  --output all \
  --output-dir output
```

**参数说明**：

| 参数 | 必需 | 默认值 | 说明 |
|------|------|--------|------|
| `--data PATH` | 否 | 自动发现 `data/*.xlsx` | Excel 排片表路径 |
| `--watchlist PATH` | 是 | — | 片单 YAML 文件 |
| `--availability PATH` | 是 | — | 可用时间 YAML 文件 |
| `--match-json PATH` | 否 | — | 豆瓣匹配 JSON（提高匹配准确率） |
| `--commute PATH` | 否 | — | 手动通勤 CSV |
| `--amap-key KEY` | 否 | 读取 `AMAP_API_KEY` 环境变量 | 高德 API 密钥 |
| `--plans N` | 否 | 3 | 生成方案数（1-5） |
| `--output FORMAT` | 否 | all | `text` / `markdown` / `ical` / `all` |
| `--output-dir DIR` | 否 | output | 输出目录 |
| `--solver SOLVER` | 否 | ilp | `ilp`（精确）/ `greedy`（快速） |

### 快捷运行脚本

`run_optimize.py` 是一个避免 shell 引号问题的 Python 脚本，预设了常用参数：

```bash
uv run python run_optimize.py
```

等价于：

```bash
uv run ff-schedule optimize \
  --data "data/第十六届北京国际电影节"北京展映"排片表.xlsx" \
  --watchlist data/watchlist_bjiff16.yaml \
  --match-json data/bjiff_16th_match.json \
  --availability examples/availability.yaml \
  --plans 5 --output all --output-dir output
```

---

## 输出说明

### schedule.txt — 简明文本

按日期分组，每场列出时间、影片、影院、影厅、票价、优先级。末尾附方案对比表。

```
▶ 04月18日 周六
  ──────────────────────────────────────────────────
  12:00–13:48  史楚锡流浪记
           📍 深影国际影城（学院南路店） 1号CGS中国巨幕厅  💴 ¥80  P5
  14:30–15:50  沃伊采克
           📍 深影国际影城（学院南路店） 1号CGS中国巨幕厅  💴 ¥70  P4
```

### schedule.md — Markdown 报告

包含：
- 每个方案的按日排片表（时间 / 影片 / 优先级 / 影院 / 票价 / 间隔 / 备注）
- 通勤警告
- 未能安排的影片列表
- 方案对比总表（覆盖数 / P5数 / 总分 / 花费 / 警告数）

### plan_X.ics — 日历文件

每场放映作为一个日历事件：
- 标题：`影片名 [★★★★☆]`
- 地点：`影院 影厅`
- 描述：优先级、票价、映后活动等

导入方式：双击 `.ics` 文件，或拖入日历应用（Apple Calendar / Google Calendar / Outlook）。

---

## 高德地图 API 配置

高德 API 用于查询影院间的真实公共交通通勤时间。

### 申请步骤

1. 注册 [高德开放平台](https://lbs.amap.com/) 账号
2. 进入控制台 → 应用管理 → 创建新应用
3. 添加 Key，服务平台选择 **Web服务**
4. 复制生成的 Key

### 配置方式

三选一：

```bash
# 方式 1：.env 文件（推荐）
echo "AMAP_API_KEY=你的Key" > .env

# 方式 2：环境变量
export AMAP_API_KEY=你的Key

# 方式 3：命令行参数
uv run ff-schedule optimize --amap-key 你的Key ...
```

### 注意事项

- 查询使用 **周五 18:30 晚高峰** 时间，确保通勤估算最保守
- 结果缓存到 `~/.amap_cache.json`，相同影院对不会重复请求
- 每次 API 调用间隔 0.2 秒，避免触发限流
- **如果使用代理/VPN**，可能导致超时，运行前执行：
  ```bash
  unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
  ```

---

## 算法说明

### ILP 建模

核心是一个 0-1 整数线性规划问题：

**决策变量**：
- `x[i] ∈ {0,1}` — 是否选中候选场次 i
- `y[f] ∈ {0,1}` — 影片 f 是否被覆盖

**目标函数**（最大化）：
```
Σ x[i] × priority_weight × multiplier + Σ y[f] × unique_bonus
```

**约束**：
1. **时间冲突**：重叠或间隔不足的场次对 `x[i] + x[j] <= 1`
2. **每片一场**：同一影片至多选一个场次
3. **通勤可行**：跨影院且间隔不足的场次对互斥
4. **方案差异**：禁止与已生成方案完全相同的解

### 五种方案策略

| 方案 | 策略 | 核心参数 |
|------|------|----------|
| A — 最大覆盖 | 尽量看更多不同的片 | unique_bonus=500, 均匀权重 |
| B — 优先级优先 | P5 权重 10 倍，牺牲广度保 P5 | P5=10.0, unique_bonus=100 |
| C — 周末优先 | 过滤掉工作日场次（P5 除外） | weekend_only=True |
| D — 省钱方案 | 高价场次扣分 | budget_penalty=0.5 |
| E — 映后活动 | 有映后交流的场次加分 | activity_bonus=80 |

### 通勤安全策略

连场转场的可行性判断：

```
同影院 → 只需 min_gap (10min)
不同影院 + gap >= safe_gap (90min) → 自动放行
不同影院 + gap < safe_gap → 需要通勤数据：
  有数据：gap - commute >= buffer (15min) → 可行
  无数据：视为不可行，排除
```

---

## 项目结构

```
ff-schedule/
├── data/
│   ├── *.xlsx                        # 排片表 Excel
│   ├── watchlist_bjiff16.yaml        # 个人片单
│   └── bjiff_16th_match.json         # 豆瓣匹配映射
├── examples/
│   ├── watchlist.yaml                # 片单示例
│   ├── availability.yaml             # 可用时间示例
│   └── commute_times.csv             # 通勤 CSV 示例
├── output/                           # 生成的方案文件
├── src/ff_schedule/
│   ├── models.py                     # 数据模型（Film, Screening, Priority...）
│   ├── preferences.py                # 加载片单 + 可用时间 + 影片匹配
│   ├── cli.py                        # 命令行入口
│   ├── parser/
│   │   ├── base.py                   # 解析器抽象基类
│   │   └── sheet1_parser.py          # Excel 排片表解析
│   ├── commute/
│   │   ├── base.py                   # 通勤提供者基类 + is_feasible()
│   │   ├── amap.py                   # 高德地图 API（含缓存）
│   │   ├── manual.py                 # CSV 手动通勤
│   │   └── default.py                # 默认模式（未知=不可行）
│   ├── scheduler/
│   │   ├── constraints.py            # 候选过滤 + 冲突对预计算
│   │   ├── ilp_solver.py             # PuLP/CBC 精确求解
│   │   ├── greedy_solver.py          # 贪心算法（备选）
│   │   └── multi_plan.py             # 多方案生成（5 种策略）
│   └── output/
│       ├── formatter.py              # 文本 / Markdown 格式化
│       └── ical_export.py            # iCal 日历导出
├── run_optimize.py                   # 快捷运行脚本
├── pyproject.toml                    # 项目配置 + 依赖
└── tests/
```

---

## 常见问题

### 高德 API 超时

**现象**：`地理编码失败 [影院名]: Read timed out.`

**原因**：代理/VPN 干扰、网络不稳。

**解决**：
```bash
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
uv run python run_optimize.py
```

### 片单中的影片未匹配

**现象**：`以下影片不在排片表中，已跳过：xxx`

**排查**：
```bash
# 查看排片表中的准确片名
uv run ff-schedule list-films --search "关键词"
```

**解决**：
- 调整片单中的 `title` 为排片表中的准确名称
- 或在 `match.json` 的 `mapping` 中添加 `schedule_title` 映射

### 没有 PuLP / ILP 求解失败

程序会自动降级到贪心算法。也可以手动指定：

```bash
uv run ff-schedule optimize --solver greedy ...
```

贪心算法速度更快，但结果是局部最优而非全局最优。

### 如何不使用高德 API

不设置 `AMAP_API_KEY` 且不传 `--amap-key` 即可。此时使用默认安全模式：跨影院间隔 < 90 分钟的连场全部排除。

### 如何修改通勤安全阈值

编辑 `availability.yaml` 中的 `settings`：

```yaml
settings:
  commute_safe_gap_minutes: 120   # 改为 2 小时
  commute_buffer_minutes: 20      # 改为 20 分钟余量
```
