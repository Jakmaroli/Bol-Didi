"""Request bodies for the auth endpoints.

Fields are typed Any with the same defaults the handlers used with payload.get(): the handlers
coerce and check every value themselves (a PIN sent as a number is accepted today), so typing a
field as str would turn requests that work now into 422s.
"""
from typing import Any

from pydantic import BaseModel


class SignupIn(BaseModel):
    name: Any = ""
    centre: Any = ""
    phone: Any = ""
    pin: Any = ""
    role: Any = None          # "worker" | "supervisor"
    lang: Any = None          # a language code; anything else falls back to the default
    invite_code: Any = ""     # required for role "supervisor"


class LoginIn(BaseModel):
    phone: Any = ""
    pin: Any = ""


class DemoLoginIn(BaseModel):
    who: Any = None           # a key of DEMO_USERS, e.g. "worker-hi"


class MeUpdateIn(BaseModel):
    lang: Any = None
