from django.contrib import admin

from accounts.models import Enrollment
from .models import Cart, Course, CourseContent, Order


class CoursePriceFilter(admin.SimpleListFilter):
    title = "price type"
    parameter_name = "price_type"

    def lookups(self, request, model_admin):
        return (
            ("free", "Free"),
            ("paid", "Paid"),
        )

    def queryset(self, request, queryset):
        if self.value() == "free":
            return queryset.filter(price=0)
        if self.value() == "paid":
            return queryset.filter(price__gt=0)
        return queryset


class CourseContentInline(admin.TabularInline):
    model = CourseContent
    extra = 1
    fields = ("title", "position", "video_url", "notes_file")


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "instructor", "price", "level", "is_published", "created_at")
    list_filter = ("category", "level", "is_published", CoursePriceFilter, "instructor", "created_at")
    search_fields = ("title", "category", "description", "instructor__name", "instructor__email")
    ordering = ("-created_at", "title")
    date_hierarchy = "created_at"
    list_select_related = ("instructor",)
    inlines = [CourseContentInline]


@admin.register(CourseContent)
class CourseContentAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "position", "video_url")
    list_filter = ("course", "course__category")
    search_fields = ("title", "course__title", "content")
    ordering = ("course__title", "position", "title")
    list_select_related = ("course",)


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "quantity")
    list_filter = ("course", "quantity")
    search_fields = ("student__name", "student__email", "student__student_id", "course__title")
    ordering = ("-id",)
    list_select_related = ("student", "course")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "student", "total_amount", "currency", "status", "razorpay_order_id", "created_at")
    list_filter = ("status", "currency", "created_at")
    search_fields = ("id", "student__name", "student__email", "razorpay_order_id", "razorpay_payment_id")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("student",)


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "date_enrolled")
    list_filter = ("course", "course__category", "date_enrolled")
    search_fields = ("student__name", "student__email", "student__student_id", "course__title")
    ordering = ("-date_enrolled",)
    date_hierarchy = "date_enrolled"
    list_select_related = ("student", "course")
