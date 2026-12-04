# User guide — Dar Al Chail (English)

## Customers (storefront)

* Open `daralchail.com/en/` (English) or `/ar/` (Arabic). The language link in the header switches language on the same page.
* **Find products**: type a name, brand, barcode or SKU in the search box (Arabic spelling variants such as أ/ا and ة/ه are
  matched). Use the category bar, the filters (price, brand, availability, made in Kuwait, unit) and sorting.
* **Choose the unit**: piece, pack or carton. The unit price is shown so you can compare. Add to cart.
* **Cart**: change quantity, remove items, choose your area to see the delivery fee, apply a coupon. Prices, delivery and
  totals are always recalculated by the server. A minimum order value applies.
* **Checkout**: as a guest or with an account. Enter name, phone, Kuwait address (area, block, street, avenue, building,
  floor, flat), optional delivery slot and notes, accept the terms. Marketing messages are a separate, optional choice.
  You are sent to the secure payment page; card details are never entered on or stored by our site.
* **After payment**: the order page shows the status. If payment failed you can retry from the same page.
  Keep the order link: guest orders open only from the browser that placed them or the link sent to you.
* **Account**: order history, invoices (PDF), returns and data-export/deletion requests.
* **Returns**: from the order page choose the lines and quantities, give a reason, and follow the status. Refunds go back to
  the original payment method after inspection.

## Staff (admin panel `/admin-panel/`)

1. **Sign in** with your username and password, then the 6-digit code from your authenticator app (Google Authenticator,
   Microsoft Authenticator, 1Password…). On first sign-in you scan a QR code. After 5 wrong passwords the account is locked for
   15 minutes. Never share your password or code; the system never asks for them by e-mail.
2. **Dashboard**: today's orders, paid/failed payments, orders needing resolution, items awaiting your approval and, for
   finance roles, ledger figures. You only see menus your role allows.
3. **Lists** (orders, shipments, customers, purchase orders, bills, vendor payments, suppliers, bank accounts, transfers,
   counts, adjustments, returns, refunds, journals, periods, tax rules, margin exceptions, audit): search, filter, open a record,
   and use the action buttons. Buttons appear only if you may use them; the system checks again on the server. Export to CSV
   needs export permission and is recorded in the audit log.
4. **Approvals (maker/checker)**: the person who creates a PO, journal, payment, refund, bank-account change, tax rule, margin
   exception or stock adjustment cannot approve it. Approval limits per role are in Settings.
5. **Orders and delivery**: confirm → pick → pack (print the packing list) → ship (carrier or manual) → delivered. The invoice
   is issued automatically at delivery. Failed delivery can be retried or returned to stock.
6. **Purchasing**: create PO (New → PO) → submit → approve (by an authorised person) → send → receive goods (partial allowed,
   with lot/expiry) → enter the vendor bill → 3-way match → pay (maker/checker, bank reference required).
7. **Stock**: transfers between warehouses (dispatch and receive), cycle counts (variance needs approval), adjustments with a
   reason. Stock is never edited directly.
8. **Imports**: download the template, fill it in (UTF-8 CSV or XLSX), upload, review the validation report (row-by-row errors),
   then commit. Quantity imports need inventory permission.
9. **Reports**: choose the report and period; export CSV/XLSX if permitted. Financial reports use posted entries only.
10. **Settings**: business settings (reservation time, minimum order, delivery tiers, approval limits, margin policy). Each change
    is versioned and audited.
11. **Users**: invite a user (a one-time temporary password is shown only to you; give it to them in person or by a secure
    channel), assign roles (conflicting roles need an owner override), deactivate leavers (their sessions end immediately).
12. **Content (CMS)**: edit home-page blocks in Arabic and English, save as draft, publish now or schedule, roll back to a
    previous version.
13. **Master data** (categories, brands, products, SKUs, suppliers, warehouses, zones, slots, carriers, price lists, coupons,
    accounts) is edited in `/django-admin/` with the same permissions and audit.

## Getting help

Every error message shows a reference code. Give that code to the technical administrator; it links to the exact log entry.
