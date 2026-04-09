# 电影节排片优化器 -- 详细实施计划

## 0. 数据探查结果

### Excel 文件结构

**文件名**: `第十六届北京国际电影节"北京展映"排片表.xlsx`

**Sheet1 "北京展映"**:
- 总计 831 行，第 1 行为标题行，第 2 行为温馨提示，第 3 行为列头，第 4 行起为数据
- 有效数据行: 823 行（有 5 行空行在末尾）
- 230 部唯一影片，31 家唯一影院
- 放映时间跨度: 2026-04-17(周五) 至 2026-04-26(周日)，共 10 天
- 列结构 (第 3 行): `单元 | 影片中文名 | 影片英文名 | 年份 | 片长(分钟) | 票价(元) | 放映时间 | 影院 | 影厅 | 活动信息`（第 11-26 列为空）

**数据质量发现**:
- **放映时间列**: 约 45 行为 `datetime` 对象，约 756 行为字符串格式 `"YYYY-MM-DD HH:MM"`，约 27 行为 `None`
- **片长范围**: 15 至 684 分钟（684 分钟 ≈ 11.4 小时，如《撒旦探戈》）
- **票价**: 30, 40, 50, 60, 70, 80, 90, 100, 120, 150, 160, 180, 240, 450, 520 元
- **活动信息**: 73 场有映后/映前活动，最常见为「映后:主创交流」(61 场)
- **同一影片多场放映**: 如「绝美之城」有 15 场，「年轻气盛 4K」有 12 场

**Sheet2 "无界∞沉浸单元"**:
- 矩阵格式：第 2-3 行为影片名横向排列（23 部影片），影片信息嵌在单元格文本中（如 `(60元/场)-29分钟/场`）
- 第 4-13 行为日期（4.16~4.25），每个单元格包含该影片当日的多个放映时间，以 `/` 和换行分隔
- 全部在同一地点: 郎园Station E4"无界∞沉浸影院"
- 数据存在格式不一致: `18：00`（全角冒号）、`18;30`（分号），需清洗

---

## 1. 项目结构

```
ff-schedule/
├── README.md                      # 项目说明（中英双语）
├── LICENSE                        # MIT 协议
├── pyproject.toml                 # 项目元数据 + 依赖
├── requirements.txt               # pip 用户的固定依赖
├── data/
│   └── *.xlsx                     # 原始电影节数据
├── examples/
│   ├── watchlist.yaml             # 示例片单（含优先级）
│   ├── availability.yaml          # 示例时间安排
│   ├── commute_times.csv          # 示例通勤矩阵
│   └── sample_output.md           # 示例输出
├── src/
│   └── ff_schedule/
│       ├── __init__.py
│       ├── models.py              # 所有数据模型（dataclass）
│       ├── parser/
│       │   ├── __init__.py
│       │   ├── base.py            # 抽象解析器基类
│       │   ├── sheet1_parser.py   # Sheet1 "北京展映" 逐行解析
│       │   └── sheet2_parser.py   # Sheet2 "无界沉浸" 矩阵解析
│       ├── preferences.py         # 加载和校验用户偏好
│       ├── commute/
│       │   ├── __init__.py
│       │   ├── base.py            # 通勤提供者抽象基类
│       │   ├── manual.py          # CSV 手动通勤查询
│       │   ├── amap.py            # 高德地图 API 集成
│       │   └── default.py         # 默认估算（启发式）
│       ├── scheduler/
│       │   ├── __init__.py
│       │   ├── constraints.py     # 约束定义与校验
│       │   ├── ilp_solver.py      # ILP 精确优化器（PuLP）
│       │   ├── greedy_solver.py   # 贪心算法（快速备选）
│       │   └── multi_plan.py      # 多方案生成器
│       ├── output/
│       │   ├── __init__.py
│       │   ├── formatter.py       # 文本/Markdown/表格输出
│       │   ├── ical_export.py     # 导出 .ics 日历文件
│       │   └── html_report.py     # 生成 HTML 报告
│       ├── cli.py                 # 命令行入口（argparse）
│       └── web/
│           ├── __init__.py
│           ├── app.py             # Streamlit 主应用
│           └── components.py      # 可复用 Streamlit 组件
├── tests/
│   ├── __init__.py
│   ├── test_parser.py
│   ├── test_models.py
│   ├── test_scheduler.py
│   ├── test_commute.py
│   └── test_preferences.py
└── docs/
    ├── algorithm.md               # 算法设计说明
    └── user_guide.md              # 用户指南
```

