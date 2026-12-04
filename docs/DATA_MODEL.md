# DATA_MODEL — Dar Al Chail

_Generated from the Django models by `scripts/gen_docs.py`. Do not edit by hand._
90 models in 18 modules.

## Entity-relationship diagram (foreign keys)

```mermaid
erDiagram
    Currency ||--o{ Company : "currency"
    Company ||--o{ Setting : "company"
    User ||--o{ Setting : "created_by"
    User ||--o{ AuditEvent : "actor"
    Company ||--o{ AuditEvent : "company"
    Company ||--o{ Sequence : "company"
    Company ||--o{ Attachment : "company"
    User ||--o{ Attachment : "uploaded_by"
    Company ||--o{ User : "company"
    Supplier ||--o{ User : "supplier"
    Carrier ||--o{ User : "carrier"
    User ||--o{ UserRole : "user"
    Role ||--o{ UserRole : "role"
    Company ||--o{ UserRole : "company"
    Warehouse ||--o{ UserRole : "warehouse"
    User ||--o{ UserRole : "granted_by"
    User ||--o{ UserRole : "sod_override_approved_by"
    Company ||--o{ Category : "company"
    Category ||--o{ Category : "parent"
    Company ||--o{ Brand : "company"
    Company ||--o{ Product : "company"
    Category ||--o{ Product : "category"
    Brand ||--o{ Product : "brand"
    Company ||--o{ SlugRedirect : "company"
    Product ||--o{ SlugRedirect : "product"
    Company ||--o{ SKU : "company"
    Product ||--o{ SKU : "product"
    TaxClass ||--o{ SKU : "tax_class"
    SKU ||--o{ SellUnit : "sku"
    Company ||--o{ Barcode : "company"
    SellUnit ||--o{ Barcode : "sell_unit"
    Product ||--o{ ProductMedia : "product"
    Product ||--o{ Review : "product"
    Customer ||--o{ Review : "customer"
    OrderLine ||--o{ Review : "order_line"
    Company ||--o{ PriceList : "company"
    Customer ||--o{ PriceList : "customer"
    Currency ||--o{ PriceList : "currency"
    PriceList ||--o{ PriceListItem : "price_list"
    SellUnit ||--o{ PriceListItem : "sell_unit"
    PriceListItem ||--o{ PriceHistory : "item"
    User ||--o{ PriceHistory : "changed_by"
    MarginException ||--o{ PriceHistory : "margin_exception"
    SKU ||--o{ MarginException : "sku"
    User ||--o{ MarginException : "requested_by"
    User ||--o{ MarginException : "approved_by"
    Company ||--o{ Coupon : "company"
    Supplier ||--o{ Coupon : "supplier_funded_by"
    User ||--o{ Coupon : "created_by"
    Coupon ||--o{ CouponRedemption : "coupon"
    Order ||--o{ CouponRedemption : "order"
    Customer ||--o{ CouponRedemption : "customer"
    Company ||--o{ TaxClass : "company"
    Company ||--o{ TaxRule : "company"
    TaxClass ||--o{ TaxRule : "tax_class"
    User ||--o{ TaxRule : "proposed_by"
    User ||--o{ TaxRule : "approved_by"
    Company ||--o{ Warehouse : "company"
    Warehouse ||--o{ Location : "warehouse"
    Company ||--o{ Lot : "company"
    SKU ||--o{ Lot : "sku"
    Supplier ||--o{ Lot : "supplier"
    Company ||--o{ StockMove : "company"
    SKU ||--o{ StockMove : "sku"
    Location ||--o{ StockMove : "location"
    Lot ||--o{ StockMove : "lot"
    User ||--o{ StockMove : "created_by"
    SKU ||--o{ StockQuant : "sku"
    Location ||--o{ StockQuant : "location"
    Lot ||--o{ StockQuant : "lot"
    SKU ||--o{ StockLevel : "sku"
    Warehouse ||--o{ StockLevel : "warehouse"
    Company ||--o{ Valuation : "company"
    SKU ||--o{ Valuation : "sku"
    Company ||--o{ Reservation : "company"
    SKU ||--o{ Reservation : "sku"
    Warehouse ||--o{ Reservation : "warehouse"
    OrderLine ||--o{ Reservation : "order_line"
    Company ||--o{ Transfer : "company"
    Warehouse ||--o{ Transfer : "source"
    Warehouse ||--o{ Transfer : "destination"
    User ||--o{ Transfer : "created_by"
    User ||--o{ Transfer : "received_by"
    Transfer ||--o{ TransferLine : "transfer"
    SKU ||--o{ TransferLine : "sku"
    Company ||--o{ CycleCount : "company"
    Warehouse ||--o{ CycleCount : "warehouse"
    User ||--o{ CycleCount : "created_by"
    User ||--o{ CycleCount : "approved_by"
    CycleCount ||--o{ CycleCountLine : "count"
    SKU ||--o{ CycleCountLine : "sku"
    Location ||--o{ CycleCountLine : "location"
    Lot ||--o{ CycleCountLine : "lot"
    Company ||--o{ StockAdjustment : "company"
    Warehouse ||--o{ StockAdjustment : "warehouse"
    User ||--o{ StockAdjustment : "requested_by"
    User ||--o{ StockAdjustment : "approved_by"
    StockAdjustment ||--o{ StockAdjustmentLine : "adjustment"
    SKU ||--o{ StockAdjustmentLine : "sku"
    Location ||--o{ StockAdjustmentLine : "location"
    Company ||--o{ Supplier : "company"
    Currency ||--o{ Supplier : "currency"
    Supplier ||--o{ SupplierBankAccount : "supplier"
    User ||--o{ SupplierBankAccount : "proposed_by"
    User ||--o{ SupplierBankAccount : "approved_by"
    Supplier ||--o{ SupplierProduct : "supplier"
    SKU ||--o{ SupplierProduct : "sku"
    Currency ||--o{ SupplierProduct : "currency"
    Supplier ||--o{ SupplierAvailability : "supplier"
    SKU ||--o{ SupplierAvailability : "sku"
    Company ||--o{ PurchaseOrder : "company"
    Supplier ||--o{ PurchaseOrder : "supplier"
    Warehouse ||--o{ PurchaseOrder : "warehouse"
    Currency ||--o{ PurchaseOrder : "currency"
    User ||--o{ PurchaseOrder : "created_by"
    User ||--o{ PurchaseOrder : "approved_by"
    PurchaseOrder ||--o{ POLine : "po"
    SKU ||--o{ POLine : "sku"
    Company ||--o{ Receipt : "company"
    PurchaseOrder ||--o{ Receipt : "po"
    Warehouse ||--o{ Receipt : "warehouse"
    User ||--o{ Receipt : "received_by"
    Receipt ||--o{ ReceiptLine : "receipt"
    POLine ||--o{ ReceiptLine : "po_line"
    Lot ||--o{ ReceiptLine : "lot"
    Company ||--o{ VendorBill : "company"
    Supplier ||--o{ VendorBill : "supplier"
    PurchaseOrder ||--o{ VendorBill : "po"
    User ||--o{ VendorBill : "variance_approved_by"
    User ||--o{ VendorBill : "created_by"
    User ||--o{ VendorBill : "posted_by"
    VendorBill ||--o{ VendorBillLine : "bill"
    POLine ||--o{ VendorBillLine : "po_line"
    Company ||--o{ VendorPayment : "company"
    VendorBill ||--o{ VendorPayment : "bill"
    SupplierBankAccount ||--o{ VendorPayment : "bank_account"
    User ||--o{ VendorPayment : "proposed_by"
    User ||--o{ VendorPayment : "approved_by"
    Company ||--o{ Customer : "company"
    User ||--o{ Customer : "user"
    Customer ||--o{ Address : "customer"
    DeliveryZone ||--o{ Address : "zone"
    Company ||--o{ Cart : "company"
    Customer ||--o{ Cart : "customer"
    Cart ||--o{ CartLine : "cart"
    SellUnit ||--o{ CartLine : "sell_unit"
    Customer ||--o{ Wishlist : "customer"
    Product ||--o{ Wishlist : "product"
    Company ||--o{ Order : "company"
    Customer ||--o{ Order : "customer"
    Currency ||--o{ Order : "currency"
    DeliveryZone ||--o{ Order : "zone"
    User ||--o{ Order : "created_by"
    Order ||--o{ OrderLine : "order"
    SKU ||--o{ OrderLine : "sku"
    SellUnit ||--o{ OrderLine : "sell_unit"
    Order ||--o{ OrderEvent : "order"
    User ||--o{ OrderEvent : "actor"
    Company ||--o{ Invoice : "company"
    Order ||--o{ Invoice : "order"
    Shipment ||--o{ Invoice : "shipment"
    Currency ||--o{ Invoice : "currency"
    Invoice ||--o{ InvoiceLine : "invoice"
    OrderLine ||--o{ InvoiceLine : "order_line"
    Company ||--o{ CreditNote : "company"
    Invoice ||--o{ CreditNote : "invoice"
    ReturnRequest ||--o{ CreditNote : "return_request"
    Company ||--o{ PaymentAttempt : "company"
    Order ||--o{ PaymentAttempt : "order"
    Company ||--o{ Refund : "company"
    Order ||--o{ Refund : "order"
    PaymentAttempt ||--o{ Refund : "attempt"
    CreditNote ||--o{ Refund : "credit_note"
    User ||--o{ Refund : "requested_by"
    User ||--o{ Refund : "approved_by"
    Company ||--o{ Settlement : "company"
    User ||--o{ Settlement : "imported_by"
    Settlement ||--o{ SettlementLine : "settlement"
    PaymentAttempt ||--o{ SettlementLine : "attempt"
    PaymentAttempt ||--o{ Dispute : "attempt"
    Company ||--o{ DeliveryZone : "company"
    Company ||--o{ SlotTemplate : "company"
    Company ||--o{ Holiday : "company"
    SlotTemplate ||--o{ SlotBooking : "template"
    Company ||--o{ Carrier : "company"
    Company ||--o{ Shipment : "company"
    Order ||--o{ Shipment : "order"
    Warehouse ||--o{ Shipment : "warehouse"
    Carrier ||--o{ Shipment : "carrier"
    User ||--o{ Shipment : "agent"
    Shipment ||--o{ ShipmentLine : "shipment"
    OrderLine ||--o{ ShipmentLine : "order_line"
    Reservation ||--o{ ShipmentLine : "reservation"
    Carrier ||--o{ CarrierEvent : "carrier"
    Company ||--o{ ReturnRequest : "company"
    Order ||--o{ ReturnRequest : "order"
    Invoice ||--o{ ReturnRequest : "invoice"
    User ||--o{ ReturnRequest : "requested_by"
    User ||--o{ ReturnRequest : "decided_by"
    User ||--o{ ReturnRequest : "inspected_by"
    ReturnRequest ||--o{ ReturnLine : "request"
    InvoiceLine ||--o{ ReturnLine : "invoice_line"
    Company ||--o{ Account : "company"
    Account ||--o{ Account : "parent"
    Company ||--o{ AccountMapping : "company"
    Account ||--o{ AccountMapping : "account"
    Company ||--o{ FiscalPeriod : "company"
    User ||--o{ FiscalPeriod : "closed_by"
    User ||--o{ FiscalPeriod : "reopened_by"
    Company ||--o{ JournalEntry : "company"
    FiscalPeriod ||--o{ JournalEntry : "period"
    User ||--o{ JournalEntry : "created_by"
    User ||--o{ JournalEntry : "approved_by"
    User ||--o{ JournalEntry : "posted_by"
    JournalEntry ||--o{ JournalEntry : "reversal_of"
    JournalEntry ||--o{ JournalLine : "entry"
    Account ||--o{ JournalLine : "account"
    Company ||--o{ Page : "company"
    Page ||--o{ PageVersion : "page"
    User ||--o{ PageVersion : "created_by"
    User ||--o{ PageVersion : "published_by"
    Company ||--o{ Redirect : "company"
    Company ||--o{ SiteFlag : "company"
    Company ||--o{ ImportJob : "company"
    Warehouse ||--o{ ImportJob : "warehouse"
    StockAdjustment ||--o{ ImportJob : "adjustment"
    User ||--o{ ImportJob : "created_by"
```


