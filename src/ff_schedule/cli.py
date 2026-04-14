"""命令行入口"""
from __future__ import annotations
import argparse
import os
import sys
from pathlib import Path


def _get_data_file(data_arg: str | None) -> Path:
    if data_arg:
        return Path(data_arg)
    data_dir = Path(__file__).parent.parent.parent.parent / "data"
    xlsx_files = list(data_dir.glob("*.xlsx"))
    if not xlsx_files:
        print("❌ 找不到数据文件，请通过 --data 指定 Excel 路径")
        sys.exit(1)
    if len(xlsx_files) > 1:
        print(f"发现多个数据文件，使用: {xlsx_files[0].name}")
    return xlsx_files[0]


def cmd_list_films(args):
    from .parser.sheet1_parser import Sheet1Parser
    data_path = _get_data_file(args.data)
    films, screenings = Sheet1Parser().parse(str(data_path))

    # 按单元分组
    by_section: dict[str, list] = {}
    for f in sorted(films, key=lambda x: (x.section, x.title_cn)):
        by_section.setdefault(f.section, []).append(f)

    filter_section = getattr(args, "section", None)
    search = getattr(args, "search", None)

    for section, section_films in by_section.items():
        if filter_section and filter_section not in section:
            continue
        filtered = section_films
        if search:
            s = search.lower()
            filtered = [f for f in filtered if s in f.title_cn.lower() or s in f.title_en.lower()]
        if not filtered:
            continue
        print(f"\n【{section}】")
        for f in filtered:
            dur = int(f.duration.total_seconds() / 60)
            print(f"  {f.title_cn:<25} {f.title_en[:30]:<30} {dur}min  {f.year or ''}")

    print(f"\n共 {len(films)} 部影片，{len(screenings)} 场放映")


def cmd_list_cinemas(args):
    from .parser.sheet1_parser import Sheet1Parser
    data_path = _get_data_file(args.data)
    _, screenings = Sheet1Parser().parse(str(data_path))

    cinema_info: dict[str, set] = {}
    for s in screenings:
        cinema_info.setdefault(s.cinema, set()).add(s.hall)

    print(f"\n共 {len(cinema_info)} 家影院：\n")
    for cinema, halls in sorted(cinema_info.items()):
        print(f"  {cinema}")
        for h in sorted(halls):
            print(f"    └─ {h}")


def cmd_optimize(args):
    from .parser.sheet1_parser import Sheet1Parser
    from .preferences import load_preferences
    from .commute.default import DefaultCommuteProvider
    from .commute.manual import ManualCommuteProvider
    from .commute.amap import AmapCommuteProvider
    from .scheduler.constraints import filter_candidates, build_conflict_pairs
    from .scheduler.multi_plan import generate_plans
    from .scheduler.greedy_solver import solve_greedy
    from .output.formatter import format_all_plans, format_all_plans_text
    from .output.ical_export import export_ical

    # 加载数据
    data_path = _get_data_file(args.data)
    print(f"📂 加载数据: {data_path.name}")
    films, screenings = Sheet1Parser().parse(str(data_path))
    print(f"   {len(films)} 部影片，{len(screenings)} 场放映")

    # 加载偏好
    match_json = getattr(args, "match_json", None)
    prefs = load_preferences(args.watchlist, args.availability, films, match_json)
    matched = sum(1 for e in prefs.watchlist if e.matched_film)
    print(f"🎬 片单: {len(prefs.watchlist)} 部，匹配成功 {matched} 部")

    # 通勤提供者
    commute = _build_commute_provider(args)

    # 筛选候选（commute_partial 时段需要通勤 provider 动态判断可达性）
    candidates = filter_candidates(
        screenings, prefs.watchlist, prefs.availability,
        commute=commute,
        commute_buffer_minutes=prefs.commute_buffer_minutes,
    )
    print(f"🔍 候选场次: {len(candidates)} 个")

    if not candidates:
        print("❌ 没有可用候选场次，请检查片单和时间配置")
        sys.exit(1)

    # 预计算冲突对
    print("⚙️  计算冲突对...")
    conflict_pairs = build_conflict_pairs(
        candidates,
        commute,
        prefs.commute_safe_gap_minutes,
        prefs.commute_buffer_minutes,
        prefs.min_gap_minutes,
    )

    # 解析影院场次上限
    cinema_max_count = None
    if getattr(args, "cinema_max", None):
        cinema_max_count = {}
        for item in args.cinema_max:
            name, cnt = item.rsplit(":", 1)
            cinema_max_count[name.strip()] = int(cnt)
        for name, cnt in cinema_max_count.items():
            print(f"🎟️  影院限制: 含「{name}」的影院最多 {cnt} 场")

    # 生成方案
    use_ilp = args.solver != "greedy"
    if use_ilp:
        try:
            import pulp
            print(f"🧮 使用 ILP 求解器，生成 {args.plans} 个方案...")
            plans = generate_plans(
                candidates=candidates,
                conflict_pairs=conflict_pairs,
                commute=commute,
                safe_gap=prefs.commute_safe_gap_minutes,
                buffer=prefs.commute_buffer_minutes,
                n_plans=args.plans,
                max_budget=prefs.max_budget,
                cinema_max_count=cinema_max_count,
            )
        except ImportError:
            print("⚠️  PuLP 未安装，降级使用贪心算法")
            use_ilp = False

    if not use_ilp:
        plan = solve_greedy(
            candidates=candidates,
            conflict_pairs=conflict_pairs,
            commute=commute,
            safe_gap=prefs.commute_safe_gap_minutes,
            buffer=prefs.commute_buffer_minutes,
        )
        plans = [plan]

    # 填充工作日出发地通勤信息
    _fill_origin_commute(plans, prefs.availability, commute)

    print(f"✅ 生成 {len(plans)} 个方案\n")

    # 输出
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    fmt = args.output
    if fmt in ("text", "all"):
        txt = format_all_plans_text(plans)
        out_file = output_dir / "schedule.txt"
        out_file.write_text(txt, encoding="utf-8")
        print(f"📋 简明文本: {out_file}")
        if fmt == "text":
            print(txt)

    if fmt in ("markdown", "all"):
        md = format_all_plans(plans)
        out_file = output_dir / "schedule.md"
        out_file.write_text(md, encoding="utf-8")
        print(f"📄 Markdown 报告: {out_file}")

    if fmt in ("ical", "all"):
        for plan in plans:
            ics_file = output_dir / f"{plan.plan_id}.ics"
            export_ical(plan, ics_file)
            print(f"📅 iCal 导出: {ics_file}")


