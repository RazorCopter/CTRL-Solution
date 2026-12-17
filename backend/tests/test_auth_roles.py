"""Gate M1 - login e capability per i 4 ruoli (Discovery §5.2)."""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from conftest import PASSWORD
from core import capabilities as cap
from core import roles
from core.models import RoleCapabilityOverride

pytestmark = pytest.mark.django_db

EXPECTED = {
    roles.SOLUTION_ARCHITECT: {
        cap.PORTFOLIO_READ, cap.CREATE_PROJECTS, cap.EDIT_OWN_PROJECTS, cap.EXECUTE_OWN_SESSIONS,
        cap.MANAGE_DEBTS, cap.RECORD_BOARD, cap.REQUEST_CLOSURE, cap.GENERATE_REPORTS, cap.EXPORT_DATA,
        cap.INTAKE_SUBMIT, cap.LIFECYCLE_ADVANCE, cap.EFFORT_LOG_OWN, cap.EFFORT_VIEW_AGGREGATE,
        cap.DELIVERABLES_MANAGE, cap.RAID_MANAGE,
    },
    roles.LEAD_SOLUTION: {
        cap.PORTFOLIO_READ, cap.CREATE_PROJECTS, cap.EDIT_OWN_PROJECTS, cap.EDIT_ANY_PROJECT,
        cap.EXECUTE_OWN_SESSIONS, cap.MANAGE_DEBTS, cap.RECORD_BOARD, cap.DECIDE_BOARD, cap.REQUEST_CLOSURE,
        cap.APPROVE_CLOSURE, cap.MANAGE_CATALOG, cap.GENERATE_REPORTS, cap.EXPORT_DATA,
        cap.MANAGE_REGISTRY, cap.INTAKE_SUBMIT, cap.INTAKE_TRIAGE, cap.LIFECYCLE_ADVANCE,
        cap.GATES_OVERRIDE, cap.EFFORT_LOG_OWN, cap.EFFORT_VIEW_AGGREGATE, cap.EFFORT_VIEW_TEAM,
        cap.DELIVERABLES_MANAGE, cap.DELIVERABLES_APPROVE, cap.RAID_MANAGE,
    },
    roles.MONITORAGGIO: {
        cap.PORTFOLIO_READ, cap.GENERATE_REPORTS, cap.EXPORT_DATA, cap.EFFORT_VIEW_AGGREGATE,
    },
    roles.ADMIN: set(cap.ALL_CAPABILITIES),
}  # fmt: skip


@pytest.mark.parametrize("role", roles.ALL_ROLES)
def test_login_per_ciascun_ruolo(users, role):
    client = APIClient(enforce_csrf_checks=True)
    # il cookie CSRF si ottiene dalla GET di sessione dopo il login (come fa il frontend)
    client.get("/api/v1/auth/session")  # anonimo: 401
    response = _login(client, f"u_{role}")
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["username"] == f"u_{role}"
    assert body["roles"] == [role]
    assert set(body["capabilities"]) == EXPECTED[role]
    assert body["is_admin"] is (role == roles.ADMIN)
    assert body["can_write"] is (role != roles.MONITORAGGIO)

    session = client.get("/api/v1/auth/session")
    assert session.status_code == 200 and session.json()["roles"] == [role]
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/session").status_code == 401


def _login(client: APIClient, username: str, password: str = PASSWORD):
    client.handler.enforce_csrf_checks = False  # il login è l'unico POST anonimo
    return client.post("/api/v1/auth/login", {"username": username, "password": password}, format="json")


def test_login_credenziali_errate_e_cookie_ag(users):
    client = APIClient()
    response = _login(client, "u_admin", "sbagliata-sbagliata")
    assert response.status_code == 401
    assert response["Content-Type"].startswith("application/problem+json")
    assert response.json()["code"] == "credenziali-non-valide"
    ok = _login(client, "u_admin")
    assert "ag_session" in ok.cookies and ok.cookies["ag_session"]["httponly"]
    assert ok["X-CSRFToken"]


def test_utente_disattivato_non_entra(users):
    users[roles.ADMIN].is_active = False
    users[roles.ADMIN].save()
    assert _login(APIClient(), "u_admin").status_code == 401


def test_anonimo_401_con_codice_session_expired(api):
    response = api.get("/api/v1/projects")
    assert response.status_code == 401 and response.json()["code"] == "session_expired"


@pytest.mark.parametrize("role", roles.ALL_ROLES)
def test_matrice_capability_per_ruolo(users, role):
    for capability in cap.ALL_CAPABILITIES:
        assert cap.has_capability(users[role], capability) is (capability in EXPECTED[role])


