"""Permission registry and role matrix (RBAC-01/02). Deny by default.

Permission code format: <area>.<object>.<action>. Field visibility codes start with "field.".
"""

PERMISSIONS = {
    # catalog
    "catalog.product.view": "View products (admin)",
    "catalog.product.create": "Create products",
    "catalog.product.edit": "Edit products",
    "catalog.product.publish": "Publish / hide / archive products",
    "catalog.import.run": "Run catalog imports",
    "catalog.export": "Export catalog",
    # pricing
    "pricing.price.view": "View price lists",
    "pricing.price.edit": "Edit prices (also needed to import prices)",
    "pricing.margin.override": "Approve sale below minimum margin",
    "pricing.coupon.manage": "Manage coupons/promotions",
    # tax
    "tax.rule.view": "View tax rules",
    "tax.rule.propose": "Propose tax rule changes",
    "tax.rule.approve": "Approve tax rule changes (checker)",
    # inventory
    "inventory.stock.view": "View stock",
    "inventory.receipt.create": "Receive goods (GRN)",
    "inventory.transfer.create": "Create transfers",
    "inventory.transfer.receive": "Receive transfers",
    "inventory.count.create": "Create/enter cycle counts",
    "inventory.count.approve": "Approve count variances / adjustments",
    "inventory.adjust.request": "Request adjustments / opening stock",
    "inventory.import.run": "Import opening stock (creates draft adjustment)",
    "inventory.pick": "Pick/pack orders",
    "inventory.recall.view": "Lot recall trace",
    # purchasing
    "purchasing.supplier.view": "View suppliers",
    "purchasing.supplier.edit": "Edit suppliers",
    "purchasing.bank.propose": "Propose supplier bank account",
    "purchasing.bank.approve": "Approve supplier bank account (checker)",
    "purchasing.po.view": "View purchase orders",
    "purchasing.po.create": "Create purchase orders",
    "purchasing.po.approve": "Approve purchase orders (within role threshold)",
    "purchasing.bill.create": "Enter vendor bills",
    "purchasing.bill.post": "Post matched vendor bills",
    "purchasing.bill.variance_approve": "Approve bill variance",
    "purchasing.payment.propose": "Propose vendor payment",
    "purchasing.payment.approve": "Approve vendor payment",
    # sales
    "sales.order.view": "View orders",
    "sales.order.create": "Create manual orders",
    "sales.order.cancel": "Cancel orders",
    "sales.order.fulfil": "Advance fulfilment / dispatch",
    "sales.order.deliver": "Confirm delivery",
    "sales.invoice.view": "View invoices",
    "sales.customer.view": "View customers",
    "sales.customer.pii": "View customer personal data",
    "returns.rma.manage": "Manage returns",
    "returns.rma.inspect": "Inspect returns",
    "payments.refund.request": "Request refunds",
    "payments.refund.approve": "Approve refunds",
    "payments.settlement.manage": "Import/reconcile gateway settlements",
    "payments.view": "View payments",
    # shipping
    "shipping.manage": "Manage zones/carriers/slots",
    "shipping.shipment.own": "Delivery agent: own shipments only",
    # ledger
    "ledger.view": "View ledger and journals",
    "ledger.journal.create": "Create manual journal drafts",
    "ledger.journal.approve": "Approve journals (checker)",
    "ledger.journal.post": "Post journals",
    "ledger.journal.reverse": "Reverse posted journals",
    "ledger.period.close": "Close fiscal periods",
    "ledger.period.reopen": "Re-open periods (exceptional)",
    "ledger.account.manage": "Manage chart of accounts",
    # reports
    "reports.sales": "Sales reports",
    "reports.finance": "Financial reports",
    "reports.inventory": "Inventory reports",
    "reports.purchasing": "Purchasing reports",
    "reports.export": "Export reports",
    # cms
    "cms.edit": "Edit CMS content",
    "cms.publish": "Publish CMS content",
    # admin
    "iam.user.manage": "Invite/deactivate users",
    "iam.role.assign": "Assign roles",
    "iam.sod.override": "Approve separation-of-duties override",
    "settings.manage": "Change settings",
    "audit.view": "View audit log",
    "audit.export": "Export audit log",
    # field-level visibility
    "field.cost.view": "See purchase cost",
    "field.margin.view": "See margins/profit",
    "field.banking.view": "See bank details",
    "field.pii.view": "See full personal data",
}

ALL = set(PERMISSIONS)

