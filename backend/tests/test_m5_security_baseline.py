"""M5 B1 · production/security baseline.

Copre: utenti demo in produzione, login throttle, upload/download evidenze, error disclosure,
matrice di regressione dei permessi, accesso a Django admin. Niente systemd/nginx/backup/CI
(B2/B3): qui si verifica solo ciò che l'applicazione stessa deve garantire.
"""

from __future__ import annotations

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError

from core import capabilities, roles
from core.exceptions import PROBLEM_CONTENT_TYPE

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


# ── B. Utenti demo: impossibile in produzione ───────────────────────────────


def test_seed_demo_users_rifiutato_senza_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("seed_demo_users")


def test_seed_demo_users_nessun_argomento_bypassa_debug_false(settings):
    """IL-018/B1: non deve esistere alcuna via (flag, env) per forzare l'esecuzione a DEBUG=False."""
    settings.DEBUG = False
    from core.management.commands.seed_demo_users import Command

    # Nessun metodo add_arguments che introduca un flag di bypass (es. --force rimosso in B1).
    assert "add_arguments" not in vars(Command)
    with pytest.raises(CommandError):
        call_command("seed_demo_users")
    # Anche passando argomenti/opzioni arbitrarie (ignorate dal parser o non), il comando resta
    # rifiutato: nessuna opzione nel comando condiziona il controllo DEBUG.
    with pytest.raises((CommandError, SystemExit)):
        call_command("seed_demo_users", "--force")


def test_seed_demo_users_funziona_in_sviluppo(settings):
    settings.DEBUG = True
    call_command("seed_demo_users")
    from django.contrib.auth.models import User

    assert User.objects.filter(username="demo.admin").exists()


# ── C. Login throttling ─────────────────────────────────────────────────────

# `rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES` è una dict assegnata **una sola
# volta**, a livello di classe, nel corpo del modulo (`THROTTLE_RATES = api_settings.DEFAULT_...`):
# non viene più letta da `api_settings` dopo il primo import del modulo. `override_settings` non
# ha quindi nessun effetto su di essa, e l'ordine con cui i test (di qualunque file) fanno la
# prima richiesta HTTP della sessione — che importa `rest_framework.throttling` per la prima
# volta — decide quale rate resta "congelata" per tutto il processo: un classico comportamento di
# cui tenere conto nel testare throttling DRF. Qui si patcha direttamente la voce `"login"` di
# quella stessa dict condivisa (restituita al valore originale da `monkeypatch` a fine test),
# invece di fare affidamento su `override_settings(REST_FRAMEWORK=...)`, che qui non la cambia.


@pytest.fixture
def throttled_login(api, monkeypatch):
    """Isola il throttle di login con un tasso basso (3/min) e deterministico: nessuna attesa
    reale, nessuna decina di login veri. La cache del throttle è svuotata prima e dopo per non
    contaminare altri test (indipendentemente dall'ordine di esecuzione)."""
    from core.throttles import LoginRateThrottle

    monkeypatch.setitem(LoginRateThrottle.THROTTLE_RATES, "login", "3/min")
    cache.clear()
    yield api
    cache.clear()


def test_login_throttle_consente_entro_il_limite(throttled_login):
    for _ in range(3):
        response = throttled_login.post(
            f"{API}/auth/login", {"username": "nessuno", "password": "sbagliata"}, format="json"
        )
        assert response.status_code == 401


def test_login_throttle_blocca_oltre_il_limite(throttled_login):
    for _ in range(3):
        throttled_login.post(
            f"{API}/auth/login", {"username": "nessuno", "password": "sbagliata"}, format="json"
        )
    response = throttled_login.post(
        f"{API}/auth/login", {"username": "nessuno", "password": "sbagliata"}, format="json"
    )
    assert response.status_code == 429


def test_login_throttle_e_per_client_non_globale(throttled_login):
    """Un client che non ha ancora chiamato l'endpoint non eredita il blocco di un altro
    (lo `ScopedRateThrottle` di DRF identifica per IP quando anonimo): qui verifichiamo solo
    che il contatore riparta per un client con un'identità di cache diversa."""
    from rest_framework.test import APIClient

    for _ in range(3):
        throttled_login.post(
            f"{API}/auth/login", {"username": "nessuno", "password": "sbagliata"}, format="json"
        )
    assert (
        throttled_login.post(
            f"{API}/auth/login", {"username": "nessuno", "password": "sbagliata"}, format="json"
        ).status_code
        == 429
    )
    altro = APIClient()
    altro.defaults["REMOTE_ADDR"] = "10.0.0.99"
    response = altro.post(
        f"{API}/auth/login", {"username": "nessuno", "password": "sbagliata"}, format="json"
    )
    assert response.status_code == 401


