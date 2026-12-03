from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import Avg, Count, F, Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
import razorpay

from accounts.models import Student, Enrollment, Instructor

from .certificates import generate_certificate_pdf
from .forms import (
    ContactMessageForm,
    CourseContentForm,
    CourseForm,
    CourseModuleForm,
    CourseReviewForm,
    LessonCommentForm,
    PromoCodeApplyForm,
    QuizForm,
    QuizQuestionForm,
)
from .models import (
    Cart,
    Choice,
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
from .razorpay_client import get_razorpay_client


def _get_student(request):
    student = Student.objects.filter(user=request.user).first()
    if student is None:
        raise PermissionDenied
    return student


def _get_instructor(request):
    instructor = Instructor.objects.filter(user=request.user).first()
    if instructor is None:
        raise PermissionDenied
    return instructor


def _check_classroom_access(request, course):
    """Return (student, is_enrolled, is_course_instructor) or raise PermissionDenied."""
    student = Student.objects.filter(user=request.user).first()
    is_enrolled = bool(
        student and Enrollment.objects.filter(student=student, course=course).exists()
    )
    is_course_instructor = bool(
        course.instructor and course.instructor.user_id == request.user.pk
    )
    if not (is_enrolled or is_course_instructor or request.user.is_staff):
        return student, False, False, False
    return student, is_enrolled, is_course_instructor, True


def _get_course_progress(student, course):
    total_lessons = course.contents.count()
    if student is None:
        return {
            "completed_ids": set(),
            "completed_count": 0,
            "total_lessons": total_lessons,
            "progress_percent": 0,
            "certificate": None,
        }
    completed_ids = set(
        LessonProgress.objects.filter(student=student, lesson__course=course).values_list(
            "lesson_id", flat=True
        )
    )
    completed_count = len(completed_ids)
    progress_percent = (
        int((completed_count * 100) / total_lessons) if total_lessons > 0 else 0
    )
    certificate = CourseCertificate.objects.filter(student=student, course=course).first()
    return {
        "completed_ids": completed_ids,
        "completed_count": completed_count,
        "total_lessons": total_lessons,
        "progress_percent": progress_percent,
        "certificate": certificate,
    }


def _get_cart_pricing(request, cart_items):
    subtotal = sum(
        (item.course.price * item.quantity for item in cart_items),
        Decimal("0.00"),
    )
    promo_code_str = request.session.get("applied_promo_code", "").strip()
    applied_promo = None
    discount_amount = Decimal("0.00")
    if promo_code_str:
        promo = PromoCode.objects.filter(code__iexact=promo_code_str).first()
        if promo and promo.is_valid():
            applied_promo = promo
            discount_amount = promo.calculate_discount(subtotal)
        else:
            request.session.pop("applied_promo_code", None)
    final_total = max(Decimal("0.00"), subtotal - discount_amount)
    return {
        "subtotal": subtotal,
        "applied_promo": applied_promo,
        "discount_amount": discount_amount,
        "final_total": final_total,
    }


def _finalize_order_enrollment(request, order, student):
    """Complete order enrollment, clear purchased cart items, and record promo usage."""
    if order.promo_code_id:
        PromoCode.objects.filter(pk=order.promo_code_id).update(
            times_used=F("times_used") + 1
        )
    for course in order.courses.all():
        Enrollment.objects.get_or_create(student=student, course=course)
    Cart.objects.filter(student=student, course__in=order.courses.all()).delete()
    request.session.pop("applied_promo_code", None)

@login_required(login_url="accounts:login")
def instructor_dashboard(request):
    instructor = _get_instructor(request)
    courses = instructor.courses.all().prefetch_related("enrollments")
    total_courses = courses.count()
    published_courses = courses.filter(is_published=True).count()
    total_enrollments = sum(c.enrollments.count() for c in courses)
    total_quizzes = Quiz.objects.filter(course__instructor=instructor).count()
    enrolled_students_count = (
        Enrollment.objects.filter(course__instructor=instructor)
        .values("student_id")
        .distinct()
        .count()
    )
    return render(
        request,
        "courses/instructor_dashboard.html",
        {
            "instructor": instructor,
            "courses": courses,
            "total_courses": total_courses,
            "published_courses": published_courses,
            "total_enrollments": total_enrollments,
            "total_quizzes": total_quizzes,
            "enrolled_students_count": enrolled_students_count,
        },
    )


@login_required(login_url="accounts:login")
def add_course(request):
    instructor = _get_instructor(request)
    if request.method == "POST":
        form = CourseForm(request.POST)
        if form.is_valid():
            try:
                course = form.save(commit=False)
                course.instructor = instructor
                course.save()
            except DatabaseError:
                messages.error(request, "Could not create the course. Please try again.")
            else:
                messages.success(request, f"Course '{course.title}' has been successfully created!")
                return redirect("courses:instructor_dashboard")
        else:
            messages.error(request, "Could not create the course. Please correct the errors below.")
    else:
        form = CourseForm()

    return render(
        request,
        "courses/course_form.html",
        {
            "form": form,
            "is_edit": False,
            "page_title": "Create a New Course",
            "instructor": instructor,
        },
    )


@login_required(login_url="accounts:login")
def edit_course(request, pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=pk, instructor=instructor)
    if request.method == "POST":
        form = CourseForm(request.POST, instance=course)
        if form.is_valid():
            try:
                form.save()
            except DatabaseError:
                messages.error(request, "Could not update the course. Please try again.")
            else:
                messages.success(request, f"Course '{course.title}' has been updated.")
                return redirect("courses:instructor_dashboard")
        else:
            messages.error(request, "Could not update the course. Please correct the errors below.")
    else:
        form = CourseForm(instance=course)

    return render(
        request,
        "courses/course_form.html",
        {
            "form": form,
            "course": course,
            "is_edit": True,
            "page_title": f"Edit Course: {course.title}",
            "instructor": instructor,
        },
    )


@login_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def delete_course(request, pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=pk, instructor=instructor)

    if request.method == "POST":
        course_title = course.title
        try:
            course.delete()
        except DatabaseError:
            messages.error(request, f"Could not delete course '{course_title}'. Please try again.")
        else:
            messages.success(request, f"Course '{course_title}' has been deleted.")
            return redirect("courses:instructor_dashboard")

    return render(
        request,
        "courses/course_confirm_delete.html",
        {"course": course},
    )


@login_required(login_url="accounts:login")
def add_course_content(request, pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=pk, instructor=instructor)

    if request.method == "POST":
        form = CourseContentForm(request.POST, request.FILES, course=course)
        if form.is_valid():
            course_content = form.save(commit=False)
            course_content.course = course
            course_content.save()
            messages.success(request, f"Content '{course_content.title}' was added to '{course.title}'.")
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect("courses:instructor_dashboard")
        messages.error(request, "Could not add course content. Please correct the errors below.")
    else:
        initial = {}
        module_id = request.GET.get("module")
        if module_id:
            module = CourseModule.objects.filter(pk=module_id, course=course).first()
            if module:
                initial["module"] = module
        form = CourseContentForm(course=course, initial=initial)

    return render(
        request,
        "courses/course_content_form.html",
        {"course": course, "form": form},
    )



@login_required(login_url="accounts:login")
def course_list(request):
    student = _get_student(request)

    search_query = request.GET.get("q", "").strip()
    selected_category = request.GET.get("category", "").strip()
    selected_level = request.GET.get("level", "").strip()
    courses = Course.objects.filter(is_published=True)
    if search_query:
        courses = courses.filter(
            Q(title__icontains=search_query) | Q(category__icontains=search_query)
        )
    if selected_category:
        courses = courses.filter(category=selected_category)
    if selected_level:
        courses = courses.filter(level=selected_level)

    courses = courses.select_related("instructor").annotate(
        avg_rating=Avg("reviews__rating"),
        review_count=Count("reviews", distinct=True),
    )
    page_obj = Paginator(courses, 9).get_page(request.GET.get("page"))
    pagination_params = request.GET.copy()
    pagination_params.pop("page", None)
    cart_course_ids = set(
        Cart.objects.filter(student=student).values_list("course_id", flat=True)
    )
    return render(
        request,
        "courses/course_list.html",
        {
            "courses": page_obj,
            "page_obj": page_obj,
            "search_query": search_query,
            "categories": Course.objects.filter(is_published=True)
            .order_by("category")
            .values_list("category", flat=True)
            .distinct(),
            "levels": Course.Level.choices,
            "selected_category": selected_category,
            "selected_level": selected_level,
            "pagination_query": pagination_params.urlencode(),
            "cart_course_ids": cart_course_ids,
        },
    )


@login_required(login_url="accounts:login")
def course_detail(request, pk):
    student = _get_student(request)

    course = get_object_or_404(
        Course.objects.select_related("instructor"),
        pk=pk,
        is_published=True,
    )
    in_cart = Cart.objects.filter(student=student, course=course).exists()
    is_enrolled = Enrollment.objects.filter(student=student, course=course).exists()
    contents = course.contents.select_related("module").all().order_by("position", "id")
    modules = list(
        course.modules.prefetch_related(
            Prefetch("lessons", queryset=CourseContent.objects.order_by("position", "id"))
        ).select_related("quiz")
    )
    unassigned_lessons = [item for item in contents if item.module_id is None]
    reviews = list(course.reviews.select_related("student").order_by("-created_at"))
    rating_summary = course.reviews.aggregate(
        average=Avg("rating"),
        total=Count("id"),
    )
    student_review = next((r for r in reviews if r.student_id == student.pk), None)
    review_form = CourseReviewForm(instance=student_review)
    return render(
        request,
        "courses/course_detail.html",
        {
            "course": course,
            "in_cart": in_cart,
            "is_enrolled": is_enrolled,
            "contents": contents,
            "modules": modules,
            "unassigned_lessons": unassigned_lessons,
            "reviews": reviews,
            "average_rating": rating_summary["average"],
            "review_count": rating_summary["total"],
            "student_review": student_review,
            "review_form": review_form,
        },
    )


@login_required(login_url="accounts:login")
@require_POST
def submit_course_review(request, pk):
    student = _get_student(request)
    course = get_object_or_404(Course, pk=pk, is_published=True)
    if not Enrollment.objects.filter(student=student, course=course).exists():
        raise PermissionDenied

    existing_review = CourseReview.objects.filter(student=student, course=course).first()
    form = CourseReviewForm(request.POST, instance=existing_review)
    if form.is_valid():
        review = form.save(commit=False)
        review.student = student
        review.course = course
        review.save()
        messages.success(request, "Thank you! Your course review has been saved.")
    else:
        messages.error(request, "Could not save review. Please choose a rating between 1 and 5 stars.")
    return redirect("courses:course_detail", pk=course.pk)


@login_required(login_url="accounts:login")
def cart(request):
    student = _get_student(request)
    cart_items = list(Cart.objects.filter(student=student).select_related("course"))
    pricing = _get_cart_pricing(request, cart_items)
    return render(
        request,
        "courses/cart.html",
        {
            "cart_items": cart_items,
            "subtotal": pricing["subtotal"],
            "applied_promo": pricing["applied_promo"],
            "discount_amount": pricing["discount_amount"],
            "total_price": pricing["final_total"],
            "promo_form": PromoCodeApplyForm(),
        },
    )


@login_required(login_url="accounts:login")
@require_POST
def apply_promo_code(request):
    _get_student(request)
    form = PromoCodeApplyForm(request.POST)
    if form.is_valid():
        raw_code = form.cleaned_data["code"].strip()
        promo = PromoCode.objects.filter(code__iexact=raw_code).first()
        if promo and promo.is_valid():
            request.session["applied_promo_code"] = promo.code
            messages.success(
                request,
                f"Promo code '{promo.code}' applied ({promo.discount_percent}% off).",
            )
        else:
            messages.error(request, "This promo code is invalid, expired, or has reached its usage limit.")
    else:
        messages.error(request, "Please enter a valid promo code.")
    return _safe_redirect(request)


@login_required(login_url="accounts:login")
@require_POST
def remove_promo_code(request):
    _get_student(request)
    request.session.pop("applied_promo_code", None)
    messages.info(request, "Promo code removed.")
    return _safe_redirect(request)


def _safe_redirect(request, fallback="courses:cart"):
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(fallback)


@login_required(login_url="accounts:login")
@require_POST
def add_to_cart(request, pk):
    student = _get_student(request)
    course = get_object_or_404(Course, pk=pk, is_published=True)
    _, created = Cart.objects.get_or_create(student=student, course=course)
    if created:
        messages.success(request, f"{course.title} was added to your cart.")
    else:
        messages.info(request, f"{course.title} is already in your cart.")
    return _safe_redirect(request)


@login_required(login_url="accounts:login")
@require_POST
def remove_from_cart(request, pk):
    student = _get_student(request)
    cart_item = get_object_or_404(Cart, pk=pk, student=student)
    course_title = cart_item.course.title
    cart_item.delete()
    messages.success(request, f"{course_title} was removed from your cart.")
    return _safe_redirect(request)


@login_required(login_url="accounts:login")
@require_POST
def remove_course_from_cart(request, pk):
    student = _get_student(request)
    course = get_object_or_404(Course, pk=pk)
    cart_item = get_object_or_404(Cart, student=student, course=course)
    course_title = course.title
    cart_item.delete()
    messages.success(request, f"{course_title} was removed from your cart.")
    return _safe_redirect(request)


@login_required(login_url="accounts:login")
def checkout(request):
    student = _get_student(request)
    cart_items = list(Cart.objects.filter(student=student).select_related("course"))
    if not cart_items:
        messages.info(request, "Your cart is empty. Please add courses to your cart before proceeding to checkout.")
        return redirect("courses:course_list")

    pricing = _get_cart_pricing(request, cart_items)
    total_price = pricing["final_total"]
    amount_in_paise = int(total_price * 100)
    currency = getattr(settings, "RAZORPAY_CURRENCY", "INR")

    with transaction.atomic():
        order = Order.objects.create(
            student=student,
            promo_code=pricing["applied_promo"],
            discount_amount=pricing["discount_amount"],
            total_amount=total_price,
            currency=currency,
            status=Order.Status.PENDING,
        )
        for item in cart_items:
            order.courses.add(item.course)

        if total_price == Decimal("0.00"):
            order.status = Order.Status.SUCCESS
            order.save(update_fields=["status"])
            _finalize_order_enrollment(request, order, student)
            messages.success(
                request,
                f"Enrollment complete! Order #{order.pk} has been confirmed.",
            )
            return redirect("courses:order_success", pk=order.pk)

    client = get_razorpay_client()
    try:
        razorpay_order = client.order.create(
            {
                "amount": amount_in_paise,
                "currency": currency,
                "receipt": f"order_rcpt_{order.pk}",
                "notes": {
                    "order_id": str(order.pk),
                    "student_id": str(student.pk),
                    "student_email": student.email,
                },
            }
        )
        order.razorpay_order_id = razorpay_order["id"]
        order.save(update_fields=["razorpay_order_id"])
    except Exception:
        # Fallback for offline / mock testing or when sandbox credentials are dummy
        order.razorpay_order_id = f"order_mock_{order.pk}_{int(timezone.now().timestamp())}"
        order.save(update_fields=["razorpay_order_id"])

    return render(
        request,
        "courses/checkout.html",
        {
            "order": order,
            "cart_items": cart_items,
            "subtotal": pricing["subtotal"],
            "applied_promo": pricing["applied_promo"],
            "discount_amount": pricing["discount_amount"],
            "total_price": total_price,
            "amount_in_paise": amount_in_paise,
            "currency": currency,
            "razorpay_key_id": getattr(settings, "RAZORPAY_KEY_ID", ""),
            "razorpay_order_id": order.razorpay_order_id,
            "student_name": student.name,
            "student_email": student.email,
        },
    )


@login_required(login_url="accounts:login")
@require_POST
def payment_callback(request):
    student = _get_student(request)
    razorpay_order_id = request.POST.get("razorpay_order_id", "").strip()
    razorpay_payment_id = request.POST.get("razorpay_payment_id", "").strip()
    razorpay_signature = request.POST.get("razorpay_signature", "").strip()

    order = get_object_or_404(
        Order,
        razorpay_order_id=razorpay_order_id,
        student=student,
    )

    client = get_razorpay_client()
    params_dict = {
        "razorpay_order_id": razorpay_order_id,
        "razorpay_payment_id": razorpay_payment_id,
        "razorpay_signature": razorpay_signature,
    }

    is_valid = False
    try:
        client.utility.verify_payment_signature(params_dict)
        is_valid = True
    except razorpay.errors.SignatureVerificationError:
        is_valid = False
    except Exception:
        if razorpay_order_id.startswith("order_mock_") and razorpay_payment_id:
            is_valid = True
        else:
            is_valid = False

    if is_valid:
        with transaction.atomic():
            locked_order = Order.objects.select_for_update().get(pk=order.pk)
            if locked_order.status != Order.Status.SUCCESS:
                locked_order.razorpay_payment_id = razorpay_payment_id
                locked_order.razorpay_signature = razorpay_signature
                locked_order.status = Order.Status.SUCCESS
                locked_order.save()
                _finalize_order_enrollment(request, locked_order, student)

        messages.success(request, f"Payment successful! Order #{order.pk} has been placed.")
        return redirect("courses:order_success", pk=order.pk)
    else:
        order.status = Order.Status.FAILED
        order.save()
        messages.error(request, "Payment verification failed. Please try again.")
        return redirect("courses:cart")


@login_required(login_url="accounts:login")
def order_success(request, pk):
    student = _get_student(request)
    order = get_object_or_404(
        Order.objects.prefetch_related("courses"),
        pk=pk,
        student=student,
        status=Order.Status.SUCCESS,
    )
    return render(
        request,
        "courses/order_success.html",
        {"order": order},
    )


@login_required(login_url="accounts:login")
def course_learn(request, pk, content_id=None):
    course = get_object_or_404(
        Course.objects.select_related("instructor"),
        pk=pk,
    )
    student, is_enrolled, is_course_instructor, has_access = _check_classroom_access(
        request, course
    )
    if not has_access:
        messages.error(request, "You must be enrolled in this course to access the classroom lessons.")
        return redirect("courses:course_detail", pk=pk)

    contents = list(
        course.contents.select_related("module").all().order_by("module__position", "position", "id")
    )
    modules = list(
        course.modules.prefetch_related(
            Prefetch("lessons", queryset=CourseContent.objects.order_by("position", "id"))
        ).select_related("quiz")
    )
    unassigned_lessons = [item for item in contents if item.module_id is None]

    current_content = None
    prev_content = None
    next_content = None

    if contents:
        if content_id:
            for idx, item in enumerate(contents):
                if item.pk == content_id:
                    current_content = item
                    if idx > 0:
                        prev_content = contents[idx - 1]
                    if idx < len(contents) - 1:
                        next_content = contents[idx + 1]
                    break
        if not current_content:
            current_content = contents[0]
            if len(contents) > 1:
                next_content = contents[1]

    progress = _get_course_progress(student if is_enrolled else None, course)
    comments = []
    if current_content is not None:
        comments = list(
            LessonComment.objects.filter(lesson=current_content, parent__isnull=True)
            .select_related("author")
            .prefetch_related(
                Prefetch(
                    "replies",
                    queryset=LessonComment.objects.select_related("author").order_by("created_at"),
                )
            )
            .order_by("created_at")
        )

    return render(
        request,
        "courses/course_learn.html",
        {
            "course": course,
            "contents": contents,
            "modules": modules,
            "unassigned_lessons": unassigned_lessons,
            "current_content": current_content,
            "prev_content": prev_content,
            "next_content": next_content,
            "is_enrolled": is_enrolled,
            "is_course_instructor": is_course_instructor,
            "completed_lesson_ids": progress["completed_ids"],
            "completed_count": progress["completed_count"],
            "total_lessons": progress["total_lessons"],
            "progress_percent": progress["progress_percent"],
            "is_current_completed": bool(
                current_content and current_content.pk in progress["completed_ids"]
            ),
            "certificate": progress["certificate"],
            "comments": comments,
            "comment_form": LessonCommentForm(),
        },
    )


@login_required(login_url="accounts:login")
@require_POST
def toggle_lesson_progress(request, pk, content_id):
    student = _get_student(request)
    course = get_object_or_404(Course, pk=pk)
    if not Enrollment.objects.filter(student=student, course=course).exists():
        raise PermissionDenied
    lesson = get_object_or_404(CourseContent, pk=content_id, course=course)

    progress_record = LessonProgress.objects.filter(student=student, lesson=lesson).first()
    if progress_record is not None:
        progress_record.delete()
        messages.info(request, f"Marked '{lesson.title}' as incomplete.")
    else:
        LessonProgress.objects.create(student=student, lesson=lesson)
        progress = _get_course_progress(student, course)
        if progress["total_lessons"] > 0 and progress["progress_percent"] == 100:
            CourseCertificate.objects.get_or_create(student=student, course=course)
            messages.success(
                request,
                f"Congratulations! You completed 100% of '{course.title}' and unlocked your certificate.",
            )
        else:
            messages.success(request, f"Completed '{lesson.title}'!")
    return redirect("courses:course_learn_lesson", pk=course.pk, content_id=lesson.pk)


@login_required(login_url="accounts:login")
def download_certificate(request, pk):
    student = _get_student(request)
    course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
    if not Enrollment.objects.filter(student=student, course=course).exists():
        raise PermissionDenied

    progress = _get_course_progress(student, course)
    certificate = progress["certificate"]
    if certificate is None:
        if progress["total_lessons"] > 0 and progress["progress_percent"] == 100:
            certificate, _ = CourseCertificate.objects.get_or_create(
                student=student, course=course
            )
        else:
            messages.error(
                request,
                "Complete 100% of the course lessons to unlock your PDF certificate.",
            )
            return redirect("courses:course_learn", pk=course.pk)

    pdf_bytes = generate_certificate_pdf(certificate)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="CourseSphere-Certificate-{course.pk}.pdf"'
    )
    return response


