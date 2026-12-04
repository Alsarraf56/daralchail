from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("api/v1/", include("apps.api.urls")),
    path("admin-panel/", include("apps.adminpanel.urls")),
    path("", include("apps.storefront.urls")),
]

handler404 = "apps.storefront.views.cms_redirect_or_404"
handler500 = "apps.storefront.views.server_error"
