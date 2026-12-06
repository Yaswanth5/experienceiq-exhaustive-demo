"""Start the API with: python -m backend"""

import uvicorn

from backend.config import get_settings
from backend.main import create_app


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_config=None,  # use our JSON logging
        access_log=False,  # Uvicorn's access log would include query strings
        server_header=False,
    )


if __name__ == "__main__":
    main()
