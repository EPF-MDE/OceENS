from typing import Optional, Any, Dict, List
from playwright.async_api import async_playwright
from fastapi import Request, HTTPException
from fastapi.responses import Response
import os

async def generate_pdf_from_url(url: str, output_path: str, cookies: Optional[List[Dict[str, Any]]] = None):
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
            
            # Small extra sleep to be sure Highcharts animations/rendering finished
            import asyncio
            await asyncio.sleep(2) 
            
            await page.pdf(path=output_path, format="A4", print_background=True)
        finally:
            await browser.close()

async def export_survey_to_pdf_service(url: str, survey_id: int, cookies: Optional[List[Dict[str, Any]]] = None) -> Optional[str]:
    """
    Orchestrates the PDF generation and returns the path to the generated file.
    """
    # Use a temporary filename in /tmp/opencode (or similar writable dir)
    output_path = f"/tmp/survey_{survey_id}.pdf"
    
    try:
        await generate_pdf_from_url(url, output_path, cookies=cookies)
        return output_path
    except Exception as e:
        print(f"Error generating PDF for survey {survey_id}: {e}")
        return None
