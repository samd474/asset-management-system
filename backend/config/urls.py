from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import SimpleRouter

from inventory import auth, views

router = SimpleRouter()
router.register("assets", views.AssetViewSet, basename="asset")
router.register("people", views.PersonViewSet, basename="person")
router.register("locations", views.LocationViewSet, basename="location")
router.register("sync-runs", views.SyncRunViewSet, basename="sync-run")
router.register("conflicts", views.ConflictViewSet, basename="conflict")
router.register("device-actions", views.DeviceActionViewSet, basename="device-action")

urlpatterns = [
    path("healthz", views.healthz),
    path("readyz", views.readyz),
    path("auth/login", auth.login_start),
    path("auth/callback", auth.login_callback),
    path("auth/logout", auth.sign_out),
    path("api/me/", views.MeView.as_view()),
    path("api/dashboard/", views.DashboardView.as_view()),
    path("api/", include(router.urls)),
]
# Django admin accepts passwords, so it only exists when local sign-in is allowed.
if settings.LOCAL_LOGIN_ENABLED:
    urlpatterns.append(path("admin/", admin.site.urls))
