import os
from pathlib import Path

import uvicorn

from .models import obtain

if os.getenv("EAR_DOWNLOAD_MODELS") == "1" and not os.getenv("EAR_ENGINE"):
    obtain(Path(os.environ["EAR_MODELS"]))

tls = {}
if os.getenv("EAR_TLS"):
    folder = Path(os.environ["EAR_TLS"])
    tls = {
        "ssl_keyfile": str(folder / "key.pem"),
        "ssl_certfile": str(folder / "cert.pem"),
    }
uvicorn.run(
    "ear.server:create_app",
    factory=True,
    host=os.getenv("EAR_BIND", "127.0.0.1"),
    port=8090,
    ws_max_size=65536,
    ws_max_queue=32,
    access_log=False,
    **tls,
)
