"""Pages and PWA files are served, demo mode is reported, and every language has the same text keys."""
import json
from pathlib import Path

import pytest

I18N = json.loads((Path(__file__).resolve().parents[2] / "frontend" / "i18n.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", ["/", "/app", "/i18n.json", "/manifest.webmanifest", "/sw.js", "/tokens.css",
                                  "/og.png", "/icon-192.png", "/icon-512.png", "/icon-maskable-512.png"])
def test_static_files_served(test_client, path):
    assert test_client.get(path).status_code == 200


def test_health_reports_demo_mode_without_key(test_client):
    assert test_client.get("/api/health").json()["mock"] is True


def test_manifest_content_type(test_client):
    assert test_client.get("/manifest.webmanifest").headers["content-type"].startswith("application/manifest+json")


def _keys(o, p=""):
    return {p} if not isinstance(o, dict) else set().union(*[_keys(v, f"{p}.{k}") for k, v in o.items()])


@pytest.mark.parametrize("lang", [lang["code"] for lang in I18N["langs"]])
def test_i18n_same_keys_as_hindi(lang):
    base, other = _keys(I18N["hi"]), _keys(I18N[lang])
    assert not base - other, f"missing {sorted(base - other)[:5]}"
    assert not other - base, f"extra {sorted(other - base)[:5]}"
