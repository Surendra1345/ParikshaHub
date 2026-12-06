import asyncio
import threading
import time

import uvicorn

from app.services.gateway.status import service_status
from app.shared.app import create_app


def test_a_dead_service_does_not_hide_a_healthy_one():
    server = uvicorn.Server(uvicorn.Config(create_app("up"), port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline, "test server did not start"
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        status = asyncio.run(service_status({"up": f"http://127.0.0.1:{port}", "down": "http://127.0.0.1:1"}))
        assert status == {"up": "ready", "down": "unavailable"}
    finally:
        server.should_exit = True
        thread.join(timeout=10)