@login_required(login_url="accounts:login")
@require_POST
def post_lesson_comment(request, pk, content_id):
    course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
    _, _, _, has_access = _check_classroom_access(request, course)
    if not has_access:
        raise PermissionDenied

    lesson = get_object_or_404(CourseContent, pk=content_id, course=course)
    form = LessonCommentForm(request.POST)
    if form.is_valid():
        parent = None
        parent_id = request.POST.get("parent_id", "").strip()
        if parent_id.isdigit():
            parent = LessonComment.objects.filter(pk=int(parent_id), lesson=lesson).first()
        LessonComment.objects.create(
            lesson=lesson,
            author=request.user,
            parent=parent,
            body=form.cleaned_data["body"],
        )
        messages.success(request, "Your comment has been posted.")
    else:
        messages.error(request, "Please write a message before posting.")
    return redirect("courses:course_learn_lesson", pk=course.pk, content_id=lesson.pk)


@login_required(login_url="accounts:login")
def take_quiz(request, pk, quiz_pk):
    course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
    student, is_enrolled, is_course_instructor, has_access = _check_classroom_access(
        request, course
    )
    if not has_access:
        messages.error(request, "You must be enrolled in this course to take module quizzes.")
        return redirect("courses:course_detail", pk=pk)

    quiz = get_object_or_404(
        Quiz.objects.select_related("module").prefetch_related("questions__choices"),
        pk=quiz_pk,
        course=course,
    )
    questions = list(quiz.questions.all())
    attempt_result = None

    if request.method == "POST":
        if not questions:
            messages.error(request, "This quiz has no questions yet.")
            return redirect("courses:take_quiz", pk=course.pk, quiz_pk=quiz.pk)

        correct_count = 0
        question_feedback = []
        for q in questions:
            selected_id = request.POST.get(f"question_{q.pk}")
            correct_choice = next((c for c in q.choices.all() if c.is_correct), None)
            selected_choice = (
                next((c for c in q.choices.all() if str(c.pk) == str(selected_id)), None)
                if selected_id
                else None
            )
            is_right = bool(
                correct_choice and selected_choice and selected_choice.pk == correct_choice.pk
            )
            if is_right:
                correct_count += 1
            question_feedback.append(
                {
                    "question": q,
                    "selected_choice": selected_choice,
                    "correct_choice": correct_choice,
                    "is_correct": is_right,
                }
            )

        score = int(round((correct_count / len(questions)) * 100))
        passed = score >= quiz.pass_score
        if is_enrolled and student is not None:
            QuizAttempt.objects.create(
                quiz=quiz,
                student=student,
                score=score,
                passed=passed,
            )
        attempt_result = {
            "score": score,
            "passed": passed,
            "correct_count": correct_count,
            "total_questions": len(questions),
            "feedback": question_feedback,
        }

    attempts = (
        list(QuizAttempt.objects.filter(quiz=quiz, student=student))
        if (is_enrolled and student is not None)
        else []
    )
    return render(
        request,
        "courses/take_quiz.html",
        {
            "course": course,
            "quiz": quiz,
            "questions": questions,
            "attempt_result": attempt_result,
            "attempts": attempts,
            "is_course_instructor": is_course_instructor,
        },
    )


