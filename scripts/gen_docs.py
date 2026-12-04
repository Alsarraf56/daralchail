"""Generate docs that must match the code exactly: DATA_MODEL.md (+ Mermaid ERD) and ROLE_MATRIX.md.
Run: python scripts/gen_docs.py   (re-run after any model or permission change; CI can diff the output)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DAC_TESTING", "1")
import django  # noqa: E402

django.setup()
from django.apps import apps  # noqa: E402
from django.db import models  # noqa: E402

from apps.iam.permissions import CONFLICTING_ROLES, PERMISSIONS, ROLE_NAMES, ROLE_PERMISSIONS  # noqa: E402

OURS = [a for a in apps.get_app_configs() if a.name.startswith("apps.")]


def field_type(f):
    if isinstance(f, models.DecimalField):
        return f"NUMERIC({f.max_digits},{f.decimal_places})"
    if isinstance(f, models.ForeignKey):
        return f"FK→{f.related_model._meta.label}"
    if isinstance(f, models.OneToOneField):
        return f"1:1→{f.related_model._meta.label}"
    if isinstance(f, models.CharField):
        return f"varchar({f.max_length})"
    return f.get_internal_type()


def data_model():
    out = ["# DATA_MODEL — Dar Al Chail", "", "_Generated from the Django models by `scripts/gen_docs.py`. Do not edit by hand._", "",
           "Money is stored as `NUMERIC(18,3)` (KWD has 3 decimals); floats are never used for money. Quantities of stock are integers in",
           "the SKU's base unit. Card numbers (PAN) and CVV are never stored: no model has a field for them.", "",
           "Database-level protections (migrations): posted journal entries/lines are immutable (PostgreSQL triggers); stock quants cannot",
           "go negative (CHECK); journal source keys are unique (idempotent posting); audit events are append-only.", ""]
    erd = ["```mermaid", "erDiagram"]
    total = 0
    for app in OURS:
        ms = [m for m in app.get_models() if not m._meta.auto_created]
        if not ms:
            continue
        out += [f"## {app.label}", ""]
        for m in ms:
            total += 1
            out += [f"### `{m._meta.label}` — table `{m._meta.db_table}`", ""]
            if m.__doc__ and not m.__doc__.startswith(m.__name__ + "("):
                out += [m.__doc__.strip().splitlines()[0], ""]
            out += ["| field | type | null | notes |", "|---|---|---|---|"]
            for f in m._meta.get_fields():
                if f.auto_created and not f.concrete:
                    continue
                if f.many_to_many:
                    out.append(f"| {f.name} | M2M→{f.related_model._meta.label} | | |")
                    continue
                notes = []
                if getattr(f, "unique", False) and not f.primary_key:
                    notes.append("unique")
                if f.choices:
                    notes.append("choices: " + ", ".join(str(c[0]) for c in f.choices)[:120])
                if getattr(f, "db_index", False) and not f.unique:
                    notes.append("indexed")
                out.append(f"| {f.name} | {field_type(f)} | {'yes' if f.null else ''} | {'; '.join(notes)} |")
                if isinstance(f, models.ForeignKey) and f.related_model._meta.app_label in {a.label for a in OURS}:
                    erd.append(f'    {f.related_model.__name__} ||--o{{ {m.__name__} : "{f.name}"')
            cons = [c.name for c in m._meta.constraints]
            if cons:
                out += ["", "Constraints: " + ", ".join(f"`{c}`" for c in cons)]
            out.append("")
    erd.append("```")
    out[3:3] = [f"{total} models in {len(OURS)} modules.", "", "## Entity-relationship diagram (foreign keys)", ""] + erd + [""]
    return "\n".join(out) + "\n"


def role_matrix():
    roles = list(ROLE_PERMISSIONS)
    out = ["# ROLE_MATRIX — Dar Al Chail", "", "_Generated from `apps/iam/permissions.py` by `scripts/gen_docs.py`. Do not edit by hand._", "",
           "Permissions are checked on the server for every action (API, admin panel, Django admin). Buttons the user cannot use are",
           "hidden, and the server refuses them anyway. Row-level scopes (customer → own orders, delivery agent → assigned shipments,",
           "supplier → own POs) are enforced in queries, not only in the UI. Field-level: `field.cost.view` (cost/margin),",
           "`field.pii.view` (unmasked phone/address).", "", "## Roles", "", "| code | Arabic | English | # permissions |", "|---|---|---|---|"]
    for r in roles:
        ar, en = ROLE_NAMES.get(r, ("", ""))
        out.append(f"| `{r}` | {ar} | {en} | {len(ROLE_PERMISSIONS[r])} |")
    out += ["", "## Separation of duties", "", "These role pairs cannot be held by one user unless an owner records an SoD override (audited):", ""]
    out += [f"- `{a}` + `{b}`" for a, b in CONFLICTING_ROLES]
    out += ["", "Maker/checker is also enforced per document: the creator of a PO, journal, vendor payment, refund, price/tax change",
            "or stock adjustment cannot approve it (tests: T38 PO, T40 supplier bank change, T11 margin exception,",
            "`test_manual_journal_maker_checker`, `test_tax_rule_requires_independent_approval`, `test_T20` count variance).",
            "", "## Permission × role", ""]
    short = [r[:6] for r in roles]
    out.append("| permission | description | " + " | ".join(f"`{s}`" for s in short) + " |")
    out.append("|---|---|" + "---|" * len(roles))
    for p in sorted(PERMISSIONS):
        desc = PERMISSIONS[p]
        desc = desc[1] if isinstance(desc, tuple) else desc
        out.append(f"| `{p}` | {desc} | " + " | ".join("✔" if p in ROLE_PERMISSIONS[r] else "" for r in roles) + " |")
    out += ["", "Column key: " + ", ".join(f"`{s}` = {r}" for s, r in zip(short, roles))]
    return "\n".join(out) + "\n"


def openapi():
    """OpenAPI 3.1 skeleton built from the real URL routes and their allowed methods (API-01)."""
    import re

    from apps.api.urls import urlpatterns
    lines = ["openapi: 3.1.0", "info:", "  title: Dar Al Chail API", "  version: '1.0.0'",
             "  description: |", "    Generated from apps/api/urls.py by scripts/gen_docs.py. Base path /api/v1.",
             "    Money is a string with 3 decimals (KWD). Prices, totals, stock and tax are ALWAYS computed by the server;",
             "    client-sent prices are ignored. Staff endpoints (/admin/...) need a session that passed MFA and the listed",
             "    permission; otherwise 403. Records outside the caller's scope return 404 (not 403) to avoid disclosure.",
             "    Mutating order/payment calls accept an Idempotency-Key header.",
             "servers:", "  - url: /api/v1", "components:", "  securitySchemes:",
             "    session: {type: apiKey, in: cookie, name: sessionid}", "    webhookSignature: {type: apiKey, in: header, name: X-Signature}",
             "  schemas:", "    Error:", "      type: object", "      required: [code, message_en, message_ar, correlation_id]", "      properties:",
             "        code: {type: string}", "        message_en: {type: string}", "        message_ar: {type: string}",
             "        field_errors: {type: object, additionalProperties: {type: string}}", "        correlation_id: {type: string}",
             "  responses:", "    Error:", "      description: Bilingual error", "      content:", "        application/json:",
             "          schema: {$ref: '#/components/schemas/Error'}", "paths:"]
    seen = set()
    for pat in urlpatterns:
        route = "/" + re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", str(pat.pattern))
        view = pat.callback
        cls = getattr(view, "cls", None)
        methods = [m for m in (getattr(cls, "http_method_names", None) or ["get"]) if m not in ("options", "head", "trace")]
        params = re.findall(r"{(\w+)}", route)
        doc = ((cls.__doc__ if cls else None) or view.__doc__ or "").strip().splitlines()
        lines.append(f"  {route}:")
        for m in methods:
            tag = "admin" if route.startswith("/admin") else "portal" if route.startswith(("/agent", "/supplier")) else \
                "webhooks" if route.startswith("/webhooks") else "customer" if route.startswith(("/me", "/orders", "/carts")) else "public"
            name = cls.__name__ if cls else view.__name__
            op = f"{name}_{m}"
            n = 2
            while op in seen:
                op, n = f"{name}_{m}_{n}", n + 1
            seen.add(op)
            lines += [f"    {m}:", f"      operationId: {op}", f"      tags: [{tag}]"]
            if doc:
                lines.append("      summary: " + repr(doc[0].strip())[1:-1].replace(":", " -"))
            if tag == "webhooks":
                lines.append("      security: [{webhookSignature: []}]")
            elif tag in ("admin", "portal"):
                lines.append("      security: [{session: []}]")
            if params:
                lines.append("      parameters:")
                for prm in params:
                    lines += [f"        - {{name: {prm}, in: path, required: true, schema: {{type: string}}}}"]
            if m in ("post", "put", "patch") and tag != "webhooks" and route.startswith(("/orders", "/carts")):
                lines += ["      x-idempotency: Idempotency-Key header honoured where the operation creates an order or payment"]
            lines += ["      responses:", "        '200': {description: OK}"]
            if m == "post":
                lines.append("        '201': {description: Created}")
            lines += ["        '4XX': {$ref: '#/components/responses/Error'}"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
    open(os.path.join(base, "DATA_MODEL.md"), "w", encoding="utf-8").write(data_model())
    open(os.path.join(base, "ROLE_MATRIX.md"), "w", encoding="utf-8").write(role_matrix())
    open(os.path.join(base, "openapi.yaml"), "w", encoding="utf-8").write(openapi())
    print("written DATA_MODEL.md, ROLE_MATRIX.md, openapi.yaml")
