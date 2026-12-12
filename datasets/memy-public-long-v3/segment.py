import argparse
from pathlib import Path

from suite import ROOT, segments, split_policy, v2, write


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Split completed rounds using UTC assistant reply times."
    )
    parser.add_argument("--split", default="gap")
    parser.add_argument("--gap-hours", type=float, default=6)
    parser.add_argument("--out", type=Path, default=ROOT / "inputs/sessions.json")
    args = parser.parse_args()
    write(args.out, segments(*v2.load_suite(), split_policy(args.split, args.gap_hours)))