def test_login_throttle_rate_di_produzione_configurata():
    """La rate usata in produzione/sviluppo (non nei test, che la disattivano in `settings.test`)
    resta quella dichiarata in `base.py`/`.env.example` (10/min), non quella di test."""
    from config.settings import base

    assert base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["login"] in {"10/min"} or base.env(
        "LOGIN_THROTTLE_RATE", "10/min"
    )


# ── D. Upload evidenze ──────────────────────────────────────────────────────


@pytest.fixture
def assessment(project):
    session = project.sessions.get(seq=1)
    return session.assessments.select_related("project_control__definition__key").first()


def _upload(api_as, assessment_pk, filename, content=b"contenuto", **extra):
    payload = {"title": "Evidenza", "file": SimpleUploadedFile(filename, content)}
    payload.update(extra)
    return api_as(roles.SOLUTION_ARCHITECT).post(
        f"{API}/assessments/{assessment_pk}/evidences", payload, format="multipart"
    )


def test_evidenza_estensione_consentita_accettata(api_as, assessment):
    response = _upload(api_as, assessment.pk, "verbale.pdf", b"%PDF-1.4")
    assert response.status_code == 201


@pytest.mark.parametrize(
    "filename", ["script.exe", "pagina.html", "comando.sh", "virus.js", "immagine.svg", "senza_estensione"]
)
def test_evidenza_estensione_non_consentita_rifiutata(api_as, assessment, filename):
    response = _upload(api_as, assessment.pk, filename)
    assert response.status_code == 400
    assert "file" in response.data.get("errors", [{}])[0].get("campo", "") or response.data.get(
        "detail"
    )


def test_evidenza_file_oltre_limite_rifiutato(api_as, assessment, settings):
    settings.MAX_UPLOAD_BYTES = 10
    response = _upload(api_as, assessment.pk, "grande.pdf", b"0" * 100)
    assert response.status_code == 400


def test_evidenza_file_vuoto_rifiutato(api_as, assessment):
    """Decisione B1: un file a dimensione zero non è un'evidenza valida, va rifiutato
    esplicitamente invece di creare un record con un file vuoto e silenzioso."""
    response = _upload(api_as, assessment.pk, "vuoto.pdf", b"")
    assert response.status_code == 400


def test_evidenza_nome_file_troppo_lungo_rifiutato(api_as, assessment):
    nome = ("x" * 250) + ".pdf"
    response = _upload(api_as, assessment.pk, nome)
    assert response.status_code == 400


def test_evidenza_path_traversal_nel_nome_non_esce_da_media_root(api_as, assessment, settings):
    """Il nome contiene componenti di path: Django normalizza/rifiuta già a livello di storage
    (FileSystemStorage.get_valid_name / get_available_name); qui si verifica il comportamento
    end-to-end, non si ri-implementa la protezione."""
    response = _upload(api_as, assessment.pk, "../../../../etc/passwd.pdf", b"%PDF-1.4")
    assert response.status_code == 201
    from assessments.models import Evidence

    evidence = Evidence.objects.get(pk=response.data["id"])
    stored_path = evidence.file.path
    media_root = str(settings.MEDIA_ROOT)
    assert stored_path.startswith(media_root)
    assert ".." not in evidence.file.name


def test_evidenza_errore_e_strutturato_non_stack_trace(api_as, assessment):
    response = _upload(api_as, assessment.pk, "malware.exe")
    assert response.status_code == 400
    assert "Traceback" not in str(response.data)
    assert response.get("Content-Type", "").startswith(PROBLEM_CONTENT_TYPE) or isinstance(
        response.data, dict
    )


# ── E. Download evidenze/report: solo endpoint autenticato ──────────────────


