import json
import hmac
import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.views import redirect_to_login
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum, Count
from django.db.models.functions import TruncDay
from django.http import Http404, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from courses.models import (
    ContactMessage,
    Course,
    CourseCertificate,
    LessonProgress,
    Order,
    Quiz,
    QuizAttempt,
)

from .forms import (
    AdminCourseForm,
    AdminInstructorForm,
    AdminOrderCreateForm,
    AdminOrderForm,
    AdminRegistrationForm,
    AdminStudentForm,
    AdminUserForm,
    AdminUserCreateForm,
    ForgotPasswordForm,
    InstructorProfileForm,
    InstructorRegistrationForm,
    OTPPasswordResetForm,
    StudentProfileForm,
    StudentRegistrationForm,
)
from .models import Admin, Enrollment, Instructor, PasswordResetOTP, Student


REGISTRATION_FORMS = {
    "student": (StudentRegistrationForm, Student),
    "instructor": (InstructorRegistrationForm, Instructor),
}
OTP_LIFETIME = timedelta(minutes=10)
OTP_RESEND_COOLDOWN = timedelta(minutes=1)
OTP_MAX_ATTEMPTS = 5
GENERIC_RESET_MESSAGE = (
    "If an account exists for that email, a password reset code has been sent."
)
INVALID_OTP_MESSAGE = "The code is invalid or expired. Request a new code and try again."


def _otp_digest(user, code):
    return salted_hmac(
        "accounts.password_reset_otp",
        f"{user.pk}:{code}",
        secret=settings.SECRET_KEY,
        algorithm="sha256",
    ).hexdigest()


def _invalidate_user_access(user):
    now = timezone.now()
    PasswordResetOTP.objects.filter(
        user=user,
        consumed_at__isnull=True,
    ).update(consumed_at=now)
    user_id = str(user.pk)
    for session in Session.objects.filter(expire_date__gte=now):
        if str(session.get_decoded().get("_auth_user_id")) == user_id:
            session.delete()


def _save_profile_with_user_sync(form):
    """Save a Student/Instructor form and keep the linked auth user's email/username in sync."""
    profile = form.save()
    if profile.user_id:
        linked_user = profile.user
        linked_user.email = form.cleaned_data["email"]
        linked_user.username = form.cleaned_data["email"]
        linked_user.save(update_fields=["email", "username"])
    return profile


def _get_student_profile(request):
    student = Student.objects.select_related("user").filter(user=request.user).first()
    if student is None:
        raise PermissionDenied
    return student


def _get_instructor_profile(request):
    instructor = Instructor.objects.select_related("user").filter(user=request.user).first()
    if instructor is None:
        raise PermissionDenied
    return instructor


def _create_registered_profile(form, profile_model):
    user = form.save(commit=False)
    user.save()
    profile_fields = {
        "user": user,
        "name": form.cleaned_data["name"],
        "email": form.cleaned_data["username"],
    }
    for field in ("student_id", "employee_id", "specialization", "image"):
        if field in form.cleaned_data:
            profile_fields[field] = form.cleaned_data[field]
    profile_model.objects.create(**profile_fields)


