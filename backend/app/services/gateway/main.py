from app.services.gateway.auth import router as auth_router
from app.services.gateway.controls import router as controls_router
from app.services.gateway.proxy import build_proxy
from app.services.gateway.status import service_status
from app.shared.app import create_app

NAMES = ["registration", "allocation", "exam", "results", "notify"]
SERVICES = {name: f"http://{name}:3000" for name in NAMES}

app = create_app("gateway")
app.include_router(auth_router)
app.include_router(controls_router)
app.include_router(build_proxy("registration", SERVICES["registration"]))
app.include_router(build_proxy("allocation", SERVICES["allocation"]))
app.include_router(build_proxy("exam", SERVICES["exam"]))
app.include_router(build_proxy("results", SERVICES["results"]))
app.include_router(build_proxy("notify", SERVICES["notify"]))


@app.get("/status")
async def status():
    return await service_status(SERVICES)
