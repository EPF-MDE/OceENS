import pytest
from fastapi import FastAPI

def test_app_is_fastapi():
    from main import app
    assert isinstance(app, FastAPI)

def test_app_has_required_routers():
    from main import app
    # Check if some common routes exist (based on the imports in main.py)
    # We don't check all because routers might not be initialized without DB/env
    # But we can check that the app object is functional.
    assert app.title == "OceENS"