Money is stored as `NUMERIC(18,3)` (KWD has 3 decimals); floats are never used for money. Quantities of stock are integers in
the SKU's base unit. Card numbers (PAN) and CVV are never stored: no model has a field for them.

Database-level protections (migrations): posted journal entries/lines are immutable (PostgreSQL triggers); stock quants cannot
go negative (CHECK); journal source keys are unique (idempotent posting); audit events are append-only.

## core

### `core.Currency` — table `core_currency`

| field | type | null | notes |
|---|---|---|---|
| code | varchar(3) |  |  |
| name_ar | varchar(60) |  |  |
| name_en | varchar(60) |  |  |
| precision | PositiveSmallIntegerField |  |  |
| active | BooleanField |  |  |

### `core.Company` — table `core_company`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| code | varchar(20) |  | unique |
| legal_name_ar | varchar(200) |  |  |
| legal_name_en | varchar(200) |  |  |
| commercial_license_no | varchar(60) |  |  |
| tax_registration_no | varchar(60) |  |  |
| legal_data_approved | BooleanField |  |  |
| country | varchar(2) |  |  |
| timezone | varchar(40) |  |  |
| currency | FK→core.Currency |  | indexed |
| address_ar | TextField |  |  |
| address_en | TextField |  |  |
| phone | varchar(30) |  |  |
| email | varchar(254) |  |  |
| created_at | DateTimeField |  |  |

### `core.Setting` — table `core_setting`

Versioned configuration (CFG-01). Each change is a new row; the latest effective row wins.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company | yes | indexed |
| key | varchar(100) |  | indexed |
| value | JSONField |  |  |
| effective_from | DateTimeField |  |  |
| version | PositiveIntegerField |  |  |
| reason | varchar(300) |  |  |
| created_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |

Constraints: `uniq_setting_version`

### `core.AuditEvent` — table `core_auditevent`

Append-only (DB trigger). SEC-01.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| at | DateTimeField |  | indexed |
| actor | FK→iam.User | yes | indexed |
| actor_label | varchar(150) |  |  |
| company | FK→core.Company | yes | indexed |
| object_type | varchar(60) |  | indexed |
| object_id | varchar(64) |  | indexed |
| action | varchar(60) |  | indexed |
| outcome | varchar(10) |  |  |
| reason | varchar(500) |  |  |
| before | JSONField | yes |  |
| after | JSONField | yes |  |
| correlation_id | varchar(64) |  |  |
| ip | GenericIPAddressField | yes |  |

### `core.Sequence` — table `core_sequence`

Gap-free document numbering, locked with SELECT FOR UPDATE.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(30) |  |  |
| prefix | varchar(20) |  |  |
| next_value | PositiveBigIntegerField |  |  |
| padding | PositiveSmallIntegerField |  |  |

Constraints: `uniq_sequence`

### `core.OutboxEvent` — table `core_outboxevent`

Transactional outbox (ARC-02). Written in the same DB transaction as the business change.

| field | type | null | notes |
|---|---|---|---|
| id | UUIDField |  |  |
| topic | varchar(80) |  | indexed |
| payload | JSONField |  |  |
| status | varchar(10) |  | choices: pending, done, failed, dead; indexed |
| attempts | PositiveSmallIntegerField |  |  |
| max_attempts | PositiveSmallIntegerField |  |  |
| next_attempt_at | DateTimeField | yes |  |
| last_error | TextField |  |  |
| dedupe_key | varchar(200) | yes | unique |
| created_at | DateTimeField |  |  |
| processed_at | DateTimeField | yes |  |

