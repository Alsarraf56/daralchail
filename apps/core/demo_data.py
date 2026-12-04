"""DEMO / TEST data only (spec §0: seed data is not real). Product names are generic; no real brands or prices."""

# (slug, ar, en, target_sku, [(sub_ar, sub_en, [(item_ar, item_en, content, cost_per_piece, pack, carton, weight_kg, track_expiry)])])
CATALOG = [
    ("personal-care", "العناية الشخصية", "Personal Care", 60, [
        ("شامبو وبلسم", "Shampoo & Conditioner", [
            ("شامبو للشعر العادي", "Shampoo for normal hair", "400 مل", "0.620", 3, 12, "0.45", True),
            ("بلسم مرطب", "Moisturising conditioner", "400 مل", "0.650", 3, 12, "0.45", True),
            ("شامبو ضد القشرة", "Anti-dandruff shampoo", "400 مل", "0.780", 3, 12, "0.45", True)]),
        ("صابون", "Soap", [
            ("صابون يدين سائل", "Liquid hand soap", "500 مل", "0.330", 3, 12, "0.55", True),
            ("صابون استحمام قطع", "Bath soap bars", "4 × 125 غ", "0.410", 3, 12, "0.52", False)]),
        ("العناية بالفم", "Oral Care", [
            ("معجون أسنان بالفلورايد", "Fluoride toothpaste", "100 مل", "0.290", 3, 24, "0.13", True),
            ("فرشاة أسنان متوسطة", "Medium toothbrush", "حبة", "0.180", 3, 48, "0.03", False),
            ("غسول فم", "Mouthwash", "500 مل", "0.520", 3, 12, "0.56", True)]),
        ("مزيل عرق", "Deodorant", [("مزيل عرق رذاذ", "Deodorant spray", "150 مل", "0.560", 3, 24, "0.15", True)]),
        ("الحلاقة", "Shaving", [("شفرات حلاقة", "Disposable razors", "5 حبات", "0.450", 3, 24, "0.08", False),
                                 ("جل حلاقة", "Shaving gel", "200 مل", "0.480", 3, 24, "0.22", True)]),
        ("القطن", "Cotton", [("أعواد قطن", "Cotton buds", "200 عود", "0.160", 3, 36, "0.06", False)]),
        ("الفوط الصحية", "Sanitary Pads", [("فوط صحية عادية", "Sanitary pads regular", "20 حبة", "0.520", 3, 24, "0.25", True)]),
    ]),
    ("home-cleaning", "نظافة المنزل", "Home Cleaning", 45, [
        ("الأرضيات", "Floors", [("منظف أرضيات بالصنوبر", "Pine floor cleaner", "3 لتر", "0.580", 2, 6, "3.10", False),
                                 ("منظف أرضيات لافندر", "Lavender floor cleaner", "3 لتر", "0.580", 2, 6, "3.10", False)]),
        ("المطهرات", "Disinfectants", [("مطهر متعدد الاستعمال", "Multi-purpose disinfectant", "1 لتر", "0.430", 3, 12, "1.05", True)]),
        ("الحمامات", "Bathrooms", [("منظف حمامات", "Bathroom cleaner", "750 مل", "0.470", 3, 12, "0.80", False),
                                    ("منظف مراحيض", "Toilet cleaner", "750 مل", "0.390", 3, 12, "0.80", False)]),
        ("الزجاج", "Glass", [("منظف زجاج", "Glass cleaner", "750 مل", "0.350", 3, 12, "0.80", False)]),
        ("مزيلات الدهون", "Degreasers", [("مزيل دهون للمطبخ", "Kitchen degreaser", "750 مل", "0.490", 3, 12, "0.80", False)]),
        ("الإسفنج والفرش", "Sponges & Brushes", [("إسفنج تنظيف", "Cleaning sponges", "5 حبات", "0.220", 4, 40, "0.08", False)]),
        ("القفازات", "Gloves", [("قفازات مطاطية", "Rubber gloves", "زوج", "0.250", 3, 36, "0.07", False)]),
        ("المعطرات", "Air Fresheners", [("معطر جو", "Air freshener spray", "300 مل", "0.410", 3, 24, "0.30", False)]),
    ]),
    ("laundry", "غسيل الملابس", "Laundry", 30, [
        ("المسحوق", "Powder", [("مسحوق غسيل أوتوماتيك", "Automatic washing powder", "3 كغ", "1.150", 2, 4, "3.05", False)]),
        ("السائل", "Liquid", [("منظف غسيل سائل", "Liquid detergent", "3 لتر", "1.250", 2, 4, "3.10", False)]),
        ("الكبسولات", "Capsules", [("كبسولات غسيل", "Laundry capsules", "30 كبسولة", "1.900", 2, 8, "0.80", False)]),
        ("المنعم", "Softener", [("منعم ملابس", "Fabric softener", "3 لتر", "0.850", 2, 4, "3.10", False)]),
        ("مزيل البقع", "Stain Remover", [("مزيل بقع", "Stain remover", "500 مل", "0.640", 3, 12, "0.55", False)]),
        ("المبيض", "Bleach", [("مبيض ملابس", "Bleach", "1 لتر", "0.280", 3, 12, "1.05", False)]),
    ]),
    ("kitchen", "مستهلكات المطبخ", "Kitchen Consumables", 45, [
        ("أكياس", "Bags", [("أكياس زبالة كبيرة", "Large garbage bags", "20 كيس", "0.380", 3, 24, "0.40", False),
                            ("أكياس حفظ بسحاب", "Zip storage bags", "25 كيس", "0.420", 3, 24, "0.15", False),
                            ("أكياس فريزر", "Freezer bags", "50 كيس", "0.360", 3, 24, "0.18", False)]),
        ("ورق قصدير ونايلون", "Foil & Wrap", [("ورق قصدير", "Aluminium foil", "30 م", "0.650", 3, 24, "0.35", False),
                                                ("نايلون تغليف", "Cling film", "100 م", "0.480", 3, 24, "0.30", False),
                                                ("ورق خبز", "Baking paper", "10 م", "0.310", 3, 24, "0.12", False)]),
        ("الصحون", "Dishwashing", [("سائل غسيل صحون", "Dishwashing liquid", "1 لتر", "0.390", 3, 12, "1.05", False),
                                    ("أقراص غسالة صحون", "Dishwasher tablets", "40 قرص", "2.100", 2, 6, "0.80", False)]),
        ("أكواب وعلب", "Cups & Containers", [("أكواب ورقية", "Paper cups", "50 كوب", "0.330", 4, 20, "0.25", False),
                                               ("علب حفظ طعام", "Food containers", "10 علب", "0.700", 2, 12, "0.40", False)]),
    ]),
    ("tissues", "المحارم والورقيات", "Tissues & Paper", 30, [
        ("محارم الوجه", "Facial Tissues", [("محارم وجه", "Facial tissues", "200 منديل", "0.170", 5, 30, "0.18", False)]),
        ("ورق الحمام", "Toilet Paper", [("ورق حمام", "Toilet rolls", "10 لفات", "0.850", 2, 6, "1.00", False)]),
        ("مناديل المطبخ", "Kitchen Towels", [("مناديل مطبخ", "Kitchen towels", "4 لفات", "0.620", 2, 6, "0.70", False)]),
        ("مناديل مبللة", "Wet Wipes", [("مناديل مبللة", "Wet wipes", "80 منديل", "0.280", 3, 24, "0.40", True)]),
        ("مناديل جيب", "Pocket Tissues", [("مناديل جيب", "Pocket tissues", "10 علب", "0.250", 4, 40, "0.15", False)]),
    ]),
    ("mother-baby", "الأم والطفل", "Mother & Baby", 30, [
        ("الحفاضات", "Diapers", [("حفاضات أطفال مقاس 3", "Baby diapers size 3", "60 حبة", "3.200", 2, 4, "1.80", True),
                                  ("حفاضات أطفال مقاس 4", "Baby diapers size 4", "52 حبة", "3.200", 2, 4, "1.80", True)]),
        ("مناديل الأطفال", "Baby Wipes", [("مناديل أطفال", "Baby wipes", "72 منديل", "0.330", 3, 24, "0.45", True)]),
        ("شامبو وصابون الأطفال", "Baby Bath", [("شامبو أطفال", "Baby shampoo", "300 مل", "0.700", 3, 12, "0.35", True)]),
    ]),
    ("elderly-care", "كبار السن", "Elderly Care", 15, [
        ("حفاضات الكبار", "Adult Diapers", [("حفاضات كبار مقاس متوسط", "Adult diapers medium", "10 حبات", "1.850", 2, 8, "0.90", True)]),
        ("مفارش الحماية", "Underpads", [("مفارش حماية", "Disposable underpads", "15 حبة", "1.400", 2, 8, "0.80", False)]),
    ]),
    ("pets", "الحيوانات والطيور", "Pets & Birds", 20, [
        ("رمل القطط", "Cat Litter", [("رمل قطط", "Cat litter", "5 كغ", "1.100", 1, 4, "5.05", False)]),
        ("حبوب الطيور", "Bird Seed", [("حبوب طيور مشكلة", "Mixed bird seed", "1 كغ", "0.600", 2, 10, "1.02", True)]),
    ]),
    ("car-care", "مستهلكات السيارة", "Car Care", 10, [
        ("معطرات السيارة", "Car Fresheners", [("معطر سيارة", "Car air freshener", "حبة", "0.240", 3, 48, "0.05", False)]),
        ("شامبو السيارة", "Car Shampoo", [("شامبو سيارات", "Car shampoo", "1 لتر", "0.600", 2, 12, "1.05", False)]),
    ]),
    ("home-essentials", "أساسيات المنزل", "Home Essentials", 15, [
        ("المناشف", "Towels", [("منشفة يد قطنية", "Cotton hand towel", "حبة", "0.700", 2, 24, "0.20", False)]),
        ("المخدات", "Pillows", [("مخدة نوم", "Sleeping pillow", "حبة", "1.600", 1, 6, "0.90", False)]),
    ]),
]

