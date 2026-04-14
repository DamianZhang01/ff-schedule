"""Regenerate all final scenarios"""
import sys
import glob

xlsx = glob.glob("data/*.xlsx")[0]

scenarios = [
    ("examples/final/availability_off_17.yaml", "output/final/off_fri17"),
    ("examples/final/availability_off_20.yaml", "output/final/off_mon20"),
    ("examples/final/availability_off_21.yaml", "output/final/off_tue21"),
    ("examples/final/availability_off_22.yaml", "output/final/off_wed22"),
    ("examples/final/availability_off_23.yaml", "output/final/off_thu23"),
    ("examples/final/availability_off_24.yaml", "output/final/off_fri24"),
]

for avail, outdir in scenarios:
    label = outdir.split("/")[-1]
    print(f"\n{'#'*60}")
    print(f"# Running: {label}")
    print(f"{'#'*60}\n")
    sys.argv = [
        "ff-schedule", "optimize",
        "--data", xlsx,
        "--watchlist", "data/watchlist_bjiff16.yaml",
        "--match-json", "data/bjiff_16th_match.json",
        "--availability", avail,
        "--plans", "3",
        "--output", "text",
        "--output-dir", outdir,
    ]
    from src.ff_schedule.cli import main
    main()
