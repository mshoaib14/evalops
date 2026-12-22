"""API entry point: ``uvicorn apps.api.main:app``."""

from evalops.api.app import create_app

app = create_app()
