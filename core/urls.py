from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("countries/<int:pk>/", views.country_dashboard, name="country-dashboard"),
    path("records/", views.record_list, name="record-list"),
    path("health/", views.health, name="health"),
    path("accounts/login/", views.RateLimitedLoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
]