**设计理由**:
- `src/` 布局是现代 Python 标准（PEP 517/518），方便打包发布
- 解析、调度、通勤、输出四大关注点各自隔离为独立子包
- 解析器用抽象基类，新电影节格式只需实现新的解析器类即可复用
- 通勤用策略模式，CSV 手动输入、高德 API、默认估算三种方式可互换

---

## 2. 数据模型

使用 Python 标准库 `dataclasses`，无额外依赖。

```python
# src/ff_schedule/models.py

class Priority(IntEnum):
    """P1（随缘）到 P5（必看）"""
    P1 = 1  # 有空就看
    P2 = 2  # 想看
    P3 = 3  # 比较想看
    P4 = 4  # 很想看
    P5 = 5  # 必看（可以突破"不可用"时间限制）

@dataclass(frozen=True)
class Film:
    """影片身份标识，frozen=True 使其可哈希，可用作字典键"""
    film_id: str              # 由中文名自动生成的唯一标识
    title_cn: str             # 影片中文名
    title_en: str             # 影片英文名
    year: Optional[int]       # 年份
    duration: timedelta       # 片长
    section: str              # 单元

@dataclass
class Screening:
    """某部影片在特定影院/影厅的一次放映"""
    screening_id: str         # 唯一编号，如 "S001"
    film: Film
    start_time: datetime      # 放映开始时间
    end_time: datetime        # 计算得出: start_time + duration
    cinema: str               # 影院
    hall: str                 # 影厅
    price: int                # 票价(元)
    activity: Optional[str]   # 活动信息
    source_sheet: str         # "sheet1" 或 "sheet2"

@dataclass
class WatchlistEntry:
    """用户想看的一部影片及其优先级"""
    film_title: str           # 匹配 title_cn 或 title_en
    priority: Priority
    preferred_cinemas: list[str]   # 可选：偏好影院
    preferred_dates: list[date]    # 可选：偏好日期
    notes: str = ""

@dataclass
class TimeSlot:
    """某一天的可用时间段"""
    date: date
    start: datetime
    end: datetime
    override_for_p5: bool     # True = 本来不可用，但 P5 可以突破

@dataclass
class UserPreferences:
    """完整的用户配置"""
    watchlist: list[WatchlistEntry]
    availability: list[TimeSlot]
    min_gap_minutes: int = 15          # 场次间最小缓冲时间
    commute_safe_gap_minutes: int = 90 # 间隔 >= 此值则不检查通勤
    max_budget: Optional[int] = None   # 可选预算限制
    prefer_activities: bool = False    # 是否偏好有映后交流的场次

@dataclass
class ScheduledScreening:
    """被选入排片方案的一次放映"""
    screening: Screening
    priority: Priority
    is_p5_override: bool              # 是否使用了 P5 突破
    commute_from_prev: Optional[int]  # 从上一场的通勤时间（分钟）
    commute_warning: Optional[str]    # 通勤数据缺失的警告

@dataclass
class SchedulePlan:
    """一套完整的排片方案"""
    plan_id: str              # 如 "plan_A"
    label: str                # 人类可读描述，如 "最大覆盖方案"
    scheduled: list[ScheduledScreening]
    total_score: float        # 总分
    films_covered: int        # 覆盖的唯一影片数
    films_missed: list[str]   # 片单中未能安排的影片
    trade_off_notes: str      # 本方案的取舍说明
    warnings: list[str]       # 通勤警告等
```

