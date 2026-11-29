"""Probe the real CLI in one Windows execution context, including a busy port."""

import json
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from airlock.config import ROOT, load_settings
from tests.browser_demo_smoke import probe
from tests.personal_image_smoke import probe as personal_probe


def check(*, detector="mock"):
    settings = load_settings(
        env={"AIRLOCK_AUTHOR_TOKEN": "a" * 32, "AIRLOCK_OPERATOR_TOKEN": "b" * 32}
    )
    with (
        socket.socket() as occupied,
        tempfile.TemporaryDirectory(prefix="airlock-cli-probe-") as temporary,
    ):
        base = Path(temporary).resolve()
        assert base.parent == Path(tempfile.gettempdir()).resolve()
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        requested = occupied.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIRLOCK_")}
        temporary_spelling = str(base)
        if os.name == "nt":
            import ctypes

            buffer = ctypes.create_unicode_buffer(32768)
            assert ctypes.windll.kernel32.GetShortPathNameW(str(base), buffer, len(buffer))
            temporary_spelling = buffer.value
            assert Path(temporary_spelling).resolve() == base
        short_alias_used = Path(temporary_spelling) != base
        env.update(TEMP=temporary_spelling, TMP=temporary_spelling)
        command = [
            sys.executable,
            "-m",
            "airlock",
            "ui-demo",
            "--port",
            str(requested),
            "--no-browser",
            "--diagnose",
        ]
        command.extend(["--detector", "general" if detector == "local" else detector])
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf8",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        lines = queue.Queue()

        def drain():
            for line in process.stdout:
                lines.put(line)
            lines.put(None)

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        ready = None
        try:
            while ready is None:
                line = lines.get(timeout=settings.startup_seconds + settings.shutdown_seconds)
                if line is None:
                    raise AssertionError("CLI exited before readiness")
                if line.startswith("Browser demo ready: "):
                    ready = line.removeprefix("Browser demo ready: ").strip()
            assert ready != f"http://127.0.0.1:{requested}/"
            if detector == "mock":
                probe(ready, settings)
            records = personal_probe(ready, settings, experimental=detector == "local")
            assert occupied.getsockname()[1] == requested
        finally:
            process.terminate()  # Only our child; simulate abrupt termination.
            try:
                process.wait(timeout=settings.shutdown_seconds)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            reader.join(timeout=settings.shutdown_seconds)
            process.stdout.close()
    assert not base.exists()
    return {
        "real_cli": "PASS",
        "detector": detector,
        "image_records": records,
        "isolated_same_execution_context": True,
        "busy_port_fallback": True,
        "windows_short_temp_alias_used": short_alias_used,
        "foreign_listener_preserved": True,
        "http_upload_preview_reveal_approve_reject": True,
        "http_jpg_png_upload_review": True,
        "only_owned_child_terminated": True,
        "owned_temporary_parent_removed": True,
        "shutdown_test": "forced owned-child termination, not native Ctrl+C acceptance",
        "actual_browser_run": False,
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