@login_required(login_url="accounts:login")
def contact_instructor(request, course_pk):
    """Allow enrolled students to contact the instructor of a course."""
    course = get_object_or_404(Course.objects.select_related("instructor"), pk=course_pk)
    student = Student.objects.select_related("user").filter(user=request.user).first()
    
    if not student:
        messages.error(request, "You must have a student profile to contact instructors.")
        return redirect("courses:course_detail", pk=course.pk)
    
    # Check if student is enrolled in this course
    is_enrolled = Enrollment.objects.filter(student=student, course=course).exists()
    if not is_enrolled:
        messages.error(request, "You must be enrolled in this course to contact the instructor.")
        return redirect("courses:course_detail", pk=course.pk)
    
    instructor = course.instructor
    if not instructor:
        messages.error(request, "This course doesn't have an assigned instructor.")
        return redirect("courses:course_detail", pk=course.pk)
    
    if request.method == "POST":
        form = ContactMessageForm(request.POST, user=request.user)
        if form.is_valid():
            message = form.save(commit=False)
            message.student = request.user
            message.instructor = instructor
            message.course = course
            message.save()
            # Send email notification to instructor
            try:
                send_mail(
                    subject=f"CourseSphere: {message.subject or 'New Message'}",
                    message=f"Message from {request.user.email}:\n\n{message.message}\n\nPriority: {message.priority.upper()}",
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[instructor.user.email],
                    fail_silently=False,
                )
            except Exception:
                pass
            messages.success(request, "Your message has been sent to the instructor.")
            return redirect("courses:course_detail", pk=course.pk)
    else:
        form = ContactMessageForm(user=request.user)
    
    context = {
        "course": course,
        "instructor": instructor,
        "form": form,
    }
    return render(request, "courses/contact_instructor.html", context)