**关键设计决策**:
- `Film` 设为 `frozen=True` 使其可哈希，便于在 ILP 模型中作为"每部影片至多选一场"约束的键
- `film_id` 由 `title_cn` 派生，用于跨行去重
- `TimeSlot.override_for_p5` 是实现"P5 突破不可用时间"的核心机制
- `SchedulePlan` 同时记录已排和未排的影片，便于方案对比

---

## 3. 各模块详细设计

### 3.1 解析模块 (`parser/`)

**base.py** -- 抽象接口:
```python
class BaseParser(ABC):
    @abstractmethod
    def parse(self, filepath: str) -> tuple[list[Film], list[Screening]]:
        """返回去重后的影片列表和所有放映记录"""
```

**sheet1_parser.py** -- 主放映数据解析:
1. 用 openpyxl 打开工作簿
2. 动态定位列头行：扫描找到 `cell(col=1) == "单元"` 的行（避免硬编码第 3 行）
3. 对列头后的每一行:
   - 跳过第 2 列（影片名）为 None 的行
   - 解析放映时间: 先检查是否为 `datetime` 对象；若为字符串，用 `datetime.strptime(val, "%Y-%m-%d %H:%M")` 解析
   - 计算 `end_time = start_time + timedelta(minutes=片长)`
   - 以 `title_cn` 去重，构建或查找 `Film` 对象
   - 分配自增 `screening_id`
4. 返回 `(films_list, screenings_list)`

**sheet2_parser.py** -- 矩阵格式解析（沉浸单元）:
1. 第 2-3 行: 影片名横向分布在各列，从单元格文本中提取影片名、时长、价格（如 `(60元/场)-29分钟/场`）
2. 第 4-13 行: A 列为日期（如 `4.16`），其余列为各影片在该日的放映时间（如 `"10:30/11:30\n13:30/14:30"`）
3. 对每个日期行、每个影片列，按 `/` 和 `\n` 拆分出各个开始时间
4. 组合日期+时间生成 `datetime`（年份从 Sheet1 推断为 2026）
5. 影院固定为「郎园Station E4 无界沉浸影院」
6. 输出与 Sheet1 相同的 `Screening` 模型
7. 特别处理数据脏问题: `18：00`（全角冒号）→`18:00`，`18;30`（分号）→`18:30`

### 3.2 偏好模块 (`preferences.py`)

从 YAML（首选）或 JSON 加载用户配置。

**片单配置示例 (watchlist.yaml)**:
```yaml
watchlist:
  - title: "都灵之马"
    priority: 5
    notes: "贝拉·塔尔必看"
  - title: "机器人总动员"
    priority: 3
    preferred_cinemas: ["英皇电影城（英皇集团中心IMAX店）"]
  - title: "绝美之城"
    priority: 4
  - title: "撒旦探戈 4K"
    priority: 5
    notes: "7小时+，需要安排整天"
```

**时间安排示例 (availability.yaml)**:
```yaml
availability:
  days:
    - date: "2026-04-17"    # 周五
      status: partial        # 部分可用
      hours: "14:00-23:00"   # 下午请假

    - date: "2026-04-18"    # 周六
      status: available      # 全天可用（默认 09:00-23:00）

    - date: "2026-04-19"    # 周日
      status: available

    - date: "2026-04-20"    # 周一（工作日）
      status: unavailable_unless_p5   # 仅 P5 可突破
      hours: "18:00-23:00"            # 即使 P5 也只能晚上

    - date: "2026-04-21"    # 周二
      status: unavailable_unless_p5
      hours: "18:00-23:00"

    - date: "2026-04-22"    # 周三
      status: unavailable    # 完全不可用，P5 也不行

    - date: "2026-04-23"    # 周四
      status: unavailable_unless_p5
      hours: "18:00-23:00"

    - date: "2026-04-24"    # 周五
      status: partial
      hours: "14:00-23:00"

    - date: "2026-04-25"    # 周六
      status: available

    - date: "2026-04-26"    # 周日
      status: available

settings:
  min_gap_minutes: 15
  commute_safe_gap_minutes: 90
```

