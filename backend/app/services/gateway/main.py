from app.services.gateway.status import service_status
from app.shared.app import create_app

NAMES = ["registration", "allocation", "exam", "results", "notify"]
SERVICES = {name: f"http://{name}:3000" for name in NAMES}

app = create_app("gateway")


@app.get("/status")
async def status():
    return await service_status(SERVICES)
