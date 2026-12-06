"""Arabic/English labels for the codes the admin panel shows: status values, filter field names, report and KPI keys.

Codes stay the stored values (and what CSV/XLSX exports and the API return); only the screen shows these labels.
A code without an entry falls back to the code with underscores turned into spaces, so nothing breaks when a new
status is added, but tests/test_adminpanel.py checks that every model choice has a label.
"""

LABELS = {
    # ---- statuses and other choice values ----
    "active": ("نشط", "Active"), "adjustment": ("تسوية", "Adjustment"), "advance": ("دفعة مقدمة", "Advance"),
    "amount": ("مبلغ ثابت", "Fixed amount"), "approved": ("معتمد", "Approved"), "archived": ("مؤرشف", "Archived"),
    "asset": ("أصول", "Asset"), "authorized": ("مفوَّض", "Authorized"), "b2b": ("شركات", "B2B"), "blog": ("مدونة", "Blog"),
    "cancelled": ("ملغى", "Cancelled"), "captured": ("مُحصَّل", "Captured"), "carton": ("كرتون", "Carton"),
    "chargeback": ("استرداد بنكي", "Chargeback"), "closed": ("مقفلة", "Closed"), "committed": ("منفَّذ", "Committed"),
    "completed": ("مكتمل", "Completed"), "confirmed": ("مؤكد", "Confirmed"), "consumed": ("مستخدم", "Consumed"),
    "contract": ("عقد", "Contract"), "count": ("جرد", "Count"), "create_only": ("إنشاء فقط", "Create only"),
    "created": ("منشأ", "Created"), "credited": ("مُشعَر دائن", "Credited"), "damage": ("تالف", "Damage"),
    "damaged": ("تالف", "Damaged"), "dead": ("متوقف", "Dead"), "delivered": ("تم التسليم", "Delivered"),
    "disabled": ("معطل", "Disabled"), "dispatched": ("تم الشحن", "Dispatched"), "done": ("منجز", "Done"),
    "draft": ("مسودة", "Draft"), "equity": ("حقوق ملكية", "Equity"), "exempt": ("معفى", "Exempt"),
    "expense": ("مصروفات", "Expense"), "expired": ("منتهي", "Expired"), "failed": ("فشل", "Failed"),
    "free_shipping": ("توصيل مجاني", "Free shipping"), "general": ("عام", "General"), "hidden": ("مخفي", "Hidden"),
    "home": ("الرئيسية", "Home"), "ignored": ("متجاهل", "Ignored"), "images": ("صور", "Images"),
    "imported": ("مستورد", "Imported"), "in_review": ("قيد المراجعة", "In review"), "in_transit": ("في الطريق", "In transit"),
    "income": ("إيرادات", "Income"), "inspected": ("تم الفحص", "Inspected"), "invalid": ("غير صالح", "Invalid"),
    "invoice": ("فاتورة", "Invoice"), "landing": ("صفحة هبوط", "Landing"), "legal": ("قانونية", "Legal"),
    "liability": ("التزامات", "Liability"), "line": ("سطر", "Line"), "manual": ("يدوي", "Manual"),
    "matched": ("مطابق", "Matched"), "mismatch": ("غير مطابق", "Mismatch"), "open": ("مفتوح", "Open"),
    "opening": ("افتتاحي", "Opening"), "opening_stock": ("مخزون افتتاحي", "Opening stock"),
    "out_of_scope": ("خارج النطاق", "Out of scope"), "pack": ("باكيت", "Pack"), "packed": ("تم التغليف", "Packed"),
    "page": ("صفحة", "Page"), "paid": ("مدفوع", "Paid"), "partially_credited": ("مُشعَر جزئياً", "Partially credited"),
    "partially_paid": ("مدفوع جزئياً", "Partially paid"), "partially_received": ("مستلم جزئياً", "Partially received"),
    "partially_refunded": ("مسترد جزئياً", "Partially refunded"), "pending": ("معلق", "Pending"),
    "pending_approval": ("بانتظار الاعتماد", "Pending approval"),
    "verify": ("تفعيل الحساب", "Account verification"), "reset": ("إعادة تعيين كلمة المرور", "Password reset"), "percent": ("نسبة مئوية", "Percent"),
    "phone": ("هاتف", "Phone"), "pick": ("التقاط", "Pick"), "picking": ("قيد التجهيز", "Picking"),
    "posted": ("مرحَّل", "Posted"), "processed": ("تمت المعالجة", "Processed"), "processing": ("قيد المعالجة", "Processing"),
    "products": ("منتجات", "Products"), "proposed": ("مقترح", "Proposed"), "published": ("منشور", "Published"),
    "quarantine": ("حجر", "Quarantine"), "queued": ("في الانتظار", "Queued"), "receipt": ("استلام", "Receipt"),
    "received": ("مستلم", "Received"), "receiving": ("قيد الاستلام", "Receiving"), "reconciled": ("مسوّى", "Reconciled"),
    "refunded": ("مسترد", "Refunded"), "rejected": ("مرفوض", "Rejected"), "release_quarantine": ("إفراج من الحجر", "Release quarantine"),
    "released": ("مُفرَج", "Released"), "requested": ("مطلوب", "Requested"), "reserved": ("محجوز", "Reserved"),
    "retail": ("تجزئة", "Retail"), "return": ("إرجاع", "Return"), "return_to_supplier": ("إرجاع للمورد", "Return to supplier"),
    "returned": ("مرتجع", "Returned"), "reversed": ("معكوس", "Reversed"), "running": ("قيد التشغيل", "Running"),
    "sale": ("بيع", "Sale"), "scheduled": ("مجدول", "Scheduled"), "segment": ("فئة عملاء", "Segment"),
    "sellable": ("صالح للبيع", "Sellable"), "sent": ("مرسل", "Sent"), "submitted": ("مقدَّم", "Submitted"),
    "succeeded": ("ناجح", "Succeeded"), "superseded": ("مستبدَل", "Superseded"), "taxable": ("خاضع", "Taxable"),
    "transfer_in": ("تحويل وارد", "Transfer in"), "transfer_out": ("تحويل صادر", "Transfer out"), "transit": ("عبور", "Transit"),
    "unallocated": ("غير مخصص", "Unallocated"), "unit": ("حبة", "Piece"), "unpaid": ("غير مدفوع", "Unpaid"),
    "update_only": ("تحديث فقط", "Update only"), "uploaded": ("مرفوع", "Uploaded"), "upsert": ("إنشاء أو تحديث", "Create or update"),
    "validated": ("تم التحقق", "Validated"), "variance": ("فرق", "Variance"), "web": ("الموقع", "Web"),
    "whatsapp": ("واتساب", "WhatsApp"), "wholesale": ("جملة", "Wholesale"), "zero_rated": ("نسبة صفرية", "Zero-rated"),
    "allowed": ("مسموح", "Allowed"), "denied": ("مرفوض", "Denied"), "error": ("خطأ", "Error"), "ok": ("ناجح", "OK"),
    # ---- filter field names ----
    "status": ("الحالة", "Status"), "payment_status": ("حالة الدفع", "Payment status"),
    "fulfillment_status": ("حالة التجهيز", "Fulfilment status"), "needs_resolution": ("يحتاج معالجة", "Needs resolution"),
    "state": ("الحالة", "State"), "kind": ("النوع", "Kind"), "source_type": ("المصدر", "Source"), "outcome": ("النتيجة", "Outcome"),
    "object_type": ("نوع الكائن", "Object type"),
    # ---- report columns, summaries and KPI keys ----
    "account": ("الحساب", "Account"), "aov": ("متوسط قيمة الطلب", "Average order value"), "as_of": ("حتى تاريخ", "As of"),
    "assets": ("الأصول", "Assets"), "available": ("المتاح", "Available"), "balance": ("الرصيد", "Balance"),
    "balanced": ("متوازن", "Balanced"), "below_reorder": ("تحت حد الطلب", "Below reorder point"), "buckets": ("الفئات", "Buckets"),
    "code": ("الرمز", "Code"), "cogs": ("تكلفة المبيعات", "Cost of goods sold"), "contra_revenue": ("خصومات الإيراد", "Contra revenue"),
    "credit": ("دائن", "Credit"), "currency": ("العملة", "Currency"), "current": ("حالي", "Current"),
    "current_year_earnings": ("أرباح السنة الحالية", "Current year earnings"), "date": ("التاريخ", "Date"), "days": ("الأيام", "Days"),
    "days_cover": ("أيام التغطية", "Days of cover"), "days_overdue": ("أيام التأخير", "Days overdue"), "debit": ("مدين", "Debit"),
    "difference": ("الفرق", "Difference"), "discounts": ("الخصومات", "Discounts"), "doc": ("المستند", "Document"),
    "due_date": ("تاريخ الاستحقاق", "Due date"), "entry": ("القيد", "Entry"), "entry_id": ("رقم القيد", "Entry id"),
    "expiry": ("الصلاحية", "Expiry"), "gl_inventory": ("المخزون في الأستاذ", "Inventory in GL"),
    "gross_after_cogs": ("الإجمالي بعد التكلفة", "Gross after COGS"), "gross_margin_pct": ("هامش الربح الإجمالي %", "Gross margin %"),
    "gross_profit": ("مجمل الربح", "Gross profit"), "gross_sales": ("إجمالي المبيعات", "Gross sales"), "group_by": ("التجميع", "Group by"),
    "in_transit_value": ("قيمة البضاعة في الطريق", "In-transit value"), "income_tax": ("ضريبة الدخل", "Income tax"),
    "incoming": ("وارد", "Incoming"), "key": ("المفتاح", "Key"), "liabilities": ("الالتزامات", "Liabilities"),
    "liabilities_and_equity": ("الالتزامات وحقوق الملكية", "Liabilities & equity"), "location": ("الموقع", "Location"),
    "lookback_days": ("أيام المراجعة", "Lookback days"), "lot": ("الدفعة", "Lot"), "memo": ("البيان", "Memo"),
    "min_price": ("أدنى سعر", "Minimum price"), "name_ar": ("الاسم (عربي)", "Name (Arabic)"), "name_en": ("الاسم (إنجليزي)", "Name (English)"),
    "net": ("الصافي", "Net"), "net_merchandise": ("صافي البضاعة", "Net merchandise"), "net_profit": ("صافي الربح", "Net profit"),
    "on_hand": ("الموجود", "On hand"), "opening_credit": ("دائن افتتاحي", "Opening credit"), "opening_debit": ("مدين افتتاحي", "Opening debit"),
    "closing_credit": ("دائن ختامي", "Closing credit"), "closing_debit": ("مدين ختامي", "Closing debit"), "operating": ("تشغيلي", "Operating"),
    "operating_expenses": ("المصروفات التشغيلية", "Operating expenses"), "operating_margin_pct": ("هامش التشغيل %", "Operating margin %"),
    "operating_profit": ("الربح التشغيلي", "Operating profit"), "orders": ("الطلبات", "Orders"), "other": ("أخرى", "Other"),
    "other_income": ("إيرادات أخرى", "Other income"), "partner": ("الطرف", "Partner"), "period_credit": ("دائن الفترة", "Period credit"),
    "period_debit": ("مدين الفترة", "Period debit"), "price": ("السعر", "Price"), "price_list": ("قائمة الأسعار", "Price list"),
    "qty": ("الكمية", "Quantity"), "reorder_point": ("حد إعادة الطلب", "Reorder point"), "returns": ("المرتجعات", "Returns"),
    "revenue": ("الإيرادات", "Revenue"), "section": ("القسم", "Section"), "shipping": ("التوصيل", "Shipping"), "sku": ("الصنف", "SKU"),
    "status_note": ("ملاحظة الحالة", "Status note"), "subledger_value": ("قيمة الدفتر الفرعي", "Sub-ledger value"),
    "suggested_qty": ("الكمية المقترحة", "Suggested quantity"), "total": ("الإجمالي", "Total"), "type": ("النوع", "Type"),
    "velocity_per_day": ("المبيع اليومي", "Sold per day"), "warehouse": ("المخزن", "Warehouse"), "report": ("التقرير", "Report"),
    "generated_at": ("وقت الإنشاء", "Generated at"), "from": ("من", "From"), "to": ("إلى", "To"),
    "cash_bank": ("النقد والبنوك", "Cash & bank"), "gateway_clearing": ("مقاصة بوابة الدفع", "Payment gateway clearing"),
    "ap": ("الدائنون (الموردون)", "Accounts payable"), "ar": ("المدينون (العملاء)", "Accounts receivable"),
    "inventory": ("المخزون", "Inventory"), "customer_advances": ("دفعات العملاء المقدمة", "Customer advances"),
}