**状态含义**:
- `available`: 任何优先级影片均可安排
- `unavailable_unless_p5`: 仅 P5 影片可使用此时段，P1-P4 被排除
- `unavailable`: 完全屏蔽，P5 也不行
- 未列出的日期视为 `unavailable`
- `hours` 省略时，`available` 默认 `09:00-23:00`

**影片匹配逻辑**:
1. 精确匹配 `title_cn`
2. 精确匹配 `title_en`
3. 子串匹配（如用户写"撒旦探戈"能匹配到"撒旦探戈 4K"）
4. 若仍无匹配，在 CLI 中提示用户确认或使用 `list-films` 查看

### 3.3 通勤模块 (`commute/`)

**策略模式**，三种实现可互换:

**manual.py** -- CSV 手动查询:
```csv
from_cinema,to_cinema,minutes
英皇电影城（英皇集团中心IMAX店）,百丽宫影城（国贸商城店）,12
百丽宫影城（国贸商城店）,英皇电影城（英皇集团中心IMAX店）,12
中国电影资料馆艺术影院,英皇电影城（英皇集团中心IMAX店）,25
```

**amap.py** -- 高德地图 API:
- 先对影院名称做地理编码（geocode），缓存坐标结果到本地 JSON
- 再查询坐标对之间的通行时间（驾车或公共交通）
- 结果同样缓存，避免重复 API 调用
- 需要环境变量 `AMAP_API_KEY`

**default.py** -- 启发式默认:
- 同影院: 0 分钟
- 不同影院: 返回 `None`（未知），在输出中触发警告
- 可选: 设置全局默认值（如北京市内所有影院间 45 分钟）

**约束中的通勤逻辑** (`constraints.py`):
```python
def is_commute_feasible(prev, next_s, provider, buffer):
    gap_minutes = (next_s.start_time - prev.end_time).total_seconds() / 60
    if gap_minutes >= SAFE_GAP:  # >= 90 分钟，安全
        return True, None
    if prev.cinema == next_s.cinema:  # 同影院，只需要缓冲
        return gap_minutes >= buffer, None
    commute = provider.get_commute_time(prev.cinema, next_s.cinema)
    if commute is None:
        return True, f"警告: {prev.cinema} → {next_s.cinema} 通勤时间未知，间隔{gap_minutes:.0f}分钟"
    return gap_minutes >= commute + buffer, None
```

### 3.4 调度模块 (`scheduler/`) -- 核心算法

#### 3.4.1 整数线性规划 (ILP) 建模

**决策变量**: 对于候选集中的每个放映场次 `s`，二元变量 `x[s] ∈ {0, 1}` 表示是否选中。

**目标函数**: 最大化加权得分
```
maximize Σ x[s] * priority_weight(s) + Σ y[f] * unique_bonus
```

其中:
- `priority_weight`: P1=10, P2=25, P3=50, P4=100, P5=200（非线性缩放，高优先级显著主导）
- `y[f]` 是辅助二元变量，表示影片 f 是否被覆盖
- `unique_bonus = 500`，大幅激励覆盖更多不同影片

**约束条件**:

1. **无时间冲突**: 对于任何时间重叠的场次对 (s1, s2)（含缓冲时间），`x[s1] + x[s2] <= 1`。预计算冲突对。

2. **每部影片至多选一场**（严格约束）:
   `Σ x[s] (s ∈ 影片f的场次) <= 1`，对每部影片 f。
   这确保我们看不同的影片而不是重复看同一部。

3. **时间可用性约束**: 
   - 场次落在 `unavailable` 时段: 直接令 `x[s] = 0`
   - 场次落在 `unavailable_unless_p5` 且优先级 < P5: 令 `x[s] = 0`
   - 场次落在 `unavailable_unless_p5` 且优先级 = P5: 正常参与求解

4. **通勤可行性**: 对同一天内的场次对 (s1, s2)，若通勤不可行: `x[s1] + x[s2] <= 1`

5. **预算约束**（可选）: `Σ x[s] * price(s) <= max_budget`