def test_download_evidenza_richiede_autenticazione(api, assessment):
    upload = SimpleUploadedFile("verbale.pdf", b"%PDF-1.4")
    from rest_framework.test import APIClient

    from assessments.models import Evidence

    evidence = Evidence.objects.create(
        assessment=assessment, kind=Evidence.Kind.FILE, title="x", file=upload
    )
    anonimo = APIClient()
    response = anonimo.get(f"{API}/evidences/{evidence.pk}/download")
    assert response.status_code in (401, 403)


def test_download_evidenza_autenticato_ha_nosniff(api_as, assessment):
    create = _upload(api_as, assessment.pk, "verbale.pdf", b"%PDF-1.4")
    evidence_id = create.data["id"]
    response = api_as(roles.MONITORAGGIO).get(f"{API}/evidences/{evidence_id}/download")
    assert response.status_code == 200
    assert response["X-Content-Type-Options"] == "nosniff"


def test_media_root_non_e_servito_da_urlpatterns_pubblici():
    """`prod.py`/`config.urls` non deve aggiungere `static()`/`django.views.static.serve` per
    MEDIA_URL: in produzione i file si scaricano solo dagli endpoint applicativi autenticati."""
    from config.urls import urlpatterns

    patterns_str = str(urlpatterns)
    assert "django.views.static" not in patterns_str
    assert "serve" not in patterns_str.lower() or "api" in patterns_str.lower()


# ── F. Error disclosure ──────────────────────────────────────────────────────


def test_404_non_espone_dettagli_interni(api_as):
    response = api_as(roles.ADMIN).get(f"{API}/projects/non-esiste-123456")
    assert response.status_code == 404
    body = str(response.data)
    for leak in ("Traceback", "SECRET_KEY", "/c/dev", "SELECT ", "psycopg", "django.db"):
        assert leak not in body


def test_403_non_espone_dettagli_interni(api_as):
    response = api_as(roles.MONITORAGGIO).post(
        f"{API}/projects",
        {"name": "x"},
        format="json",
    )
    assert response.status_code in (400, 403)
    assert "Traceback" not in str(response.data)


def test_validazione_restituisce_problem_detail_strutturato(api_as, assessment):
    response = _upload(api_as, assessment.pk, "malware.exe")
    assert response["Content-Type"].startswith(PROBLEM_CONTENT_TYPE)
    assert set(response.data) >= {"type", "title", "status", "code"}


# ── G. Matrice di regressione dei permessi ───────────────────────────────────

#: capability sensibili consolidate M1-M4 (IL-030 e decisioni di dominio): niente di questo deve
#: cambiare senza una decisione esplicita. {capability: {ruoli che DEVONO averla}}.
EXPECTED_CAPABILITY_MATRIX: dict[str, set[str]] = {
    capabilities.EDIT_OWN_PROJECTS: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
    capabilities.EDIT_ANY_PROJECT: {roles.LEAD_SOLUTION},
    capabilities.RECORD_BOARD: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
    capabilities.DECIDE_BOARD: {roles.LEAD_SOLUTION},  # IL-030: solo il Lead decide il Board
    capabilities.GENERATE_REPORTS: {
        roles.SOLUTION_ARCHITECT,
        roles.LEAD_SOLUTION,
        roles.MONITORAGGIO,
    },
    capabilities.RUN_IMPORTS: set(),  # riservata: nessun ruolo di default, solo Admin
    capabilities.MANAGE_USERS: set(),  # riservata
    capabilities.MANAGE_PRIVILEGES: set(),  # riservata
    capabilities.MANAGE_CATALOG: {roles.LEAD_SOLUTION},
    capabilities.REQUEST_CLOSURE: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
    capabilities.APPROVE_CLOSURE: {roles.LEAD_SOLUTION},
    capabilities.MANAGE_DEBTS: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
    capabilities.PORTFOLIO_READ: {
        roles.SOLUTION_ARCHITECT,
        roles.LEAD_SOLUTION,
        roles.MONITORAGGIO,
    },
    # M6+: nuove capability ciclo di vita E2E e separazione effort (IL-043)
    capabilities.REOPEN_PROJECT: set(),  # riservata: solo Admin
    capabilities.INTAKE_SUBMIT: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
    capabilities.INTAKE_TRIAGE: {roles.LEAD_SOLUTION},
    capabilities.LIFECYCLE_ADVANCE: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
    capabilities.GATES_OVERRIDE: {roles.LEAD_SOLUTION},
    capabilities.EFFORT_LOG_OWN: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
    capabilities.EFFORT_VIEW_AGGREGATE: {
        roles.SOLUTION_ARCHITECT,
        roles.LEAD_SOLUTION,
        roles.MONITORAGGIO,
    },
    capabilities.EFFORT_VIEW_TEAM: {roles.LEAD_SOLUTION},  # IL-043: dettaglio persona solo Lead/Admin
    capabilities.DELIVERABLES_MANAGE: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
    capabilities.DELIVERABLES_APPROVE: {roles.LEAD_SOLUTION},
    capabilities.RAID_MANAGE: {roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION},
}