### `core.Attachment` — table `core_attachment`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| object_type | varchar(60) |  |  |
| object_id | varchar(64) |  |  |
| file | FileField |  |  |
| original_name | varchar(255) |  |  |
| content_type | varchar(100) |  |  |
| size | PositiveIntegerField |  |  |
| sha256 | varchar(64) |  |  |
| uploaded_by | FK→iam.User |  | indexed |
| uploaded_at | DateTimeField |  |  |

## iam

### `iam.User` — table `iam_user`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| password | varchar(128) |  |  |
| last_login | DateTimeField | yes |  |
| is_superuser | BooleanField |  |  |
| username | varchar(150) |  | unique |
| first_name | varchar(150) |  |  |
| last_name | varchar(150) |  |  |
| email | varchar(254) |  |  |
| is_staff | BooleanField |  |  |
| is_active | BooleanField |  |  |
| date_joined | DateTimeField |  |  |
| company | FK→core.Company | yes | indexed |
| phone | varchar(30) |  |  |
| preferred_lang | varchar(2) |  |  |
| mfa_enabled | BooleanField |  |  |
| mfa_secret | varchar(64) |  |  |
| session_version | PositiveIntegerField |  |  |
| supplier | FK→purchasing.Supplier | yes | indexed |
| carrier | FK→shipping.Carrier | yes | indexed |
| deactivated_at | DateTimeField | yes |  |
| deactivation_reason | varchar(300) |  |  |
| groups | M2M→auth.Group | | |
| user_permissions | M2M→auth.Permission | | |

### `iam.Role` — table `iam_role`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| code | varchar(40) |  | unique |
| name_ar | varchar(100) |  |  |
| name_en | varchar(100) |  |  |
| permissions | JSONField |  |  |
| is_system | BooleanField |  |  |

### `iam.UserRole` — table `iam_userrole`

Role grant with scope (company / warehouse).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| user | FK→iam.User |  | indexed |
| role | FK→iam.Role |  | indexed |
| company | FK→core.Company |  | indexed |
| warehouse | FK→inventory.Warehouse | yes | indexed |
| active | BooleanField |  |  |
| granted_by | FK→iam.User | yes | indexed |
| granted_at | DateTimeField |  |  |
| sod_override_approved_by | FK→iam.User | yes | indexed |

Constraints: `uniq_user_role_scope`

## catalog

### `catalog.Category` — table `catalog_category`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| parent | FK→catalog.Category | yes | indexed |
| name_ar | varchar(120) |  |  |
| name_en | varchar(120) |  |  |
| slug | varchar(140) |  | indexed |
| sort | IntegerField |  |  |
| active | BooleanField |  |  |
| target_sku_count | PositiveIntegerField |  |  |
| restricted | BooleanField |  |  |

Constraints: `uniq_category_slug`

### `catalog.Brand` — table `catalog_brand`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| name_ar | varchar(120) |  |  |
| name_en | varchar(120) |  |  |
| origin_country | varchar(2) |  |  |
| made_in_kuwait | BooleanField |  |  |

Constraints: `uniq_brand_name`

### `catalog.Product` — table `catalog_product`

Product template. Variants are SKUs.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| public_id | UUIDField |  | unique |
| name_ar | varchar(200) |  |  |
| name_en | varchar(200) |  |  |
| short_desc_ar | varchar(300) |  |  |
| short_desc_en | varchar(300) |  |  |
| desc_ar | TextField |  |  |
| desc_en | TextField |  |  |
| ingredients_ar | TextField |  |  |
| ingredients_en | TextField |  |  |
| warnings_ar | TextField |  |  |
| warnings_en | TextField |  |  |
| category | FK→catalog.Category |  | indexed |
| brand | FK→catalog.Brand | yes | indexed |
| origin_country | varchar(2) |  |  |
| manufacturer | varchar(150) |  |  |
| agent | varchar(150) |  |  |
| tags | JSONField |  |  |
| status | varchar(10) |  | choices: draft, active, hidden, scheduled, archived; indexed |
| publish_at | DateTimeField | yes |  |
| slug | varchar(200) |  | indexed |
| seo_title_ar | varchar(200) |  |  |
| seo_title_en | varchar(200) |  |  |
| seo_desc_ar | varchar(300) |  |  |
| seo_desc_en | varchar(300) |  |  |
| search_text | TextField |  |  |
| price_from | NUMERIC(18,3) | yes | indexed |
| in_stock | BooleanField |  | indexed |
| created_at | DateTimeField |  |  |
| updated_at | DateTimeField |  |  |
| version | PositiveIntegerField |  |  |
| alternatives | M2M→catalog.Product | | |
| complements | M2M→catalog.Product | | |

Constraints: `uniq_product_slug`

### `catalog.SlugRedirect` — table `catalog_slugredirect`

STO-09: 301 when a product slug changes.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| old_slug | varchar(200) |  | indexed |
| product | FK→catalog.Product |  | indexed |

Constraints: `uniq_old_slug`

### `catalog.SKU` — table `catalog_sku`

Sellable/stockable variant. Base unit is always a single piece; quantities are integers.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| product | FK→catalog.Product |  | indexed |
| code | varchar(60) |  |  |
| external_id | varchar(80) |  |  |
| variant_label_ar | varchar(120) |  |  |
| variant_label_en | varchar(120) |  |  |
| base_uom | varchar(20) |  |  |
| content_label | varchar(40) |  |  |
| weight_kg | NUMERIC(10,3) |  |  |
| length_cm | NUMERIC(8,1) |  |  |
| width_cm | NUMERIC(8,1) |  |  |
| height_cm | NUMERIC(8,1) |  |  |
| tax_class | FK→tax.TaxClass |  | indexed |
| track_lot | BooleanField |  |  |
| track_expiry | BooleanField |  |  |
| reorder_point | PositiveIntegerField |  |  |
| safety_stock | PositiveIntegerField |  |  |
| max_stock | PositiveIntegerField |  |  |
| lead_time_days | PositiveIntegerField |  |  |
| allow_backorder | BooleanField |  |  |
| min_margin | NUMERIC(5,4) | yes |  |
| hazard_class | varchar(40) |  |  |
| active | BooleanField |  |  |
| created_at | DateTimeField |  |  |

Constraints: `uniq_sku_code`

### `catalog.SellUnit` — table `catalog_sellunit`

Unit of sale for a SKU: piece / pack / carton with integer factor of base units (UOM conversion).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| sku | FK→catalog.SKU |  | indexed |
| unit | varchar(10) |  | choices: unit, pack, carton |
| factor | PositiveIntegerField |  |  |
| barcode | varchar(40) |  |  |
| barcode_type | varchar(10) |  |  |
| sellable | BooleanField |  |  |
| purchasable | BooleanField |  |  |
| min_qty | PositiveIntegerField |  |  |
| max_qty | PositiveIntegerField |  |  |

Constraints: `uniq_sellunit`, `sellunit_factor_positive`

### `catalog.Barcode` — table `catalog_barcode`

Unique barcode registry per company (covers sell-unit barcodes and extra/internal codes).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(40) |  |  |
| sell_unit | FK→catalog.SellUnit |  | indexed |

Constraints: `uniq_barcode`

### `catalog.ProductMedia` — table `catalog_productmedia`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| product | FK→catalog.Product |  | indexed |
| image | FileField |  |  |
| image_url | varchar(300) |  |  |
| alt_ar | varchar(200) |  |  |
| alt_en | varchar(200) |  |  |
| sort | IntegerField |  |  |
| licensed | BooleanField |  |  |

### `catalog.Review` — table `catalog_review`