**求解器**: PuLP + CBC（免费，随 PuLP 一起安装，无需额外配置）。对于约 300 个二元变量和约 5000 个约束，CBC 求解时间远小于 1 秒。

#### 3.4.2 贪心算法（备选方案）

当 PuLP 不可用或需要快速近似时:
1. 筛选候选场次: 仅保留片单中的影片，且在可用时间内
2. 排序: `(-优先级, 是否为该影片唯一场次, 开始时间)`
3. 贪心选择: 逐个选入得分最高且不与已选场次冲突的场次
4. 每选入一个场次，移除同一影片的其他场次
5. 重复直到无候选

#### 3.4.3 多方案生成 (`multi_plan.py`)

生成 3-5 个有实质差异的方案:

| 方案 | 策略 | 调整方式 |
|------|------|----------|
| **方案 A: 最大覆盖** | 标准 ILP | 标准权重，优先覆盖更多不同影片 |
| **方案 B: 优先级优先** | 拉高 P5/P4 权重 | P5=1000, P4=500，unique_bonus=100 |
| **方案 C: 周末优先** | 工作日惩罚 | 工作日场次 -50 分，尽量集中在周末 |
| **方案 D: 省钱方案** | 加入预算/价格因素 | 高价场次 -price/10 分，或设预算上限 |
| **方案 E: 活动爱好者** | 映后交流加分 | 有活动的场次 +50 分 |

**确保方案差异性**: 求解方案 A 后，添加约束禁止完全相同的解:
```
Σ x[s] (s ∈ 方案A的选择) <= len(方案A) - 1
```
这强制至少有一处不同。结合不同的目标权重，确保每个方案在各自标准下都是最优的。

### 3.5 输出模块 (`output/`)

**formatter.py** -- 按日展示排片:
```markdown
# 排片方案 A: 最大覆盖

**总分**: 1,850 | **覆盖影片**: 8/12 | **总花费**: ¥620

## 2026-04-18 周六

| # | 时间           | 影片          | 优先级 | 影院              | 票价  | 间隔      | 备注     |
|---|---------------|--------------|--------|-------------------|-------|----------|---------|
| 1 | 10:00 - 11:52 | 都灵之马      | ★★★★★ | 中国电影资料馆      | ¥80   | --       |         |
| 2 | 13:30 - 15:42 | 绝美之城      | ★★★★  | 英皇电影城(IMAX)    | ¥100  | 98min ✓  | 映后交流 |
| 3 | 16:30 - 18:30 | 机器人总动员   | ★★★   | 百丽宫影城(国贸)    | ¥70   | 48min ✓  |         |

> 通勤: 绝美之城(英皇IMAX) → 机器人总动员(百丽宫国贸): 12min 车程 + 15min 缓冲 = 27min 需要, 48min 可用 ✓

---
### 未覆盖影片
| 影片           | 优先级 | 原因                              |
|---------------|--------|-----------------------------------|
| 来自伦敦的男人  | P2    | 全部 10 场均与更高优先级影片冲突       |
| 春风化雨 4K    | P1    | 唯一场次在 04-22（完全不可用日）       |

### 方案对比
| 指标          | 方案A(覆盖) | 方案B(优先) | 方案C(周末) |
|---------------|------------|------------|------------|
| 覆盖影片数     | 8          | 6          | 7          |
| P5 覆盖率     | 2/2        | 2/2        | 2/2        |
| 总分          | 1,850      | 2,100      | 1,700      |
| 总花费        | ¥620       | ¥540       | ¥580       |
| 占用工作日场次  | 2          | 3          | 0          |
```

**ical_export.py**: 生成 `.ics` 日历文件，每个场次作为一个日历事件（摘要=影片名，地点=影院+影厅，描述=优先级+票价+活动）。

**html_report.py**: 生成独立 HTML 页面，所有方案并排展示，带基础 CSS 样式。

### 3.6 CLI 命令行界面 (`cli.py`)

使用 `argparse`（标准库，零依赖）:

