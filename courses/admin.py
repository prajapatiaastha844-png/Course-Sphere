from django.contrib import admin

from accounts.models import Enrollment
from .models import Cart, Course, CourseContent, Order


class CourseContentInline(admin.TabularInline):
    model = CourseContent
    extra = 1
    fields = ("title", "position", "video_url", "notes_file")


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "instructor", "price", "level", "is_published", "created_at")
    list_filter = ("category", "level", "is_published", "created_at")
    search_fields = ("title", "category", "description", "instructor__name")
    inlines = [CourseContentInline]


@admin.register(CourseContent)
class CourseContentAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "position", "video_url")
    list_filter = ("course",)
    search_fields = ("title", "course__title", "content")


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "quantity")
    list_filter = ("course",)
    search_fields = ("student__name", "student__email", "course__title")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "student", "total_amount", "currency", "status", "razorpay_order_id", "created_at")
    list_filter = ("status", "currency", "created_at")
    search_fields = ("student__name", "student__email", "razorpay_order_id", "razorpay_payment_id")


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "date_enrolled")
    list_filter = ("course", "date_enrolled")
    search_fields = ("student__name", "student__email", "course__title")
