from django.contrib import admin

from accounts.models import Enrollment
from .models import (
    Cart,
    Choice,
    ContactMessage,
    Course,
    CourseCertificate,
    CourseContent,
    CourseModule,
    CourseReview,
    LessonComment,
    LessonProgress,
    Order,
    PromoCode,
    Question,
    Quiz,
    QuizAttempt,
)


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


@admin.register(CourseModule)
class CourseModuleAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "position")
    list_filter = ("course",)
    search_fields = ("title", "course__title", "description")
    ordering = ("course__title", "position")
    list_select_related = ("course",)


@admin.register(PromoCode)
class PromoCodeAdmin(admin.ModelAdmin):
    list_display = ("code", "discount_percent", "times_used", "max_uses", "valid_from", "valid_until", "is_active")
    list_filter = ("is_active", "valid_from", "valid_until")
    search_fields = ("code",)
    ordering = ("-valid_until",)


@admin.register(LessonProgress)
class LessonProgressAdmin(admin.ModelAdmin):
    list_display = ("student", "lesson", "completed_at")
    list_filter = ("lesson__course", "completed_at")
    search_fields = ("student__name", "student__email", "lesson__title")
    ordering = ("-completed_at",)
    list_select_related = ("student", "lesson")


@admin.register(CourseCertificate)
class CourseCertificateAdmin(admin.ModelAdmin):
    list_display = ("certificate_id", "student", "course", "issued_at")
    list_filter = ("course", "issued_at")
    search_fields = ("certificate_id", "student__name", "student__email", "course__title")
    ordering = ("-issued_at",)
    list_select_related = ("student", "course")


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 4


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("text", "quiz", "position")
    list_filter = ("quiz__course", "quiz")
    search_fields = ("text", "quiz__title")
    ordering = ("quiz", "position")
    inlines = [ChoiceInline]


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "module", "pass_score")
    list_filter = ("course",)
    search_fields = ("title", "course__title", "module__title")
    list_select_related = ("course", "module")


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    list_display = ("student", "quiz", "score", "passed", "attempted_at")
    list_filter = ("passed", "quiz__course", "attempted_at")
    search_fields = ("student__name", "student__email", "quiz__title")
    ordering = ("-attempted_at",)
    list_select_related = ("student", "quiz")


@admin.register(CourseReview)
class CourseReviewAdmin(admin.ModelAdmin):
    list_display = ("course", "student", "rating", "created_at")
    list_filter = ("rating", "course", "created_at")
    search_fields = ("course__title", "student__name", "comment")
    ordering = ("-created_at",)
    list_select_related = ("course", "student")


@admin.register(LessonComment)
class LessonCommentAdmin(admin.ModelAdmin):
    list_display = ("lesson", "author", "parent", "created_at")
    list_filter = ("lesson__course", "created_at")
    search_fields = ("body", "author__username", "lesson__title")
    ordering = ("-created_at",)
    list_select_related = ("lesson", "author", "parent")


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("subject", "student", "instructor", "course", "priority", "is_read", "created_at")
    list_filter = ("priority", "is_read", "created_at")
    search_fields = ("subject", "message", "student__username", "student__email", "instructor__name")
    ordering = ("-created_at",)
    list_select_related = ("student", "instructor", "course")
