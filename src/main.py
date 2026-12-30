"""Worker entry point: hands each request to the FastAPI app."""

from workers import asgi

from friendfinder.api import app

Default = asgi.entrypoint(app)
