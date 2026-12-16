import logging
from pathlib import Path

from fastapi.templating import Jinja2Templates

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"

templates = Jinja2Templates(directory=TEMPLATES_DIR)
templates.env.policies["json.dumps_kwargs"] = {"sort_keys": False}

logger = logging.getLogger("uvicorn")
logger.level=logging.DEBUG
