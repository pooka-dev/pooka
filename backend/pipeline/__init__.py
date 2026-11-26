"""Agent pipeline libraries that run without the product app.

Code here may import only the standard library, Pydantic and other ``pipeline`` modules. FastAPI,
SQLAlchemy sessions, the app settings and ``app.*`` are wired in by the product's assembly code.
:mod:`pipeline.contracts` holds the shared stage request and result types.
"""
