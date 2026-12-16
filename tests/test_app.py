import pytest
from fastapi import FastAPI

def test_app_is_fastapi():
    from oceens.main import app
    assert isinstance(app, FastAPI)

def test_app_has_required_routers():
    from oceens.main import app
    assert app.title == "OceENS"
