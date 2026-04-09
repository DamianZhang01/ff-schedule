"""Helper to run optimize from Python directly (avoids shell quoting issues)"""
import sys
import glob

xlsx = glob.glob("data/*.xlsx")[0]
sys.argv = [
    "ff-schedule", "optimize",
    "--data", xlsx,
    "--watchlist", "data/watchlist_bjiff16.yaml",
    "--match-json", "data/bjiff_16th_match.json",
    "--availability", "examples/availability.yaml",
    "--plans", "5",
    "--output", "all",
    "--output-dir", "output",
]

from src.ff_schedule.cli import main
main()