BRANDS = [("دار البيت", "DarAlBait", True), ("نقاء", "Naqaa", False), ("خليج", "Khaleej", True), ("سنا", "Sana", False)]

SCENTS = [("", ""), ("برائحة الليمون", "Lemon"), ("برائحة الورد", "Rose")]

ZONES = [
    ("العاصمة", "Capital", [("الشويخ", "Shuwaikh"), ("الدسمة", "Dasma"), ("كيفان", "Kaifan"), ("الشامية", "Shamiya")]),
    ("حولي", "Hawalli", [("حولي", "Hawalli"), ("السالمية", "Salmiya"), ("الجابرية", "Jabriya"), ("مشرف", "Mishref")]),
    ("الفروانية", "Farwaniya", [("الفروانية", "Farwaniya"), ("خيطان", "Khaitan"), ("العارضية", "Ardiya")]),
    ("مبارك الكبير", "Mubarak Al-Kabeer", [("صباح السالم", "Sabah Al-Salem"), ("القرين", "Qurain")]),
    ("الأحمدي", "Ahmadi", [("الفحيحيل", "Fahaheel"), ("المنقف", "Mangaf"), ("الأحمدي", "Ahmadi")]),
    ("الجهراء", "Jahra", [("الجهراء", "Jahra"), ("سعد العبدالله", "Saad Al-Abdullah")]),
]
REMOTE_EXTRA = {"Jahra": "0.500", "Saad Al-Abdullah": "0.500", "Ahmadi": "0.250"}

DEMO_USERS = [
    ("owner", "owner"), ("gm", "general_manager"), ("finance", "finance_manager"), ("accountant", "accountant"),
    ("purchasing", "purchasing_manager"), ("purchclerk", "purchasing_clerk"), ("warehouse", "warehouse_manager"),
    ("picker", "warehouse_picker"), ("sales", "sales_manager"), ("support", "customer_support"),
    ("marketing", "marketing_manager"), ("editor", "cms_editor"), ("driver", "delivery_agent"),
    ("auditor", "external_auditor"), ("tech", "technical_admin"), ("catalog", "catalog_manager"),
]

LEGAL_PAGES = [
    ("about", "من نحن", "About us"), ("contact", "اتصل بنا", "Contact us"), ("privacy", "سياسة الخصوصية", "Privacy policy"),
    ("terms", "شروط البيع", "Terms of sale"), ("returns", "سياسة الاسترجاع", "Returns policy"),
    ("delivery", "سياسة التوصيل", "Delivery policy"), ("license", "بيانات الترخيص", "License information"),
]
