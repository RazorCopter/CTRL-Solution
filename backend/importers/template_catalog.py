"""Catalogo controlli guidato dal foglio `Controlli Template` dell'Excel v2 (M13).

Con il layout v2 il template è la fonte di verità dei controlli (codice, scopo, priorità):

1. si riusa la versione pubblicata più recente che coincide esattamente con il template
   (stessi codici, stesso scopo e priorità);
2. altrimenti la più recente che contiene tutti i controlli del template con scopo e priorità
   identici (i controlli in più restano «non applicabili» sul progetto);
3. altrimenti si crea e si pubblica una nuova versione (`AAAA.N` successivo, es. 2026.2) che
   eredita testi, procedura ed evidenze dalla versione di base e prende codici, ordine, scopo e
   priorità dal template. Il catalogo pubblicato resta immutabile (R6).

Il file v1 continua a usare il catalogo seed 2026.1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from django.db.models import F

from catalog.models import CatalogVersion, ControlDefinition, ControlKey
from catalog.seed import ensure_catalog_2026_1
from core.models import AdminAuditEvent
from importers.controlli_parser import (
    PRIORITIES,
    TEMPLATE_SHEET,
    ParsedAnomaly,
    ParsedWorkbook,
    TemplateControl,
)

RE_CODE = re.compile(r"^(\d{4})\.(\d+)$")


@dataclass
class CatalogResolution:
    version: CatalogVersion
    created: bool = False
    reused_superset: bool = False
    changes: dict[str, Any] = field(default_factory=dict)

    def as_report(self) -> dict[str, Any]:
        return {
            "code": self.version.code,
            "created": self.created,
            "controls": self.version.definitions.count(),
            "changes": self.changes,
        }


def _published() -> list[CatalogVersion]:
    return list(
        CatalogVersion.objects.filter(status=CatalogVersion.Status.PUBLISHED)
        .prefetch_related("definitions__key")
        .order_by(F("published_at").desc(nulls_last=True), "-code")
    )


def _signature(version: CatalogVersion) -> dict[str, tuple[str, str]]:
    return {d.key.code: (d.scope, d.priority) for d in version.definitions.all()}


def _wanted(
    controls: list[TemplateControl], base: dict[str, ControlDefinition]
) -> dict[str, tuple[str, str]]:
    """Scopo/priorità voluti dal template; un valore non valido (già IMP-17 ERROR) eredita la base."""
    wanted = {}
    for item in controls:
        fallback = base.get(item.code)
        scope = item.scope or (fallback.scope if fallback else "")
        priority = item.priority if item.priority in PRIORITIES else (fallback.priority if fallback else "")
        wanted[item.code] = (scope, priority)
    return wanted


def next_catalog_code(year: int) -> str:
    numbers = [0]
    for code in CatalogVersion.objects.values_list("code", flat=True):
        match = RE_CODE.match(code)
        if match and int(match.group(1)) == year:
            numbers.append(int(match.group(2)))
    return f"{year}.{max(numbers) + 1}"


def _latest_definition(code: str) -> ControlDefinition | None:
    return (
        ControlDefinition.objects.filter(key__code=code)
        .exclude(catalog_version__status=CatalogVersion.Status.DRAFT)
        .select_related("catalog_version")
        .order_by(F("catalog_version__published_at").desc(nulls_last=True), "-catalog_version__code")
        .first()
    )


def resolve_catalog(
    parsed: ParsedWorkbook,
    *,
    year: int,
    source_name: str,
    user: Any | None,
    extra: list[ParsedAnomaly],
) -> CatalogResolution:
    seed = ensure_catalog_2026_1()
    controls = parsed.template_controls
    if not parsed.is_v2_template or not controls:
        return CatalogResolution(seed)

    published = _published()
    base_version = published[0] if published else seed
    base = {d.key.code: d for d in base_version.definitions.select_related("key")}
    wanted = _wanted(controls, base)
    invalid = [code for code, (scope, priority) in wanted.items() if not scope or priority not in PRIORITIES]
    if invalid:
        # Controlli nuovi senza scopo/priorità validi: non si può generare un catalogo coerente.
        extra.append(
            ParsedAnomaly(
                TEMPLATE_SHEET,
                "IMP-17",
                "ERROR",
                f"Scopo/priorità non validi per {', '.join(invalid)}: catalogo non aggiornabile dal template, "
                f"si usa {base_version.code}.",
                proposed_fix="Correggere scopo e priorità nel foglio «Controlli Template».",
            )
        )
        return CatalogResolution(base_version)

    for version in published:
        if _signature(version) == wanted:
            return CatalogResolution(version)
    for version in published:
        signature = _signature(version)
        if all(signature.get(code) == value for code, value in wanted.items()):
            return CatalogResolution(version, reused_superset=True)

    # Nuova versione dal template.
    base_signature = _signature(base_version)
    changes = {
        "base": base_version.code,
        "added": [c for c in wanted if c not in base_signature],
        "removed": [c for c in base_signature if c not in wanted],
        "changed": [
            {
                "code": code,
                "before": {"scope": base_signature[code][0], "priority": base_signature[code][1]},
                "after": {"scope": value[0], "priority": value[1]},
            }
            for code, value in wanted.items()
            if code in base_signature and base_signature[code] != value
        ],
    }
    lines = [
        f"Generata dall'import Excel «{source_name}» (foglio {TEMPLATE_SHEET}), base {base_version.code}."
    ]
    labels = {
        "scope": ("scopo", dict(ControlDefinition.Scope.choices)),
        "priority": ("priorità", dict(ControlDefinition.Priority.choices)),
    }
    for item in changes["changed"]:
        parts = [
            f"{labels[k][0]} {labels[k][1].get(item['before'][k], item['before'][k])} → "
            f"{labels[k][1].get(item['after'][k], item['after'][k])}"
            for k in ("scope", "priority")
            if item["before"][k] != item["after"][k]
        ]
        lines.append(f"{item['code']}: " + ", ".join(parts) + ".")
    if changes["removed"]:
        lines.append("Non più previsti: " + ", ".join(changes["removed"]) + ".")
    if changes["added"]:
        lines.append("Nuovi: " + ", ".join(changes["added"]) + ".")

    version = CatalogVersion.objects.create(code=next_catalog_code(year), changelog="\n".join(lines))
    by_code = {item.code: item for item in controls}
    for order, (code, (scope, priority)) in enumerate(wanted.items(), start=1):
        source = base.get(code) or _latest_definition(code)
        text = by_code[code].title
        key, _ = ControlKey.objects.get_or_create(code=code)
        ControlDefinition.objects.create(
            catalog_version=version,
            key=key,
            title=(source.title if source else text)[:200],
            full_text=source.full_text if source else text,
            scope=scope,
            priority=priority,
            procedure_ref=source.procedure_ref if source else "",
            evidence_required=source.evidence_required if source else False,
            guidance=source.guidance if source else "",
            sort_order=order,
        )
    version.publish(user)
    AdminAuditEvent.record(
        "catalog.published", "CatalogVersion", version.pk, version.code,
        {"source": "import", "file": source_name, **changes}, actor=user,
    )  # fmt: skip
    extra.append(
        ParsedAnomaly(
            TEMPLATE_SHEET,
            "IMP-17",
            "INFO",
            f"Il template controlli differisce dal catalogo {base_version.code}: creata e pubblicata la "
            f"versione {version.code}. " + " ".join(lines[1:]),
            proposed_fix=f"Verificare la versione {version.code} in Catalogo controlli.",
            context={"catalog": version.code, **changes},
        )
    )
    return CatalogResolution(version, created=True, changes=changes)