@login_required(login_url="accounts:login")
def registered_members_list(request):
    """List all registered students and instructors with search, role, status, and sort filters."""
    if not request.user.is_staff:
        raise PermissionDenied

    search_query = request.GET.get("q", "").strip()
    selected_role = request.GET.get("role", "all").strip().lower()
    if selected_role not in {"all", "students", "instructors"}:
        selected_role = "all"
    selected_status = request.GET.get("status", "all").strip().lower()
    if selected_status not in {"all", "active", "inactive"}:
        selected_status = "all"
    selected_sort = request.GET.get("sort", "newest").strip().lower()
    sort_choices = (
        ("newest", "Newest first"),
        ("name_asc", "Name (A-Z)"),
        ("name_desc", "Name (Z-A)"),
    )
    if selected_sort not in {choice[0] for choice in sort_choices}:
        selected_sort = "newest"

    student_order = {
        "newest": ("-enrollment_date", "-pk"),
        "name_asc": ("name", "pk"),
        "name_desc": ("-name", "-pk"),
    }[selected_sort]
    instructor_order = {
        "newest": ("-pk",),
        "name_asc": ("name", "pk"),
        "name_desc": ("-name", "-pk"),
    }[selected_sort]

    students = Student.objects.select_related("user").order_by(*student_order)
    instructors = Instructor.objects.select_related("user").order_by(*instructor_order)

    if search_query:
        students = students.filter(
            Q(name__icontains=search_query)
            | Q(email__icontains=search_query)
            | Q(student_id__icontains=search_query)
        )
        instructors = instructors.filter(
            Q(name__icontains=search_query)
            | Q(email__icontains=search_query)
            | Q(employee_id__icontains=search_query)
            | Q(specialization__icontains=search_query)
        )

    if selected_status in {"active", "inactive"}:
        active_flag = selected_status == "active"
        students = students.filter(user__is_active=active_flag)
        instructors = instructors.filter(user__is_active=active_flag)

    if selected_role == "students":
        instructors = Instructor.objects.none()
    elif selected_role == "instructors":
        students = Student.objects.none()

    student_count = students.count()
    instructor_count = instructors.count()

    return render(
        request,
        "accounts/registered_members.html",
        {
            "active_section": "directory",
            "profile": Admin.objects.filter(user=request.user).first(),
            "students": students,
            "instructors": instructors,
            "student_count": student_count,
            "instructor_count": instructor_count,
            "total_count": student_count + instructor_count,
            "search_query": search_query,
            "selected_role": selected_role,
            "selected_status": selected_status,
            "selected_sort": selected_sort,
            "sort_choices": sort_choices,
        },
    )


def _apply_select_filter(request, records, param_name, label, options, apply_fn):
    """Apply a validated query-parameter filter and return its UI descriptor."""
    raw_value = request.GET.get(param_name, "all").strip()
    valid_values = {value for value, _ in options}
    selected = raw_value if raw_value in valid_values else "all"
    if selected != "all":
        records = apply_fn(records, selected)
    descriptor = {
        "name": param_name,
        "label": label,
        "selected": selected,
        "options": options,
    }
    return records, descriptor


