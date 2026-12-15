import asyncio
from typing import Any

from playwright.async_api import async_playwright
from tempfile import NamedTemporaryFile
from oceens.core.dependencies import logger



async def generate_pdf_from_url(url: str, output_path: str, cookies: list[dict[str, Any]] | None = None):
    """
    Uses Playwright to navigate to a URL and save it as a PDF.
    This ensures that JavaScript-rendered content (like Highcharts) is fully loaded.
    """
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox", "--disable-setuid-sandbox"])
        context = await browser.new_context()
        if cookies:
            await context.add_cookies(cookies)
        page = await context.new_page()

        try:
            # Navigate to the URL and wait for 'networkidle' to ensure charts are fully loaded
            await page.goto(url, wait_until="networkidle")

            # Wait for Highcharts to finish rendering (with a fallback timeout of 10s)
            try:
                await page.evaluate("() => window.__chartsReady", timeout=10_000)
            except Exception:
                pass  # Fallback: if promise doesn't exist, continue

            await asyncio.sleep(1)

            await page.pdf(path=output_path, format="A4", print_background=True)
        finally:
            await browser.close()

async def export_survey_to_pdf_service(url: str, survey_id: int, cookies: list[dict[str, Any]] | None = None) -> str | None:
    """
    Orchestrates the PDF generation and returns the path to the generated file.
    """
    # Use a temporary filename in /tmp/opencode (or similar writable dir)
    with NamedTemporaryFile(
        prefix=f"survey_{survey_id}_",
        suffix=".pdf",
        delete=False
    ) as tmp:
        output_path = tmp.name
    logger.debug(f"Le pdf est généré temporaire vers {output_path}")

    
    try:
        await generate_pdf_from_url(url, output_path, cookies=cookies)
        return output_path
    except Exception as e:
        print(f"Error generating PDF for survey {survey_id}: {e}")
        return None
