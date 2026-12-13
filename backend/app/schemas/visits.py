"""Request bodies for the visit endpoints (see auth.py for why fields are Any)."""
from typing import Any

from pydantic import BaseModel


class RecordIn(BaseModel):
    record: Any = None        # the 8-field visit record as shown on screen