_R = {
    "owner": ALL,
    "general_manager": ALL - {"iam.role.assign", "settings.manage", "ledger.period.reopen", "tax.rule.approve",
                              "purchasing.bank.approve", "audit.export"},
    "finance_manager": {
        "ledger.view", "ledger.journal.approve", "ledger.journal.post", "ledger.journal.reverse", "ledger.period.close",
        "reports.finance", "reports.sales", "reports.inventory", "reports.purchasing", "reports.export",
        "purchasing.bill.post", "purchasing.bill.variance_approve", "purchasing.payment.approve",
        "purchasing.bank.approve", "payments.view", "payments.refund.approve", "payments.settlement.manage",
        "tax.rule.view", "tax.rule.propose", "sales.order.view", "sales.invoice.view", "purchasing.po.view",
        "purchasing.supplier.view", "inventory.stock.view", "field.cost.view", "field.margin.view",
        "field.banking.view", "audit.view", "pricing.price.view", "inventory.count.approve", "pricing.margin.override",
        "inventory.recall.view",
    },
    "accountant": {
        "ledger.view", "ledger.journal.create", "reports.finance", "purchasing.bill.create", "purchasing.payment.propose",
        "payments.view", "payments.settlement.manage", "sales.invoice.view", "purchasing.po.view",
        "purchasing.supplier.view", "inventory.stock.view", "field.cost.view", "field.margin.view", "tax.rule.view",
        "tax.rule.propose", "sales.order.view",
    },
    "purchasing_manager": {
        "purchasing.supplier.view", "purchasing.supplier.edit", "purchasing.bank.propose", "purchasing.po.view",
        "purchasing.po.create", "purchasing.po.approve", "reports.purchasing", "inventory.stock.view",
        "catalog.product.view", "field.cost.view", "field.margin.view", "pricing.price.view",
    },
    "purchasing_clerk": {
        "purchasing.supplier.view", "purchasing.po.view", "purchasing.po.create", "catalog.product.view",
        "inventory.stock.view", "field.cost.view",
    },
    "warehouse_manager": {
        "inventory.stock.view", "inventory.receipt.create", "inventory.transfer.create", "inventory.transfer.receive",
        "inventory.count.create", "inventory.adjust.request", "inventory.import.run", "inventory.pick",
        "inventory.recall.view", "purchasing.po.view", "sales.order.view", "sales.order.fulfil", "returns.rma.inspect",
        "reports.inventory", "catalog.product.view",
    },
    "warehouse_picker": {"inventory.pick", "inventory.count.create", "sales.order.fulfil", "inventory.stock.view"},
    "sales_manager": {
        "pricing.price.view", "pricing.price.edit", "pricing.coupon.manage", "reports.sales", "sales.order.view",
        "sales.order.create", "sales.order.cancel", "sales.customer.view", "catalog.product.view",
        "field.margin.view", "field.cost.view",
    },
    "customer_support": {
        "sales.order.view", "sales.order.create", "sales.customer.view", "sales.customer.pii", "returns.rma.manage",
        "payments.refund.request", "sales.invoice.view", "catalog.product.view", "field.pii.view",
    },
    "marketing_manager": {"pricing.coupon.manage", "cms.edit", "reports.sales", "catalog.product.view", "pricing.price.view"},
    "cms_editor": {"cms.edit", "cms.publish", "catalog.product.view"},
    "delivery_agent": {"shipping.shipment.own"},
    "external_auditor": {"ledger.view", "reports.finance", "reports.inventory", "sales.invoice.view",
                         "purchasing.po.view", "audit.view", "field.cost.view", "field.margin.view"},
    "technical_admin": {"audit.view", "iam.user.manage"},
    "supplier": set(),  # portal (P1): row-scoped by supplier, no internal permissions
    "catalog_manager": {"catalog.product.view", "catalog.product.create", "catalog.product.edit",
                        "catalog.product.publish", "catalog.import.run", "catalog.export", "pricing.price.view"},
}

ROLE_PERMISSIONS = {k: sorted(v) for k, v in _R.items()}

ROLE_NAMES = {
    "owner": ("المالك / المدير الأعلى", "Owner / Super Admin"),
    "general_manager": ("المدير العام", "General Manager"),
    "finance_manager": ("المدير المالي", "Finance Manager"),
    "accountant": ("محاسب", "Accountant"),
    "purchasing_manager": ("مدير المشتريات", "Purchasing Manager"),
    "purchasing_clerk": ("موظف مشتريات", "Purchasing Clerk"),
    "warehouse_manager": ("مدير المخزن", "Warehouse Manager"),
    "warehouse_picker": ("مجهز طلبات", "Warehouse Picker"),
    "sales_manager": ("مدير المبيعات", "Sales Manager"),
    "customer_support": ("خدمة العملاء", "Customer Support"),
    "marketing_manager": ("مدير التسويق", "Marketing Manager"),
    "cms_editor": ("محرر المحتوى", "CMS Editor"),
    "delivery_agent": ("مندوب توصيل", "Delivery Agent"),
    "external_auditor": ("مدقق خارجي", "External Auditor"),
    "technical_admin": ("مسؤول تقني", "Technical Admin"),
    "supplier": ("مورد", "Supplier"),
    "catalog_manager": ("مدير الكتالوج", "Catalog Manager"),
}

# Role pairs that break separation of duties if held together (needs iam.sod.override approval).
CONFLICTING_ROLES = [
    ("purchasing_manager", "finance_manager"),
    ("purchasing_clerk", "accountant"),
    ("warehouse_manager", "accountant"),
    ("accountant", "finance_manager"),
]
