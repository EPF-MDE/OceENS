from playwright.sync_api import sync_playwright
import threading
import uvicorn
import pytest
import time
import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse

# The HTML we want to test, pointing to our local HighCharts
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

app = FastAPI()
# Use absolute path for static directory to ensure it works from any test location
base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
static_path = os.path.join(base_dir, "static")

if os.path.exists(static_path):
    app.mount("/static", StaticFiles(directory=static_path), name="static")
else:
    print(f"Warning: static directory not found at {static_path}")

@app.get("/test-highcharts", response_class=HTMLResponse)
async def get_highcharts_page():
    return HTML_CONTENT

def run_server():
    uvicorn.run(app, host="127.0.0.1", port=8001, log_level="error")

@pytest.fixture(scope="module")
def server():
    thread = threading.Thread(target=run_server, daemon=True)
    thread.start()
    time.sleep(2)  # Wait for server to start
    return thread

def test_highcharts_is_loaded_locally(server):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        # Navigate to our test endpoint
        page.goto("http://127.0.0.1:8001/test-highcharts")
        
        # Check if the Highcharts variable is set in the window object
        is_loaded = page.evaluate("window.__highcharts_loaded")
        
        browser.close()
        
        assert is_loaded is True, "Highcharts failed to load from local static path"
