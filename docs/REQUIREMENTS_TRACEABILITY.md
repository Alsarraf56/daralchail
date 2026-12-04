# REQUIREMENTS_TRACEABILITY — Dar Al Chail (spec v1.0 → code → tests)

Status key: **Implemented** = built and covered by an automated test or measured run · **Partial** = core built, listed
parts missing · **Deferred** = P1/P2 or later phase, intentionally not built · **Blocked** = needs an owner decision,
contract, credential or external access. Test results: `docs/UAT_RESULTS.md`. Nothing is marked Implemented without a test or
recorded run.

## 1. Functional requirements

| ID | Requirement | Status | Where | Evidence / what is missing |
|---|---|---|---|---|
| UX-01 | Design system, true RTL/LTR, full AR/EN strings, responsive, WCAG AA | Implemented | `templates/store`, `static/css`, `apps/core/i18n.py` | axe WCAG 2.1 AA: 0 violations on 42 page scans AR/EN desktop/mobile; keyboard journey passes (T52/T53). WCAG **2.2**-specific rules not automated; manual screen-reader test pending |
| UX-02 | Home: header (logo, language, area, account, cart), AR/EN search, offers strip, hero, quick links, categories, carousels | Implemented | `storefront.views.home`, CMS blocks | `test_home_category_product_ar_en`; carousels use real data only (new / best-sellers filled with featured, never invented numbers) |
| CAT-01 | Initial category tree | Implemented | `apps/core/demo_data.py` (seed) | 10 top-level categories with AR/EN names; editable in Django admin |
| STO-01 | Search AR/EN by name/barcode/SKU/brand, normalisation, synonyms, autocomplete, filters | Implemented | `apps/catalog/search.py`, `services._query` | `test_search_arabic_normalisation_and_barcode`; filters: price, brand, availability, made in Kuwait, unit, origin, category; sort. Size/scent facet: not yet |
| STO-02 | Product card: name, image, 3-dp price, unit price, availability, quick add; no misleading discount | Partial | `_card.html`, `catalog.card` | Implemented except **favourites** (model `Wishlist` exists, no UI) and purchase-limit display |
| STO-03 | Product page: media, specs, warnings, sell units, unit comparison, alternatives/complements, reviews | Partial | `product.html` | Implemented incl. JSON-LD; video, buyer review submission (only approved reviews display) not built |
| STO-04 | Cart: qty/unit edit, remove, coupon, delivery estimate, server recalculation, minimum order | Implemented | `cart_view`, `cart_update`, `sales.build_quote` | T46, T12, T49, `test_full_guest_checkout…`; saved cart for logged-in users: session-based only |
| STO-05 | Checkout: guest or account, Kuwait address fields, slot, terms, separate marketing consent, idempotent | Implemented | `checkout` | `test_full_guest_checkout_sandbox_payment_invoice` (double submit → one order), `test_failed_payment_then_retry` |
| STO-06 | Account: addresses, orders, PDF invoices, reorder, lists, preferences | Partial | `account`, `invoice_pdf` | orders, invoices, returns, data requests done; multiple-address book UI, reorder, shopping lists deferred |
| STO-07 | Support: contact form, WhatsApp, tickets, SLA, back-in-stock alerts | Deferred | — | needs support tooling and a messaging provider (not contracted). Contact page is a CMS page |
| STO-08 | Returns from the account: full/partial, reason, status, refund tracking | Implemented | `order_return`, `apps/returns` | T23, T24, T25; photo upload deferred |
| STO-09 | SEO: readable URLs, canonical, hreflang, sitemap, robots, structured data, 301, 404 | Implemented | `storefront` | `test_seo_robots_sitemap_404…`, 301 in `test_home_category_product_ar_en` |
| STO-10 | Legal content, separate marketing consent | Blocked | CMS legal pages | pages exist and are visibly marked **“Pending legal approval”** (`test_legal_page_marked_pending`); texts must come from the owner's lawyer |
| ORD-01 | Manual/phone/WhatsApp orders, payment link, controlled edits; no silent price change after payment | Partial | `sales.place_order(channel=…)`, order actions | service supports non-web channels and change control (T10); admin manual-order form and payment links deferred (payment link needs a provider) |
| ADM-01 | Admin top bar: global search, company/warehouse/period, alerts, user, language | Partial | `templates/admin/base.html` | order search, language, user, MFA done; multi-company/warehouse switcher deferred (single company today) |
| ADM-02 | Role-based dashboard | Implemented | `adminpanel.dashboard`, `reports.owner_dashboard` | `test_reports_pages_render`, `test_menu_by_role…` |
| ADM-03 | Each screen: list, search, filter, detail, create/edit/approve, print/export, history, attachments, pagination | Implemented | `adminpanel/resources.py` registry | `test_list_search_filter_export_audited`, `test_po_flow_maker_checker_through_ui`; attachments model exists, upload UI on documents deferred |
| PRD-01 | Product master tabs (general, variants & UOM, prices, suppliers, inventory, tax, media, SEO, audit) | Partial | Django admin (RBAC) + API | all data fields exist and are editable with audit; a single tabbed custom screen is deferred |
| IMP-01 | CSV/XLSX import: template, UTF-8 Arabic, preview/dry run, validation, row errors, async commit, rollback-safe | Implemented | `apps/imports` | T41 (10k rows: validate 0.1 s, commit ≈6 s), T42, T43, T44, T45, `test_import_api_upload_validate_queue` |
| PRI-01 | Dated price lists by customer type, unit, qty, channel; documented priority | Implemented | `pricing.resolve_price(s)` | T10, T11, T46; zone-specific lists not used |
| PRI-02 | Landed cost allocation | Deferred | — | needs accountant-approved allocation policy |
| PRI-03 | Below-margin warn/block, dated exception approval, price history | Implemented | `pricing`, `MarginException`, `PriceHistory` | T11 (formula + block + exception) |
| PUR-01 | Supplier profile, documents, bank account with dual control, terms, limits | Implemented | `purchasing.Supplier*` | T40 (bank change independent approval) |
| PUR-02 | PR → RFQ → quotes → comparison → PO → approval → GRN → bill → 3-way match → payment | Partial | `apps/purchasing` | PO → approval thresholds → send → GRN → bill → 3-way match → maker/checker payment implemented (T17, T18, T38, `test_po_amount_thresholds`); **purchase requests, RFQ and quote comparison deferred** |
| PUR-03 | Receiving by barcode/lot/expiry, shortages/damage, landed costs, returns to supplier | Partial | `purchasing.receive` | lots/expiry/partial receipt done (T18, T21); supplier returns & debit notes, landed costs deferred |
| PUR-04 (P1) | Supplier portal | Partial | `/api/v1/supplier/pos` | row-scoped read API done (T37); upload of invoices/prices deferred |
| INV-01 | Warehouses/locations, stock states, available = on hand − reserved − blocked | Implemented | `apps/inventory` | T01, T02, T21 |
| INV-02 | Atomic reservation with TTL, release, late payment handling | Implemented | `inventory.reserve`, worker | T01, T03, T04, `test_worker_expires_unpaid_orders…` |
| INV-03 | Append-only stock ledger, receipts, shipments, two-sided transfers, counts with variance approval, FEFO, lots, recall | Implemented | `StockMove`, `Transfer`, `Count` | T19, T20, T21, T22 |
| INV-04 | Reorder point, suggestions, aging, valuation vs GL | Partial | `reports.reorder_suggestions`, `inventory_valuation_vs_gl` | T34; turnover/days-on-hand and 30/60/90/180 aging reports deferred |
| PAY-01 | Provider adapter, hosted page, KNET/cards/Apple Pay, no PAN/CVV | Blocked | `apps/payments` (adapter + sandbox) | adapter and sandbox fully tested (T05–T09, T47); **real provider needs contract and credentials**; production refuses sandbox |
| PAY-02 | Attempt IDs, idempotency, server-side verification, signature | Implemented | `payments.services` | T05, T06, T07, T08, T47 |
| PAY-03 | Settlement import and matching, fees, refunds, chargebacks | Implemented | `import_settlement`, `Dispute` | T16; chargeback workflow UI deferred (model only) |
| SHP-01 | Multiple carriers via adapter + manual fallback, Kuwait zones, fees by zone/weight/basket, free threshold, slots | Implemented | `apps/shipping` | T48, T49; real courier APIs blocked on contracts |
| SHP-02 | Shipment per fulfilment, packing list, tracking, POD, failed delivery, return to stock | Implemented | `shipping`, `packing_list_pdf` | T50, `test_order_fulfilment_through_ui…`; carrier labels need courier APIs |
| RET-01 | RMA by invoice line and allowed qty, inspection, restock only good stock, refund/credit note | Implemented | `apps/returns` | T23, T24, T25, T09 |
| ACC-01 | Double-entry, perpetual inventory, balanced, immutable, audit | Implemented — **pending accountant approval** | `apps/ledger` | T31, T32, T33, T34; deviation from Odoo: ARCHITECTURE.md §2 |
| ACC-02 | Posting engine per event | Implemented — pending accountant approval | ACCOUNTING_MAP.md | T14, T15, T16, T17, T24 |
| ACC-03 | GL/AR/AP, TB, receipts/payments, manual journals, accruals, fixed assets, close | Partial | ledger + reports | GL, TB, AR/AP aging, manual journals with maker/checker, periods; fixed assets, accrual schedules, year-end close deferred |
| ACC-04 | Statutory/management reports | Partial | REPORT_CATALOG.md | TB, P&L, BS, GL, aging, inventory vs GL done; cash flow, bank reconciliation, cost centres, budgets deferred |
| ACC-05 | Monthly management P&L example | Implemented | `reports.management_pnl` | T35 reproduces 6,550 |
| TAX-01 | Tax settings per entity/country/class, dated, inclusive/exclusive, approval | Implemented | `apps/tax` | T26, T29, T30, `test_tax_rule_requires_independent_approval` |
| TAX-02 | Worked examples 26.250 / 23.810 + 1.190 | Implemented | `tax.compute` | T27, T28 |
| TAX-03 | Bilingual invoice, unique sequence, company/licence data | Partial | `sales/pdf.py` | PDF AR/EN tested (`test_full_guest_checkout…`); numbers from the locked gap-free `Sequence`; **company legal data pending owner** |
| RBAC-01 | Least privilege, server-side enforcement on API/action/record/field/export, SoD | Implemented | `apps/iam` | T36, T37, T38, T39, ROLE_MATRIX.md |
| RBAC-02 | Granular permissions, amount limits, field visibility, configurable approvals | Implemented | `permissions.py`, `approvals.po_thresholds` | `test_po_amount_thresholds`, T36 |
| SEC-01 | Append-only audit with before/after, denials, logins, exports, webhooks | Implemented | `core.AuditEvent` | T08, T37 (`supplier.po.denied`), export audit test |
| CMS-01 | Block editor with approved components, schedule per language, versions, rollback | Implemented (form-based, not drag & drop) | `apps/cms`, `/admin-panel/cms/` | T51, `test_cms_editor_schedule_publish`; ordering by number field instead of drag/drop |
| MKT-01 | Promotions: %, amount, BxGy, bundles, flash, first order, free shipping, limits, stacking | Partial | `pricing.Coupon` | % / amount coupons, limits, non-stacking, concurrency-safe last use (T12, T13), free-shipping threshold; BxGy, bundles, flash sales deferred (bundles page says “coming later”) |
| MKT-02 (P1) | CRM segments, RFM, loyalty | Deferred | — | P1 |
| MKT-03 (P1) | Bundles and subscriptions | Deferred | — | P1 (T57 not applicable yet) |
| HR-01 (P1) | HR and payroll | Deferred | — | P1; recommend Odoo/ERPNext HR module rather than custom |
| REP-01 | Report engine with filters, exports, saved views, schedules, drill-down | Partial | REPORT_CATALOG.md | filters + CSV/XLSX export with audit done; saved views, schedules, drill-down deferred |
| REP-02 | KPI definitions | Partial | REPORT_CATALOG.md | AOV, gross margin, net sales defined and computed; conversion/CAC/repeat need analytics and ad-spend sources |
| AI-01 (P2) | Owner AI assistant | Deferred | — | P2; T60 not applicable yet |
| ARC-01 | Odoo/ERPNext as system of record | **Blocked → deviation** | ARCHITECTURE.md §2 | Odoo/ERPNext sources blocked by the build network; internal ledger behind `post_event` seam; owner decision required |
| ARC-02 | Outbox, bounded retry, dead letter, reconciliation | Implemented | `OutboxEvent`, `run_worker` | `test_outbox_retry_then_dead_letter`, T06, T47 |
| DATA-01 | Logical data map | Implemented | DATA_MODEL.md (generated, 90 models) | — |
| API-01 | API contract, versioned, bilingual errors, idempotency | Implemented | `/api/v1`, `docs/openapi.yaml` (generated, 51 operations) | `test_api_security.py` (11 tests) |
| CFG-01 | Settings editable without code, by permission, versioned | Implemented | `/admin-panel/settings/`, `core.Setting` | `test_settings_versioned_and_tax_rule_maker_checker`; legal company info values pending owner |

