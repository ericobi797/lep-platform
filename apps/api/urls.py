from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

app_name = "api"

router = SimpleRouter()
router.register("countries", views.CountryViewSet, basename="country")
router.register("records", views.RecordViewSet, basename="record")
router.register("users", views.UserViewSet, basename="user")

urlpatterns = [
    path("auth/token/", views.ObtainTokenView.as_view(), name="token-obtain"),
    path("auth/logout/", views.RevokeTokenView.as_view(), name="token-revoke"),
    path("me/", views.CurrentUserView.as_view(), name="me"),
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    *router.urls,
]
