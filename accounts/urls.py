from django.contrib.auth import views as auth_views
from django.urls import path

from .forms import EmailAuthenticationForm
from . import views


app_name = "accounts"

urlpatterns = [
    path("register/<str:role>/", views.register, name="register"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            authentication_form=EmailAuthenticationForm,
            template_name="accounts/login.html",
            next_page="accounts:dashboard",
        ),
        name="login",
    ),
    path(
        "logout/",
        auth_views.LogoutView.as_view(next_page="accounts:login"),
        name="logout",
    ),
    path("forgot-password/", views.forgot_password, name="forgot_password"),
    path("reset-password/", views.reset_password, name="reset_password"),
    path(
        "admin/directory/",
        views.registered_members_list,
        name="registered_members",
    ),
    path(
        "admin/<str:section>/",
        views.admin_section,
        name="admin_section",
    ),
    path(
        "admin/<str:section>/add/",
        views.admin_add,
        name="admin_add",
    ),
    path(
        "admin/<str:section>/<int:pk>/",
        views.admin_record,
        {"action": "view"},
        name="admin_record",
    ),
    path(
        "admin/<str:section>/<int:pk>/edit/",
        views.admin_record,
        {"action": "edit"},
        name="admin_record_edit",
    ),
    path(
        "admin/<str:section>/<int:pk>/delete/",
        views.admin_record,
        {"action": "delete"},
        name="admin_record_delete",
    ),
    path(
        "admin/<str:section>/<int:pk>/toggle-active/",
        views.admin_toggle_user_active,
        name="admin_record_toggle_active",
    ),
    path("chart/enrollments/", views.course_enrollments_chart, name="course_enrollments_chart"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("profile/", views.student_profile, name="student_profile"),
    path("profile/edit/", views.student_profile_edit, name="student_profile_edit"),
    path("instructor/profile/", views.instructor_profile, name="instructor_profile"),
    path("instructor/profile/edit/", views.instructor_profile_edit, name="instructor_profile_edit"),
]