Verified-buyer reviews only (STO-03).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| product | FK→catalog.Product |  | indexed |
| customer | FK→sales.Customer |  | indexed |
| order_line | FK→sales.OrderLine |  | unique |
| rating | PositiveSmallIntegerField |  |  |
| text | TextField |  |  |
| approved | BooleanField |  |  |
| created_at | DateTimeField |  |  |

Constraints: `review_rating_range`

## pricing

### `pricing.PriceList` — table `pricing_pricelist`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| name | varchar(100) |  |  |
| kind | varchar(10) |  | choices: contract, segment, general |
| segment | varchar(30) |  |  |
| customer | FK→sales.Customer | yes | indexed |
| channel | varchar(20) |  |  |
| currency | FK→core.Currency |  | indexed |
| valid_from | DateTimeField |  |  |
| valid_to | DateTimeField | yes |  |
| priority | IntegerField |  |  |
| active | BooleanField |  |  |

### `pricing.PriceListItem` — table `pricing_pricelistitem`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| price_list | FK→pricing.PriceList |  | indexed |
| sell_unit | FK→catalog.SellUnit |  | indexed |
| min_qty | PositiveIntegerField |  |  |
| price | NUMERIC(18,3) |  |  |
| compare_at_price | NUMERIC(18,3) | yes |  |
| updated_at | DateTimeField |  |  |

Constraints: `uniq_price_item`, `price_nonnegative`

### `pricing.PriceHistory` — table `pricing_pricehistory`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| item | FK→pricing.PriceListItem |  | indexed |
| old_price | NUMERIC(18,3) | yes |  |
| new_price | NUMERIC(18,3) |  |  |
| changed_by | FK→iam.User |  | indexed |
| changed_at | DateTimeField |  |  |
| margin_exception | FK→pricing.MarginException | yes | indexed |

### `pricing.MarginException` — table `pricing_marginexception`

Dated approval to sell a SKU below its minimum margin (PRI-03, T11).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| sku | FK→catalog.SKU |  | indexed |
| min_unit_price | NUMERIC(18,3) |  |  |
| reason | varchar(300) |  |  |
| requested_by | FK→iam.User |  | indexed |
| approved_by | FK→iam.User | yes | indexed |
| valid_to | DateTimeField |  |  |
| created_at | DateTimeField |  |  |

### `pricing.Coupon` — table `pricing_coupon`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(40) |  |  |
| kind | varchar(15) |  | choices: percent, amount, free_shipping |
| value | NUMERIC(18,3) |  |  |
| min_basket | NUMERIC(18,3) |  |  |
| max_uses | PositiveIntegerField | yes |  |
| max_uses_per_customer | PositiveIntegerField | yes |  |
| uses_count | PositiveIntegerField |  |  |
| reserved_count | PositiveIntegerField |  |  |
| first_order_only | BooleanField |  |  |
| stackable | BooleanField |  |  |
| priority | IntegerField |  |  |
| valid_from | DateTimeField |  |  |
| valid_to | DateTimeField | yes |  |
| budget | NUMERIC(18,3) | yes |  |
| spent | NUMERIC(18,3) |  |  |
| supplier_funded_by | FK→purchasing.Supplier | yes | indexed |
| active | BooleanField |  |  |
| created_by | FK→iam.User | yes | indexed |

Constraints: `uniq_coupon_code`

### `pricing.CouponRedemption` — table `pricing_couponredemption`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| coupon | FK→pricing.Coupon |  | indexed |
| order | FK→sales.Order |  | indexed |
| customer | FK→sales.Customer | yes | indexed |
| amount | NUMERIC(18,3) |  |  |
| status | varchar(10) |  | choices: reserved, consumed, released |
| created_at | DateTimeField |  |  |

Constraints: `uniq_coupon_order`

## tax

### `tax.TaxClass` — table `tax_taxclass`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(30) |  |  |
| name_ar | varchar(100) |  |  |
| name_en | varchar(100) |  |  |
| treatment | varchar(15) |  | choices: taxable, zero_rated, exempt, out_of_scope |

Constraints: `uniq_taxclass`

### `tax.TaxRule` — table `tax_taxrule`

Dated, versioned tax rule with maker/checker (TAX-01, TAX-03). Kuwait VAT ships DISABLED.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| country | varchar(2) |  |  |
| tax_class | FK→tax.TaxClass |  | indexed |
| name | varchar(100) |  |  |
| status | varchar(10) |  | choices: disabled, active |
| rate | NUMERIC(7,4) |  |  |
| inclusive | BooleanField |  |  |
| rounding | varchar(10) |  | choices: line, invoice |
| applies_to_shipping | BooleanField |  |  |
| valid_from | DateTimeField |  |  |
| valid_to | DateTimeField | yes |  |
| state | varchar(10) |  | choices: proposed, approved, rejected |
| legal_basis | varchar(300) |  |  |
| proposed_by | FK→iam.User |  | indexed |
| approved_by | FK→iam.User | yes | indexed |
| approved_at | DateTimeField | yes |  |
| created_at | DateTimeField |  |  |

Constraints: `taxrule_rate_range`

## inventory

### `inventory.Warehouse` — table `inventory_warehouse`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(20) |  |  |
| name_ar | varchar(100) |  |  |
| name_en | varchar(100) |  |  |
| address | TextField |  |  |
| active | BooleanField |  |  |
| priority | IntegerField |  |  |

Constraints: `uniq_wh_code`

### `inventory.Location` — table `inventory_location`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| warehouse | FK→inventory.Warehouse |  | indexed |
| code | varchar(30) |  |  |
| kind | varchar(12) |  | choices: sellable, receiving, quarantine, damaged, transit |
| aisle | varchar(10) |  |  |
| rack | varchar(10) |  |  |
| bin | varchar(10) |  |  |
| is_default | BooleanField |  |  |

Constraints: `uniq_location`

### `inventory.Lot` — table `inventory_lot`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| code | varchar(60) |  |  |
| expiry_date | DateField | yes |  |
| manufacture_date | DateField | yes |  |
| supplier | FK→purchasing.Supplier | yes | indexed |
| blocked | BooleanField |  |  |
| created_at | DateTimeField |  |  |

Constraints: `uniq_lot`, `lot_expiry_after_mfg`

### `inventory.StockMove` — table `inventory_stockmove`

Append-only stock ledger (DB trigger blocks UPDATE/DELETE). qty is signed, in base units.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| location | FK→inventory.Location |  | indexed |
| lot | FK→inventory.Lot | yes | indexed |
| qty | BigIntegerField |  |  |
| unit_cost | NUMERIC(18,6) |  |  |
| value | NUMERIC(18,3) |  |  |
| move_type | varchar(20) |  | choices: receipt, sale, transfer_out, transfer_in, adjustment, count, opening, damage, return, return_to_supplier, quarantine, re |
| ref_type | varchar(30) |  |  |
| ref_id | varchar(64) |  |  |
| idem_key | varchar(150) | yes | unique |
| reason | varchar(200) |  |  |
| created_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |

Constraints: `move_nonzero`

### `inventory.StockQuant` — table `inventory_stockquant`

Projection of moves per (sku, location, lot). Never negative.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| sku | FK→catalog.SKU |  | indexed |
| location | FK→inventory.Location |  | indexed |
| lot | FK→inventory.Lot | yes | indexed |
| qty | BigIntegerField |  |  |

Constraints: `uniq_quant`, `quant_nonnegative`

### `inventory.StockLevel` — table `inventory_stocklevel`

Lockable per (sku, warehouse) row used for atomic reservation (INV-02).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| sku | FK→catalog.SKU |  | indexed |
| warehouse | FK→inventory.Warehouse |  | indexed |
| on_hand_sellable | BigIntegerField |  |  |
| reserved | BigIntegerField |  |  |

Constraints: `uniq_level`, `level_onhand_nonneg`, `level_reserved_nonneg`

### `inventory.Valuation` — table `inventory_valuation`

