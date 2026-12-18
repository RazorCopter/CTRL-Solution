"""M10 · Impostazioni personali Redmine (cifratura a riposo, isolamento per utente, API)."""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from core import roles
from core.models import UserRedmineSettings
from core.secrets import decrypt_secret, encrypt_secret

pytestmark = pytest.mark.django_db


def test_secret_roundtrip_and_tamper():
    raw = "abc1234567890-redmine-secret-key"
    token = encrypt_secret(raw)
    assert token.startswith("v1:") and raw not in token
    assert decrypt_secret(token) == raw
    with pytest.raises(ValueError):
        decrypt_secret(token[:-4] + "AAAA")


def test_redmine_settings_per_user_and_never_exposes_key(users):
    arch = users[roles.SOLUTION_ARCHITECT]
    lead = users[roles.LEAD_SOLUTION]

    c_arch = APIClient()
    c_arch.force_authenticate(arch)
    c_lead = APIClient()
    c_lead.force_authenticate(lead)

    # Default GET
    r = c_arch.get("/api/v1/auth/redmine-settings")
    assert r.status_code == 200
    assert r.data["base_url"] == "https://redmine.gbm.lan"
    assert r.data["sa_project"] == "richieste-sa"
    assert r.data["sa_tracker_id"] == "259"
    assert r.data["debt_project"] == "gestione-debito-tecnico"
    assert r.data["has_api_key"] is False
    assert "api_key" not in r.data

    # PUT salva chiave cifrata e non la espone in chiaro
    r = c_arch.put(
        "/api/v1/auth/redmine-settings",
        {
            "base_url": "https://redmine.gbm.lan/",
            "api_key": "0123456789abcdef9876",
            "sa_tracker_id": "259",
            "connection_mode": "BRIDGE",
        },
        format="json",
    )
    assert r.status_code == 200
    assert r.data["base_url"] == "https://redmine.gbm.lan"
    assert r.data["has_api_key"] is True
    assert r.data["api_key_last4"] == "9876"
    assert "api_key" not in r.data
    assert "0123456789abcdef9876" not in str(r.data)

    obj = UserRedmineSettings.objects.get(user=arch)
    assert obj.api_key_encrypted.startswith("v1:")
    assert decrypt_secret(obj.api_key_encrypted) == "0123456789abcdef9876"

    # Isolamento: il Lead ha le proprie impostazioni indipendenti
    r_lead = c_lead.get("/api/v1/auth/redmine-settings")
    assert r_lead.status_code == 200
    assert r_lead.data["has_api_key"] is False

    # Rimozione esplicita API key
    r_clear = c_arch.put("/api/v1/auth/redmine-settings", {"clear_api_key": True}, format="json")
    assert r_clear.status_code == 200
    assert r_clear.data["has_api_key"] is False
    assert r_clear.data["api_key_last4"] == ""