@login_required(login_url="accounts:login")
def admin_section(request, section):
    if not request.user.is_staff:
        raise PermissionDenied

    user_model = get_user_model()
    section_configs = {
        "users": {
            "records": user_model.objects.all(),
            "title": "User accounts",
            "description": "Review all accounts registered on CourseSphere.",
            "search_fields": ("username", "email"),
            "add_label": "user",
            "sort_options": (
                ("newest", "Newest joined", ("-date_joined", "-pk")),
                ("oldest", "Oldest joined", ("date_joined", "pk")),
                ("username_asc", "Username (A-Z)", ("username", "pk")),
                ("username_desc", "Username (Z-A)", ("-username", "-pk")),
                ("email_asc", "Email (A-Z)", ("email", "pk")),
                ("status", "Active first", ("-is_active", "username")),
            ),
        },
        "students": {
            "records": Student.objects.select_related("user"),
            "title": "Students",
            "description": "Review learner profiles and registration details.",
            "search_fields": ("name", "email", "student_id"),
            "add_label": "student",
            "sort_options": (
                ("newest", "Newest enrolled", ("-enrollment_date", "-pk")),
                ("oldest", "Oldest enrolled", ("enrollment_date", "pk")),
                ("name_asc", "Name (A-Z)", ("name", "pk")),
                ("name_desc", "Name (Z-A)", ("-name", "-pk")),
                ("id_asc", "Student ID (A-Z)", ("student_id", "pk")),
            ),
        },
        "instructors": {
            "records": Instructor.objects.select_related("user"),
            "title": "Instructors",
            "description": "Review instructor profiles and specializations.",
            "search_fields": ("name", "email", "employee_id", "specialization"),
            "add_label": "instructor",
            "sort_options": (
                ("newest", "Newest added", ("-pk",)),
                ("name_asc", "Name (A-Z)", ("name", "pk")),
                ("name_desc", "Name (Z-A)", ("-name", "-pk")),
                ("id_asc", "Employee ID (A-Z)", ("employee_id", "pk")),
                ("specialization", "Specialization (A-Z)", ("specialization", "name")),
            ),
        },
        "courses": {
            "records": Course.objects.select_related("instructor"),
            "title": "Courses",
            "description": "Review every course in the CourseSphere catalog.",
            "search_fields": ("title", "category", "instructor__name"),
            "add_label": "course",
            "sort_options": (
                ("newest", "Newest created", ("-created_at", "-pk")),
                ("oldest", "Oldest created", ("created_at", "pk")),
                ("title_asc", "Title (A-Z)", ("title", "pk")),
                ("title_desc", "Title (Z-A)", ("-title", "-pk")),
                ("price_asc", "Price (Low to High)", ("price", "title")),
                ("price_desc", "Price (High to Low)", ("-price", "title")),
            ),
        },
        "orders": {
            "records": Order.objects.select_related("student").prefetch_related("courses"),
            "title": "Orders",
            "description": "Review payments and course purchases.",
            "search_fields": (
                "student__name",
                "student__email",
                "razorpay_order_id",
                "status",
            ),
            "add_label": "order",
            "sort_options": (
                ("newest", "Newest orders", ("-created_at", "-pk")),
                ("oldest", "Oldest orders", ("created_at", "pk")),
                ("amount_desc", "Amount (High to Low)", ("-total_amount", "-created_at")),
                ("amount_asc", "Amount (Low to High)", ("total_amount", "-created_at")),
                ("status", "Status (A-Z)", ("status", "-created_at")),
            ),
        },
    }
    if section not in section_configs:
        raise Http404("Unknown admin section.")

    config = section_configs[section]
    records = config["records"]
    search_fields = config["search_fields"]

    search_query = request.GET.get("q", "").strip()
    if search_query:
        search_filter = Q(**{f"{search_fields[0]}__icontains": search_query})
        for field in search_fields[1:]:
            search_filter |= Q(**{f"{field}__icontains": search_query})
        records = records.filter(search_filter)

    section_filters = []
    if section in {"users", "students", "instructors"}:
        status_field = "is_active" if section == "users" else "user__is_active"
        records, status_filter = _apply_select_filter(
            request,
            records,
            "status",
            "Filter by status",
            [("all", "All statuses"), ("active", "Active"), ("inactive", "Inactive")],
            lambda qs, val: qs.filter(**{status_field: val == "active"}),
        )
        section_filters.append(status_filter)

    if section == "users":
        access_queries = {
            "superuser": Q(is_superuser=True),
            "staff": Q(is_staff=True, is_superuser=False),
            "user": Q(is_staff=False, is_superuser=False),
        }
        records, access_filter = _apply_select_filter(
            request,
            records,
            "access",
            "Filter by access",
            [
                ("all", "All access levels"),
                ("superuser", "Superuser"),
                ("staff", "Staff"),
                ("user", "User"),
            ],
            lambda qs, val: qs.filter(access_queries[val]),
        )
        section_filters.append(access_filter)
    elif section == "instructors":
        specializations = list(
            Instructor.objects.order_by("specialization")
            .values_list("specialization", flat=True)
            .distinct()
        )
        spec_options = [("all", "All specializations")] + [
            (spec, spec) for spec in specializations if spec
        ]
        records, spec_filter = _apply_select_filter(
            request,
            records,
            "specialization",
            "Filter by specialization",
            spec_options,
            lambda qs, val: qs.filter(specialization=val),
        )
        section_filters.append(spec_filter)
    elif section == "courses":
        records, published_filter = _apply_select_filter(
            request,
            records,
            "published",
            "Filter by publication status",
            [("all", "All statuses"), ("published", "Published"), ("draft", "Draft")],
            lambda qs, val: qs.filter(is_published=val == "published"),
        )
        section_filters.append(published_filter)

        level_options = [("all", "All levels"), *Course.Level.choices]
        records, level_filter = _apply_select_filter(
            request,
            records,
            "level",
            "Filter by level",
            level_options,
            lambda qs, val: qs.filter(level=val),
        )
        section_filters.append(level_filter)

        categories = list(
            Course.objects.order_by("category")
            .values_list("category", flat=True)
            .distinct()
        )
        category_options = [("all", "All categories")] + [
            (cat, cat) for cat in categories if cat
        ]
        records, category_filter = _apply_select_filter(
            request,
            records,
            "category",
            "Filter by category",
            category_options,
            lambda qs, val: qs.filter(category=val),
        )
        section_filters.append(category_filter)
    elif section == "orders":
        order_status_options = [("all", "All statuses"), *Order.Status.choices]
        records, order_status_filter = _apply_select_filter(
            request,
            records,
            "order_status",
            "Filter by order status",
            order_status_options,
            lambda qs, val: qs.filter(status=val),
        )
        section_filters.append(order_status_filter)

    sort_options = config["sort_options"]
    sort_map = {key: order for key, _, order in sort_options}
    default_sort = sort_options[0][0]
    selected_sort = request.GET.get("sort", default_sort).strip().lower()
    if selected_sort not in sort_map:
        selected_sort = default_sort
    records = records.order_by(*sort_map[selected_sort])

    query_params = request.GET.copy()
    query_params.pop("page", None)
    pagination_query = query_params.urlencode()
    has_active_filters = bool(
        search_query
        or any(f["selected"] != "all" for f in section_filters)
        or selected_sort != default_sort
    )

    page_obj = Paginator(records, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "accounts/admin_section.html",
        {
            "active_section": section,
            "add_label": config["add_label"],
            "has_active_filters": has_active_filters,
            "page_obj": page_obj,
            "pagination_query": pagination_query,
            "profile": Admin.objects.filter(user=request.user).first(),
            "search_query": search_query,
            "section_description": config["description"],
            "section_filters": section_filters,
            "section_title": config["title"],
            "selected_sort": selected_sort,
            "sort_choices": [(key, label) for key, label, _ in sort_options],
        },
    )


