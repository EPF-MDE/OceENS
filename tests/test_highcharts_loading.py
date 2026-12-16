from playwright.sync_api import sync_playwright
import threading
import oceens
import uvicorn
import pytest
import time
import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse

HTML_CONTENT = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <script src="/static/vendor/highcharts/highcharts.js"></script>
</head>
<body id="test-body">
    <div id="container"></div>
    <script>
        window.__highcharts_loaded = typeof Highcharts !== 'undefined';
    </script>
</body>
</html>
"""

START_LIMIT_SECONDS = 30
POLL_SECONDS = 0.05

app = FastAPI()
static_path = os.path.join(os.path.dirname(oceens.__file__), "static")

if os.path.exists(static_path):
    app.mount("/static", StaticFiles(directory=static_path), name="static")
else:
    print(f"Warning: static directory not found at {static_path}")

@app.get("/test-highcharts", response_class=HTMLResponse)
async def get_highcharts_page():
    return HTML_CONTENT

@pytest.fixture(scope="module")
def server():
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8001, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + START_LIMIT_SECONDS
    while not server.started:
        assert thread.is_alive(), "The test server stopped before it answered"
        assert time.monotonic() < deadline, f"No test server after {START_LIMIT_SECONDS} s"
        thread.join(POLL_SECONDS)
    yield
    server.should_exit = True
    thread.join(START_LIMIT_SECONDS)

def test_highcharts_is_loaded_locally(server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        page.goto("http://127.0.0.1:8001/test-highcharts")

        is_loaded = page.evaluate("window.__highcharts_loaded")
        
        browser.close()
        
        assert is_loaded is True, "Highcharts failed to load from local static path"
