"""Replay saved mock development scores; validates split metadata before opening scores."""

import argparse
from pathlib import Path

from airlock.replay import KIND, fixture_packet, inventories, metadata, replay
from scripts.phase3_readiness import write_report
from scripts.validation_prep import configuration, encoded


def from_files(inventory: Path, complete: Path, scores: Path, proposed: Path) -> dict:
    config = configuration()
    rows = metadata(inventory, config["max_metadata_bytes"])
    full = metadata(complete, config["max_metadata_bytes"])
    inventories(rows, full)  # No score or policy file opens until this passes.
    packet = metadata(scores, config["max_metadata_bytes"])
    if (
        not isinstance(packet, dict)
        or packet.get("kind") != KIND
        or packet.get("inventory") != rows
        or packet.get("complete_inventory") != full
    ):
        raise ValueError("Saved packet must bind the exact checked inventories")
    return replay(packet, metadata(proposed, config["max_metadata_bytes"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixture", action="store_true", help="Bundled synthetic example; no inference"
    )
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--complete-inventory", type=Path)
    parser.add_argument("--scores", type=Path)
    parser.add_argument("--proposed-policy", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        if args.fixture:
            if any((args.inventory, args.complete_inventory, args.scores)):
                raise ValueError("Fixture mode cannot accept score paths")
            packet = fixture_packet()
            proposed = (
                metadata(args.proposed_policy, configuration()["max_metadata_bytes"])
                if args.proposed_policy
                else packet["original_policy"]
            )
            report = replay(packet, proposed)
        else:
            if not all(
                (args.inventory, args.complete_inventory, args.scores, args.proposed_policy)
            ):
                raise ValueError("All inventory, score and policy paths are required")
            report = from_files(
                args.inventory, args.complete_inventory, args.scores, args.proposed_policy
            )
        if args.report:
            write_report(report, args.report)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        parser.exit(2, "Replay refused: invalid, unsafe, locked or unsupported mock metadata.\n")
    print(encoded(report).decode("utf8"), end="")


if __name__ == "__main__":
    main()