@login_required(login_url="accounts:login")
def admin_add(request, section):
    if not request.user.is_staff:
        raise PermissionDenied

    form_config = {
        "users": (AdminUserCreateForm, "user account"),
        "students": (StudentRegistrationForm, "student"),
        "instructors": (InstructorRegistrationForm, "instructor"),
        "courses": (AdminCourseForm, "course"),
        "orders": (AdminOrderCreateForm, "order"),
    }
    if section not in form_config:
        raise Http404("Unknown admin section.")

    form_class, record_label = form_config[section]
    form = form_class(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if section == "users":
                form.save()
            elif section == "students":
                _create_registered_profile(form, Student)
            elif section == "instructors":
                _create_registered_profile(form, Instructor)
            else:
                form.save()
        messages.success(request, f"The {record_label} was added.")
        return redirect("accounts:admin_section", section=section)

    return render(
        request,
        "accounts/admin_record.html",
        {
            "action": "add",
            "active_section": section,
            "form": form,
            "profile": Admin.objects.filter(user=request.user).first(),
            "record_label": record_label,
            "section_title": section.title(),
        },
    )


def _get_admin_record(section, pk):
    if section == "users":
        return get_object_or_404(get_user_model(), pk=pk)
    if section == "students":
        return get_object_or_404(Student.objects.select_related("user"), pk=pk)
    if section == "instructors":
        return get_object_or_404(Instructor.objects.select_related("user"), pk=pk)
    if section == "courses":
        return get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
    if section == "orders":
        return get_object_or_404(
            Order.objects.select_related("student").prefetch_related("courses"),
            pk=pk,
        )
    raise Http404("Unknown admin section.")


@login_required(login_url="accounts:login")
def admin_record(request, section, pk, action):
    if not request.user.is_staff:
        raise PermissionDenied
    if section not in {"users", "students", "instructors", "courses", "orders"}:
        raise Http404("Unknown admin section.")
    if action not in {"view", "edit", "delete"}:
        raise Http404("Unknown admin action.")
    if action == "view" and request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    if action != "view" and request.method not in {"GET", "POST"}:
        return HttpResponseNotAllowed(["GET", "POST"])

    record = _get_admin_record(section, pk)
    if (
        section == "users"
        and record.is_superuser
        and not request.user.is_superuser
    ):
        raise PermissionDenied
    if (
        action == "delete"
        and section in {"students", "instructors"}
        and record.user_id == request.user.pk
    ):
        raise PermissionDenied
    if (
        action == "delete"
        and section == "users"
        and record.pk == request.user.pk
    ):
        raise PermissionDenied

    form_classes = {
        "users": AdminUserForm,
        "students": AdminStudentForm,
        "instructors": AdminInstructorForm,
        "courses": AdminCourseForm,
        "orders": AdminOrderForm,
    }
    record_labels = {
        "users": "user account",
        "students": "student",
        "instructors": "instructor",
        "courses": "course",
        "orders": "order",
    }
    delete_warnings = {
        "users": (
            "This also removes the account's role profile and related enrollments, "
            "carts, and orders. Instructor courses will remain but become unassigned."
        ),
        "students": (
            "This removes the student's login account, profile, enrollments, "
            "cart, and orders."
        ),
        "instructors": (
            "This removes the instructor's login account and profile. Their "
            "courses will remain but become unassigned."
        ),
        "courses": (
            "This removes the course and its cart/enrollment links. Existing "
            "orders remain, but will no longer list this course."
        ),
        "orders": "This permanently removes the order and its payment record.",
    }
    context = {
        "action": action,
        "active_section": section,
        "delete_warning": delete_warnings[section],
        "profile": Admin.objects.filter(user=request.user).first(),
        "record": record,
        "record_label": record_labels[section],
        "section_title": section.title(),
    }

    if action == "view":
        return render(request, "accounts/admin_record.html", context)
    if action == "delete":
        if request.method == "POST":
            record_name = str(record)
            if section in {"students", "instructors"} and record.user_id:
                record.user.delete()
            else:
                record.delete()
            messages.success(
                request,
                f"The {record_labels[section]} '{record_name}' was deleted.",
            )
            return redirect("accounts:admin_section", section=section)
        return render(request, "accounts/admin_record.html", context)

    form_class = form_classes[section]
    form = form_class(request.POST or None, instance=record)
    if request.method == "POST" and form.is_valid():
        if (
            section == "users"
            and record.pk == request.user.pk
            and not form.cleaned_data["is_active"]
        ):
            form.add_error("is_active", "You cannot deactivate your own account.")
        else:
            with transaction.atomic():
                if section == "users":
                    updated_user = form.save()
                    if not updated_user.is_active:
                        _invalidate_user_access(updated_user)
                    for profile_model in (Admin, Student, Instructor):
                        profile_model.objects.filter(user=record).update(
                            email=form.cleaned_data["email"]
                        )
                else:
                    if section in {"students", "instructors"}:
                        _save_profile_with_user_sync(form)
                    else:
                        form.save()
            messages.success(
                request,
                f"The {record_labels[section]} was updated.",
            )
            return redirect("accounts:admin_record", section=section, pk=record.pk)

    context["form"] = form
    return render(request, "accounts/admin_record.html", context)


@login_required(login_url="accounts:login")
def admin_toggle_user_active(request, section, pk):
    if not request.user.is_staff:
        raise PermissionDenied
    if section not in {"users", "students", "instructors"}:
        raise Http404("Unknown admin section.")
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    record = _get_admin_record(section, pk)
    target_user = record if section == "users" else record.user
    next_url = request.POST.get("next", "").strip()
    fallback_url = reverse("accounts:admin_section", kwargs={"section": section})
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        redirect_target = next_url
    else:
        redirect_target = fallback_url

    if target_user is None:
        messages.error(request, "This profile does not have a linked login account.")
        return redirect(redirect_target)
    if target_user.is_superuser and not request.user.is_superuser:
        raise PermissionDenied
    if target_user.pk == request.user.pk:
        raise PermissionDenied

    with transaction.atomic():
        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=["is_active"])
        if not target_user.is_active:
            _invalidate_user_access(target_user)

    record_labels = {
        "users": "user account",
        "students": "student",
        "instructors": "instructor",
    }
    status_verb = "reactivated" if target_user.is_active else "deactivated"
    messages.success(
        request,
        f"The {record_labels[section]} '{record}' was {status_verb}.",
    )
    return redirect(redirect_target)