```
用法: python -m ff_schedule [命令] [选项]

命令:
  list-films      列出数据文件中的所有影片
  list-cinemas    列出所有影院
  optimize        运行排片优化

optimize 选项:
  --data PATH             Excel 文件路径（默认: data/*.xlsx）
  --watchlist PATH        片单 YAML/JSON 路径
  --availability PATH     时间安排 YAML/JSON 路径
  --commute PATH          通勤 CSV 路径（可选）
  --amap-key KEY          高德 API 密钥（可选）
  --plans N               生成方案数（默认: 3）
  --output FORMAT         输出格式: text|markdown|html|ical（默认: text）
  --output-dir PATH       输出目录（默认: ./output/）
  --solver SOLVER         求解器: ilp|greedy（默认: ilp）
```

**使用流程**:
```bash
# 第一步: 查看有哪些影片
python -m ff_schedule list-films --data data/排片表.xlsx

# 第二步: 创建片单和时间安排（从 examples/ 复制修改）
cp examples/watchlist.yaml my_watchlist.yaml
cp examples/availability.yaml my_availability.yaml
# 编辑这两个文件...

# 第三步: 运行优化
python -m ff_schedule optimize \
  --watchlist my_watchlist.yaml \
  --availability my_availability.yaml \
  --output markdown
```

### 3.7 Web 界面 (`web/`)

**技术选型: Streamlit**（不用 Flask）。

理由: Streamlit 无需前端代码，纯 Python 即可生成交互式界面，原生支持表格/文件上传/下载，是数据工具的标准选择。Flask 需要 HTML 模板、CSS、JavaScript，对此场景过于复杂。

**页面设计**:

**页面 1 -- 数据总览**:
- 上传 Excel 文件（或使用默认）
- 展示: 总影片数、放映日期范围、影院列表
- 可筛选影片表格（按单元、日期、影院过滤）
- 影片名搜索

**页面 2 -- 我的片单**:
- 交互式构建:
  - 搜索并选择影片
  - 设置优先级（P1-P5 滑块或下拉）
  - 可选: 偏好影院、偏好日期
- 时间安排日历构建器:
  - 按天选择状态（可用 / 部分可用 / 仅P5可用 / 不可用）
  - 部分可用时的时间段选择
- 导出 YAML 供下次复用

**页面 3 -- 排片优化**:
- "生成方案" 按钮
- 3-5 个方案卡片并排展示
- 每个卡片: 方案名称、总分、覆盖/未覆盖数、取舍说明
- 可展开查看按日详细排片
- 警告信息醒目展示
- 下载: Markdown、iCal、HTML 报告

**页面 4 -- 通勤设置**（侧边栏或子页面）:
- 上传 CSV 或输入高德 API 密钥
- 测试: 选两家影院，查看预估通勤时间

---

## 4. 算法深入分析

### 4.1 为什么选 ILP 而不是纯贪心/回溯/遗传算法？

| 方案 | 最优性 | 速度（N=300变量） | 多方案生成 |
|------|--------|------------------|-----------|
| 贪心 | 仅局部最优 | ~1ms | 难以变化 |
| 回溯/分支定界 | 全局最优 | 可能很慢 | 中等 |
| 遗传算法 | 近似最优 | 数秒 | 天然（种群） |
| **ILP (PuLP/CBC)** | **全局最优（可证明）** | **<1秒** | **简单（改权重即可）** |

ILP 在此场景下是最佳选择:
- 问题规模小（用户片单 20-80 部影片 → 约 50-300 个候选场次 → 50-300 个二元变量）
- CBC 求解器瞬间完成
- 保证最优性，不是"差不多好"
- 改变目标函数系数即可轻松生成多方案
- 约束（无冲突、通勤、可用性）天然映射为线性不等式

### 4.2 冲突图预计算

