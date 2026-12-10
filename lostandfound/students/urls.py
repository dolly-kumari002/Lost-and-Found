from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("items/<int:pk>/photo/", views.item_photo, name="item_photo"),
    path("staff/handovers/<int:pk>/proof/", views.handover_proof, name="handover_proof"),
    path("items/new/", views.report_item, name="report_item"),
    path("items/<int:pk>/submit-to-campus/", views.submit_found_item, name="submit_found_item"),
    path("items/<int:pk>/", views.item_detail, name="item_detail"),
    path("items/<int:pk>/claim/", views.submit_claim, name="submit_claim"),
    path("account/", views.dashboard, name="dashboard"),
    path("accounts/register/", views.register, name="register"),
    path("accounts/activate/<str:user_id>/<str:token>/", views.activate_account, name="activate_account"),
    path("accounts/activation/resend/", views.resend_activation, name="resend_activation"),
    path("accounts/login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
]