def test_capability_riservate_solo_admin(users):
    assert {
        cap.RUN_IMPORTS, cap.MANAGE_USERS, cap.MANAGE_PRIVILEGES, cap.PROJECTS_DELETE, cap.MANAGE_BACKUPS,
        cap.REOPEN_PROJECT,
    } == set(cap.RESERVED_CAPABILITIES)  # fmt: skip
    for role in (roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION, roles.MONITORAGGIO):
        assert not cap.RESERVED_CAPABILITIES & cap.capabilities_for_role(role)
    # un override a DB non può concederle
    RoleCapabilityOverride.objects.create(role=roles.LEAD_SOLUTION, capability=cap.RUN_IMPORTS, enabled=True)
    assert cap.RUN_IMPORTS not in cap.capabilities_for_role(roles.LEAD_SOLUTION)


def test_override_capability_a_db(users):
    RoleCapabilityOverride.objects.create(role=roles.MONITORAGGIO, capability=cap.MANAGE_REGISTRY, enabled=True)
    RoleCapabilityOverride.objects.create(role=roles.LEAD_SOLUTION, capability=cap.MANAGE_CATALOG, enabled=False)
    assert cap.has_capability(users[roles.MONITORAGGIO], cap.MANAGE_REGISTRY)
    assert not cap.has_capability(users[roles.LEAD_SOLUTION], cap.MANAGE_CATALOG)


def test_endpoint_enforcement_server_side(api_as):
    # lettura portafoglio: tutti
    for role in roles.ALL_ROLES:
        assert api_as(role).get("/api/v1/projects").status_code == 200
        assert api_as(role).get("/api/v1/catalog/versions").status_code == 200
    # anagrafiche in scrittura: solo registry.manage (Lead, Admin)
    payload = {"name": "Fornitore Test", "active": True}
    assert api_as(roles.MONITORAGGIO).post("/api/v1/registry/suppliers", payload, format="json").status_code == 403
    assert api_as(roles.SOLUTION_ARCHITECT).post("/api/v1/registry/suppliers", payload, format="json").status_code == 403
    assert api_as(roles.LEAD_SOLUTION).post("/api/v1/registry/suppliers", payload, format="json").status_code == 201
    # import e utenti: solo Admin
    for path in ("/api/v1/imports/batches", "/api/v1/imports/anomalies", "/api/v1/admin/users", "/api/v1/admin/roles/capabilities"):
        for role in (roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION, roles.MONITORAGGIO):
            assert api_as(role).get(path).status_code == 403, (path, role)
        assert api_as(roles.ADMIN).get(path).status_code == 200, path


def test_admin_gestione_utenti_e_ruoli(api_as, users):
    admin = api_as(roles.ADMIN)
    created = admin.post(
        "/api/v1/admin/users",
        {"username": "nuovo.architetto", "password": "una-password-lunga-1", "roles": [roles.SOLUTION_ARCHITECT]},
        format="json",
    )
    assert created.status_code == 201 and created.json()["roles"] == [roles.SOLUTION_ARCHITECT]
    uid = created.json()["id"]
    patched = admin.patch(f"/api/v1/admin/users/{uid}", {"roles": [roles.MONITORAGGIO]}, format="json")
    assert patched.json()["roles"] == [roles.MONITORAGGIO]
    # ultimo admin protetto
    admin_id = users[roles.ADMIN].id
    assert admin.patch(f"/api/v1/admin/users/{admin_id}", {"roles": []}, format="json").status_code == 409
    # matrice ruoli x capability: le riservate non si assegnano
    bad = admin.put(
        "/api/v1/admin/roles/capabilities",
        {"role": roles.LEAD_SOLUTION, "capabilities": [cap.PORTFOLIO_READ, cap.RUN_IMPORTS]},
        format="json",
    )
    assert bad.status_code == 400
    good = admin.put(
        "/api/v1/admin/roles/capabilities",
        {"role": roles.MONITORAGGIO, "capabilities": [cap.PORTFOLIO_READ]},
        format="json",
    )
    assert good.json()["capabilities"] == [cap.PORTFOLIO_READ]


def test_entra_id_resta_stub(settings):
    from core.auth.providers import EntraIdOidcProvider, get_auth_provider

    settings.AUTH_PROVIDER = "entra_id"
    provider = get_auth_provider()
    assert isinstance(provider, EntraIdOidcProvider) and provider.interactive is False
    with pytest.raises(NotImplementedError):
        provider.login(None)
    settings.AUTH_PROVIDER = "inesistente"
    with pytest.raises(RuntimeError):
        get_auth_provider()


def test_seed_demo_users_un_utente_per_ruolo(db, settings):
    from django.core.management import call_command

    settings.DEBUG = True
    call_command("seed_demo_users")
    from django.contrib.auth.models import User

    from core.management.commands.seed_demo_users import DEMO_PASSWORD

    for username, _first, _last, role in (
        ("demo.architect", 0, 0, roles.SOLUTION_ARCHITECT),
        ("demo.lead", 0, 0, roles.LEAD_SOLUTION),
        ("demo.monitoraggio", 0, 0, roles.MONITORAGGIO),
        ("demo.admin", 0, 0, roles.ADMIN),
    ):
        assert roles.roles_of(User.objects.get(username=username)) == {role}
        assert _login(APIClient(), username, DEMO_PASSWORD).status_code == 200
    settings.DEBUG = False
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("seed_demo_users")