def _fill_origin_commute(plans, availability, commute):
    """为工作日 commute_partial 的每天首场填充出发地→影院通勤信息"""
    from .models import CommuteDetail, DayStatus
    MODES = ["transit", "driving", "bicycling", "walking"]

    # 建立 date -> commute_partial slot 映射
    commute_slots = {}
    for slot in availability:
        if slot.status == DayStatus.COMMUTE_PARTIAL and slot.depart_from:
            commute_slots[slot.date] = slot

    for plan in plans:
        by_date = plan.by_date()
        for d, items in by_date.items():
            slot = commute_slots.get(d)
            if not slot:
                continue
            first = items[0]
            cinema = first.screening.cinema
            origin = slot.depart_from
            depart_time = slot.start
            arrive_time = first.screening.start_time
            gap = int((arrive_time - depart_time).total_seconds() / 60)

            modes = getattr(slot, 'transport_modes', None) or MODES
            mode_times = {}
            for mode in modes:
                t = commute.get_commute_minutes(origin, cinema, mode)
                if t is not None:
                    mode_times[mode] = t

            best_mode = min(mode_times, key=mode_times.get) if mode_times else None
            best_mins = mode_times[best_mode] if best_mode else None

            first.commute_from_origin = CommuteDetail(
                from_cinema=origin,
                to_cinema=cinema,
                gap_minutes=gap,
                best_mode=best_mode,
                best_minutes=best_mins,
                mode_times=mode_times,
            )


def _build_commute_provider(args):
    from .commute.default import DefaultCommuteProvider
    from .commute.manual import ManualCommuteProvider
    from .commute.amap import AmapCommuteProvider

    commute_csv = getattr(args, "commute", None)
    amap_key = getattr(args, "amap_key", None) or os.environ.get("AMAP_API_KEY", "")

    if amap_key:
        print(f"🗺️  使用高德地图 API 查询通勤时间")
        return AmapCommuteProvider(api_key=amap_key)
    elif commute_csv and Path(commute_csv).exists():
        print(f"🗺️  使用手动通勤 CSV: {commute_csv}")
        return ManualCommuteProvider(commute_csv)
    else:
        print("🗺️  通勤: 默认模式（同影院=0，跨影院=未知+警告）")
        return DefaultCommuteProvider()


def main():
    # 加载 .env
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    parser = argparse.ArgumentParser(
        prog="ff-schedule",
        description="电影节排片优化器 / Film Festival Schedule Optimizer",
    )
    parser.add_argument("--data", metavar="PATH", help="Excel 数据文件路径")
    sub = parser.add_subparsers(dest="command")

    # list-films
    p_films = sub.add_parser("list-films", help="列出所有影片")
    p_films.add_argument("--data", metavar="PATH")
    p_films.add_argument("--section", metavar="SECTION", help="按单元过滤")
    p_films.add_argument("--search", metavar="KEYWORD", help="搜索关键词")

    # list-cinemas
    p_cinemas = sub.add_parser("list-cinemas", help="列出所有影院")
    p_cinemas.add_argument("--data", metavar="PATH")

    # optimize
    p_opt = sub.add_parser("optimize", help="生成排片方案")
    p_opt.add_argument("--data", metavar="PATH")
    p_opt.add_argument("--watchlist", required=True, metavar="PATH", help="片单 YAML 路径")
    p_opt.add_argument("--availability", required=True, metavar="PATH", help="时间安排 YAML 路径")
    p_opt.add_argument("--match-json", metavar="PATH", help="豆瓣匹配 JSON 路径（如 bjiff_16th_match.json）")
    p_opt.add_argument("--commute", metavar="PATH", help="通勤 CSV 路径")
    p_opt.add_argument("--amap-key", metavar="KEY", help="高德 API Key")
    p_opt.add_argument("--plans", type=int, default=3, help="生成方案数（默认3）")
    p_opt.add_argument("--output", choices=["text", "markdown", "ical", "all"], default="all")
    p_opt.add_argument("--output-dir", default="output", metavar="DIR", help="输出目录")
    p_opt.add_argument("--solver", choices=["ilp", "greedy"], default="ilp")
    p_opt.add_argument(
        "--cinema-max", metavar="NAME:N", action="append",
        help="限制某影院最多场次，如 '资料馆:5'（可多次使用）",
    )

    args = parser.parse_args()

    if args.command == "list-films":
        cmd_list_films(args)
    elif args.command == "list-cinemas":
        cmd_list_cinemas(args)
    elif args.command == "optimize":
        cmd_optimize(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