Weighted-average cost state per company+SKU (policy pending accountant approval).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| qty | BigIntegerField |  |  |
| value | NUMERIC(18,3) |  |  |

Constraints: `uniq_valuation`, `valuation_qty_nonneg`

### `inventory.Reservation` — table `inventory_reservation`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| warehouse | FK→inventory.Warehouse |  | indexed |
| qty | PositiveBigIntegerField |  |  |
| order_line | FK→sales.OrderLine | yes | indexed |
| status | varchar(10) |  | choices: active, consumed, released, expired; indexed |
| expires_at | DateTimeField | yes |  |
| released_reason | varchar(100) |  |  |
| created_at | DateTimeField |  |  |
| closed_at | DateTimeField | yes |  |

### `inventory.Transfer` — table `inventory_transfer`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| source | FK→inventory.Warehouse |  | indexed |
| destination | FK→inventory.Warehouse |  | indexed |
| status | varchar(12) |  | choices: draft, in_transit, received, cancelled |
| created_by | FK→iam.User |  | indexed |
| received_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |

### `inventory.TransferLine` — table `inventory_transferline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| transfer | FK→inventory.Transfer |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| qty | PositiveBigIntegerField |  |  |
| allocations | JSONField |  |  |

### `inventory.CycleCount` — table `inventory_cyclecount`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| warehouse | FK→inventory.Warehouse |  | indexed |
| blind | BooleanField |  |  |
| status | varchar(10) |  | choices: open, submitted, approved, rejected |
| created_by | FK→iam.User |  | indexed |
| approved_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |

### `inventory.CycleCountLine` — table `inventory_cyclecountline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| count | FK→inventory.CycleCount |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| location | FK→inventory.Location |  | indexed |
| lot | FK→inventory.Lot | yes | indexed |
| expected_qty | BigIntegerField |  |  |
| counted_qty | BigIntegerField | yes |  |

### `inventory.StockAdjustment` — table `inventory_stockadjustment`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| warehouse | FK→inventory.Warehouse |  | indexed |
| kind | varchar(12) |  | choices: opening, adjustment, damage |
| status | varchar(10) |  | choices: draft, approved, rejected |
| reason | varchar(300) |  |  |
| reference | varchar(100) |  |  |
| requested_by | FK→iam.User |  | indexed |
| approved_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |

### `inventory.StockAdjustmentLine` — table `inventory_stockadjustmentline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| adjustment | FK→inventory.StockAdjustment |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| location | FK→inventory.Location |  | indexed |
| lot_code | varchar(60) |  |  |
| expiry_date | DateField | yes |  |
| qty | BigIntegerField |  |  |
| unit_cost | NUMERIC(18,6) |  |  |

## purchasing

### `purchasing.Supplier` — table `purchasing_supplier`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(30) |  |  |
| name_ar | varchar(200) |  |  |
| name_en | varchar(200) |  |  |
| license_no | varchar(60) |  |  |
| address | TextField |  |  |
| contact_name | varchar(120) |  |  |
| phone | varchar(30) |  |  |
| email | varchar(254) |  |  |
| currency | FK→core.Currency |  | indexed |
| payment_terms_days | PositiveSmallIntegerField |  |  |
| credit_limit | NUMERIC(18,3) |  |  |
| lead_time_days | PositiveSmallIntegerField |  |  |
| min_order_value | NUMERIC(18,3) |  |  |
| contract_expiry | DateField | yes |  |
| active | BooleanField |  |  |
| created_at | DateTimeField |  |  |

Constraints: `uniq_supplier_code`

### `purchasing.SupplierBankAccount` — table `purchasing_supplierbankaccount`

Maker/checker controlled (PUR-01, T40).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| supplier | FK→purchasing.Supplier |  | indexed |
| bank_name | varchar(100) |  |  |
| iban | varchar(40) |  |  |
| account_name | varchar(150) |  |  |
| status | varchar(10) |  | choices: pending, approved, rejected, superseded |
| proposed_by | FK→iam.User |  | indexed |
| approved_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |
| decided_at | DateTimeField | yes |  |

### `purchasing.SupplierProduct` — table `purchasing_supplierproduct`

Supplier price list line: cost per BASE unit, effective dated.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| supplier | FK→purchasing.Supplier |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| supplier_sku | varchar(60) |  |  |
| purchase_unit_factor | PositiveIntegerField |  |  |
| moq | PositiveIntegerField |  |  |
| unit_cost | NUMERIC(18,6) |  |  |
| currency | FK→core.Currency |  | indexed |
| valid_from | DateField |  |  |
| valid_to | DateField | yes |  |
| is_default | BooleanField |  |  |

### `purchasing.SupplierAvailability` — table `purchasing_supplieravailability`

Virtual supplier stock (INV-01): NOT owned, never in valuation.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| supplier | FK→purchasing.Supplier |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| qty | PositiveIntegerField |  |  |
| confirmed_at | DateTimeField |  |  |
| lead_time_days | PositiveSmallIntegerField |  |  |

Constraints: `uniq_supplier_avail`

### `purchasing.PurchaseOrder` — table `purchasing_purchaseorder`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| revision | PositiveSmallIntegerField |  |  |
| supplier | FK→purchasing.Supplier |  | indexed |
| warehouse | FK→inventory.Warehouse |  | indexed |
| status | varchar(20) |  | choices: draft, pending_approval, approved, rejected, sent, partially_received, received, closed, cancelled; indexed |
| currency | FK→core.Currency |  | indexed |
| expected_date | DateField | yes |  |
| notes | TextField |  |  |
| total | NUMERIC(18,3) |  |  |
| created_by | FK→iam.User |  | indexed |
| approved_by | FK→iam.User | yes | indexed |
| approved_at | DateTimeField | yes |  |
| rejection_reason | varchar(300) |  |  |
| created_at | DateTimeField |  |  |

Constraints: `uniq_po_number_rev`

### `purchasing.POLine` — table `purchasing_poline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| po | FK→purchasing.PurchaseOrder |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| qty | PositiveBigIntegerField |  |  |
| unit_cost | NUMERIC(18,6) |  |  |
| qty_received | PositiveBigIntegerField |  |  |
| qty_rejected | PositiveBigIntegerField |  |  |
| qty_billed | PositiveBigIntegerField |  |  |

### `purchasing.Receipt` — table `purchasing_receipt`

GRN. supplier_delivery_ref is unique per PO so a re-sent GRN is not booked twice (PUR-03).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| po | FK→purchasing.PurchaseOrder |  | indexed |
| warehouse | FK→inventory.Warehouse |  | indexed |
| supplier_delivery_ref | varchar(60) |  |  |
| received_by | FK→iam.User |  | indexed |
| received_at | DateTimeField |  |  |
| value | NUMERIC(18,3) |  |  |

Constraints: `uniq_grn_ref`

### `purchasing.ReceiptLine` — table `purchasing_receiptline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| receipt | FK→purchasing.Receipt |  | indexed |
| po_line | FK→purchasing.POLine |  | indexed |
| qty_accepted | PositiveBigIntegerField |  |  |
| qty_rejected | PositiveBigIntegerField |  |  |
| reject_reason | varchar(200) |  |  |
| lot | FK→inventory.Lot | yes | indexed |
| unit_cost | NUMERIC(18,6) |  |  |

### `purchasing.VendorBill` — table `purchasing_vendorbill`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| supplier | FK→purchasing.Supplier |  | indexed |
| supplier_invoice_ref | varchar(60) |  |  |
| po | FK→purchasing.PurchaseOrder |  | indexed |
| bill_date | DateField |  |  |
| due_date | DateField |  |  |
| status | varchar(15) |  | choices: draft, variance, matched, posted, partially_paid, paid, cancelled; indexed |
| subtotal | NUMERIC(18,3) |  |  |
| tax | NUMERIC(18,3) |  |  |
| total | NUMERIC(18,3) |  |  |
| amount_paid | NUMERIC(18,3) |  |  |
| match_result | JSONField |  |  |
| variance_approved_by | FK→iam.User | yes | indexed |
| variance_reason | varchar(300) |  |  |
| created_by | FK→iam.User |  | indexed |
| posted_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |

