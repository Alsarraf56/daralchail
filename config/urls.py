from django.contrib import admin
from django.urls import include, path, re_path

from apps.core.media import product_media

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("api/v1/", include("apps.api.urls")),
    path("admin-panel/", include("apps.adminpanel.urls")),
    re_path(r"^media/products/(?P<path>[\w./-]+)$", product_media),
    path("", include("apps.storefront.urls")),
]

handler404 = "apps.storefront.views.cms_redirect_or_404"
handler500 = "apps.storefront.views.server_error"
