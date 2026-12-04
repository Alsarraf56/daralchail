# KNOWN_LIMITATIONS

1. **No real payment, courier, SMS/e-mail or bank integration.** Payments run through a sandbox provider that is visibly
   labelled and disabled in production. Notifications are recorded in the outbox log, not delivered.
2. **Ledger is not an audited accounting product** and deviates from the spec's preferred Odoo core (ARCHITECTURE.md §2).
3. **Legal pages, company legal data and tax settings are placeholders pending approval.**
4. P0 parts not built yet: favourites UI, address book, reorder, manual order form, payment links, purchase requests/RFQ,
   supplier returns, landed costs, cash-flow and bank-reconciliation reports, saved report views/schedules, global admin search
   beyond orders, drag-and-drop CMS ordering, document attachments UI. See REQUIREMENTS_TRACEABILITY.md (Partial rows).
5. P1/P2 not built: CRM/loyalty, subscriptions, bundles, B2B credit, HR/payroll, supplier portal uploads, AI assistant,
   multi-company switching.
6. Performance measured only on a 4-vCPU development container (UAT_RESULTS.md §T54). Must be re-measured on production
   hardware; 20 concurrent admin users not load-tested.
7. Accessibility verified by automated axe-core scans and a scripted keyboard journey; a manual screen-reader test and
   real-device tests are still needed.
8. Search uses PostgreSQL with Arabic normalisation and a synonym table; typo tolerance is limited. A search engine may be
   needed above ~100k SKUs.
9. Single company configured; the schema is company-scoped but multi-company has not been exercised (T59).
10. Session cart for guests; logged-in carts are not synced across devices.
11. Uploaded files are not virus-scanned.
12. The demo catalogue (`seed_demo`) is sample data for development/staging only and is labelled as such on every page.
13. **Uploaded media on Render are stored on the instance disk** and are lost on each redeploy until a persistent disk or
    object storage is approved.
14. The site is an installable PWA (manifest, service worker, offline page). Push notifications are not sent yet (no
    subscription storage or VAPID keys); iPhone supports web push only for the app added to the home screen (iOS 16.4+).
