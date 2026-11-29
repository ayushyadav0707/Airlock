"""Seal the completed matched-image development export and prepare its private viewer."""

import argparse
import hashlib
import json
import random
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from airlock.config import ROOT

PACKET_NAME = "MatchedPhotoFirstPass-2026-11-27-v3"
MANIFEST = ROOT / "results/breastfeeding_matched_first_pass_clear_contact_2026-11-27.json"
PACKET_DIR = ROOT / "storage/matched-infant-care-review"
FIRST_EXPORT = PACKET_DIR / "airlock-matched-first-pass-v3.json"
SEAL = PACKET_DIR / "second-pass-setup.json"
VIEWER = PACKET_DIR / "second-pass.html"
REVIEW_GAP = timedelta(days=14)
LABELS = {"breastfeeding", "no_feeding", "unclear", "skip"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def as_json(data: object) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def replace_once(page: str, old: str, new: str) -> str:
    if page.count(old) != 1:
        raise ValueError("The original viewer differs from the expected template")
    return page.replace(old, new, 1)


def second_pass_page(template: str, packet: dict, opens_at: str) -> str:
    page, replacements = re.subn(
        r"^const packet = .+;$",
        lambda _: "function startReview() {\nconst packet = " + as_json(packet) + ";",
        template,
        flags=re.MULTILINE,
    )
    if replacements != 1:
        raise ValueError("Unable to replace the first-pass inventory")
    for old, new in (
        ("<title>Airlock image review</title>", "<title>Airlock infant-care second pass</title>"),
        (
            "<main>",
            """<main id="waiting">
<h1>Airlock infant-care second pass</h1>
<section class="card">
<p>The second pass opens 14 days after the first-pass export was sealed.</p>
<p><strong id="opens"></strong></p>
<p>Keep this page bookmarked and reopen it at that time.</p>
</section>
</main>
<main id="review" hidden>""",
        ),
        (
            "First pass · Review one still at a time and label what you can see.",
            "Second pass · Reveal one image at a time and label what you can see.",
        ),
        ("'airlock-review-' + packet.inventory", "'airlock-review-pass-2-' + packet.inventory"),
        ("'images/' + files[index] + '.png'", "packet.files[files[index]]"),
        ("pass:1,submitted_at:", "pass:2,submitted_at:"),
        ("airlock-matched-first-pass-v3.json", "airlock-matched-second-pass-v3.json"),
        (
            "showCase();\n</script>",
            """showCase();
}
const reviewUnlock = new Date("""
            + as_json(opens_at)
            + """);
document.getElementById('opens').textContent = new Intl.DateTimeFormat('en-IN', {
  dateStyle: 'long', timeStyle: 'short', timeZone: 'Asia/Kolkata'
}).format(reviewUnlock) + ' IST';
function checkAvailability() {
  const remaining = reviewUnlock.getTime() - Date.now();
  if (remaining > 0) {
    setTimeout(checkAvailability, Math.min(remaining, 30000));
    return;
  }
  document.getElementById('waiting').hidden = true;
  document.getElementById('review').hidden = false;
  startReview();
}
checkAvailability();
</script>""",
        ),
    ):
        page = replace_once(page, old, new)
    return page


def prepare(source: Path) -> dict:
    manifest_raw = MANIFEST.read_bytes()
    manifest = json.loads(manifest_raw)
    rows = manifest["rows"]
    membership = [{"id": row["id"], "sha256": row["sha256"]} for row in rows]
    ids = [row["id"] for row in membership]
    if (
        len(ids) != 24
        or len(set(ids)) != 24
        or len({row["sha256"] for row in membership}) != 24
        or any(not re.fullmatch(r"R-[0-9A-F]{8}", item) for item in ids)
        or digest(as_json(membership).encode()) != manifest["inventory_sha256"]
    ):
        raise ValueError("The matched first-pass inventory differs from the fixed 24-item packet")

    export_raw = FIRST_EXPORT.read_bytes()
    export = json.loads(export_raw)
    if (
        export["pass"] != 1
        or export["inventory"] != manifest["inventory_sha256"]
        or [row["id"] for row in export["responses"]] != ids
        or any(
            row.get("label") not in LABELS or not isinstance(row.get("note"), str)
            for row in export["responses"]
        )
    ):
        raise ValueError("The first-pass export must contain one valid response per packet item")

    template = (source / "first-pass.html").read_bytes()
    if digest(template) != manifest["viewer_sha256"]:
        raise ValueError("The first-pass viewer differs from its recorded bytes")
    file_urls = {}
    for row in rows:
        image = (source / "images" / (row["id"] + ".png")).resolve(strict=True)
        if digest(image.read_bytes()) != row["sha256"]:
            raise ValueError("A matched image differs from its recorded bytes")
        file_urls[row["id"]] = image.as_uri()

    inputs = {
        "manifest_sha256": digest(manifest_raw),
        "first_export_sha256": digest(export_raw),
        "first_export_submitted_at_utc": export["submitted_at"],
    }
    saved = json.loads(SEAL.read_bytes()) if SEAL.exists() else None
    if saved is not None and any(saved.get(key) != value for key, value in inputs.items()):
        raise ValueError("The sealed first-pass inputs changed")
    seed = saved["shuffle_seed"] if saved is not None else secrets.randbits(64)
    order = list(membership)
    random.Random(seed).shuffle(order)
    # New display IDs make it harder to recall the first-pass item from its code.
    aliases = [
        {
            "id": "S-" + digest(f"{seed}:{row['id']}".encode())[:12].upper(),
            "first_pass_id": row["id"],
            "sha256": row["sha256"],
        }
        for row in order
    ]
    inventory = digest(as_json(aliases).encode())
    packet = {
        "inventory": inventory,
        "ids": [row["id"] for row in aliases],
        "files": {row["id"]: file_urls[row["first_pass_id"]] for row in aliases},
    }
    if saved is None and VIEWER.exists():
        raise ValueError("A second-pass viewer already exists without its setup record")
    sealed_at = (
        datetime.fromisoformat(saved["sealed_at_utc"])
        if saved is not None
        else datetime.now(timezone.utc)
    )
    submitted_at = datetime.fromisoformat(export["submitted_at"])
    if submitted_at.tzinfo is None or submitted_at > sealed_at:
        raise ValueError("The first-pass submission time is missing a timezone or is in the future")
    opens_at = (sealed_at + REVIEW_GAP).isoformat()
    page = second_pass_page(template.decode(), packet, opens_at).encode()
    record = {
        "scope": "Private, score-blind development labeling",
        "packet_version": "matched-second-pass-v3",
        **inputs,
        "sealed_at_utc": sealed_at.isoformat(),
        "opens_at_utc": opens_at,
        "review_timezone": "Asia/Kolkata",
        "shuffle_seed": seed,
        "inventory_sha256": inventory,
        "rows": aliases,
        "viewer_sha256": digest(page),
    }
    if saved is None:
        with SEAL.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(record, stream, indent=2)
            stream.write("\n")
    elif saved != record:
        raise ValueError("The second-pass setup differs from the saved record")
    if not VIEWER.exists():
        with VIEWER.open("xb") as stream:
            stream.write(page)
    elif VIEWER.read_bytes() != page:
        raise ValueError("The prepared second-pass page differs from its recorded bytes")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path.home() / "AppData" / "Local" / "Airlock" / PACKET_NAME,
        help="Folder of the verified original packet",
    )
    args = parser.parse_args()
    record = prepare(args.source.resolve(strict=True))
    print(f"Second-pass viewer: {VIEWER}")
    print(f"Review opens at {record['opens_at_utc']} UTC.")


if __name__ == "__main__":
    main()
