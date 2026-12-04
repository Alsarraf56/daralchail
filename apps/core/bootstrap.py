"""Reference data needed by every environment (production-safe: no demo data, no users, no tax activation)."""
from django.db import transaction

from apps.core.models import Company, Currency
from apps.iam.models import Role
from apps.iam.permissions import ROLE_NAMES, ROLE_PERMISSIONS
from apps.ledger.coa import ACCOUNTS, MAPPINGS
from apps.ledger.models import Account, AccountMapping
from apps.tax.models import TaxClass

CURRENCIES = [("KWD", "دينار كويتي", "Kuwaiti Dinar", 3), ("USD", "دولار أمريكي", "US Dollar", 2),
              ("SAR", "ريال سعودي", "Saudi Riyal", 2), ("AED", "درهم إماراتي", "UAE Dirham", 2)]

TAX_CLASSES = [("STANDARD", "قياسي", "Standard", "taxable"), ("ZERO", "نسبة صفرية", "Zero-rated", "zero_rated"),
               ("EXEMPT", "معفى", "Exempt", "exempt"), ("OUT_OF_SCOPE", "خارج النطاق", "Out of scope", "out_of_scope"),
               ("SHIPPING", "خدمة توصيل", "Delivery service", "taxable")]


@transaction.atomic
def bootstrap(company_code="DAC"):
    for code, ar, en, p in CURRENCIES:
        Currency.objects.update_or_create(code=code, defaults={"name_ar": ar, "name_en": en, "precision": p})
    company, _ = Company.objects.get_or_create(code=company_code, defaults={
        "legal_name_ar": "دار الچيل (اسم مشروع — بانتظار اعتماد الاسم القانوني)",
        "legal_name_en": "Dar Al Chail (project name — legal name pending approval)",
        "currency_id": "KWD", "legal_data_approved": False})
    for code, perms in ROLE_PERMISSIONS.items():
        ar, en = ROLE_NAMES[code]
        Role.objects.update_or_create(code=code, defaults={"name_ar": ar, "name_en": en, "permissions": perms, "is_system": True})
    by_code = {}
    for code, ar, en, typ, parent, group, sub in ACCOUNTS:
        acc, _ = Account.objects.update_or_create(company=company, code=code, defaults={
            "name_ar": ar, "name_en": en, "type": typ, "is_group": group, "subtype": sub, "parent": by_code.get(parent)})
        by_code[code] = acc
    for key, code in MAPPINGS.items():
        AccountMapping.objects.get_or_create(company=company, key=key, defaults={"account": by_code[code]})
    for code, ar, en, tr in TAX_CLASSES:
        TaxClass.objects.get_or_create(company=company, code=code, defaults={"name_ar": ar, "name_en": en, "treatment": tr})
    return company
