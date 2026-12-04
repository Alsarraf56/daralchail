"""Kuwait governorates and residential/commercial areas (reference data for delivery zones).
Fees are NOT set here: every area starts with no extra fee; the owner adjusts fees per area."""

KUWAIT_AREAS = [
    ("العاصمة", "Capital", [
        ("مدينة الكويت", "Kuwait City"), ("شرق", "Sharq"), ("المرقاب", "Mirqab"), ("القبلة", "Qibla"), ("دسمان", "Dasman"),
        ("الصالحية", "Salhiya"), ("بنيد القار", "Bneid Al-Gar"), ("الدسمة", "Dasma"), ("الدعية", "Daiya"), ("الشامية", "Shamiya"),
        ("الشويخ", "Shuwaikh"), ("الشويخ الصناعية", "Shuwaikh Industrial"), ("كيفان", "Kaifan"),
        ("ضاحية عبدالله السالم", "Abdullah Al-Salem"), ("العديلية", "Adailiya"), ("الفيحاء", "Faiha"), ("الخالدية", "Khaldiya"),
        ("القادسية", "Qadsiya"), ("المنصورية", "Mansouriya"), ("النزهة", "Nuzha"), ("الروضة", "Rawda"), ("السرة", "Surra"),
        ("اليرموك", "Yarmouk"), ("قرطبة", "Qortuba"), ("غرناطة", "Granada"), ("الصليبيخات", "Sulaibikhat"),
        ("الدوحة", "Doha"), ("القيروان", "Qairawan"), ("النهضة", "Nahda"), ("مدينة جابر الأحمد", "Jaber Al-Ahmad City"),
        ("شمال غرب الصليبيخات", "North West Sulaibikhat"),
    ]),
    ("حولي", "Hawalli", [
        ("حولي", "Hawalli"), ("السالمية", "Salmiya"), ("الجابرية", "Jabriya"), ("مشرف", "Mishref"), ("الرميثية", "Rumaithiya"),
        ("سلوى", "Salwa"), ("بيان", "Bayan"), ("الشعب", "Shaab"), ("الشهداء", "Shuhada"), ("الصديق", "Siddiq"),
        ("حطين", "Hittin"), ("السلام", "Salam"), ("الزهراء", "Zahra"), ("ميدان حولي", "Maidan Hawalli"),
        ("مبارك العبدالله", "Mubarak Al-Abdullah"), ("البدع", "Bidaa"), ("أنجفة", "Anjafa"),
    ]),
    ("الفروانية", "Farwaniya", [
        ("الفروانية", "Farwaniya"), ("خيطان", "Khaitan"), ("جنوب خيطان", "South Khaitan"), ("أبرق خيطان", "Abraq Khaitan"),
        ("العارضية", "Ardiya"), ("العارضية الحرفية", "Ardiya Industrial"), ("الأندلس", "Andalous"), ("إشبيلية", "Ishbiliya"),
        ("جليب الشيوخ", "Jleeb Al-Shuyoukh"), ("العمرية", "Omariya"), ("الرابية", "Rabiya"), ("الرحاب", "Rehab"),
        ("الري", "Rai"), ("الفردوس", "Firdous"), ("ضاحية عبدالله المبارك", "Abdullah Al-Mubarak"),
        ("غرب عبدالله المبارك", "West Abdullah Al-Mubarak"), ("صباح الناصر", "Sabah Al-Nasser"), ("الرقعي", "Riggae"),
        ("الضجيج", "Dhajeej"),
    ]),
    ("مبارك الكبير", "Mubarak Al-Kabeer", [
        ("مبارك الكبير", "Mubarak Al-Kabeer"), ("صباح السالم", "Sabah Al-Salem"), ("القرين", "Qurain"), ("القصور", "Qusour"),
        ("العدان", "Adan"), ("المسيلة", "Messila"), ("أبو فطيرة", "Abu Fatira"), ("أبو الحصانية", "Abu Al-Hasaniya"),
        ("الفنيطيس", "Fnaitees"), ("المسايل", "Masayel"), ("صبحان", "Sabhan"),
    ]),
    ("الأحمدي", "Ahmadi", [
        ("الأحمدي", "Ahmadi"), ("الفحيحيل", "Fahaheel"), ("المنقف", "Mangaf"), ("أبو حليفة", "Abu Halifa"), ("الفنطاس", "Fintas"),
        ("المهبولة", "Mahboula"), ("العقيلة", "Egaila"), ("الرقة", "Riqqa"), ("هدية", "Hadiya"), ("الصباحية", "Sabahiya"),
        ("الظهر", "Dhaher"), ("فهد الأحمد", "Fahad Al-Ahmad"), ("جابر العلي", "Jaber Al-Ali"),
        ("علي صباح السالم (أم الهيمان)", "Ali Sabah Al-Salem"), ("مدينة صباح الأحمد", "Sabah Al-Ahmad City"),
        ("صباح الأحمد البحرية (الخيران)", "Sabah Al-Ahmad Marine City"), ("الخيران", "Khairan"), ("الوفرة", "Wafra"),
        ("الزور", "Zour"), ("النويصيب", "Nuwaiseeb"), ("ميناء عبدالله", "Mina Abdullah"), ("الشعيبة", "Shuaiba"),
        ("الجليعة", "Julaia"), ("بنيدر", "Bnaider"), ("الضباعية", "Dubaiya"),
    ]),
    ("الجهراء", "Jahra", [
        ("الجهراء", "Jahra"), ("سعد العبدالله", "Saad Al-Abdullah"), ("النسيم", "Naseem"), ("العيون", "Oyoun"), ("القصر", "Qasr"),
        ("تيماء", "Taima"), ("الواحة", "Waha"), ("النعيم", "Naeem"), ("الصليبية", "Sulaibiya"), ("أمغرة", "Amghara"),
        ("كبد", "Kabd"), ("العبدلي", "Abdali"), ("الصبية", "Subiya"), ("مدينة المطلاع", "Mutlaa City"),
        ("الجهراء الصناعية", "Jahra Industrial"),
    ]),
]