def register(request, role):
    if role == "admin":
        if not request.user.is_authenticated:
            return redirect_to_login(
                request.get_full_path(), reverse("accounts:login")
            )
        if not request.user.is_staff:
            raise PermissionDenied
        if Admin.objects.filter(user=request.user).exists():
            return redirect("accounts:dashboard")
        form_class = AdminRegistrationForm
        profile_model = Admin
    else:
        try:
            form_class, profile_model = REGISTRATION_FORMS[role]
        except KeyError as exc:
            raise Http404("Unknown account role.") from exc

    form = form_class(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if role == "admin":
            profile = form.save(commit=False)
            profile.user = request.user
            profile.save()
        else:
            with transaction.atomic():
                _create_registered_profile(form, profile_model)
        return redirect(
            "accounts:dashboard" if role == "admin" else "accounts:login"
        )

    return render(
        request,
        "accounts/register.html",
        {"form": form, "role": role.lower()},
    )


@login_required(login_url="accounts:login")
def dashboard(request):
    if request.user.is_staff:
        profile = Admin.objects.filter(user=request.user).first()
        role = "Admin"
    else:
        profile = None
        role = None
        for profile_model, role_name in (
            (Student, "Student"),
            (Instructor, "Instructor"),
        ):
            profile = profile_model.objects.filter(user=request.user).first()
            if profile is not None:
                role = role_name
                break

    context = {"profile": profile, "role": role}
    if isinstance(profile, Instructor):
        instructor_courses = profile.courses.all()
        context["courses"] = instructor_courses
        context["instructor_stats"] = {
            "courses": instructor_courses.count(),
            "published_courses": instructor_courses.filter(is_published=True).count(),
            "quizzes": Quiz.objects.filter(course__instructor=profile).count(),
            "enrolled_students": Enrollment.objects.filter(course__instructor=profile)
            .values("student_id")
            .distinct()
            .count(),
        }
    elif isinstance(profile, Student):
        enrollments = list(
            Enrollment.objects.filter(student=profile).select_related("course__instructor")
        )
        enrolled_courses = [e.course for e in enrollments]
        completed_lessons_by_course = {}
        for course_id in LessonProgress.objects.filter(
            student=profile, lesson__course__in=enrolled_courses
        ).values_list("lesson__course_id", flat=True):
            completed_lessons_by_course[course_id] = (
                completed_lessons_by_course.get(course_id, 0) + 1
            )
        certificates_by_course = {
            cert.course_id: cert
            for cert in CourseCertificate.objects.filter(
                student=profile, course__in=enrolled_courses
            )
        }
        enrollment_cards = []
        for course in enrolled_courses:
            total_lessons = course.contents.count()
            completed_count = completed_lessons_by_course.get(course.pk, 0)
            progress_percent = (
                int((completed_count * 100) / total_lessons) if total_lessons > 0 else 0
            )
            enrollment_cards.append(
                {
                    "course": course,
                    "completed_count": completed_count,
                    "total_lessons": total_lessons,
                    "progress_percent": progress_percent,
                    "certificate": certificates_by_course.get(course.pk),
                }
            )
        active_tab = request.GET.get("tab", "courses").strip().lower()
        if active_tab not in {"courses", "cart", "messages"}:
            active_tab = "courses"
        sent_messages = list(
            ContactMessage.objects.filter(student=request.user)
            .select_related("instructor", "course")
            .order_by("-created_at")
        )
        context["cart_items"] = profile.cart_items.select_related("course")
        context["enrolled_courses"] = enrolled_courses
        context["enrollments"] = enrollments
        context["enrollment_cards"] = enrollment_cards
        context["sent_messages"] = sent_messages
        context["active_tab"] = active_tab
        context["student_stats"] = {
            "enrolled_courses": len(enrolled_courses),
            "quizzes_taken": QuizAttempt.objects.filter(student=profile)
            .values("quiz_id")
            .distinct()
            .count(),
            "lessons_completed": sum(completed_lessons_by_course.values()),
            "certificates": len(certificates_by_course),
        }
    elif request.user.is_staff:
        successful_orders = Order.objects.filter(status=Order.Status.SUCCESS)
        user_model = get_user_model()
        context.update(
            {
                "active_section": "overview",
                "admin_stats": {
                    "users": user_model.objects.count(),
                    "active_users": user_model.objects.filter(is_active=True).count(),
                    "inactive_users": user_model.objects.filter(is_active=False).count(),
                    "students": Student.objects.count(),
                    "enrolled_students": Enrollment.objects.values("student_id")
                    .distinct()
                    .count(),
                    "instructors": Instructor.objects.count(),
                    "courses": Course.objects.count(),
                    "published_courses": Course.objects.filter(is_published=True).count(),
                    "quizzes": Quiz.objects.count(),
                    "quiz_attempts": QuizAttempt.objects.count(),
                    "enrollments": Enrollment.objects.count(),
                    "orders": Order.objects.count(),
                    "successful_orders": successful_orders.count(),
                    "revenue": successful_orders.aggregate(
                        total=Sum("total_amount")
                    )["total"]
                    or Decimal("0.00"),
                },
                "recent_students": Student.objects.select_related("user").order_by(
                    "-enrollment_date", "-pk"
                )[:5],
                "recent_instructors": Instructor.objects.select_related("user").order_by(
                    "-pk"
                )[:5],
                "recent_courses": Course.objects.select_related("instructor").order_by(
                    "-created_at"
                )[:5],
                "recent_orders": Order.objects.select_related("student")
                .prefetch_related("courses")
                .order_by("-created_at")[:5],
            }
        )
        return render(request, "accounts/admin_dashboard.html", context)
    return render(
        request,
        "accounts/dashboard.html",
        context,
    )


@login_required(login_url="accounts:login")
def student_profile(request):
    """Display the signed-in student's profile details and learning summary."""
    student = _get_student_profile(request)
    enrollments = Enrollment.objects.filter(student=student).select_related(
        "course__instructor"
    )
    return render(
        request,
        "accounts/student_profile.html",
        {
            "student": student,
            "enrollments": enrollments,
            "cart_count": student.cart_items.count(),
        },
    )


@login_required(login_url="accounts:login")
def student_profile_edit(request):
    """Allow the signed-in student to update their profile details."""
    student = _get_student_profile(request)
    form = StudentProfileForm(request.POST or None, request.FILES or None, instance=student)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            _save_profile_with_user_sync(form)
        messages.success(request, "Your student profile has been updated.")
        return redirect("accounts:student_profile")

    return render(
        request,
        "accounts/student_profile_edit.html",
        {
            "student": student,
            "form": form,
        },
    )


@login_required(login_url="accounts:login")
def instructor_profile(request):
    """Display the signed-in instructor's profile details and teaching summary."""
    instructor = _get_instructor_profile(request)
    courses = list(instructor.courses.prefetch_related("enrollments").order_by("-created_at"))
    total_enrollments = sum(course.enrollments.count() for course in courses)
    total_quizzes = Quiz.objects.filter(course__instructor=instructor).count()
    enrolled_students_count = (
        Enrollment.objects.filter(course__instructor=instructor)
        .values("student_id")
        .distinct()
        .count()
    )
    return render(
        request,
        "accounts/instructor_profile.html",
        {
            "instructor": instructor,
            "courses": courses,
            "published_count": sum(1 for c in courses if c.is_published),
            "total_enrollments": total_enrollments,
            "total_quizzes": total_quizzes,
            "enrolled_students_count": enrolled_students_count,
        },
    )


@login_required(login_url="accounts:login")
def instructor_profile_edit(request):
    """Allow the signed-in instructor to update their profile details."""
    instructor = _get_instructor_profile(request)
    form = InstructorProfileForm(
        request.POST or None, request.FILES or None, instance=instructor
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            _save_profile_with_user_sync(form)
        messages.success(request, "Your instructor profile has been updated.")
        return redirect("accounts:instructor_profile")

    return render(
        request,
        "accounts/instructor_profile_edit.html",
        {
            "instructor": instructor,
            "form": form,
        },
    )


def forgot_password(request):
    form = ForgotPasswordForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        users = get_user_model()._default_manager.filter(
            email__iexact=form.cleaned_data["email"],
            is_active=True,
        )
        if users.count() == 1:
            user = users.first()
            now = timezone.now()
            recently_requested = PasswordResetOTP.objects.filter(
                user=user,
                created_at__gte=now - OTP_RESEND_COOLDOWN,
            ).exists()
            if not recently_requested:
                code = f"{secrets.randbelow(1_000_000):06d}"
                with transaction.atomic():
                    PasswordResetOTP.objects.filter(
                        user=user,
                        consumed_at__isnull=True,
                    ).update(consumed_at=now)
                    PasswordResetOTP.objects.create(
                        user=user,
                        code_hash=_otp_digest(user, code),
                        expires_at=now + OTP_LIFETIME,
                    )
                    sent_count = send_mail(
                        subject="Your CourseSphere password reset code",
                        message=(
                            f"Your CourseSphere password reset code is: {code}\n"
                            "It expires in 10 minutes. If you did not request this, "
                            "you can ignore this email."
                        ),
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        recipient_list=[user.email],
                        fail_silently=False,
                    )
                    if sent_count != 1:
                        raise RuntimeError("The password reset email was not sent.")

        return render(
            request,
            "accounts/forgot_password.html",
            {"form": ForgotPasswordForm(), "message": GENERIC_RESET_MESSAGE},
        )

    return render(request, "accounts/forgot_password.html", {"form": form})


def reset_password(request):
    form = OTPPasswordResetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        users = get_user_model()._default_manager.filter(
            email__iexact=form.cleaned_data["email"],
            is_active=True,
        )
        reset_complete = False
        if users.count() == 1:
            user = users.first()
            now = timezone.now()
            with transaction.atomic():
                challenge = (
                    PasswordResetOTP.objects.select_for_update()
                    .filter(user=user, consumed_at__isnull=True)
                    .order_by("-created_at", "-pk")
                    .first()
                )
                if (
                    challenge is not None
                    and challenge.expires_at > now
                    and challenge.attempts < OTP_MAX_ATTEMPTS
                    and hmac.compare_digest(
                        _otp_digest(user, form.cleaned_data["otp"]),
                        challenge.code_hash,
                    )
                ):
                    try:
                        validate_password(form.cleaned_data["new_password1"], user)
                    except ValidationError as error:
                        form.add_error("new_password1", error)
                    else:
                        user.set_password(form.cleaned_data["new_password1"])
                        user.save(update_fields=["password"])
                        challenge.consumed_at = now
                        challenge.save(update_fields=["consumed_at"])
                        PasswordResetOTP.objects.filter(
                            user=user,
                            consumed_at__isnull=True,
                        ).exclude(pk=challenge.pk).update(consumed_at=now)
                        reset_complete = True
                elif challenge is not None and challenge.expires_at > now:
                    challenge.attempts += 1
                    if challenge.attempts >= OTP_MAX_ATTEMPTS:
                        challenge.consumed_at = now
                        challenge.save(update_fields=["attempts", "consumed_at"])
                    else:
                        challenge.save(update_fields=["attempts"])

        if reset_complete:
            messages.success(request, "Your password has been reset. Please log in.")
            return redirect("accounts:login")
        if not form.errors:
            form.add_error(None, INVALID_OTP_MESSAGE)

    return render(request, "accounts/reset_password.html", {"form": form})


@login_required(login_url="accounts:login")
def course_enrollments_chart(request):
    """Render a line chart of course enrollments over the last 30 days."""
    today = timezone.now().date()
    thirty_days_ago = today - datetime.timedelta(days=30)

    enrollments_by_day = (
        Enrollment.objects.filter(date_enrolled__date__gte=thirty_days_ago)
        .annotate(day=TruncDay("date_enrolled"))
        .values("day")
        .annotate(count=Count("id"))
        .order_by("day")
    )

    labels = [entry["day"].strftime("%b %d") for entry in enrollments_by_day]
    data = [entry["count"] for entry in enrollments_by_day]

    # Ensure 30 days are represented even if some days have zero enrollments
    from collections import OrderedDict

    # Create a dict mapping day -> count for quick lookup
    counts_dict = OrderedDict()
    for entry in enrollments_by_day:
        key = entry["day"].strftime("%Y-%m-%d")
        counts_dict[key] = entry["count"]

    # Fill missing days with 0
    full_labels = []
    full_data = []
    delta = timedelta(days=1)
    current = thirty_days_ago
    while current <= today:
        day_key = current.strftime("%Y-%m-%d")
        full_labels.append(current.strftime("%b %d"))
        full_data.append(counts_dict.get(day_key, 0))
        current += delta

    context = {
        "chart_labels": json.dumps(full_labels),
        "chart_data": json.dumps(full_data),
    }
    return render(request, "accounts/course_enrollment_chart.html", context)
