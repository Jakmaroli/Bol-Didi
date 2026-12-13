"""Main FastAPI application.

This creates the FastAPI app. During refactoring, pieces are gradually extracted
to their own layers (services, repositories, routers, etc).

The original monolithic server.py is kept for backward compatibility with:
  uvicorn backend.server:app

This module supports the new command:
  uvicorn backend.app.main:app
"""

# For now, import and re-export from the monolithic server.py
# This will be refactored into proper layers during development
import sys
from pathlib import Path

# Import from parent package (backend/)
parent = Path(__file__).parent.parent
sys.path.insert(0, str(parent))

from server import app, init_db, seed_demo

# Initialize on import
init_db()
seed_demo()

__all__ = ["app"]
