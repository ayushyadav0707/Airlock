"""Safe fixture and metadata checks; never a confirmatory evaluation runner."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

GROUPS = ("origin_group", "near_duplicate_group", "video_id", "media_sha256")
FIELDS = {
    "item_id",
    "dataset_id",
    "dataset_version",
    "source_id",
    "media_sha256",
    "origin_group",
    "near_duplicate_group",
    "video_id",
    "split",
    "fixture_path",
}
SPLITS = {"train", "validation", "calibration", "test_locked"}
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9._:-]*\Z")
DEFAULT_GATE = Path(__file__).resolve().parents[1] / "configs/evidence_gates.yaml"


def identifier(value: Any, field: str) -> str:
    """Require canonical case-sensitive tokens; do not silently merge identities."""
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"Invalid {field}: use a lowercase identifier without whitespace")
    if value in {"unknown", "none", "null", "tbd"}:
        raise ValueError(f"Unknown {field}: use null for missing groups")
    return value


def held_out_sources_from_gate(path: Path) -> set[str]:
    """Read source declarations only; this is not the confirmatory gate validator."""
    try:
        import yaml
    except ModuleNotFoundError as error:
        raise ValueError(
            "PyYAML is required for gate checks; install requirements-dev.txt"
        ) from error

    class UniqueKeySafeLoader(yaml.SafeLoader):
        def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
            self.flatten_mapping(node)
            keys = set()
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=deep)
                if key in keys:
                    raise ValueError(f"Duplicate YAML key: {key}")
                keys.add(key)
            return super().construct_mapping(node, deep=deep)

    try:
        config = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeySafeLoader)
        declaration = config["data"]["held_out_source"]
        if not isinstance(declaration, dict):
            raise ValueError("held_out_source must be a mapping")
        sources = declaration["source_ids"]
        if not isinstance(sources, list):
            raise ValueError("held_out_source.source_ids must be a list")
        validated = {identifier(source, "held-out source") for source in sources}
        if len(validated) != len(sources):
            raise ValueError("Duplicate held-out source declaration")
        if declaration.get("available") is True and not validated:
            raise ValueError("Available held-out source requires source_ids")
        return validated
    except (KeyError, TypeError, yaml.YAMLError) as error:
        raise ValueError("Invalid held-out source declaration in gate file") from error


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clusters(rows: list[dict[str, Any]]) -> list[list[str]]:
    """Connect all known dependencies transitively, including exact duplicates."""
    parents: dict[str, str] = {}
    seen: dict[tuple[str, str], str] = {}

    def root(item: str) -> str:
        while parents[item] != item:
            parents[item] = parents[parents[item]]
            item = parents[item]
        return item

    for row in rows:
        item = identifier(row.get("item_id"), "item_id")
        if item in parents:
            raise ValueError("Duplicate item_id")
        parents[item] = item
        for field in GROUPS:
            value = row.get(field)
            if value is None:
                continue
            identifier(value, field)
            key = (field, value)
            if key in seen:
                parents[root(item)] = root(seen[key])
            else:
                seen[key] = item
    components: dict[str, list[str]] = {}
    for item in parents:
        components.setdefault(root(item), []).append(item)
    return sorted(sorted(members) for members in components.values())


def validate(
    rows: list[dict[str, Any]],
    *,
    held_out_sources: set[str] | None = None,
    require_declared_sources: bool = True,
) -> list[list[str]]:
    """Check score-free inventory shape and whole-cluster split isolation."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("Inventory is empty")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Inventory must contain objects")
        if set(row) - FIELDS:
            raise ValueError("Inventory contains unapproved columns; no scores or labels allowed")
        for field in ("dataset_id", "dataset_version", "source_id"):
            identifier(row.get(field), field)
        digest = row.get("media_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("Invalid media_sha256")
        if any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("Invalid media_sha256")
        if not isinstance(row.get("split"), str) or row["split"] not in SPLITS:
            raise ValueError("Unknown split")
        if "fixture_path" in row:
            path = row["fixture_path"]
            if not isinstance(path, str) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", path):
                raise ValueError("fixture_path must be a filename without directories")
        if row["source_id"] in (held_out_sources or set()) and row["split"] != "test_locked":
            raise ValueError("Held-out source entered development")
    components = clusters(rows)
    by_id = {row["item_id"]: row for row in rows}
    for component in components:
        if len({by_id[item]["split"] for item in component}) != 1:
            raise ValueError("Dependence cluster crosses splits")
    declared = {identifier(source, "held-out source") for source in (held_out_sources or set())}
    if require_declared_sources and declared - {row["source_id"] for row in rows}:
        raise ValueError("Declared held-out source is absent from complete inventory")
    return components


def blind_packet(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Export supplied IDs only; syntax validation does not establish semantic opacity."""
    validate(rows)
    return [{"item_id": row["item_id"]} for row in rows]


def development_only(
    rows: list[dict[str, Any]],
    *,
    held_out_sources: set[str],
    complete_inventory: list[dict[str, Any]] | None = None,
) -> None:
    """Refuse the whole input instead of silently dropping locked examples."""
    # A development-only subset is expected to exclude held-out sources entirely.
    validate(rows, held_out_sources=held_out_sources, require_declared_sources=False)
    if any(row["split"] == "test_locked" for row in rows):
        raise ValueError("Locked test data is forbidden for development")
    if held_out_sources and complete_inventory is None:
        raise ValueError(
            "Declared held-out sources require a complete inventory for development checks"
        )
    if complete_inventory is not None:
        validate(complete_inventory, held_out_sources=held_out_sources)
        by_id = {row["item_id"]: row for row in complete_inventory}
        if any(by_id.get(row["item_id"]) != row for row in rows):
            raise ValueError("Development rows must match their complete-inventory records exactly")


def write_json(path: Path, value: Any) -> None:
    path.write_bytes((json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def fixtures(destination: Path) -> None:
    """Generate nonrepresentational colors; never generate content positives."""
    # Creation is exclusive: existing evidence or fixtures are never overwritten.
    destination.mkdir(parents=True, exist_ok=False)
    created: list[Path] = []
    try:
        build_fixtures(destination, created)
    except (OSError, ValueError, TypeError) as error:
        # Remove only files this invocation attempted to create, never recursively.
        try:
            for path in created:
                path.unlink(missing_ok=True)
            destination.rmdir()
        except OSError as cleanup_error:
            error.add_note(f"Fixture cleanup incomplete: {cleanup_error}")
        raise


def build_fixtures(destination: Path, created: list[Path]) -> None:
    rows = []
    colors = {"blue": (0, 0, 255), "green": (0, 255, 0), "red": (255, 0, 0)}
    for name, color in colors.items():
        item_id = f"color-{name}"
        path = destination / f"{item_id}.ppm"
        created.append(path)
        path.write_bytes(b"P6\n2 2\n255\n" + bytes(color) * 4)
        rows.append(
            {
                "item_id": item_id,
                "dataset_id": "airlock-harmless-colors",
                "dataset_version": "v1",
                "source_id": "project-authored-colors",
                "media_sha256": sha256(path),
                # All colors share a generator/origin; they stay in one split.
                "origin_group": "airlock-color-generator-v1",
                "near_duplicate_group": None,
                "video_id": None,
                "split": "train",
                "fixture_path": path.name,
            }
        )
    components = validate(rows)
    for name, data in (
        ("inventory.json", rows),
        ("clusters.json", components),
        ("blind_packet.json", blind_packet(rows)),
    ):
        path = destination / name
        created.append(path)
        write_json(path, data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("fixtures")
    generate.add_argument("destination", type=Path)
    check = commands.add_parser("check")
    check.add_argument("inventory", type=Path)
    check.add_argument("--held-out-source", action="append", default=[])
    check.add_argument("--gate-file", type=Path, default=DEFAULT_GATE)
    check.add_argument("--development-only", action="store_true")
    check.add_argument("--complete-inventory", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "fixtures":
            fixtures(args.destination)
        else:
            rows = json.loads(args.inventory.read_text(encoding="utf-8"))
            held_out = held_out_sources_from_gate(args.gate_file)
            if args.held_out_source and set(args.held_out_source) != held_out:
                raise ValueError("--held-out-source must exactly match gate-file source_ids")
            if args.complete_inventory and not args.development_only:
                raise ValueError("--complete-inventory requires --development-only")
            if args.development_only:
                complete = None
                if args.complete_inventory:
                    complete = json.loads(args.complete_inventory.read_text(encoding="utf-8"))
                development_only(rows, held_out_sources=held_out, complete_inventory=complete)
            else:
                validate(rows, held_out_sources=held_out)
            print(
                "Metadata checks passed; dataset approval and gate freeze are separate requirements."
            )
    except (ValueError, OSError, TypeError) as error:
        notes = "".join(f"\n{note}" for note in getattr(error, "__notes__", []))
        parser.exit(1, f"Refused: {error}{notes}\n")


if __name__ == "__main__":
    main()