SETTING_TITLES = {
    "inventory.reservation_ttl_minutes": ("مدة حجز المخزون للسلة (دقائق)", "Cart stock reservation time (minutes)"),
    "inventory.safety_stock_reduces_available": ("مخزون الأمان يُخصم من المتاح", "Safety stock reduces available stock"),
    "inventory.allow_backorder": ("السماح بالطلب عند نفاد المخزون", "Allow backorders"),
    "pricing.margin_policy": ("سياسة البيع تحت الهامش", "Below-margin pricing policy"),
    "pricing.default_min_margin": ("الحد الأدنى الافتراضي للهامش", "Default minimum margin"),
    "purchasing.match_tolerance_qty_pct": ("سماحية فرق الكمية في المطابقة %", "Matching tolerance — quantity %"),
    "purchasing.match_tolerance_price_pct": ("سماحية فرق السعر في المطابقة %", "Matching tolerance — price %"),
    "approvals.po_thresholds": ("حدود اعتماد أوامر الشراء", "Purchase order approval limits"),
    "approvals.refund_support_limit": ("حد الرد لموظف الدعم (د.ك)", "Support refund limit (KWD)"),
    "shipping.min_order": ("الحد الأدنى للطلب (د.ك)", "Minimum order (KWD)"),
    "shipping.tiers": ("شرائح رسوم التوصيل", "Delivery fee tiers"),
    "shipping.free_max_weight_kg": ("أقصى وزن للتوصيل المجاني (كغ)", "Max weight for free delivery (kg)"),
    "payments.cod_enabled": ("الدفع عند الاستلام", "Cash on delivery"),
    "orders.max_qty_per_line": ("أقصى كمية لكل صنف في الطلب", "Max quantity per order line"),
    "tax.kw_vat_status": ("حالة ضريبة القيمة المضافة في الكويت", "Kuwait VAT status"),
    "legal.policies_approved": ("السياسات القانونية معتمدة", "Legal policies approved"),
    "report": ("التقرير", "Report"), "profit_and_loss": ("قائمة الدخل", "Profit & loss"), "trial_balance": ("ميزان المراجعة", "Trial balance"),
    "balance_sheet": ("الميزانية", "Balance sheet"), "general_ledger": ("دفتر الأستاذ", "General ledger"), "ap_aging": ("أعمار الدائنين", "AP aging"),
    "ar_aging": ("أعمار المدينين", "AR aging"), "inventory_vs_gl": ("المخزون مقابل الأستاذ", "Inventory vs GL"),
}


def label(code, lang):
    if code is None or code == "":
        return ""
    found = LABELS.get(str(code)) or SETTING_TITLES.get(str(code))
    if found:
        return found[0] if lang == "ar" else found[1]
    return str(code).replace("_", " ")
