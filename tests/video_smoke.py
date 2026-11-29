"""Real loopback video upload, held inspection and reviewer publication checks."""

import json

from tests.review_smoke import check_review

if __name__ == "__main__":
    print(json.dumps(check_review(video=True), indent=2))
