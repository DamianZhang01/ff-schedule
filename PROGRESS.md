# ff-schedule 进度记录（2026-04-09）

## 今日完成的工作

### 1. 多时段可用性支持（已完成）
`preferences.py` 现在支持每天配置多个时段，例如：
```yaml
- date: "2026-04-24"
  slots:
    - status: partial
      hours: "21:00-24:00"          # 确定可用
    - status: unavailable_unless_p5
      hours: "14:00-21:00"          # 仅P5可突破
```
相关函数：`_parse_slot_cfg()`，兼容旧的单时段格式。

### 2. availability.yaml 已更新
`examples/availability.yaml` 已按新格式更新，4.24 使用了多时段（21点后确定 + 下午P5豁免）。

### 3. 简明TXT输出格式（已完成）
`formatter.py` 新增 `format_plan_text()` 和 `format_all_plans_text()`，按日期输出影院、场次、价格。  
CLI 默认输出改为 `--output all`（同时生成 txt + md + ics）。

### 4. 安全通勤策略（已完成）
`base.py` 修改：通勤未知且 gap < safe_gap 时，**视为不可行**（之前是放行+警告）。  
这样默认策略是：不同影院之间间隔 < 90min 的连场直接排除。
用户要求："除非同影院连场，不然间隔时间都在一个半小时以上"。

---

## 当前已知问题

### 高德API超时
运行时高德地理编码 API 出现超时：
```
⚠️ 地理编码失败 [中国电影资料馆艺术影院]: Read timed out.
⚠️ 地理编码失败 [朝阳剧场]: Read timed out.
⚠️ 地理编码失败 [深影国际影城]: Read timed out.
```
原因可能：网络问题 / API 限速 / VPN 干扰。

**解决方案（待完成）**：
1. 在 `amap.py` 的 `_geocode()` 和 `_transit_time_peak()` 加重试逻辑（建议3次，指数退避）
2. 或在有网络的时候单独跑一次：
   ```bash
   uv run python -c "
   from ff_schedule.commute.amap import AmapCommuteProvider
   amap = AmapCommuteProvider()
   # 手动预热几个关键影院
   for cinema in ['中国电影资料馆艺术影院', '朝阳剧场', '深影国际影城（学院南路店CGS中国巨幕店）']:
       print(cinema, amap._geocode(cinema))
   "
   ```

### 片单匹配 11 部未匹配
以下片目通过 `--match-json` 也未能匹配（可能排片表已下线或片名不同）：
- 如果有腿，我会踢你 4K
- 诺斯费拉图：夜晚的幽灵 4K
- 阿基尔，上帝的愤怒 4K
- 毕正明的证明（露天专场）
- 天生杀人狂
- 生命的讯息
- 莉莉玛莲
- 小丑回魂
- 脸庞，村庄
- 当哈利遇到莎莉
- 死亡诗社

这 11 部走的是 `_load_watchlist()`（watchlist YAML），不是 match_json 路径。  
**解决方案**：在 `data/bjiff_16th_match.json` 中补全这些片目的 `schedule_title`，或更新 watchlist YAML 中的片名。

---

## 下一步任务

### 优先（明天继续）

1. **生成最终排片方案**
   - 先用无 Amap 的安全模式（默认: 跨影院 < 90min 全部排除）跑一版
   - 命令：`uv run python run_optimize.py`
   - 或直接：`uv run ff-schedule optimize --data "data/*.xlsx" --watchlist ... --availability ... --plans 5 --output all`

2. **修复高德API重试**  
   在 `amap.py` 的 `_geocode()` 加重试（3次，每次超时10s，间隔1s），然后跑带通勤数据的版本。

3. **README 文档**（task #6，pending）  
   覆盖：环境配置、Amap key 获取、豆瓣 cookie 设置、match JSON 生成流程（参考 DOUBAN_SCRAPING.md）、完整 CLI 用法

### 次要

4. Streamlit Web UI（Phase 4）

---

## 快速运行命令

```bash
# 安全模式（无Amap，跨影院间隔≥90min）
uv run python run_optimize.py

# 或带 Amap（需网络正常）
XLSX=$(ls data/*.xlsx) && uv run ff-schedule optimize \
  --data "$XLSX" \
  --watchlist data/watchlist_bjiff16.yaml \
  --match-json data/bjiff_16th_match.json \
  --availability examples/availability.yaml \
  --plans 5 --output all --output-dir output \
  --amap-key $AMAP_API_KEY
```

输出文件：
- `output/schedule.md` — Markdown 方案（含对比表）
- `output/schedule.txt` — 简明文本（日期/影院/场次/价格）
- `output/plan_A.ics` ~ `plan_E.ics` — 日历文件

---

## 关键文件状态

| 文件 | 状态 |
|------|------|
| `src/ff_schedule/preferences.py` | ✅ 支持多时段 slots |
| `src/ff_schedule/commute/base.py` | ✅ 未知通勤=不可行（安全模式）|
| `src/ff_schedule/output/formatter.py` | ✅ 新增简明TXT格式 |
| `src/ff_schedule/cli.py` | ✅ 默认 --output all |
| `examples/availability.yaml` | ✅ 4.24多时段，全部日期已配置 |
| `run_optimize.py` | ✅ 绕过shell引号问题的运行脚本 |
| `src/ff_schedule/commute/amap.py` | ⚠️ 无重试，网络不稳时超时 |
| `data/bjiff_16th_match.json` | ⚠️ 11部片未匹配 |
