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


INFO_PAGE_KIND = {"about": "page", "contact": "page"}
POLICY_PAGES = [
    ("about", "من نحن", "About us"), ("contact", "اتصل بنا", "Contact us"), ("privacy", "سياسة الخصوصية", "Privacy policy"),
    ("terms", "شروط البيع", "Terms of sale"), ("returns", "سياسة الاسترجاع", "Returns policy"),
    ("delivery", "سياسة التوصيل", "Delivery policy"), ("license", "بيانات الترخيص", "License information"),
]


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
    # Pages exist from day one so the CMS has something to edit. No content is published here: the home page falls
    # back to a neutral layout and policy pages show "pending approval" until the owner publishes approved text.
    from apps.cms.models import Page
    Page.objects.get_or_create(company=company, slug="home", defaults={"kind": "home", "title_ar": "الرئيسية", "title_en": "Home"})
    for slug, ar, en in POLICY_PAGES:
        Page.objects.get_or_create(company=company, slug=slug, defaults={"kind": INFO_PAGE_KIND.get(slug, "legal"),
                                                                        "title_ar": ar, "title_en": en, "show_in_footer": True})
    # "About" and "Contact" are ordinary pages, not legal texts: no legal-approval notice on them.
    Page.objects.filter(company=company, slug__in=list(INFO_PAGE_KIND), kind="legal").update(kind="page")
    return company
