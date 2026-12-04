# ROLE_MATRIX — Dar Al Chail

_Generated from `apps/iam/permissions.py` by `scripts/gen_docs.py`. Do not edit by hand._

Permissions are checked on the server for every action (API, admin panel, Django admin). Buttons the user cannot use are
hidden, and the server refuses them anyway. Row-level scopes (customer → own orders, delivery agent → assigned shipments,
supplier → own POs) are enforced in queries, not only in the UI. Field-level: `field.cost.view` (cost/margin),
`field.pii.view` (unmasked phone/address).

## Roles

| code | Arabic | English | # permissions |
|---|---|---|---|
| `owner` | المالك / المدير الأعلى | Owner / Super Admin | 76 |
| `general_manager` | المدير العام | General Manager | 70 |
| `finance_manager` | المدير المالي | Finance Manager | 32 |
| `accountant` | محاسب | Accountant | 16 |
| `purchasing_manager` | مدير المشتريات | Purchasing Manager | 12 |
| `purchasing_clerk` | موظف مشتريات | Purchasing Clerk | 6 |
| `warehouse_manager` | مدير المخزن | Warehouse Manager | 15 |
| `warehouse_picker` | مجهز طلبات | Warehouse Picker | 4 |
| `sales_manager` | مدير المبيعات | Sales Manager | 11 |
| `customer_support` | خدمة العملاء | Customer Support | 9 |
| `marketing_manager` | مدير التسويق | Marketing Manager | 5 |
| `cms_editor` | محرر المحتوى | CMS Editor | 3 |
| `delivery_agent` | مندوب توصيل | Delivery Agent | 1 |
| `external_auditor` | مدقق خارجي | External Auditor | 8 |
| `technical_admin` | مسؤول تقني | Technical Admin | 2 |
| `supplier` | مورد | Supplier | 0 |
| `catalog_manager` | مدير الكتالوج | Catalog Manager | 7 |

## Separation of duties

These role pairs cannot be held by one user unless an owner records an SoD override (audited):

- `purchasing_manager` + `finance_manager`
- `purchasing_clerk` + `accountant`
- `warehouse_manager` + `accountant`
- `accountant` + `finance_manager`

Maker/checker is also enforced per document: the creator of a PO, journal, vendor payment, refund, price/tax change
or stock adjustment cannot approve it (tests: T38 PO, T40 supplier bank change, T11 margin exception,
`test_manual_journal_maker_checker`, `test_tax_rule_requires_independent_approval`, `test_T20` count variance).

## Permission × role

