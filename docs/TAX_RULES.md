# TAX_RULES — Dar Al Chail (TAX-01 … TAX-03)

## Current status

**Kuwait VAT is DISABLED by default** (`tax.kw_vat_status = disabled`). No tax is charged, shown or posted until the owner,
on documented legal advice, proposes **and** a different authorised user approves an active rule. No rate, effective date or
legal basis has been invented: the fields are empty until filled by an authorised person.

## Model

* **Tax classes** (`TaxClass`, read-only in admin): `STANDARD` (taxable), `ZERO` (zero-rated), `EXEMPT` (exempt),
  `OOS` (out of scope). Zero-rated, exempt and out-of-scope are kept distinct (T30) because they report differently.
* **Tax rules** (`TaxRule`): per company, country and tax class; `status` disabled/active; `rate` as Decimal (0.0500 = 5%);
  `inclusive` or exclusive; rounding `line`; `applies_to_shipping`; `valid_from` / `valid_to` (timezone-aware, Asia/Kuwait);
  `legal_basis`; `proposed_by`, `approved_by`.
* **Maker/checker**: the proposer cannot approve (`test_tax_rule_requires_independent_approval`). Retroactive rules
  (valid_from in the past) are refused (T29).
* **Snapshot**: every order and invoice line stores the rule id, rate, inclusive flag and status used. Later rule changes never
  alter issued documents (T29, T10).

## Computation (`apps/tax/services.compute`)

| Case | Formula (3-decimal half-up) | Verified example (TAX-02) |
|---|---|---|
| No approved active rule / exempt / out of scope | tax = 0, base = gross = amount | T26 |
| Exclusive | tax = round(base × rate); gross = base + tax | 25.000 @ 5% → 1.250, total 26.250 (T27) |
| Inclusive | base = round(gross ÷ (1 + rate)); tax = gross − base | 25.000 incl. 5% → base 23.810, tax 1.190 (T28) |
| Zero-rated (taxable at 0%) | tax = 0, reported as zero-rated | T30 |
| Shipping | taxed only if `applies_to_shipping` | — |

Output tax posts to 2040, input tax on vendor bills to 1400 (see ACCOUNTING_MAP).

## Invoice (TAX-03)

Bilingual PDF invoice with sequential number from a gap-free `Sequence` (never reused), customer, lines, units, tax column
(shown only when a rule applies), totals in KWD with 3 decimals. **Company legal data (licence number, tax registration,
address) is “Pending approval”** and printed as such until entered in Settings by the owner. E-invoicing/QR to a tax
authority format: not required today; deferred until a Kuwaiti regulation specifies it.

## Owner decisions needed

1. Whether/when VAT or any excise applies, the rate, effective date and legal basis (from a tax adviser).
2. Which product categories are standard, zero-rated, exempt or out of scope.
3. Prices displayed inclusive or exclusive of tax once tax is active.
