"""Compare three day-off scenarios for fitting 艾德·伍德 + 象人 4K"""
import sys
import glob
import os

xlsx = glob.glob("data/*.xlsx")[0]

scenarios = [
    ("off_fri17", "examples/availability_off_fri17.yaml", "output/off_fri17"),
    ("off_wed22", "examples/availability_off_wed22.yaml", "output/off_wed22"),
    ("off_fri24", "examples/availability_off_fri24.yaml", "output/off_fri24"),
]

for name, avail, outdir in scenarios:
    print(f"\n{'='*60}")
    print(f"  Running scenario: {name}")
    print(f"{'='*60}\n")
    os.makedirs(outdir, exist_ok=True)
    sys.argv = [
        "ff-schedule", "optimize",
        "--data", xlsx,
        "--watchlist", "data/watchlist_bjiff16.yaml",
        "--match-json", "data/bjiff_16th_match.json",
        "--availability", avail,
        "--plans", "5",
        "--output", "all",
        "--output-dir", outdir,
    ]
    # Re-import to reset state
    from src.ff_schedule.cli import main
    try:
        main()
    except SystemExit:
        pass
    print(f"\n  Done: {outdir}/schedule.txt")
