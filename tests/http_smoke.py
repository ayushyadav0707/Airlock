"""Live HTTP regression: slow chunked uploads and valid chunked fixture upload."""

import json
import os
import secrets
import socket
import time
from pathlib import Path

import httpx
import yaml

from airlock.__main__ import demo_storage, services, wait_for_api
from airlock.config import ROOT, load_settings


def check_http_bounds():
    env = {
        **os.environ,
        "AIRLOCK_AUTHOR_TOKEN": secrets.token_urlsafe(32),
        "AIRLOCK_OPERATOR_TOKEN": secrets.token_urlsafe(32),
    }
    env.pop("AIRLOCK_SECOND_AUTHOR_TOKEN", None)
    initial = load_settings(env=env)
    with demo_storage(
        prefix="airlock-http-check-",
        cleanup_seconds=initial.shutdown_seconds,
        poll_seconds=initial.poll_seconds,
    ) as directory:
        config = yaml.safe_load((ROOT / "configs/framework.yaml").read_bytes())
        config["timeouts"]["http_seconds"] = 0.25  # Fault injection, not measured target.
        path = Path(directory) / "config.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf8", newline="\n")
        env.update(AIRLOCK_CONFIG=str(path), AIRLOCK_DATA_DIR=str(Path(directory) / "data"))
        settings = load_settings(env=env)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with services(port, env) as processes:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False
            ) as client:
                wait_for_api(client, processes, settings)
                with socket.create_connection(("127.0.0.1", port), timeout=3) as slow:
                    slow.sendall(
                        (
                            "POST /v1/submissions HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer "
                            + env["AIRLOCK_AUTHOR_TOKEN"]
                            + "\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n1\r\nx\r\n"
                        ).encode()
                    )
                    time.sleep(0.4)
                    response = slow.recv(8192)
                    if b" 408 " not in response.split(b"\r\n", 1)[0]:
                        raise RuntimeError("Slow chunked body did not receive 408")
                media = next(iter(settings.approved_fixtures.values()))
                boundary = "safe-fixture-boundary"
                body = (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fixture.ppm"\r\nContent-Type: image/x-portable-pixmap\r\n\r\n'.encode()
                    + media
                    + f"\r\n--{boundary}--\r\n".encode()
                )
                result = client.post(
                    "/v1/submissions",
                    headers={
                        "Authorization": "Bearer " + env["AIRLOCK_AUTHOR_TOKEN"],
                        "Idempotency-Key": "chunked",
                        "Content-Type": "multipart/form-data; boundary=" + boundary,
                    },
                    content=iter([body[:30], body[30:]]),
                )
                if result.status_code != 202:
                    raise RuntimeError("Valid chunked fixture upload failed")
    return {
        "label": "workflow verification, not ML evidence",
        "slow_chunked_status": 408,
        "valid_chunked_status": 202,
        "config_sha256": settings.config_sha256,
    }


if __name__ == "__main__":
    print(json.dumps(check_http_bounds(), indent=2))
