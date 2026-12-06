from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.dashboard),
    path("login/", v.login_view),
    path("mfa/", v.mfa_view),
    path("logout/", v.logout_view),
    path("lang/<str:lang>/", v.set_lang),
    path("r/<slug:slug>/", v.resource_list),
    path("r/<slug:slug>/<int:pk>/", v.resource_detail),
    path("r/<slug:slug>/<int:pk>/<slug:code>/", v.resource_action),
    path("shipments/<int:pk>/packing.pdf", v.shipment_packing_pdf),
    path("new/<slug:kind>/", v.create_form),
    path("reports/", v.reports_view),
    path("reports/<slug:name>/", v.reports_view),
    path("imports/", v.imports_view),
    path("imports/template/<slug:kind>.csv", v.import_template),
    path("settings/", v.settings_view),
    path("company/", v.company_view),
    path("payments/", v.payments_view),
    path("coupons/", v.coupons_view),
    path("stock/", v.stock_view),
    path("users/", v.users_view),
    path("cms/", v.cms_view),
    path("cms/<int:page_id>/", v.cms_view),
]
