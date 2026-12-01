from django.contrib import admin

from .models import Admin, Instructor, PasswordResetOTP, Student


def _set_profile_users_active(modeladmin, request, queryset, is_active):
    user_ids = queryset.exclude(user_id__isnull=True).values_list("user_id", flat=True)
    user_model = Student._meta.get_field("user").remote_field.model
    updated = user_model.objects.filter(pk__in=user_ids).exclude(pk=request.user.pk).update(
        is_active=is_active
    )
    verb = "reactivated" if is_active else "deactivated"
    modeladmin.message_user(request, f"{updated} user account(s) {verb}.")


@admin.action(description="Deactivate selected user accounts")
def deactivate_profile_users(modeladmin, request, queryset):
    _set_profile_users_active(modeladmin, request, queryset, False)


@admin.action(description="Reactivate selected user accounts")
def reactivate_profile_users(modeladmin, request, queryset):
    _set_profile_users_active(modeladmin, request, queryset, True)


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "student_id", "is_active", "enrollment_date")
    list_filter = ("user__is_active", "enrollment_date")
    search_fields = ("name", "email", "student_id", "user__username")
    ordering = ("-enrollment_date", "name")
    date_hierarchy = "enrollment_date"
    list_select_related = ("user",)
    actions = (deactivate_profile_users, reactivate_profile_users)

    @admin.display(boolean=True, ordering="user__is_active", description="Active")
    def is_active(self, obj):
        return bool(obj.user_id and obj.user.is_active)


@admin.register(Instructor)
class InstructorAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "employee_id", "specialization", "is_active")
    list_filter = ("specialization", "user__is_active")
    search_fields = ("name", "email", "employee_id", "specialization", "user__username")
    ordering = ("name",)
    list_select_related = ("user",)
    actions = (deactivate_profile_users, reactivate_profile_users)

    @admin.display(boolean=True, ordering="user__is_active", description="Active")
    def is_active(self, obj):
        return bool(obj.user_id and obj.user.is_active)


@admin.register(Admin)
class AdminProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "is_active", "is_staff")
    list_filter = ("user__is_active", "user__is_staff", "user__is_superuser")
    search_fields = ("name", "email", "user__username")
    ordering = ("name",)
    list_select_related = ("user",)

    @admin.display(boolean=True, ordering="user__is_active", description="Active")
    def is_active(self, obj):
        return bool(obj.user_id and obj.user.is_active)

    @admin.display(boolean=True, ordering="user__is_staff", description="Staff")
    def is_staff(self, obj):
        return bool(obj.user_id and obj.user.is_staff)


@admin.register(PasswordResetOTP)
class PasswordResetOTPAdmin(admin.ModelAdmin):
    list_display = ("user", "created_at", "expires_at", "attempts", "consumed_at")
    list_filter = ("attempts", "created_at", "consumed_at")
    search_fields = ("user__username", "user__email")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("user",)