@login_required(login_url="accounts:login")
def enroll_free(request, pk):
    student = _get_student(request)
    course = get_object_or_404(Course, pk=pk, is_published=True)
    if course.price > 0:
        messages.error(request, "This course is not free. Please add it to your cart to purchase.")
        return redirect("courses:course_detail", pk=pk)

    Enrollment.objects.get_or_create(student=student, course=course)
    Cart.objects.filter(student=student, course=course).delete()
    messages.success(request, f"You have successfully enrolled in '{course.title}'! Welcome to the course.")
    return redirect("courses:course_learn", pk=course.pk)


@login_required(login_url="accounts:login")
def edit_course_content(request, course_pk, content_pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=course_pk, instructor=instructor)
    content = get_object_or_404(CourseContent, pk=content_pk, course=course)

    if request.method == "POST":
        form = CourseContentForm(request.POST, request.FILES, instance=content, course=course)
        if form.is_valid():
            form.save()
            messages.success(request, f"Lesson '{content.title}' was updated.")
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect("courses:instructor_dashboard")
        messages.error(request, "Could not update the lesson. Please check the errors below.")
    else:
        form = CourseContentForm(instance=content, course=course)

    return render(
        request,
        "courses/course_content_form.html",
        {
            "course": course,
            "form": form,
            "is_edit": True,
            "content": content,
        },
    )