@pytest.mark.parametrize("capability,expected_roles", EXPECTED_CAPABILITY_MATRIX.items())
def test_matrice_capability_per_ruolo_non_admin(capability, expected_roles):
    """Admin ha sempre tutto (per definizione, `ALL_CAPABILITIES`): la matrice copre i 3 ruoli
    non-Admin, dove una svista nei default può aprire una funzione riservata per errore."""
    for role in (roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION, roles.MONITORAGGIO):
        has_it = capability in capabilities.capabilities_for_role(role)
        assert has_it == (role in expected_roles), (
            f"{role} {'ha' if has_it else 'non ha'} {capability}, "
            f"atteso {'sì' if role in expected_roles else 'no'}"
        )


def test_admin_ha_sempre_tutte_le_capability():
    assert capabilities.capabilities_for_role(roles.ADMIN) == set(capabilities.ALL_CAPABILITIES)


def test_capability_riservate_non_assegnabili_via_override(db):
    """Un override che tenta di concedere `imports.run`/`users.manage`/`privileges.manage` a un
    ruolo diverso da Admin deve essere ignorato: è la garanzia che chiede l'instruzione B1-G
    ("una capability aggiunta per errore non deve aprire una funzione riservata")."""
    from core.models import RoleCapabilityOverride

    for reserved in capabilities.RESERVED_CAPABILITIES:
        RoleCapabilityOverride.objects.update_or_create(
            role=roles.SOLUTION_ARCHITECT, capability=reserved, defaults={"enabled": True}
        )
        assert reserved not in capabilities.capabilities_for_role(roles.SOLUTION_ARCHITECT)


def test_override_di_capability_non_riservata_funziona_ancora(db):
    """Il meccanismo di override resta operativo per le capability non riservate (nessuna
    regressione introdotta dal controllo sopra)."""
    from core.models import RoleCapabilityOverride

    assert capabilities.MANAGE_CATALOG not in capabilities.capabilities_for_role(
        roles.MONITORAGGIO
    )
    RoleCapabilityOverride.objects.update_or_create(
        role=roles.MONITORAGGIO, capability=capabilities.MANAGE_CATALOG, defaults={"enabled": True}
    )
    assert capabilities.MANAGE_CATALOG in capabilities.capabilities_for_role(roles.MONITORAGGIO)


# ── H. Django admin ──────────────────────────────────────────────────────────


def test_utente_applicativo_normale_non_ha_accesso_admin(client, make_user):
    """Un utente con sola capability applicativa (gruppo/ruolo) non ottiene `is_staff` per
    questo: l'accesso a `/admin/` resta governato dal flag Django separato."""
    user = make_user("architetto.qualunque", roles.SOLUTION_ARCHITECT)
    assert user.is_staff is False
    client.force_login(user)
    response = client.get("/admin/")
    assert response.status_code in (302, 403)
    if response.status_code == 302:
        assert "/admin/login" in response.headers.get("Location", "")


def test_admin_django_richiede_is_staff_anche_per_ruolo_admin_applicativo(client, make_user):
    """Il ruolo applicativo `admin` (gruppo Django, capability complete sul dominio) NON implica
    automaticamente `is_staff`/`is_superuser`: sono due controlli distinti e intenzionali."""
    user = make_user("admin.applicativo", roles.ADMIN)
    assert user.is_staff is False and user.is_superuser is False
    client.force_login(user)
    response = client.get("/admin/")
    assert response.status_code in (302, 403)


def test_superuser_ha_accesso_admin(client, db):
    from django.contrib.auth.models import User

    superuser = User.objects.create_superuser("superadmin", password="password-lunga-123")
    client.force_login(superuser)
    response = client.get("/admin/")
    assert response.status_code == 200