```python
def build_conflict_pairs(candidates, commute, buffer, safe_gap):
    """返回不能同时选中的候选场次索引对"""
    conflicts = []
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            si, sj = candidates[i], candidates[j]
            earlier, later = (si, sj) if si.start_time <= sj.start_time else (sj, si)
            # 时间重叠检查（含缓冲）
            if earlier.end_time + timedelta(minutes=buffer) > later.start_time:
                conflicts.append((i, j))
                continue
            # 通勤可行性检查（同日，间隔 < 安全间隔）
            if earlier.end_time.date() == later.start_time.date():
                gap = (later.start_time - earlier.end_time).total_seconds() / 60
                if gap < safe_gap:
                    feasible, _ = is_commute_feasible(earlier, later, commute, buffer)
                    if not feasible:
                        conflicts.append((i, j))
    return conflicts
```

300 个候选 → 约 45,000 对需检查，运行极快。

### 4.3 P5 突破机制

在构建 ILP 之前进行预过滤:
- 场次在 `unavailable` 时段: 从候选集中移除
- 场次在 `unavailable_unless_p5` 且优先级 < P5: 移除
- 场次在 `unavailable_unless_p5` 且优先级 = P5: 保留，标记 `is_p5_override=True`

这比在 ILP 中编码为软约束更简单清晰。

### 4.4 确保多方案差异性

1. 求解方案 A（标准目标函数）
2. 方案 B: 添加约束禁止方案 A 的精确解: `Σ x[s∈A] <= |A| - 1`，再用不同权重求解
3. 方案 C/D/E: 使用不同的目标权重配置（如 3.4.3 所述），可选地禁止之前的解

---

## 5. 依赖管理

```toml
# pyproject.toml
[project]
name = "ff-schedule"
version = "0.1.0"
description = "电影节排片优化器 / Film Festival Schedule Optimizer"
requires-python = ">=3.10"
dependencies = [
    "openpyxl>=3.1.0",       # Excel 解析
    "pyyaml>=6.0",           # YAML 配置文件
    "pulp>=2.7",             # ILP 求解器（内含 CBC）
]

[project.optional-dependencies]
web = ["streamlit>=1.30.0"]   # Web 界面
map = ["requests>=2.28.0"]    # 高德 API
dev = ["pytest>=7.0", "pytest-cov"]

[project.scripts]
ff-schedule = "ff_schedule.cli:main"
```

核心依赖极简: `openpyxl`（已安装）、`pyyaml`、`pulp`。Streamlit 和 requests 为可选。

---

## 6. 实施顺序（分阶段）

### 阶段 1: 基础框架（解析 + 模型 + CLI 骨架）
**目标**: 解析 Excel 数据，展示影片和场次信息

| 步骤 | 任务 | 关键文件 | 预估时间 |
|------|------|---------|---------|
| 1.1 | 搭建项目结构、pyproject.toml、安装依赖 | `pyproject.toml`, `__init__.py` 等 | 30min |
| 1.2 | 实现数据模型 | `models.py` | 1h |
| 1.3 | 实现 Sheet1 解析器（含日期时间规范化） | `parser/sheet1_parser.py` | 2h |
| 1.4 | 编写解析器测试 | `tests/test_parser.py` | 1h |
| 1.5 | 实现 `list-films` 和 `list-cinemas` CLI 命令 | `cli.py` | 1h |
| 1.6 | 创建示例配置文件 | `examples/` | 30min |

**里程碑**: `python -m ff_schedule list-films` 正常展示 230 部影片

### 阶段 2: 偏好加载 + 核心调度
**目标**: 加载用户偏好，求解排片问题，输出一个最优方案

| 步骤 | 任务 | 关键文件 | 预估时间 |
|------|------|---------|---------|
| 2.1 | 实现偏好加载器（YAML）含影片匹配 | `preferences.py` | 2h |
| 2.2 | 实现约束构建器（冲突对、可用性过滤） | `scheduler/constraints.py` | 2h |
| 2.3 | 实现 ILP 求解器 | `scheduler/ilp_solver.py` | 3h |
| 2.4 | 实现贪心求解器（备选） | `scheduler/greedy_solver.py` | 1h |
| 2.5 | 实现文本/Markdown 输出格式化 | `output/formatter.py` | 2h |
| 2.6 | 接入 `optimize` CLI 命令 | `cli.py` | 1h |
| 2.7 | 编写调度器测试 | `tests/test_scheduler.py` | 2h |