Constraints: `uniq_supplier_bill_ref`, `bill_not_overpaid`

### `purchasing.VendorBillLine` — table `purchasing_vendorbillline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| bill | FK→purchasing.VendorBill |  | indexed |
| po_line | FK→purchasing.POLine |  | indexed |
| qty | PositiveBigIntegerField |  |  |
| unit_cost | NUMERIC(18,6) |  |  |
| tax | NUMERIC(18,3) |  |  |

### `purchasing.VendorPayment` — table `purchasing_vendorpayment`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| bill | FK→purchasing.VendorBill |  | indexed |
| amount | NUMERIC(18,3) |  |  |
| bank_account | FK→purchasing.SupplierBankAccount |  | indexed |
| status | varchar(10) |  | choices: proposed, approved, paid, rejected |
| proposed_by | FK→iam.User |  | indexed |
| approved_by | FK→iam.User | yes | indexed |
| paid_reference | varchar(60) |  |  |
| created_at | DateTimeField |  |  |

Constraints: `vpay_positive`

## sales

### `sales.Customer` — table `sales_customer`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| user | FK→iam.User | yes | unique |
| name | varchar(150) |  |  |
| phone | varchar(30) |  |  |
| email | varchar(254) |  |  |
| segment | varchar(10) |  | choices: retail, wholesale, b2b |
| locale | varchar(2) |  |  |
| is_guest | BooleanField |  |  |
| marketing_consent | BooleanField |  |  |
| marketing_consent_at | DateTimeField | yes |  |
| tax_status | varchar(20) |  |  |
| tax_number | varchar(40) |  |  |
| erasure_requested_at | DateTimeField | yes |  |
| created_at | DateTimeField |  |  |

### `sales.Address` — table `sales_address`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| customer | FK→sales.Customer |  | indexed |
| label | varchar(40) |  |  |
| country | varchar(2) |  |  |
| zone | FK→shipping.DeliveryZone |  | indexed |
| block | varchar(20) |  |  |
| street | varchar(100) |  |  |
| avenue | varchar(60) |  |  |
| building | varchar(40) |  |  |
| floor | varchar(10) |  |  |
| apartment | varchar(10) |  |  |
| notes | varchar(300) |  |  |
| is_default | BooleanField |  |  |

### `sales.Cart` — table `sales_cart`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| token | UUIDField |  | unique |
| customer | FK→sales.Customer | yes | indexed |
| coupon_codes | JSONField |  |  |
| updated_at | DateTimeField |  |  |
| created_at | DateTimeField |  |  |

### `sales.CartLine` — table `sales_cartline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| cart | FK→sales.Cart |  | indexed |
| sell_unit | FK→catalog.SellUnit |  | indexed |
| qty | PositiveIntegerField |  |  |

Constraints: `uniq_cart_line`

### `sales.Wishlist` — table `sales_wishlist`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| customer | FK→sales.Customer |  | indexed |
| product | FK→catalog.Product |  | indexed |
| list_name | varchar(40) |  |  |

Constraints: `uniq_wishlist`

### `sales.Order` — table `sales_order`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| public_id | UUIDField |  | unique |
| access_token | UUIDField |  |  |
| customer | FK→sales.Customer |  | indexed |
| channel | varchar(10) |  | choices: web, manual, phone, whatsapp, b2b |
| status | varchar(10) |  | choices: draft, pending, confirmed, processing, completed, cancelled; indexed |
| payment_status | varchar(20) |  | choices: unpaid, pending, authorized, captured, failed, partially_refunded, refunded, chargeback; indexed |
| fulfillment_status | varchar(12) |  | choices: unallocated, reserved, picking, packed, dispatched, delivered, failed, returned; indexed |
| currency | FK→core.Currency |  | indexed |
| subtotal | NUMERIC(18,3) |  |  |
| discount_total | NUMERIC(18,3) |  |  |
| shipping_fee | NUMERIC(18,3) |  |  |
| shipping_tax | NUMERIC(18,3) |  |  |
| tax_total | NUMERIC(18,3) |  |  |
| total | NUMERIC(18,3) |  |  |
| amount_paid | NUMERIC(18,3) |  |  |
| amount_refunded | NUMERIC(18,3) |  |  |
| advance_applied | NUMERIC(18,3) |  |  |
| contact_name | varchar(150) |  |  |
| contact_phone | varchar(30) |  |  |
| contact_email | varchar(254) |  |  |
| address | JSONField |  |  |
| zone | FK→shipping.DeliveryZone |  | indexed |
| slot | JSONField | yes |  |
| notes | varchar(500) |  |  |
| weight_kg | NUMERIC(10,3) |  |  |
| shipping_rule | varchar(60) |  |  |
| idempotency_key | varchar(80) |  |  |
| terms_version | varchar(20) |  |  |
| terms_accepted_at | DateTimeField | yes |  |
| created_by | FK→iam.User | yes | indexed |
| needs_resolution | BooleanField |  |  |
| resolution_reason | varchar(200) |  |  |
| created_at | DateTimeField |  | indexed |
| confirmed_at | DateTimeField | yes |  |
| completed_at | DateTimeField | yes |  |
| cancelled_at | DateTimeField | yes |  |

Constraints: `uniq_order_number`, `uniq_order_idem`, `order_refund_le_paid`

### `sales.OrderLine` — table `sales_orderline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| order | FK→sales.Order |  | indexed |
| sku | FK→catalog.SKU |  | indexed |
| sell_unit | FK→catalog.SellUnit |  | indexed |
| name_ar | varchar(250) |  |  |
| name_en | varchar(250) |  |  |
| unit | varchar(10) |  |  |
| factor | PositiveIntegerField |  |  |
| qty | PositiveIntegerField |  |  |
| qty_base | PositiveBigIntegerField |  |  |
| list_price | NUMERIC(18,3) |  |  |
| price_source | varchar(60) |  |  |
| discount | NUMERIC(18,3) |  |  |
| net_amount | NUMERIC(18,3) |  |  |
| tax_amount | NUMERIC(18,3) |  |  |
| tax_snapshot | JSONField |  |  |
| gross_amount | NUMERIC(18,3) |  |  |
| cost_snapshot | NUMERIC(18,6) |  |  |
| cogs_actual | NUMERIC(18,3) |  |  |
| qty_base_delivered | PositiveBigIntegerField |  |  |

Constraints: `orderline_qty_positive`

### `sales.OrderEvent` — table `sales_orderevent`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| order | FK→sales.Order |  | indexed |
| at | DateTimeField |  |  |
| actor | FK→iam.User | yes | indexed |
| field | varchar(20) |  |  |
| from_value | varchar(20) |  |  |
| to_value | varchar(20) |  |  |
| reason | varchar(300) |  |  |
| override | BooleanField |  |  |

### `sales.Invoice` — table `sales_invoice`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| order | FK→sales.Order |  | indexed |
| shipment | FK→shipping.Shipment | yes | unique |
| status | varchar(20) |  | choices: draft, posted, partially_credited, credited |
| issued_at | DateTimeField | yes |  |
| currency | FK→core.Currency |  | indexed |
| customer_snapshot | JSONField |  |  |
| company_snapshot | JSONField |  |  |
| subtotal | NUMERIC(18,3) |  |  |
| discount_total | NUMERIC(18,3) |  |  |
| shipping_fee | NUMERIC(18,3) |  |  |
| tax_total | NUMERIC(18,3) |  |  |
| total | NUMERIC(18,3) |  |  |

Constraints: `uniq_invoice_number`

