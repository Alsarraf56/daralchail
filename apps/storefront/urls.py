from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.root),
    path("robots.txt", v.robots),
    path("sitemap.xml", v.sitemap),
    path("manifest.webmanifest", v.pwa_file, {"name": "manifest.webmanifest"}),
    path("sw.js", v.pwa_file, {"name": "sw.js"}),
    path("offline.html", v.pwa_file, {"name": "offline.html"}),
    path("sandbox-gateway/<str:ref>/", v.sandbox_gateway),
]
_lang = [
    ("", v.home),
    ("c/<slug:slug>/", v.category),
    ("search/", v.search),
    ("offers/", v.offers),
    ("bundles/", v.bundles),
    ("p/<slug:slug>/", v.product),
    ("cart/", v.cart_view),
    ("cart/add/", v.cart_add),
    ("cart/update/", v.cart_update),
    ("checkout/", v.checkout),
    ("order/<uuid:public_id>/", v.order_view),
    ("order/<uuid:public_id>/pay/", v.order_retry_payment),
    ("order/<uuid:public_id>/paid/", v.order_paid_return),
    ("order/<uuid:public_id>/return/", v.order_return),
    ("invoice/<str:number>.pdf", v.invoice_pdf),
    ("favourites/", v.favourites),
    ("fav/toggle/", v.fav_toggle),
    ("account/", v.account),
    ("account/orders/", v.account_orders),
    ("account/orders/<uuid:public_id>/reorder/", v.order_reorder),
    ("account/login/", v.account_login),
    ("account/register/", v.account_register),
    ("account/verify/", v.account_verify),
    ("account/forgot/", v.account_forgot),
    ("account/reset/", v.account_reset),
    ("account/logout/", v.account_logout),
    ("account/data-request/", v.account_data_request),
    ("account/profile/", v.account_profile),
    ("account/password/", v.account_password),
    ("account/address/", v.account_address),
    ("page/<slug:slug>/", v.cms_page),
]
for route, view in _lang:
    for code in ("ar", "en"):
        urlpatterns.append(path(f"{code}/{route}", view, {"lang": code}))