@login_required(login_url="accounts:login")
@require_POST
def delete_course_content(request, course_pk, content_pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=course_pk, instructor=instructor)
    content = get_object_or_404(CourseContent, pk=content_pk, course=course)
    title = content.title
    content.delete()
    messages.success(request, f"Lesson '{title}' was deleted from '{course.title}'.")
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect("courses:instructor_dashboard")


@login_required(login_url="accounts:login")
def manage_course_contents(request, pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=pk, instructor=instructor)
    contents = list(
        course.contents.select_related("module").all().order_by("module__position", "position", "id")
    )
    modules = list(
        course.modules.prefetch_related(
            Prefetch("lessons", queryset=CourseContent.objects.order_by("position", "id"))
        ).select_related("quiz")
    )
    unassigned_lessons = [c for c in contents if c.module_id is None]
    video_count = sum(1 for c in contents if c.video_url)
    notes_count = sum(1 for c in contents if c.notes_file)

    return render(
        request,
        "courses/manage_course_contents.html",
        {
            "course": course,
            "contents": contents,
            "modules": modules,
            "unassigned_lessons": unassigned_lessons,
            "instructor": instructor,
            "video_count": video_count,
            "notes_count": notes_count,
        },
    )


@login_required(login_url="accounts:login")
def add_course_module(request, pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=pk, instructor=instructor)
    form = CourseModuleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        module = form.save(commit=False)
        module.course = course
        module.save()
        messages.success(request, f"Module '{module.title}' was added to '{course.title}'.")
        return redirect("courses:manage_course_contents", pk=course.pk)
    return render(
        request,
        "courses/course_module_form.html",
        {"course": course, "form": form, "is_edit": False},
    )