### `sales.InvoiceLine` — table `sales_invoiceline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| invoice | FK→sales.Invoice |  | indexed |
| order_line | FK→sales.OrderLine |  | indexed |
| name_ar | varchar(250) |  |  |
| name_en | varchar(250) |  |  |
| unit | varchar(10) |  |  |
| factor | PositiveIntegerField |  |  |
| qty_base | PositiveBigIntegerField |  |  |
| unit_price | NUMERIC(18,3) |  |  |
| discount | NUMERIC(18,3) |  |  |
| net_amount | NUMERIC(18,3) |  |  |
| tax_amount | NUMERIC(18,3) |  |  |
| tax_snapshot | JSONField |  |  |
| gross_amount | NUMERIC(18,3) |  |  |
| cogs | NUMERIC(18,3) |  |  |
| returned_qty_base | PositiveBigIntegerField |  |  |
| pending_return_qty_base | PositiveBigIntegerField |  |  |

Constraints: `invline_return_bounded`

### `sales.CreditNote` — table `sales_creditnote`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| invoice | FK→sales.Invoice |  | indexed |
| return_request | FK→returns.ReturnRequest | yes | unique |
| reason | varchar(300) |  |  |
| net_amount | NUMERIC(18,3) |  |  |
| tax_amount | NUMERIC(18,3) |  |  |
| total | NUMERIC(18,3) |  |  |
| issued_at | DateTimeField |  |  |
| lines | JSONField |  |  |

Constraints: `uniq_credit_number`

## payments

### `payments.PaymentAttempt` — table `payments_paymentattempt`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| order | FK→sales.Order |  | indexed |
| provider | varchar(20) |  |  |
| public_id | UUIDField |  | unique |
| idempotency_key | varchar(100) |  | unique |
| provider_ref | varchar(100) | yes |  |
| amount | NUMERIC(18,3) |  |  |
| currency | varchar(3) |  |  |
| method | varchar(20) |  |  |
| status | varchar(12) |  | choices: created, pending, authorized, captured, failed, expired, mismatch, cancelled; indexed |
| redirect_url | varchar(500) |  |  |
| verified_amount | NUMERIC(18,3) | yes |  |
| verified_currency | varchar(3) |  |  |
| last_error | varchar(300) |  |  |
| created_at | DateTimeField |  |  |
| captured_at | DateTimeField | yes |  |
| last_checked_at | DateTimeField | yes |  |

Constraints: `uniq_provider_ref`, `attempt_amount_positive`

### `payments.GatewayEvent` — table `payments_gatewayevent`

Webhook inbox. (provider, event_id) unique → processed at most once (T05).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| provider | varchar(20) |  |  |
| event_id | varchar(120) |  |  |
| event_type | varchar(60) |  |  |
| provider_ref | varchar(100) |  |  |
| payload | JSONField |  |  |
| signature_valid | BooleanField |  |  |
| status | varchar(10) |  | choices: received, processed, ignored, rejected, failed, dead |
| attempts | PositiveSmallIntegerField |  |  |
| error | varchar(300) |  |  |
| received_at | DateTimeField |  |  |
| processed_at | DateTimeField | yes |  |

Constraints: `uniq_gateway_event`

### `payments.Refund` — table `payments_refund`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| order | FK→sales.Order |  | indexed |
| attempt | FK→payments.PaymentAttempt |  | indexed |
| kind | varchar(10) |  | choices: advance, return |
| credit_note | FK→sales.CreditNote | yes | indexed |
| amount | NUMERIC(18,3) |  |  |
| status | varchar(10) |  | choices: requested, approved, pending, succeeded, failed, rejected; indexed |
| reason | varchar(300) |  |  |
| idempotency_key | varchar(100) |  | unique |
| provider_ref | varchar(100) |  |  |
| provider_attempts | PositiveSmallIntegerField |  |  |
| last_error | varchar(300) |  |  |
| requested_by | FK→iam.User | yes | indexed |
| approved_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |
| completed_at | DateTimeField | yes |  |

Constraints: `refund_positive`

### `payments.Settlement` — table `payments_settlement`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| provider | varchar(20) |  |  |
| payout_reference | varchar(100) |  |  |
| payout_date | DateField |  |  |
| gross | NUMERIC(18,3) |  |  |
| fees | NUMERIC(18,3) |  |  |
| refunds | NUMERIC(18,3) |  |  |
| net | NUMERIC(18,3) |  |  |
| file_sha256 | varchar(64) |  |  |
| status | varchar(12) |  | choices: imported, reconciled, variance |
| imported_by | FK→iam.User |  | indexed |
| created_at | DateTimeField |  |  |

Constraints: `uniq_settlement_ref`

### `payments.SettlementLine` — table `payments_settlementline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| settlement | FK→payments.Settlement |  | indexed |
| kind | varchar(12) |  |  |
| provider_ref | varchar(100) |  |  |
| attempt | FK→payments.PaymentAttempt | yes | indexed |
| gross | NUMERIC(18,3) |  |  |
| fee | NUMERIC(18,3) |  |  |
| net | NUMERIC(18,3) |  |  |
| matched | BooleanField |  |  |
| note | varchar(200) |  |  |

Constraints: `uniq_settlement_line`

### `payments.Dispute` — table `payments_dispute`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| attempt | FK→payments.PaymentAttempt |  | indexed |
| provider_ref | varchar(100) |  |  |
| amount | NUMERIC(18,3) |  |  |
| status | varchar(10) |  |  |
| opened_at | DateTimeField |  |  |

### `payments.SandboxTransaction` — table `payments_sandboxtransaction`