**里程碑**: `python -m ff_schedule optimize --watchlist w.yaml --availability a.yaml` 输出一个最优排片方案

### 阶段 3: 多方案 + 通勤
**目标**: 生成多个差异化方案，集成通勤处理

| 步骤 | 任务 | 关键文件 | 预估时间 |
|------|------|---------|---------|
| 3.1 | 实现多方案生成器 | `scheduler/multi_plan.py` | 2h |
| 3.2 | 实现手动 CSV 通勤提供者 | `commute/manual.py` | 1h |
| 3.3 | 将通勤集成到约束构建器 | `scheduler/constraints.py` 更新 | 1h |
| 3.4 | 实现方案对比输出（取舍表格） | `output/formatter.py` 更新 | 1h |
| 3.5 | 实现 iCal 导出 | `output/ical_export.py` | 1h |

**里程碑**: CLI 输出 3-5 个方案，含对比表格和 iCal 导出

### 阶段 4: Web 界面（Streamlit）
**目标**: 交互式 Web 应用

| 步骤 | 任务 | 关键文件 | 预估时间 |
|------|------|---------|---------|
| 4.1 | 数据总览页（上传、浏览影片） | `web/app.py` | 2h |
| 4.2 | 片单构建页（交互式选片+优先级） | `web/app.py` | 3h |
| 4.3 | 时间安排日历构建器 | `web/app.py` | 2h |
| 4.4 | 优化页（运行求解、展示方案） | `web/app.py` | 2h |
| 4.5 | 下载按钮（YAML、Markdown、iCal） | `web/app.py` | 1h |

**里程碑**: `streamlit run src/ff_schedule/web/app.py` 提供完整交互体验

### 阶段 5: 打磨 + 可选功能
**目标**: 生产级质量，可选增强

| 步骤 | 任务 | 关键文件 | 预估时间 |
|------|------|---------|---------|
| 5.1 | Sheet2（沉浸单元）解析器 | `parser/sheet2_parser.py` | 2h |
| 5.2 | 高德地图 API 通勤集成 | `commute/amap.py` | 2h |
| 5.3 | HTML 报告生成器 | `output/html_report.py` | 2h |
| 5.4 | 模糊影片名匹配 | `preferences.py` 更新 | 1h |
| 5.5 | README、文档 | `README.md`, `docs/` | 2h |

---

## 7. 风险与应对

| 风险 | 影响 | 应对措施 |
|------|------|---------|
| PuLP/CBC 安装失败 | 无法使用 ILP | 贪心算法作为备选始终可用 |
| 超长影片（684分钟）占满全天 | 降低排片灵活性 | 输出中特别提示，建议用户为此规划专天 |
| Sheet2 格式不一致（全角冒号、分号） | 解析失败 | 正则表达式清洗 + 全角/半角字符归一化 |
| 用户片单名称与数据不匹配 | 匹配失败 | 模糊匹配 + CLI `list-films` 供参考 |
| 通勤数据不可用 | 可能出现不可行的连续场次 | 输出中标明警告，默认"未知"并提示用户 |
| 同一影片名称存在细微差异 | 重复影片条目 | 按中文名去重，空格归一化 |

---

## 8. 关键设计决策总结

1. **ILP 优于贪心**: 全局最优、速度快、易生成变体方案
2. **Streamlit 优于 Flask**: 零前端代码、快速迭代、数据工具标配
3. **YAML 优于 JSON 作为配置**: 人类友好、支持注释、广泛使用
4. **严格"每片至多一场"**: 最大化覆盖不同影片，可通过参数放宽
5. **P5 突破作为预过滤**: 比在 ILP 中编码软约束更简洁
6. **解析器和通勤的抽象基类**: 支持复用到其他电影节（戛纳、上影节等）
7. **冲突图预计算**: O(N^2) 但 N 小（~300），逻辑清晰