## 2. Non-functional requirements

| ID | Status | Evidence / gap |
|---|---|---|
| NFR-01 Security | Implemented in code; external items open | SECURITY.md; pen test, WAF, AV scanning, secret manager pending |
| NFR-02 Performance | Measured (dev hardware) | T54 below; target scale (100k SKU, 10k orders/day) not claimed |
| NFR-03 Reliability | Partial | backups encrypted + drill passed (T55); PITR / 15-min RPO depends on host; monitoring wiring pending host |
| NFR-04 Deployment | Partial | Dockerfile, compose, CI; staging/production hosting, DNS, TLS, e-mail records **not touched** (owner approval required) |

## 3. Acceptance tests T01–T60

| Test | Result | Automated test / evidence |
|---|---|---|
| T01 | Pass | `test_T01_two_buyers_last_piece_concurrently` |
| T02 | Pass | `test_T02_uom_arithmetic_240` |
| T03 | Pass | `test_T03_unpaid_order_expiry_releases_once` |
| T04 | Pass | `test_T04_late_payment_after_reservation_expired_and_sold_out` |
| T05 | Pass | `test_T05_duplicate_and_reordered_webhooks` |
| T06 | Pass | `test_T06_customer_never_returns_reconciliation_job` |
| T07 | Pass | `test_T07_amount_mismatch_not_accepted` |
| T08 | Pass | `test_T08_bad_signature_rejected_and_logged`, `test_webhook_bad_signature_rejected` |
| T09 | Pass | `test_T09_refund_timeout_then_retry_no_double_refund` |
| T10 | Pass | `test_T10_price_change_after_confirmation` |
| T11 | Pass | `test_T11_min_price_for_margin_formula`, `test_T11_price_below_margin_blocked_until_exception_approved` |
| T12 | Pass | `test_T12_non_stackable_coupons_refused` |
| T13 | Pass | `test_T13_last_coupon_use_concurrently` |
| T14 | Pass | `test_T14_prepayment_is_liability_not_revenue` |
| T15 | Pass | `test_T15_delivery_recognises_revenue_and_cogs` |
| T16 | Pass | `test_T16_gateway_settlement_clears_transaction` |
| T17 | Pass | `test_T17_bill_100_vs_received_90_blocked` |
| T18 | Pass | `test_T18_partial_then_full_receipt_and_3way_match` |
| T19 | Pass | `test_T19_transfer_A_to_B` |
| T20 | Pass | `test_T20_cycle_count_variance_needs_approval` |
| T21 | Pass | `test_T21_fefo_skips_expired` |
| T22 | Pass | `test_T22_lot_recall_trace` |
| T23 | Pass | `test_T23_partial_return_uses_original_net_price` |
| T24 | Pass | `test_T24_damaged_return_not_restocked` |
| T25 | Pass | `test_T25_over_return_refused_including_concurrent`, `test_T25_concurrent_returns` |
| T26 | Pass | `test_T26_tax_disabled_by_default` |
| T27 | Pass | `test_T27_exclusive_5pct` |
| T28 | Pass | `test_T28_inclusive_5pct` |
| T29 | Pass | `test_T29_rate_change_with_future_effective_date`, `test_T29_retroactive_tax_rule_refused` |
| T30 | Pass | `test_T30_exempt_zero_out_of_scope_distinct` |
| T31 | Pass | `test_T31_unbalanced_entry_refused`, `test_T31_db_trigger_blocks_unbalanced_post_even_via_sql` |
| T32 | Pass | `test_T32_posted_entry_cannot_be_edited_or_deleted_even_by_owner`, `test_T32_api_delete_posted_journal_refused_even_for_owner` |
| T33 | Pass | `test_T33_closed_period_refuses_posting_until_approved_reopen` |
| T34 | Pass | `test_T34_trial_balance_and_inventory_reconcile`; also checked after the load test |
| T35 | Pass | `test_T35_acc05_management_pnl` |
| T36 | Pass | `test_T36_cost_hidden_from_warehouse_staff_in_api_and_export` |
| T37 | Pass | `test_T37_supplier_cannot_read_other_suppliers_po` |
| T38 | Pass | `test_T38_creator_cannot_approve_own_po`, `test_po_flow_maker_checker_through_ui` |
| T39 | Pass | `test_T39_deactivated_user_old_session_rejected`, `test_users_deactivate_revokes_session` |
| T40 | Pass | `test_T40_supplier_bank_change_needs_independent_approval` |
| T41 | Pass | `test_T41_ten_thousand_rows_accurate_and_measured` |
| T42 | Pass | `test_T42_duplicates_and_bad_columns_detected_before_execution` |
| T43 | Pass | `test_T43_quantity_import_without_inventory_permission_refused` |
| T44 | Pass | `test_T44_executable_and_zip_traversal_rejected` |
| T45 | Pass | `test_T45_formula_injection_neutralised_in_exports` |
| T46 | Pass | `test_T46_forged_price_and_hidden_sku`, `test_T46_api_ignores_client_price_and_rejects_hidden_sku` |
| T47 | Pass | `test_T47_failure_inside_payment_processing_is_recoverable` |
| T48 | Pass | `test_T48_carrier_outage_falls_back_to_manual_on_same_shipment` |
| T49 | Pass | `test_T49_free_shipping_not_eligible_by_weight_or_zone` |
| T50 | Pass | `test_T50_order_split_across_two_warehouses` |
| T51 | Pass | `test_T51_cms_banner_scheduled_per_language_and_rollback` |
| T52 | Pass (automated) | `tools/a11y/axe_scan.js`: 42 page scans AR/EN × desktop/mobile, 0 overflow, 0 console errors; invoice PDF AR/EN tested; screenshots in `docs/evidence/screenshots`. Real-device check by the owner pending |
| T53 | Partial | axe WCAG 2.1 A/AA (incl. contrast): 0 violations; keyboard journey 6/6; **screen-reader test (NVDA/VoiceOver) by a person not done** |
| T54 | Pass on dev hardware | 100 concurrent shoppers, 2 s think time: public API p95 38–41 ms (target ≤500), checkout submit p95 322 ms (target ≤2 s), 0 errors, ledger and stock reconciled. Stress without think time: 0 errors, p95 1.27 s (CPU-bound on 4 vCPU shared with the load generator). 20 concurrent admin users not tested. Must be repeated on production hardware |
| T55 | Pass | `scripts/restore_drill.sh`: encrypted backup → separate DB → identical fingerprints, 4.2 s total on the demo DB |
| T56 (P1) | Not applicable yet | B2B credit sales deferred (`credit_limit` field exists, no credit sale flow) |
| T57 (P1) | Not applicable yet | subscriptions deferred |
| T58 (P1) | Not applicable yet | loyalty deferred |
| T59 (P2) | Not applicable yet | second company: data model is company-scoped everywhere, but a second company has not been set up or tested |
| T60 (P2) | Not applicable yet | AI assistant not built |