State held by the SANDBOX provider simulator (stands in for the provider's own database).

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| provider_ref | varchar(100) |  | unique |
| amount | NUMERIC(18,3) |  |  |
| currency | varchar(3) |  |  |
| status | varchar(12) |  |  |
| refunded | NUMERIC(18,3) |  |  |
| refund_keys | JSONField |  |  |
| created_at | DateTimeField |  |  |

## shipping

### `shipping.DeliveryZone` — table `shipping_deliveryzone`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(80) |  |  |
| governorate_ar | varchar(60) |  |  |
| governorate_en | varchar(60) |  |  |
| area_ar | varchar(80) |  |  |
| area_en | varchar(80) |  |  |
| extra_fee | NUMERIC(10,3) |  |  |
| free_shipping_allowed | BooleanField |  |  |
| active | BooleanField |  |  |

Constraints: `uniq_zone`

### `shipping.SlotTemplate` — table `shipping_slottemplate`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| weekday | PositiveSmallIntegerField |  |  |
| start | TimeField |  |  |
| end | TimeField |  |  |
| capacity | PositiveIntegerField |  |  |
| cutoff_hours | PositiveSmallIntegerField |  |  |
| active | BooleanField |  |  |

### `shipping.Holiday` — table `shipping_holiday`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| date | DateField |  |  |
| name | varchar(100) |  |  |

### `shipping.SlotBooking` — table `shipping_slotbooking`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| template | FK→shipping.SlotTemplate |  | indexed |
| date | DateField |  |  |
| booked | PositiveIntegerField |  |  |

Constraints: `uniq_slot_booking`

### `shipping.Carrier` — table `shipping_carrier`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(30) |  |  |
| name | varchar(100) |  |  |
| adapter | varchar(20) |  |  |
| active | BooleanField |  |  |
| priority | IntegerField |  |  |
| cost_per_shipment | NUMERIC(10,3) |  |  |

Constraints: `uniq_carrier`

### `shipping.Shipment` — table `shipping_shipment`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| order | FK→sales.Order |  | indexed |
| warehouse | FK→inventory.Warehouse |  | indexed |
| carrier | FK→shipping.Carrier | yes | indexed |
| booked_via | varchar(20) |  |  |
| agent | FK→iam.User | yes | indexed |
| status | varchar(12) |  | choices: pending, picking, packed, dispatched, delivered, failed, returned, cancelled; indexed |
| tracking_number | varchar(60) |  |  |
| cartons | PositiveSmallIntegerField |  |  |
| weight_kg | NUMERIC(10,3) |  |  |
| cost_actual | NUMERIC(10,3) |  |  |
| attempts | PositiveSmallIntegerField |  |  |
| failure_reason | varchar(200) |  |  |
| proof_of_delivery | varchar(200) |  |  |
| delivered_at | DateTimeField | yes |  |
| created_at | DateTimeField |  |  |

Constraints: `uniq_active_shipment_per_wh`

### `shipping.ShipmentLine` — table `shipping_shipmentline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| shipment | FK→shipping.Shipment |  | indexed |
| order_line | FK→sales.OrderLine |  | indexed |
| qty_base | PositiveBigIntegerField |  |  |
| reservation | FK→inventory.Reservation | yes | indexed |
| allocations | JSONField |  |  |

### `shipping.CarrierEvent` — table `shipping_carrierevent`

Inbound carrier webhook inbox: unique event id → processed once.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| carrier | FK→shipping.Carrier |  | indexed |
| event_id | varchar(100) |  |  |
| payload | JSONField |  |  |
| processed | BooleanField |  |  |
| received_at | DateTimeField |  |  |

Constraints: `uniq_carrier_event`

## returns

### `returns.ReturnRequest` — table `returns_returnrequest`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| order | FK→sales.Order |  | indexed |
| invoice | FK→sales.Invoice |  | indexed |
| status | varchar(10) |  | choices: requested, approved, rejected, inspected, closed; indexed |
| reason | varchar(300) |  |  |
| resolution | varchar(10) |  |  |
| requested_by | FK→iam.User | yes | indexed |
| decided_by | FK→iam.User | yes | indexed |
| inspected_by | FK→iam.User | yes | indexed |
| decision_note | varchar(300) |  |  |
| created_at | DateTimeField |  |  |

### `returns.ReturnLine` — table `returns_returnline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| request | FK→returns.ReturnRequest |  | indexed |
| invoice_line | FK→sales.InvoiceLine |  | indexed |
| qty_base | PositiveBigIntegerField |  |  |
| condition | varchar(10) |  | choices: pending, sellable, quarantine, damaged |
| refund_net | NUMERIC(18,3) |  |  |
| refund_tax | NUMERIC(18,3) |  |  |

## ledger

### `ledger.Account` — table `ledger_account`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| code | varchar(20) |  |  |
| name_ar | varchar(150) |  |  |
| name_en | varchar(150) |  |  |
| type | varchar(10) |  | choices: asset, liability, equity, income, expense |
| parent | FK→ledger.Account | yes | indexed |
| is_group | BooleanField |  |  |
| active | BooleanField |  |  |
| subtype | varchar(30) |  |  |

Constraints: `uniq_account_code`

### `ledger.AccountMapping` — table `ledger_accountmapping`

Posting-key → account (ACC-02). Editable by the finance team; changes are audited.

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| key | varchar(60) |  |  |
| account | FK→ledger.Account |  | indexed |

Constraints: `uniq_account_mapping`

### `ledger.FiscalPeriod` — table `ledger_fiscalperiod`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| year | PositiveIntegerField |  |  |
| month | PositiveSmallIntegerField |  |  |
| start | DateField |  |  |
| end | DateField |  |  |
| state | varchar(6) |  | choices: open, closed |
| closed_by | FK→iam.User | yes | indexed |
| closed_at | DateTimeField | yes |  |
| reopen_reason | varchar(300) |  |  |
| reopened_by | FK→iam.User | yes | indexed |
| reopen_until | DateTimeField | yes |  |

Constraints: `uniq_period`

### `ledger.JournalEntry` — table `ledger_journalentry`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| number | varchar(30) |  |  |
| date | DateField |  |  |
| period | FK→ledger.FiscalPeriod |  | indexed |
| state | varchar(10) |  | choices: draft, approved, posted, reversed; indexed |
| source_type | varchar(40) |  |  |
| source_id | varchar(64) |  |  |
| event_type | varchar(60) |  |  |
| version | PositiveIntegerField |  |  |
| memo | varchar(300) |  |  |
| currency | varchar(3) |  |  |
| created_by | FK→iam.User | yes | indexed |
| approved_by | FK→iam.User | yes | indexed |
| posted_by | FK→iam.User | yes | indexed |
| posted_at | DateTimeField | yes |  |
| reversal_of | FK→ledger.JournalEntry | yes | unique |
| created_at | DateTimeField |  |  |

Constraints: `uniq_posting_source`, `uniq_je_number`

### `ledger.JournalLine` — table `ledger_journalline`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| entry | FK→ledger.JournalEntry |  | indexed |
| account | FK→ledger.Account |  | indexed |
| debit | NUMERIC(18,3) |  |  |
| credit | NUMERIC(18,3) |  |  |
| partner_type | varchar(20) |  |  |
| partner_id | varchar(64) |  |  |
| warehouse_code | varchar(20) |  |  |
| cost_center | varchar(30) |  |  |
| channel | varchar(20) |  |  |
| memo | varchar(300) |  |  |
| match_key | varchar(100) |  | indexed |

Constraints: `jl_nonnegative`, `jl_one_side`

## cms

### `cms.Page` — table `cms_page`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| slug | varchar(120) |  | indexed |
| kind | varchar(10) |  | choices: home, page, legal, landing, blog |
| title_ar | varchar(200) |  |  |
| title_en | varchar(200) |  |  |
| seo_desc_ar | varchar(300) |  |  |
| seo_desc_en | varchar(300) |  |  |
| show_in_footer | BooleanField |  |  |
| approved_legal_text | BooleanField |  |  |

Constraints: `uniq_page_slug`

### `cms.PageVersion` — table `cms_pageversion`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| page | FK→cms.Page |  | indexed |
| version | PositiveIntegerField |  |  |
| blocks | JSONField |  |  |
| state | varchar(10) |  | choices: draft, in_review, published, archived |
| publish_at | DateTimeField | yes |  |
| created_by | FK→iam.User |  | indexed |
| published_by | FK→iam.User | yes | indexed |
| created_at | DateTimeField |  |  |
| note | varchar(200) |  |  |

Constraints: `uniq_page_version`

### `cms.Redirect` — table `cms_redirect`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| from_path | varchar(300) |  |  |
| to_path | varchar(300) |  |  |
| permanent | BooleanField |  |  |

Constraints: `uniq_redirect`

### `cms.SiteFlag` — table `cms_siteflag`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | unique |
| maintenance_mode | BooleanField |  |  |
| maintenance_message_ar | varchar(300) |  |  |
| maintenance_message_en | varchar(300) |  |  |

## imports

### `imports.ImportJob` — table `imports_importjob`

| field | type | null | notes |
|---|---|---|---|
| id | BigAutoField |  |  |
| company | FK→core.Company |  | indexed |
| kind | varchar(15) |  | choices: products, opening_stock, images |
| mode | varchar(12) |  | choices: create_only, update_only, upsert |
| file | FileField |  |  |
| original_name | varchar(255) |  |  |
| sha256 | varchar(64) |  | indexed |
| status | varchar(10) |  | choices: uploaded, validated, invalid, queued, running, committed, failed; indexed |
| total_rows | PositiveIntegerField |  |  |
| processed_rows | PositiveIntegerField |  |  |
| errors | JSONField |  |  |
| summary | JSONField |  |  |
| row_results | JSONField |  |  |
| warehouse | FK→inventory.Warehouse | yes | indexed |
| adjustment | FK→inventory.StockAdjustment | yes | indexed |
| created_by | FK→iam.User |  | indexed |
| created_at | DateTimeField |  |  |
| started_at | DateTimeField | yes |  |
| finished_at | DateTimeField | yes |  |
| duration_ms | PositiveIntegerField | yes |  |