| permission | description | `owner` | `genera` | `financ` | `accoun` | `purcha` | `purcha` | `wareho` | `wareho` | `sales_` | `custom` | `market` | `cms_ed` | `delive` | `extern` | `techni` | `suppli` | `catalo` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `audit.export` | Export audit log | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `audit.view` | View audit log | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  | ✔ | ✔ |  |  |
| `catalog.export` | Export catalog | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  | ✔ |
| `catalog.import.run` | Run catalog imports | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  | ✔ |
| `catalog.product.create` | Create products | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  | ✔ |
| `catalog.product.edit` | Edit products | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  | ✔ |
| `catalog.product.publish` | Publish / hide / archive products | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  | ✔ |
| `catalog.product.view` | View products (admin) | ✔ | ✔ |  |  | ✔ | ✔ | ✔ |  | ✔ | ✔ | ✔ | ✔ |  |  |  |  | ✔ |
| `cms.edit` | Edit CMS content | ✔ | ✔ |  |  |  |  |  |  |  |  | ✔ | ✔ |  |  |  |  |  |
| `cms.publish` | Publish CMS content | ✔ | ✔ |  |  |  |  |  |  |  |  |  | ✔ |  |  |  |  |  |
| `field.banking.view` | See bank details | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `field.cost.view` | See purchase cost | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |  |  | ✔ |  |  |  |  | ✔ |  |  |  |
| `field.margin.view` | See margins/profit | ✔ | ✔ | ✔ | ✔ | ✔ |  |  |  | ✔ |  |  |  |  | ✔ |  |  |  |
| `field.pii.view` | See full personal data | ✔ | ✔ |  |  |  |  |  |  |  | ✔ |  |  |  |  |  |  |  |
| `iam.role.assign` | Assign roles | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `iam.sod.override` | Approve separation-of-duties override | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `iam.user.manage` | Invite/deactivate users | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  | ✔ |  |  |
| `inventory.adjust.request` | Request adjustments / opening stock | ✔ | ✔ |  |  |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |
| `inventory.count.approve` | Approve count variances / adjustments | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `inventory.count.create` | Create/enter cycle counts | ✔ | ✔ |  |  |  |  | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `inventory.import.run` | Import opening stock (creates draft adjustment) | ✔ | ✔ |  |  |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |
| `inventory.pick` | Pick/pack orders | ✔ | ✔ |  |  |  |  | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `inventory.recall.view` | Lot recall trace | ✔ | ✔ | ✔ |  |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |
| `inventory.receipt.create` | Receive goods (GRN) | ✔ | ✔ |  |  |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |
| `inventory.stock.view` | View stock | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `inventory.transfer.create` | Create transfers | ✔ | ✔ |  |  |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |
| `inventory.transfer.receive` | Receive transfers | ✔ | ✔ |  |  |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |
| `ledger.account.manage` | Manage chart of accounts | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ledger.journal.approve` | Approve journals (checker) | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ledger.journal.create` | Create manual journal drafts | ✔ | ✔ |  | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ledger.journal.post` | Post journals | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ledger.journal.reverse` | Reverse posted journals | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ledger.period.close` | Close fiscal periods | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ledger.period.reopen` | Re-open periods (exceptional) | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ledger.view` | View ledger and journals | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  | ✔ |  |  |  |
| `payments.refund.approve` | Approve refunds | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `payments.refund.request` | Request refunds | ✔ | ✔ |  |  |  |  |  |  |  | ✔ |  |  |  |  |  |  |  |
| `payments.settlement.manage` | Import/reconcile gateway settlements | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `payments.view` | View payments | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `pricing.coupon.manage` | Manage coupons/promotions | ✔ | ✔ |  |  |  |  |  |  | ✔ |  | ✔ |  |  |  |  |  |  |
| `pricing.margin.override` | Approve sale below minimum margin | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `pricing.price.edit` | Edit prices (also needed to import prices) | ✔ | ✔ |  |  |  |  |  |  | ✔ |  |  |  |  |  |  |  |  |
| `pricing.price.view` | View price lists | ✔ | ✔ | ✔ |  | ✔ |  |  |  | ✔ |  | ✔ |  |  |  |  |  | ✔ |
| `purchasing.bank.approve` | Approve supplier bank account (checker) | ✔ |  | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.bank.propose` | Propose supplier bank account | ✔ | ✔ |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.bill.create` | Enter vendor bills | ✔ | ✔ |  | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.bill.post` | Post matched vendor bills | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.bill.variance_approve` | Approve bill variance | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.payment.approve` | Approve vendor payment | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.payment.propose` | Propose vendor payment | ✔ | ✔ |  | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.po.approve` | Approve purchase orders (within role threshold) | ✔ | ✔ |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.po.create` | Create purchase orders | ✔ | ✔ |  |  | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.po.view` | View purchase orders | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  | ✔ |  |  |  |
| `purchasing.supplier.edit` | Edit suppliers | ✔ | ✔ |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |
| `purchasing.supplier.view` | View suppliers | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |
| `reports.export` | Export reports | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `reports.finance` | Financial reports | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  | ✔ |  |  |  |
| `reports.inventory` | Inventory reports | ✔ | ✔ | ✔ |  |  |  | ✔ |  |  |  |  |  |  | ✔ |  |  |  |
| `reports.purchasing` | Purchasing reports | ✔ | ✔ | ✔ |  | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |
| `reports.sales` | Sales reports | ✔ | ✔ | ✔ |  |  |  |  |  | ✔ |  | ✔ |  |  |  |  |  |  |
| `returns.rma.inspect` | Inspect returns | ✔ | ✔ |  |  |  |  | ✔ |  |  |  |  |  |  |  |  |  |  |
| `returns.rma.manage` | Manage returns | ✔ | ✔ |  |  |  |  |  |  |  | ✔ |  |  |  |  |  |  |  |
| `sales.customer.pii` | View customer personal data | ✔ | ✔ |  |  |  |  |  |  |  | ✔ |  |  |  |  |  |  |  |
| `sales.customer.view` | View customers | ✔ | ✔ |  |  |  |  |  |  | ✔ | ✔ |  |  |  |  |  |  |  |
| `sales.invoice.view` | View invoices | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  | ✔ |  |  |  | ✔ |  |  |  |
| `sales.order.cancel` | Cancel orders | ✔ | ✔ |  |  |  |  |  |  | ✔ |  |  |  |  |  |  |  |  |
| `sales.order.create` | Create manual orders | ✔ | ✔ |  |  |  |  |  |  | ✔ | ✔ |  |  |  |  |  |  |  |
| `sales.order.deliver` | Confirm delivery | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `sales.order.fulfil` | Advance fulfilment / dispatch | ✔ | ✔ |  |  |  |  | ✔ | ✔ |  |  |  |  |  |  |  |  |  |
| `sales.order.view` | View orders | ✔ | ✔ | ✔ | ✔ |  |  | ✔ |  | ✔ | ✔ |  |  |  |  |  |  |  |
| `settings.manage` | Change settings | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `shipping.manage` | Manage zones/carriers/slots | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `shipping.shipment.own` | Delivery agent: own shipments only | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  | ✔ |  |  |  |  |
| `tax.rule.approve` | Approve tax rule changes (checker) | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `tax.rule.propose` | Propose tax rule changes | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `tax.rule.view` | View tax rules | ✔ | ✔ | ✔ | ✔ |  |  |  |  |  |  |  |  |  |  |  |  |  |

Column key: `owner` = owner, `genera` = general_manager, `financ` = finance_manager, `accoun` = accountant, `purcha` = purchasing_manager, `purcha` = purchasing_clerk, `wareho` = warehouse_manager, `wareho` = warehouse_picker, `sales_` = sales_manager, `custom` = customer_support, `market` = marketing_manager, `cms_ed` = cms_editor, `delive` = delivery_agent, `extern` = external_auditor, `techni` = technical_admin, `suppli` = supplier, `catalo` = catalog_manager