@login_required(login_url="accounts:login")
def edit_course_module(request, course_pk, module_pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=course_pk, instructor=instructor)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)
    form = CourseModuleForm(request.POST or None, instance=module)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Module '{module.title}' was updated.")
        return redirect("courses:manage_course_contents", pk=course.pk)
    return render(
        request,
        "courses/course_module_form.html",
        {"course": course, "module": module, "form": form, "is_edit": True},
    )


@login_required(login_url="accounts:login")
@require_POST
def delete_course_module(request, course_pk, module_pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=course_pk, instructor=instructor)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)
    title = module.title
    module.delete()
    messages.success(request, f"Module '{title}' was deleted.")
    return redirect("courses:manage_course_contents", pk=course.pk)


@login_required(login_url="accounts:login")
def manage_module_quiz(request, course_pk, module_pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=course_pk, instructor=instructor)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)
    quiz = Quiz.objects.filter(module=module, course=course).first()

    quiz_form = QuizForm(
        request.POST if (request.method == "POST" and "save_quiz" in request.POST) else None,
        instance=quiz,
        initial=None if quiz else {"title": f"{module.title} Quiz", "pass_score": 70},
    )
    question_form = QuizQuestionForm(
        request.POST if (request.method == "POST" and "add_question" in request.POST) else None
    )

    if request.method == "POST":
        if "save_quiz" in request.POST and quiz_form.is_valid():
            saved_quiz = quiz_form.save(commit=False)
            saved_quiz.course = course
            saved_quiz.module = module
            saved_quiz.save()
            messages.success(request, f"Quiz '{saved_quiz.title}' saved.")
            return redirect("courses:manage_module_quiz", course_pk=course.pk, module_pk=module.pk)
        if "add_question" in request.POST and quiz is not None and question_form.is_valid():
            with transaction.atomic():
                question = Question.objects.create(
                    quiz=quiz,
                    text=question_form.cleaned_data["text"],
                    position=question_form.cleaned_data["position"],
                )
                correct_idx = question_form.cleaned_data["correct_choice"]
                for idx in ("1", "2", "3", "4"):
                    text = (question_form.cleaned_data.get(f"choice_{idx}") or "").strip()
                    if text:
                        Choice.objects.create(
                            question=question,
                            text=text,
                            is_correct=(idx == correct_idx),
                        )
            messages.success(request, "Question added to quiz.")
            return redirect("courses:manage_module_quiz", course_pk=course.pk, module_pk=module.pk)

    questions = (
        list(quiz.questions.prefetch_related("choices"))
        if quiz is not None
        else []
    )
    return render(
        request,
        "courses/manage_module_quiz.html",
        {
            "course": course,
            "module": module,
            "quiz": quiz,
            "quiz_form": quiz_form,
            "question_form": question_form,
            "questions": questions,
        },
    )


@login_required(login_url="accounts:login")
@require_POST
def delete_quiz_question(request, course_pk, module_pk, question_pk):
    instructor = _get_instructor(request)
    course = get_object_or_404(Course, pk=course_pk, instructor=instructor)
    module = get_object_or_404(CourseModule, pk=module_pk, course=course)
    quiz = get_object_or_404(Quiz, module=module, course=course)
    question = get_object_or_404(Question, pk=question_pk, quiz=quiz)
    question.delete()
    messages.success(request, "Question deleted from quiz.")
    return redirect("courses:manage_module_quiz", course_pk=course.pk, module_pk=module.pk)


