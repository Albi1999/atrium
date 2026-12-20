"""Entry point: ``python -m atrium`` or the ``atrium`` console script."""

from __future__ import annotations

import logging

import uvicorn

from atrium.api.app import create_app
from atrium.config import get_settings


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = get_settings()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
