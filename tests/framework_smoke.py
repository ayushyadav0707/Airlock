"""Real loopback fixture replay, post-publication removal and operator demonstrations."""

import argparse
import asyncio
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import httpx

from airlock.browser_demo import demo_environment, demo_socket, run_server
from airlock.config import ROOT, load_settings
from airlock.replay import fixture_packet
from scripts.phase3_readiness import write_report


async def check():
    with demo_socket(0) as listener:
        port = listener.getsockname()[1]
        with demo_environment(port) as env:
            settings = load_settings(env=env)
            packet = fixture_packet()
            captured = {}

            async def ready(server, url):
                try:
                    async with httpx.AsyncClient(
                        base_url=url, trust_env=False, timeout=settings.http_seconds
                    ) as client:

                        async def call(method, path, actor="operator", key=None, **kwargs):
                            secret = next(s for s, a in settings.credentials if a.id == actor)
                            headers = {"Authorization": "Bearer " + secret}
                            if key:
                                headers["Idempotency-Key"] = key
                            response = await client.request(method, path, headers=headers, **kwargs)
                            response.raise_for_status()
                            return response.json()

                        ids = []
                        for row, scenario, record in zip(
                            sorted(packet["inventory"], key=lambda x: x["item_id"]),
                            ("approve", "hold", "reject"),
                            packet["records"],
                        ):
                            content = settings.approved_fixtures[row["media_sha256"]]
                            uploaded = await call(
                                "POST",
                                "/v1/submissions",
                                "author",
                                row["item_id"],
                                files={"file": ("fixture.ppm", content, "image/x-portable-pixmap")},
                                data={"scenario": scenario},
                            )
                            ids.append(uploaded["id"])
                            end = asyncio.get_running_loop().time() + settings.startup_seconds
                            while asyncio.get_running_loop().time() < end:
                                status = await call(
                                    "GET", "/v1/submissions/" + uploaded["id"], "author"
                                )
                                if status["state"] in ("PUBLISHED", "HELD", "REJECTED"):
                                    break
                                await asyncio.sleep(settings.poll_seconds)
                            else:
                                raise RuntimeError("Fixture processing did not finish")
                            with closing(
                                sqlite3.connect(settings.data_dir / "airlock.sqlite3")
                            ) as source:
                                decision = source.execute(
                                    "SELECT target,simulated_score FROM decision_history WHERE submission_id=? ORDER BY sequence LIMIT 1",
                                    (uploaded["id"],),
                                ).fetchone()
                            record.update(recorded_state=decision[0], simulated_score=decision[1])
                        result = await call(
                            "POST",
                            "/v1/policy/replay",
                            json={"packet": packet, "proposed_policy": packet["original_policy"]},
                        )
                        assert (
                            result["original_reproduction"]["passed"]
                            and not result["changed_decisions"]
                        )
                        changed = await call(
                            "POST",
                            "/v1/policy/replay",
                            json={
                                "packet": packet,
                                "proposed_policy": {
                                    **packet["original_policy"],
                                    "policy_version": "mock-proposal-v2",
                                    "approve_max": 0.6,
                                    "reject_min": 0.95,
                                },
                            },
                        )
                        assert (
                            len(changed["changed_decisions"]) == 2
                            and not changed["routing_changed"]
                        )
                        sid = ids[0]
                        path = "/v1/operator/layer2/" + sid
                        history = await call("GET", path)
                        original_approval = history["published_decision_id"]
                        assert (
                            history["state"] == "PUBLISHED"
                            and history["recorded_demo_view_events"] == 0
                        )
                        for _ in range(2):
                            assert (
                                await client.get("/v1/published/" + sid + "/media")
                            ).status_code == 200
                        assert (await call("GET", path))["recorded_demo_view_events"] == 0
                        binding = {
                            "published_decision_id": original_approval,
                            "revision": history["revision"],
                        }
                        first = await call(
                            "POST", "/v1/operator/views/" + sid, key="view-one", json=binding
                        )
                        assert (
                            await call(
                                "POST", "/v1/operator/views/" + sid, key="view-one", json=binding
                            )
                            == first
                        )
                        await call(
                            "POST", "/v1/operator/views/" + sid, key="view-two", json=binding
                        )
                        retained = await call(
                            "POST",
                            "/v1/operator/rescan/" + sid,
                            key="retain",
                            json={**binding, "scenario": "approve"},
                        )
                        assert retained["state"] == "PUBLISHED"
                        removal_body = {
                            "published_decision_id": original_approval,
                            "revision": retained["revision"],
                            "scenario": "reject",
                        }
                        removed = await call(
                            "POST", "/v1/operator/rescan/" + sid, key="remove", json=removal_body
                        )
                        assert (
                            removed["state"] == "REMOVED"
                            and removed["exposure_before_removal"] == 2
                        )
                        assert (
                            await call(
                                "POST",
                                "/v1/operator/rescan/" + sid,
                                key="remove",
                                json=removal_body,
                            )
                            == removed
                        )
                        assert (
                            await client.get("/v1/published/" + sid + "/media")
                        ).status_code == 404
                        final = await call("GET", path)
                        assert (
                            final["published_decision_id"] == original_approval
                            and len(final["decisions"]) == 2
                        )
                        with closing(
                            sqlite3.connect(settings.data_dir / "airlock.sqlite3")
                        ) as source:
                            before = list(source.iterdump())
                        failures = []
                        for name in ("error", "timeout", "restart", "duplicate"):
                            failure = await call(
                                "POST", "/v1/operator/failure-demo", json={"case": name}
                            )
                            assert (
                                failure["state"] == "HELD" and failure["public_media_status"] == 404
                            )
                            failures.append(failure)
                        with closing(
                            sqlite3.connect(settings.data_dir / "airlock.sqlite3")
                        ) as source:
                            assert list(source.iterdump()) == before
                        sampling = await call(
                            "POST",
                            "/v1/operator/sampling",
                            json=(await call("GET", "/v1/operator/options"))["sampling"],
                        )
                        captured.update(
                            status="PASSED",
                            replay=result,
                            proposed_replay=changed,
                            layer2=final,
                            failures=failures,
                            sampling=sampling,
                            stats=await call("GET", "/v1/stats"),
                            public_media_after_removal=404,
                            view_retries_deduplicated=True,
                            media_get_did_not_count_views=True,
                            failure_demonstrations_left_source_unchanged=True,
                        )
                finally:
                    server.should_exit = True

            await run_server(settings, port, listener, open_browser=False, on_ready=ready)
            captured.update(
                date="2026-11-24",
                scope="Real loopback local framework check; admitted harmless fixtures and mock outputs only",
                policy_version=settings.policy_version,
                model_version=settings.model_version,
                config_sha256=settings.config_sha256,
                dataset_versions=["airlock-harmless-colors:v1"],
                seed=42,
                user_store_used=False,
                user_browser_used=False,
                ml_result_state="Untested",
                ml_wording="No suitable confirmatory evaluation was run.",
                source_sha256={
                    name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                    for name in (
                        "airlock/replay.py",
                        "airlock/layer2.py",
                        "airlock/operator_api.py",
                        "airlock/framework_api.py",
                        "tests/framework_smoke.py",
                    )
                },
            )
    return captured


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Use a new report path")
    result = asyncio.run(check())
    write_report(result, args.report)
    print(json.dumps({"status": result["status"], "report": str(args.report)}))


if __name__ == "__main__":
    main()
