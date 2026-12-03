import re
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.test import override_settings
from django.utils import timezone
from django.urls import reverse

from courses.models import Course, Order

from .models import Admin, Enrollment, Instructor, PasswordResetOTP, Student


class AccountRegistrationTests(TestCase):
    def test_registration_pages_show_role_specific_copy_and_fields(self):
        student_response = self.client.get(
            reverse("accounts:register", kwargs={"role": "student"})
        )
        self.assertContains(student_response, "Make learning yours.")
        self.assertContains(student_response, 'name="student_id"')

        instructor_response = self.client.get(
            reverse("accounts:register", kwargs={"role": "instructor"})
        )
        self.assertContains(instructor_response, "Share what you know.")
        self.assertContains(instructor_response, 'name="employee_id"')
        self.assertContains(instructor_response, 'name="specialization"')

    def test_student_registration_creates_auth_user_and_profile(self):
        response = self.client.post(
            reverse("accounts:register", kwargs={"role": "student"}),
            {
                "name": "Student Example",
                "username": "student@example.com",
                "student_id": "ST-001",
                "password1": "StrongPassword-2026!",
                "password2": "StrongPassword-2026!",
            },
        )

        self.assertRedirects(response, reverse("accounts:login"))
        user = get_user_model().objects.get(username="student@example.com")
        student = Student.objects.get(user=user)
        self.assertEqual(student.email, "student@example.com")
        self.assertTrue(user.check_password("StrongPassword-2026!"))

    def test_instructor_registration_creates_instructor_profile(self):
        response = self.client.post(
            reverse("accounts:register", kwargs={"role": "instructor"}),
            {
                "name": "Instructor Example",
                "username": "instructor@example.com",
                "employee_id": "IN-001",
                "specialization": "Mathematics",
                "password1": "StrongPassword-2026!",
                "password2": "StrongPassword-2026!",
            },
        )

        self.assertRedirects(response, reverse("accounts:login"))
        self.assertTrue(
            Instructor.objects.filter(
                email="instructor@example.com",
                employee_id="IN-001",
                specialization="Mathematics",
            ).exists()
        )

    def test_admin_profile_registration_requires_staff_and_uses_existing_user(self):
        response = self.client.post(
            reverse("accounts:register", kwargs={"role": "admin"}),
            {"name": "Not Staff", "email": "not-staff@example.com"},
        )
        self.assertEqual(response.status_code, 302)

        regular_user = get_user_model().objects.create_user(
            username="regular@example.com",
            email="regular@example.com",
            password="StrongPassword-2026!",
        )
        self.client.force_login(regular_user)
        response = self.client.post(
            reverse("accounts:register", kwargs={"role": "admin"}),
            {"name": "Not Staff", "email": "regular@example.com"},
        )
        self.assertEqual(response.status_code, 403)

        staff_user = get_user_model().objects.create_user(
            username="staff@example.com",
            email="staff@example.com",
            password="StrongPassword-2026!",
            is_staff=True,
        )
        self.client.force_login(staff_user)
        response = self.client.post(
            reverse("accounts:register", kwargs={"role": "admin"}),
            {"name": "Staff Admin", "email": "staff@example.com"},
        )

        self.assertRedirects(response, reverse("accounts:dashboard"))
        self.assertTrue(Admin.objects.filter(user=staff_user).exists())
        self.assertEqual(get_user_model().objects.count(), 2)


class AccountAuthenticationTests(TestCase):
    def test_home_redirects_to_dashboard(self):
        response = self.client.get("/")

        self.assertRedirects(
            response,
            reverse("accounts:dashboard"),
            fetch_redirect_response=False,
        )

    def test_login_form_preserves_the_requested_destination(self):
        destination = reverse("courses:course_list")

        response = self.client.get(
            reverse("accounts:login"),
            {"next": destination},
        )

        self.assertContains(
            response,
            f'name="next" value="{destination}"',
        )

    def test_login_with_email_and_post_logout(self):
        get_user_model().objects.create_user(
            username="legacy-learner",
            email="learner@example.com",
            password="StrongPassword-2026!",
        )

        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": "learner@example.com",
                "password": "StrongPassword-2026!",
            },
        )
        self.assertRedirects(response, reverse("accounts:dashboard"))
        self.assertEqual(
            self.client.get(reverse("accounts:dashboard")).status_code,
            200,
        )

        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)


class DashboardViewTests(TestCase):
    def test_staff_dashboard_shows_admin_data_and_custom_section_links(self):
        user_model = get_user_model()
        admin_user = user_model.objects.create_user(
            username="admin@example.com",
            password="StrongPassword-2026!",
            is_staff=True,
            is_superuser=True,
        )
        student_user = user_model.objects.create_user(
            username="dashboard-student@example.com",
            password="StrongPassword-2026!",
        )
        student = Student.objects.create(
            user=student_user,
            name="Dashboard Student",
            email="dashboard-student@example.com",
            student_id="ST-ADMIN-1",
        )
        instructor_user = user_model.objects.create_user(
            username="dashboard-instructor@example.com",
            password="StrongPassword-2026!",
        )
        instructor = Instructor.objects.create(
            user=instructor_user,
            name="Dashboard Instructor",
            email="dashboard-instructor@example.com",
            employee_id="IN-ADMIN-1",
            specialization="Science",
        )
        course = Course.objects.create(
            title="Admin Dashboard Course",
            category="Science",
            price="25.00",
            description="Course visible in the admin dashboard.",
            instructor=instructor,
            is_published=True,
        )
        Enrollment.objects.create(student=student, course=course)
        order = Order.objects.create(
            student=student,
            total_amount="25.00",
            status=Order.Status.SUCCESS,
        )
        order.courses.add(course)
        self.client.force_login(admin_user)

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/admin_dashboard.html")
        self.assertContains(response, "Admin dashboard")
        self.assertContains(response, "Dashboard Student")
        self.assertContains(response, "Dashboard Instructor")
        self.assertContains(response, "Admin Dashboard Course")
        self.assertContains(response, f"#{order.pk}")
        self.assertContains(
            response,
            reverse("accounts:admin_section", kwargs={"section": "users"}),
        )
        self.assertContains(
            response,
            reverse("accounts:admin_section", kwargs={"section": "orders"}),
        )
        for section, record in (
            ("orders", order),
            ("courses", course),
            ("students", student),
            ("instructors", instructor),
        ):
            self.assertContains(
                response,
                reverse(
                    "accounts:admin_record_edit",
                    kwargs={"section": section, "pk": record.pk},
                ),
            )
        self.assertNotContains(response, 'href="/admin/')
        self.assertEqual(response.context["admin_stats"]["users"], 3)
        self.assertEqual(response.context["admin_stats"]["students"], 1)
        self.assertEqual(response.context["admin_stats"]["instructors"], 1)
        self.assertEqual(response.context["admin_stats"]["courses"], 1)
        self.assertEqual(response.context["admin_stats"]["enrollments"], 1)
        self.assertEqual(response.context["admin_stats"]["orders"], 1)
        self.assertEqual(response.context["admin_stats"]["successful_orders"], 1)
        self.assertEqual(
            response.context["admin_stats"]["revenue"],
            Decimal("25.00"),
        )

        for section in ("users", "students", "instructors", "courses", "orders"):
            section_response = self.client.get(
                reverse("accounts:admin_section", kwargs={"section": section})
            )
            self.assertEqual(section_response.status_code, 200)
            self.assertTemplateUsed(
                section_response,
                "accounts/admin_section.html",
            )
            self.assertEqual(section_response.context["active_section"], section)
            self.assertNotContains(section_response, "Site administration")

        search_response = self.client.get(
            reverse(
                "accounts:admin_section",
                kwargs={"section": "students"},
            ),
            {"q": "Dashboard Student"},
        )
        self.assertContains(search_response, "Dashboard Student")
        self.assertEqual(search_response.context["page_obj"].paginator.count, 1)

    def test_non_staff_dashboard_does_not_show_admin_data(self):
        user = get_user_model().objects.create_user(
            username="regular-dashboard@example.com",
            password="StrongPassword-2026!",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Admin dashboard")
        self.assertNotContains(response, "Manage CourseSphere")
        self.assertNotIn("admin_stats", response.context)
        self.assertEqual(
            self.client.get(
                reverse(
                    "accounts:admin_section",
                    kwargs={"section": "students"},
                )
            ).status_code,
            403,
        )

    def test_admin_record_view_edit_delete_actions_work_for_every_section(self):
        user_model = get_user_model()
        admin_user = user_model.objects.create_superuser(
            username="crud-admin@example.com",
            email="crud-admin@example.com",
            password="StrongPassword-2026!",
        )
        student_user = user_model.objects.create_user(
            username="crud-student@example.com",
            email="crud-student@example.com",
            password="StrongPassword-2026!",
        )
        student = Student.objects.create(
            user=student_user,
            name="CRUD Student",
            email="crud-student@example.com",
            student_id="ST-CRUD-1",
        )
        instructor_user = user_model.objects.create_user(
            username="crud-instructor@example.com",
            email="crud-instructor@example.com",
            password="StrongPassword-2026!",
        )
        instructor = Instructor.objects.create(
            user=instructor_user,
            name="CRUD Instructor",
            email="crud-instructor@example.com",
            employee_id="IN-CRUD-1",
            specialization="Science",
        )
        course = Course.objects.create(
            title="CRUD Course",
            category="Science",
            price="20.00",
            description="Course used to test admin actions.",
            instructor=instructor,
        )
        order = Order.objects.create(
            student=student,
            total_amount="20.00",
        )
        order.courses.add(course)
        target_user = user_model.objects.create_user(
            username="delete-user@example.com",
            email="delete-user@example.com",
            password="StrongPassword-2026!",
        )
        self.client.force_login(admin_user)

        records = {
            "users": target_user,
            "students": student,
            "instructors": instructor,
            "courses": course,
            "orders": order,
        }
        for section, record in records.items():
            listing = self.client.get(
                reverse("accounts:admin_section", kwargs={"section": section})
            )
            self.assertContains(listing, "View")
            self.assertContains(listing, "Edit")
            self.assertContains(listing, "Delete")
            for action, route_name in (
                ("view", "admin_record"),
                ("edit", "admin_record_edit"),
                ("delete", "admin_record_delete"),
            ):
                action_url = reverse(
                    f"accounts:{route_name}",
                    kwargs={"section": section, "pk": record.pk},
                )
                response = self.client.get(action_url)
                self.assertEqual(response.status_code, 200)
                if action == "delete":
                    self.assertContains(response, "This action cannot be undone.")

        user_edit_url = reverse(
            "accounts:admin_record_edit",
            kwargs={"section": "users", "pk": target_user.pk},
        )
        self.assertRedirects(
            self.client.post(
                user_edit_url,
                {
                    "username": "updated-user@example.com",
                    "first_name": "Updated",
                    "last_name": "User",
                    "email": "updated-user@example.com",
                    "is_active": "on",
                },
            ),
            reverse(
                "accounts:admin_record",
                kwargs={"section": "users", "pk": target_user.pk},
            ),
        )
        target_user.refresh_from_db()
        self.assertEqual(target_user.username, "updated-user@example.com")

        self.client.post(
            reverse(
                "accounts:admin_record_edit",
                kwargs={"section": "users", "pk": student_user.pk},
            ),
            {
                "username": "crud-student@example.com",
                "first_name": "",
                "last_name": "",
                "email": "student-updated-via-user@example.com",
                "is_active": "on",
            },
        )
        student.refresh_from_db()
        self.assertEqual(student.email, "student-updated-via-user@example.com")

        student_edit_url = reverse(
            "accounts:admin_record_edit",
            kwargs={"section": "students", "pk": student.pk},
        )
        self.assertRedirects(
            self.client.post(
                student_edit_url,
                {
                    "name": "Updated Student",
                    "email": "updated-student@example.com",
                    "student_id": "ST-CRUD-1",
                },
            ),
            reverse(
                "accounts:admin_record",
                kwargs={"section": "students", "pk": student.pk},
            ),
        )
        student_user.refresh_from_db()
        self.assertEqual(student_user.username, "updated-student@example.com")
        self.assertEqual(student_user.email, "updated-student@example.com")

        instructor_edit_url = reverse(
            "accounts:admin_record_edit",
            kwargs={"section": "instructors", "pk": instructor.pk},
        )
        self.assertRedirects(
            self.client.post(
                instructor_edit_url,
                {
                    "name": "Updated Instructor",
                    "email": "crud-instructor@example.com",
                    "employee_id": "IN-CRUD-1",
                    "specialization": "Mathematics",
                },
            ),
            reverse(
                "accounts:admin_record",
                kwargs={"section": "instructors", "pk": instructor.pk},
            ),
        )
        instructor.refresh_from_db()
        self.assertEqual(instructor.specialization, "Mathematics")

        course_edit_url = reverse(
            "accounts:admin_record_edit",
            kwargs={"section": "courses", "pk": course.pk},
        )
        self.assertRedirects(
            self.client.post(
                course_edit_url,
                {
                    "title": "Updated CRUD Course",
                    "category": "Science",
                    "price": "22.50",
                    "level": Course.Level.INTERMEDIATE,
                    "description": "Updated course description.",
                    "is_published": "on",
                    "instructor": str(instructor.pk),
                },
            ),
            reverse(
                "accounts:admin_record",
                kwargs={"section": "courses", "pk": course.pk},
            ),
        )
        course.refresh_from_db()
        self.assertEqual(course.title, "Updated CRUD Course")

        order_edit_url = reverse(
            "accounts:admin_record_edit",
            kwargs={"section": "orders", "pk": order.pk},
        )
        self.assertRedirects(
            self.client.post(
                order_edit_url,
                {
                    "status": Order.Status.FAILED,
                    "total_amount": "22.50",
                    "currency": "INR",
                    "courses": [str(course.pk)],
                },
            ),
            reverse(
                "accounts:admin_record",
                kwargs={"section": "orders", "pk": order.pk},
            ),
        )
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.FAILED)

        delete_records = {
            "orders": order,
            "courses": course,
            "instructors": instructor,
            "students": student,
            "users": target_user,
        }
        for section, record in delete_records.items():
            delete_url = reverse(
                "accounts:admin_record_delete",
                kwargs={"section": section, "pk": record.pk},
            )
            self.assertEqual(self.client.post(delete_url).status_code, 302)
            if section == "students":
                self.assertFalse(user_model.objects.filter(pk=student_user.pk).exists())
            elif section == "instructors":
                self.assertFalse(
                    user_model.objects.filter(pk=instructor_user.pk).exists()
                )
            else:
                self.assertFalse(
                    {
                        "users": user_model,
                        "courses": Course,
                        "orders": Order,
                    }[section]
                    .objects.filter(pk=record.pk)
                    .exists()
                )

    def test_staff_can_add_records_from_each_custom_section(self):
        admin_user = get_user_model().objects.create_superuser(
            username="add-admin@example.com",
            email="add-admin@example.com",
            password="StrongPassword-2026!",
        )
        self.client.force_login(admin_user)

        add_sections = ("users", "students", "instructors", "courses", "orders")
        for section in add_sections:
            response = self.client.get(
                reverse("accounts:admin_add", kwargs={"section": section})
            )
            self.assertEqual(response.status_code, 200)

        user_response = self.client.post(
            reverse("accounts:admin_add", kwargs={"section": "users"}),
            {
                "username": "added-user@example.com",
                "email": "added-user@example.com",
                "first_name": "Added",
                "last_name": "User",
                "password1": "StrongPassword-2026!",
                "password2": "StrongPassword-2026!",
                "is_active": "on",
            },
        )
        self.assertEqual(user_response.status_code, 302)
        self.assertTrue(
            get_user_model().objects.filter(username="added-user@example.com").exists()
        )

        student_response = self.client.post(
            reverse("accounts:admin_add", kwargs={"section": "students"}),
            {
                "name": "Added Student",
                "username": "added-student@example.com",
                "student_id": "ST-ADD-1",
                "password1": "StrongPassword-2026!",
                "password2": "StrongPassword-2026!",
            },
        )
        self.assertEqual(student_response.status_code, 302)
        student = Student.objects.get(student_id="ST-ADD-1")

        instructor_response = self.client.post(
            reverse("accounts:admin_add", kwargs={"section": "instructors"}),
            {
                "name": "Added Instructor",
                "username": "added-instructor@example.com",
                "employee_id": "IN-ADD-1",
                "specialization": "Design",
                "password1": "StrongPassword-2026!",
                "password2": "StrongPassword-2026!",
            },
        )
        self.assertEqual(instructor_response.status_code, 302)
        instructor = Instructor.objects.get(employee_id="IN-ADD-1")

        course_response = self.client.post(
            reverse("accounts:admin_add", kwargs={"section": "courses"}),
            {
                "title": "Admin Created Course",
                "category": "Design",
                "price": "19.99",
                "level": Course.Level.BEGINNER,
                "description": "Created from the custom admin dashboard.",
                "instructor": str(instructor.pk),
            },
        )
        self.assertEqual(course_response.status_code, 302)
        course = Course.objects.get(title="Admin Created Course")

        order_response = self.client.post(
            reverse("accounts:admin_add", kwargs={"section": "orders"}),
            {
                "student": str(student.pk),
                "status": Order.Status.PENDING,
                "total_amount": "19.99",
                "currency": "INR",
                "courses": [str(course.pk)],
            },
        )
        self.assertEqual(order_response.status_code, 302)
        order = Order.objects.get(student=student)
        self.assertEqual(list(order.courses.all()), [course])

    def test_student_dashboard_shows_course_catalog_and_profile(self):
        user = get_user_model().objects.create_user(
            username="student@example.com",
            password="StrongPassword-2026!",
        )
        Student.objects.create(
            user=user,
            name="Student Example",
            email="student@example.com",
            student_id="ST-100",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Student dashboard")
        self.assertContains(response, "Explore courses")
        self.assertContains(response, "ST-100")

    def test_student_dashboard_displays_cart_items(self):
        user = get_user_model().objects.create_user(
            username="student-cart@example.com",
            password="StrongPassword-2026!",
        )
        student = Student.objects.create(
            user=user,
            name="Cart Student Example",
            email="student-cart@example.com",
            student_id="ST-CART-1",
        )
        course = Course.objects.create(
            title="Cart Course Item",
            category="Design",
            price="29.99",
            description="Course in cart.",
            is_published=True,
        )
        from courses.models import Cart
        Cart.objects.create(student=student, course=course)
        self.client.force_login(user)

        response = self.client.get(reverse("accounts:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your cart (1)")
        self.assertContains(response, "Cart Course Item")

    def test_instructor_dashboard_lists_assigned_courses(self):
        user = get_user_model().objects.create_user(
            username="instructor@example.com",
            password="StrongPassword-2026!",
        )
        instructor = Instructor.objects.create(
            user=user,
            name="Instructor Example",
            email="instructor@example.com",
            employee_id="IN-100",
            specialization="Mathematics",
        )
        Course.objects.create(
            title="Algebra Basics",
            category="Mathematics",
            price="15.00",
            description="An introduction to algebra.",
            instructor=instructor,
        )
        self.client.force_login(user)

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Instructor dashboard")
        self.assertContains(response, "IN-100")
        self.assertContains(response, "Algebra Basics")

    def test_footer_only_shows_links_for_the_signed_in_role(self):
        student_user = get_user_model().objects.create_user(
            username="footer-student@example.com",
            password="StrongPassword-2026!",
        )
        Student.objects.create(
            user=student_user,
            name="Footer Student",
            email=student_user.email,
            student_id="ST-FOOTER-1",
        )
        self.client.force_login(student_user)

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'href="{reverse("courses:cart")}"')
        self.assertNotContains(
            response,
            f'href="{reverse("courses:instructor_dashboard")}"',
        )
        self.assertNotContains(response, f'href="{reverse("courses:add_course")}"')

        instructor_user = get_user_model().objects.create_user(
            username="footer-instructor@example.com",
            password="StrongPassword-2026!",
        )
        Instructor.objects.create(
            user=instructor_user,
            name="Footer Instructor",
            email=instructor_user.email,
            employee_id="IN-FOOTER-1",
            specialization="Technology",
        )
        self.client.force_login(instructor_user)

        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'href="{reverse("courses:instructor_dashboard")}"',
        )
        self.assertContains(response, f'href="{reverse("courses:add_course")}"')
        self.assertNotContains(response, f'href="{reverse("courses:course_list")}"')
        self.assertNotContains(response, f'href="{reverse("courses:cart")}"')


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="reset@example.com",
            email="reset@example.com",
            password="OriginalPassword-2026!",
        )

    def request_code(self, email="reset@example.com"):
        return self.client.post(
            reverse("accounts:forgot_password"),
            {"email": email},
        )

    def test_reset_code_resets_password_and_cannot_be_reused(self):
        response = self.request_code()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "If an account exists")
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r"code is: (\d{6})", mail.outbox[0].body)
        self.assertIsNotNone(match)
        code = match.group(1)
        challenge = PasswordResetOTP.objects.get(user=self.user)
        self.assertNotIn(code, challenge.code_hash)

        response = self.client.post(
            reverse("accounts:reset_password"),
            {
                "email": self.user.email,
                "otp": code,
                "new_password1": "UpdatedPassword-2026!",
                "new_password2": "UpdatedPassword-2026!",
            },
        )
        self.assertRedirects(response, reverse("accounts:login"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("UpdatedPassword-2026!"))

        response = self.client.post(
            reverse("accounts:reset_password"),
            {
                "email": self.user.email,
                "otp": code,
                "new_password1": "AnotherPassword-2026!",
                "new_password2": "AnotherPassword-2026!",
            },
        )
        self.assertContains(response, "code is invalid or expired")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("UpdatedPassword-2026!"))

    def test_unknown_email_gets_generic_response_without_sending_email(self):
        response = self.request_code("unknown@example.com")

        self.assertContains(response, "If an account exists")
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_code_attempts_are_limited(self):
        self.request_code()
        challenge = PasswordResetOTP.objects.get(user=self.user)
        code = re.search(r"code is: (\d{6})", mail.outbox[0].body).group(1)
        wrong_code = f"{(int(code) + 1) % 1_000_000:06d}"

        for _ in range(5):
            response = self.client.post(
                reverse("accounts:reset_password"),
                {
                    "email": self.user.email,
                    "otp": wrong_code,
                    "new_password1": "UpdatedPassword-2026!",
                    "new_password2": "UpdatedPassword-2026!",
                },
            )
        challenge.refresh_from_db()
        self.assertEqual(challenge.attempts, 5)
        self.assertIsNotNone(challenge.consumed_at)
        self.assertContains(response, "code is invalid or expired")

    def test_expired_code_is_rejected_and_resend_is_throttled(self):
        self.request_code()
        challenge = PasswordResetOTP.objects.get(user=self.user)
        code = re.search(r"code is: (\d{6})", mail.outbox[0].body).group(1)
        challenge.expires_at = timezone.now() - timedelta(seconds=1)
        challenge.save(update_fields=["expires_at"])

        response = self.client.post(
            reverse("accounts:reset_password"),
            {
                "email": self.user.email,
                "otp": code,
                "new_password1": "UpdatedPassword-2026!",
                "new_password2": "UpdatedPassword-2026!",
            },
        )
        self.assertContains(response, "code is invalid or expired")

        response = self.request_code()
        self.assertContains(response, "If an account exists")
        self.assertEqual(len(mail.outbox), 1)


class RegisteredMembersDirectoryTests(TestCase):
    def setUp(self):
        self.staff_user = get_user_model().objects.create_user(
            username="admin-dir@example.com",
            email="admin-dir@example.com",
            password="StrongPassword-2026!",
            is_staff=True,
        )
        Admin.objects.create(
            user=self.staff_user,
            name="Admin Directory",
            email=self.staff_user.email,
        )
        self.student_user = get_user_model().objects.create_user(
            username="dir-student@example.com",
            email="dir-student@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            name="Aarav Sharma",
            email=self.student_user.email,
            student_id="DIR-ST-001",
        )
        self.instructor_user = get_user_model().objects.create_user(
            username="dir-instructor@example.com",
            email="dir-instructor@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Meera Nair",
            email=self.instructor_user.email,
            employee_id="DIR-IN-001",
            specialization="Data Science",
        )

    def test_staff_can_list_all_registered_students_and_instructors(self):
        self.client.force_login(self.staff_user)
        response = self.client.get(reverse("accounts:registered_members"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/registered_members.html")
        self.assertContains(response, "Aarav Sharma")
        self.assertContains(response, "DIR-ST-001")
        self.assertContains(response, "Meera Nair")
        self.assertContains(response, "DIR-IN-001")
        self.assertContains(response, "Data Science")
        self.assertEqual(response.context["student_count"], 1)
        self.assertEqual(response.context["instructor_count"], 1)
        self.assertEqual(response.context["total_count"], 2)

    def test_directory_supports_search_and_role_filtering(self):
        self.client.force_login(self.staff_user)

        students_only = self.client.get(
            reverse("accounts:registered_members"),
            {"role": "students"},
        )
        self.assertEqual(students_only.status_code, 200)
        self.assertContains(students_only, "Aarav Sharma")
        self.assertNotContains(students_only, "Meera Nair")

        search_response = self.client.get(
            reverse("accounts:registered_members"),
            {"q": "Data Science"},
        )
        self.assertEqual(search_response.status_code, 200)
        self.assertContains(search_response, "Meera Nair")
        self.assertNotContains(search_response, "Aarav Sharma")

    def test_non_staff_user_gets_403(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("accounts:registered_members"))
        self.assertEqual(response.status_code, 403)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class UserActivationTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.superuser = user_model.objects.create_superuser(
            username="super-active@example.com",
            email="super-active@example.com",
            password="StrongPassword-2026!",
        )
        self.staff_user = user_model.objects.create_user(
            username="staff-active@example.com",
            email="staff-active@example.com",
            password="StrongPassword-2026!",
            is_staff=True,
        )
        self.student_user = user_model.objects.create_user(
            username="student-active@example.com",
            email="student-active@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            name="Active Student",
            email=self.student_user.email,
            student_id="ST-ACT-1",
        )
        self.instructor_user = user_model.objects.create_user(
            username="instructor-active@example.com",
            email="instructor-active@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Active Instructor",
            email=self.instructor_user.email,
            employee_id="IN-ACT-1",
            specialization="Physics",
        )
        self.plain_user = user_model.objects.create_user(
            username="plain-active@example.com",
            email="plain-active@example.com",
            password="StrongPassword-2026!",
        )

    def test_staff_can_deactivate_and_reactivate_across_user_student_and_instructor_sections(self):
        self.client.force_login(self.staff_user)

        # Toggle plain user via users section
        users_url = reverse("accounts:admin_section", kwargs={"section": "users"})
        toggle_user_url = reverse(
            "accounts:admin_record_toggle_active",
            kwargs={"section": "users", "pk": self.plain_user.pk},
        )
        response = self.client.post(toggle_user_url, {"next": users_url}, follow=True)
        self.assertRedirects(response, users_url)
        self.plain_user.refresh_from_db()
        self.assertFalse(self.plain_user.is_active)
        self.assertContains(response, "was deactivated.")
        self.assertContains(response, "Reactivate")

        response = self.client.post(toggle_user_url, {"next": users_url}, follow=True)
        self.assertRedirects(response, users_url)
        self.plain_user.refresh_from_db()
        self.assertTrue(self.plain_user.is_active)
        self.assertContains(response, "was reactivated.")

        # Toggle student via students section
        students_url = reverse("accounts:admin_section", kwargs={"section": "students"})
        toggle_student_url = reverse(
            "accounts:admin_record_toggle_active",
            kwargs={"section": "students", "pk": self.student.pk},
        )
        response = self.client.post(
            toggle_student_url, {"next": students_url}, follow=True
        )
        self.assertRedirects(response, students_url)
        self.student_user.refresh_from_db()
        self.assertFalse(self.student_user.is_active)
        self.assertContains(response, "Inactive")

        # Toggle instructor via registered_members directory
        directory_url = reverse("accounts:registered_members")
        toggle_instructor_url = reverse(
            "accounts:admin_record_toggle_active",
            kwargs={"section": "instructors", "pk": self.instructor.pk},
        )
        response = self.client.post(
            toggle_instructor_url, {"next": directory_url}, follow=True
        )
        self.assertRedirects(response, directory_url)
        self.instructor_user.refresh_from_db()
        self.assertFalse(self.instructor_user.is_active)
        self.assertContains(response, "Inactive")

        # Reactivate instructor
        self.client.post(toggle_instructor_url, {"next": directory_url})
        self.instructor_user.refresh_from_db()
        self.assertTrue(self.instructor_user.is_active)

    def test_deactivated_user_is_logged_out_blocked_from_login_and_restored_on_reactivation(self):
        # Student logs in and holds an active session
        logged_in = self.client.login(
            username=self.student_user.email,
            password="StrongPassword-2026!",
        )
        self.assertTrue(logged_in)
        self.assertEqual(self.client.get(reverse("accounts:dashboard")).status_code, 200)

        # Request a password reset OTP while active
        self.client.post(
            reverse("accounts:forgot_password"),
            {"email": self.student_user.email},
        )
        otp = PasswordResetOTP.objects.get(user=self.student_user)
        self.assertIsNone(otp.consumed_at)

        # Admin deactivates student in a separate client
        admin_client = self.client_class()
        admin_client.force_login(self.staff_user)
        toggle_url = reverse(
            "accounts:admin_record_toggle_active",
            kwargs={"section": "students", "pk": self.student.pk},
        )
        admin_client.post(toggle_url)

        otp.refresh_from_db()
        self.assertIsNotNone(otp.consumed_at)

        # Existing session is invalidated on deactivation
        dashboard_response = self.client.get(reverse("accounts:dashboard"), follow=True)
        self.assertRedirects(
            dashboard_response,
            f"{reverse('accounts:login')}?next={reverse('accounts:dashboard')}",
        )

        # Cannot log in while inactive
        login_response = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.student_user.email,
                "password": "StrongPassword-2026!",
            },
        )
        self.assertEqual(login_response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        # Reactivate: old invalidated session remains logged out, fresh login succeeds
        admin_client.post(toggle_url)
        self.assertRedirects(
            self.client.get(reverse("accounts:dashboard")),
            f"{reverse('accounts:login')}?next={reverse('accounts:dashboard')}",
        )
        reactivated_login = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.student_user.email,
                "password": "StrongPassword-2026!",
            },
        )
        self.assertRedirects(reactivated_login, reverse("accounts:dashboard"))

    def test_toggle_active_permissions_methods_and_status_filtering(self):
        toggle_plain_url = reverse(
            "accounts:admin_record_toggle_active",
            kwargs={"section": "users", "pk": self.plain_user.pk},
        )

        # Non-staff cannot toggle
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.post(toggle_plain_url).status_code, 403)

        # Staff checks
        self.client.force_login(self.staff_user)
        self.assertEqual(self.client.get(toggle_plain_url).status_code, 405)

        # Cannot deactivate self
        self_toggle_url = reverse(
            "accounts:admin_record_toggle_active",
            kwargs={"section": "users", "pk": self.staff_user.pk},
        )
        self.assertEqual(self.client.post(self_toggle_url).status_code, 403)

        # Non-superuser staff cannot deactivate superuser
        super_toggle_url = reverse(
            "accounts:admin_record_toggle_active",
            kwargs={"section": "users", "pk": self.superuser.pk},
        )
        self.assertEqual(self.client.post(super_toggle_url).status_code, 403)

        # Unsafe external next URL falls back to section page
        response = self.client.post(
            toggle_plain_url, {"next": "https://evil.example.com/phish"}
        )
        self.assertRedirects(
            response,
            reverse("accounts:admin_section", kwargs={"section": "users"}),
        )

        # Status filtering in admin_section and registered_members
        self.client.post(
            reverse(
                "accounts:admin_record_toggle_active",
                kwargs={"section": "students", "pk": self.student.pk},
            )
        )
        inactive_users = self.client.get(
            reverse("accounts:admin_section", kwargs={"section": "users"}),
            {"status": "inactive"},
        )
        self.assertContains(inactive_users, self.plain_user.username)
        self.assertContains(inactive_users, self.student_user.username)
        self.assertNotContains(inactive_users, self.instructor_user.username)

        active_directory = self.client.get(
            reverse("accounts:registered_members"),
            {"status": "active"},
        )
        self.assertContains(active_directory, self.instructor.name)
        self.assertNotContains(active_directory, self.student.name)

        dashboard_response = self.client.get(reverse("accounts:dashboard"))
        self.assertEqual(dashboard_response.context["admin_stats"]["inactive_users"], 2)
        self.assertEqual(dashboard_response.context["admin_stats"]["active_users"], 3)


class AdminFilterAndSortTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.superuser = user_model.objects.create_superuser(
            username="filter-super@example.com",
            email="filter-super@example.com",
            password="StrongPassword-2026!",
        )
        self.staff_user = user_model.objects.create_user(
            username="filter-staff@example.com",
            email="filter-staff@example.com",
            password="StrongPassword-2026!",
            is_staff=True,
        )
        self.active_student_user = user_model.objects.create_user(
            username="zara-student@example.com",
            email="zara-student@example.com",
            password="StrongPassword-2026!",
            is_active=True,
        )
        self.active_student = Student.objects.create(
            user=self.active_student_user,
            name="Zara Student",
            email=self.active_student_user.email,
            student_id="FLT-ST-002",
        )
        self.inactive_student_user = user_model.objects.create_user(
            username="alpha-student@example.com",
            email="alpha-student@example.com",
            password="StrongPassword-2026!",
            is_active=False,
        )
        self.inactive_student = Student.objects.create(
            user=self.inactive_student_user,
            name="Alpha Student",
            email=self.inactive_student_user.email,
            student_id="FLT-ST-001",
        )
        self.instructor_user_a = user_model.objects.create_user(
            username="inst-a@example.com",
            email="inst-a@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor_a = Instructor.objects.create(
            user=self.instructor_user_a,
            name="Aarav Instructor",
            email=self.instructor_user_a.email,
            employee_id="FLT-IN-001",
            specialization="Mathematics",
        )
        self.instructor_user_b = user_model.objects.create_user(
            username="inst-b@example.com",
            email="inst-b@example.com",
            password="StrongPassword-2026!",
            is_active=False,
        )
        self.instructor_b = Instructor.objects.create(
            user=self.instructor_user_b,
            name="Meera Instructor",
            email=self.instructor_user_b.email,
            employee_id="FLT-IN-002",
            specialization="Design",
        )
        self.free_course = Course.objects.create(
            title="Calculus Intro",
            category="Mathematics",
            price="0.00",
            level=Course.Level.BEGINNER,
            description="Free beginner math course.",
            instructor=self.instructor_a,
            is_published=True,
        )
        self.paid_course = Course.objects.create(
            title="Advanced UI Systems",
            category="Design",
            price="499.00",
            level=Course.Level.ADVANCED,
            description="Paid advanced design course.",
            instructor=self.instructor_b,
            is_published=False,
        )
        self.success_order = Order.objects.create(
            student=self.active_student,
            total_amount="499.00",
            status=Order.Status.SUCCESS,
        )
        self.success_order.courses.add(self.paid_course)
        self.failed_order = Order.objects.create(
            student=self.inactive_student,
            total_amount="100.00",
            status=Order.Status.FAILED,
        )
        self.failed_order.courses.add(self.free_course)

    def test_django_admin_changelist_filters_search_and_sorting(self):
        self.client.force_login(self.superuser)

        # StudentAdmin: filter by user__is_active, search, and sort by name
        student_changelist = reverse("admin:accounts_student_changelist")
        filtered_students = self.client.get(
            student_changelist,
            {"user__is_active__exact": "0"},
        )
        self.assertEqual(filtered_students.status_code, 200)
        self.assertContains(filtered_students, "Alpha Student")
        self.assertNotContains(filtered_students, "Zara Student")

        searched_students = self.client.get(student_changelist, {"q": "FLT-ST-002"})
        self.assertContains(searched_students, "Zara Student")
        self.assertNotContains(searched_students, "Alpha Student")

        sorted_students = self.client.get(student_changelist, {"o": "1"})
        self.assertEqual(
            list(sorted_students.context["cl"].result_list),
            [self.inactive_student, self.active_student],
        )

        # InstructorAdmin: filter by specialization and user__is_active
        instructor_changelist = reverse("admin:accounts_instructor_changelist")
        filtered_instructors = self.client.get(
            instructor_changelist,
            {"specialization": "Mathematics"},
        )
        self.assertEqual(filtered_instructors.status_code, 200)
        self.assertContains(filtered_instructors, "Aarav Instructor")
        self.assertNotContains(filtered_instructors, "Meera Instructor")

        # CourseAdmin: custom CoursePriceFilter, search, and sort by price descending
        course_changelist = reverse("admin:courses_course_changelist")
        free_courses = self.client.get(course_changelist, {"price_type": "free"})
        self.assertEqual(free_courses.status_code, 200)
        self.assertContains(free_courses, "Calculus Intro")
        self.assertNotContains(free_courses, "Advanced UI Systems")

        sorted_courses = self.client.get(course_changelist, {"o": "-4"})
        self.assertEqual(
            list(sorted_courses.context["cl"].result_list),
            [self.paid_course, self.free_course],
        )

        # OrderAdmin: filter by status and search by student name
        order_changelist = reverse("admin:courses_order_changelist")
        success_orders = self.client.get(
            order_changelist,
            {"status__exact": Order.Status.SUCCESS, "q": "Zara"},
        )
        self.assertEqual(success_orders.status_code, 200)
        self.assertEqual(
            list(success_orders.context["cl"].result_list),
            [self.success_order],
        )

    def test_custom_admin_sections_support_filters_search_and_sorting(self):
        self.client.force_login(self.staff_user)

        # Users: access filter + sort
        staff_only = self.client.get(
            reverse("accounts:admin_section", kwargs={"section": "users"}),
            {"access": "staff", "sort": "username_asc"},
        )
        self.assertEqual(staff_only.status_code, 200)
        self.assertContains(staff_only, self.staff_user.username)
        self.assertNotContains(staff_only, self.superuser.username)
        self.assertNotContains(staff_only, self.active_student_user.username)

        # Students: sort by name ascending and descending
        students_asc = self.client.get(
            reverse("accounts:admin_section", kwargs={"section": "students"}),
            {"sort": "name_asc"},
        )
        self.assertEqual(
            list(students_asc.context["page_obj"]),
            [self.inactive_student, self.active_student],
        )

        # Instructors: filter by specialization
        math_instructors = self.client.get(
            reverse("accounts:admin_section", kwargs={"section": "instructors"}),
            {"specialization": "Mathematics"},
        )
        self.assertEqual(
            list(math_instructors.context["page_obj"]),
            [self.instructor_a],
        )

        # Courses: filter by level/published and sort by price
        courses_sorted = self.client.get(
            reverse("accounts:admin_section", kwargs={"section": "courses"}),
            {"sort": "price_desc"},
        )
        self.assertEqual(
            list(courses_sorted.context["page_obj"]),
            [self.paid_course, self.free_course],
        )
        draft_courses = self.client.get(
            reverse("accounts:admin_section", kwargs={"section": "courses"}),
            {"published": "draft", "level": Course.Level.ADVANCED},
        )
        self.assertEqual(
            list(draft_courses.context["page_obj"]),
            [self.paid_course],
        )

        # Orders: filter by order_status and sort by amount_asc
        orders_sorted = self.client.get(
            reverse("accounts:admin_section", kwargs={"section": "orders"}),
            {"sort": "amount_asc"},
        )
        self.assertEqual(
            list(orders_sorted.context["page_obj"]),
            [self.failed_order, self.success_order],
        )
        failed_orders = self.client.get(
            reverse("accounts:admin_section", kwargs={"section": "orders"}),
            {"order_status": Order.Status.FAILED},
        )
        self.assertEqual(
            list(failed_orders.context["page_obj"]),
            [self.failed_order],
        )

        # Registered members directory: sort by name_asc
        directory_sorted = self.client.get(
            reverse("accounts:registered_members"),
            {"role": "students", "sort": "name_asc"},
        )
        self.assertEqual(
            list(directory_sorted.context["students"]),
            [self.inactive_student, self.active_student],
        )


class StudentProfileTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.student_user = user_model.objects.create_user(
            username="profile-student@example.com",
            email="profile-student@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            name="Priya Patel",
            email="profile-student@example.com",
            student_id="ST-PROF-101",
        )
        self.instructor_user = user_model.objects.create_user(
            username="profile-instructor@example.com",
            email="profile-instructor@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Prof. Rao",
            email="profile-instructor@example.com",
            employee_id="IN-PROF-101",
            specialization="Physics",
        )
        self.course = Course.objects.create(
            title="Quantum Mechanics 101",
            category="Physics",
            price="0.00",
            description="Introductory quantum mechanics.",
            instructor=self.instructor,
            is_published=True,
        )
        Enrollment.objects.create(student=self.student, course=self.course)

    def test_requires_authentication_and_student_profile(self):
        profile_url = reverse("accounts:student_profile")
        edit_url = reverse("accounts:student_profile_edit")

        self.assertRedirects(
            self.client.get(profile_url),
            f"{reverse('accounts:login')}?next={profile_url}",
        )
        self.assertRedirects(
            self.client.get(edit_url),
            f"{reverse('accounts:login')}?next={edit_url}",
        )

        self.client.force_login(self.instructor_user)
        self.assertEqual(self.client.get(profile_url).status_code, 403)
        self.assertEqual(self.client.get(edit_url).status_code, 403)

    def test_student_can_view_profile_and_enrolled_courses(self):
        self.client.force_login(self.student_user)

        dashboard_response = self.client.get(reverse("accounts:dashboard"))
        self.assertContains(dashboard_response, reverse("accounts:student_profile"))
        self.assertContains(dashboard_response, reverse("accounts:student_profile_edit"))

        response = self.client.get(reverse("accounts:student_profile"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/student_profile.html")
        self.assertContains(response, "Priya Patel")
        self.assertContains(response, "profile-student@example.com")
        self.assertContains(response, "ST-PROF-101")
        self.assertContains(response, "Quantum Mechanics 101")

    def test_student_can_edit_profile_and_syncs_auth_user(self):
        self.client.force_login(self.student_user)
        edit_url = reverse("accounts:student_profile_edit")

        get_response = self.client.get(edit_url)
        self.assertEqual(get_response.status_code, 200)
        self.assertTemplateUsed(get_response, "accounts/student_profile_edit.html")

        post_response = self.client.post(
            edit_url,
            {
                "name": "Priya Verma",
                "email": "priya.verma@example.com",
                "student_id": "TAMPERED-ID",
            },
            follow=True,
        )
        self.assertRedirects(post_response, reverse("accounts:student_profile"))
        self.assertContains(post_response, "Your student profile has been updated.")

        self.student.refresh_from_db()
        self.student_user.refresh_from_db()
        self.assertEqual(self.student.name, "Priya Verma")
        self.assertEqual(self.student.email, "priya.verma@example.com")
        self.assertEqual(self.student.student_id, "ST-PROF-101")
        self.assertEqual(self.student_user.email, "priya.verma@example.com")
        self.assertEqual(self.student_user.username, "priya.verma@example.com")

        # Updating only name while keeping same email also succeeds
        same_email_response = self.client.post(
            edit_url,
            {"name": "Priya S. Verma", "email": "priya.verma@example.com"},
        )
        self.assertRedirects(same_email_response, reverse("accounts:student_profile"))
        self.student.refresh_from_db()
        self.assertEqual(self.student.name, "Priya S. Verma")

    def test_student_profile_edit_rejects_duplicate_email(self):
        self.client.force_login(self.student_user)
        response = self.client.post(
            reverse("accounts:student_profile_edit"),
            {
                "name": "Priya Patel",
                "email": self.instructor.email,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this email address already exists.")
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, "profile-student@example.com")


class StudentSentMessagesDashboardTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.student_user = user_model.objects.create_user(
            username="msg-student@example.com",
            email="msg-student@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            name="Rohan Das",
            email=self.student_user.email,
            student_id="ST-MSG-01",
        )
        self.other_student_user = user_model.objects.create_user(
            username="other-msg-student@example.com",
            email="other-msg-student@example.com",
            password="StrongPassword-2026!",
        )
        self.other_student = Student.objects.create(
            user=self.other_student_user,
            name="Other Learner",
            email=self.other_student_user.email,
            student_id="ST-MSG-02",
        )
        self.instructor_user = user_model.objects.create_user(
            username="msg-inst@example.com",
            email="msg-inst@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Neha Kapoor",
            email=self.instructor_user.email,
            employee_id="IN-MSG-01",
            specialization="Python",
        )
        self.course = Course.objects.create(
            title="Python Mastery",
            category="Programming",
            price="0.00",
            description="Complete Python course.",
            instructor=self.instructor,
            is_published=True,
        )
        Enrollment.objects.create(student=self.student, course=self.course)
        Enrollment.objects.create(student=self.other_student, course=self.course)

    def test_student_dashboard_sent_messages_tab_displays_own_messages_and_empty_state(self):
        from courses.models import ContactMessage

        self.client.force_login(self.student_user)
        empty_resp = self.client.get(reverse("accounts:dashboard"), {"tab": "messages"})
        self.assertEqual(empty_resp.status_code, 200)
        self.assertEqual(empty_resp.context["active_tab"], "messages")
        self.assertContains(empty_resp, "Sent Messages (0)")
        self.assertContains(empty_resp, "No sent messages yet")

        # Send a message through contact_instructor view
        contact_url = reverse(
            "courses:contact_instructor", kwargs={"course_pk": self.course.pk}
        )
        self.assertEqual(self.client.get(contact_url).status_code, 200)
        self.client.post(
            contact_url,
            {
                "course": str(self.course.pk),
                "subject": "Clarification on Decorators",
                "message": "Could you share one more example of functools.wraps?",
                "priority": ContactMessage.Priority.HIGH,
            },
        )

        # Another student's message must not appear in this student's tab
        ContactMessage.objects.create(
            student=self.other_student_user,
            instructor=self.instructor,
            course=self.course,
            subject="Private Other Question",
            message="Should not leak to Rohan",
            priority=ContactMessage.Priority.LOW,
        )

        resp = self.client.get(reverse("accounts:dashboard"), {"tab": "messages"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["active_tab"], "messages")
        self.assertContains(resp, "Sent Messages (1)")
        self.assertContains(resp, "Clarification on Decorators")
        self.assertContains(resp, "Could you share one more example of functools.wraps?")
        self.assertContains(resp, "Neha Kapoor")
        self.assertContains(resp, "Python Mastery")
        self.assertContains(resp, "High")
        self.assertNotContains(resp, "Private Other Question")

        # Invalid tab safely defaults to courses
        fallback_resp = self.client.get(reverse("accounts:dashboard"), {"tab": "unknown"})
        self.assertEqual(fallback_resp.context["active_tab"], "courses")


class InstructorProfileTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.instructor_user = user_model.objects.create_user(
            username="inst-prof@example.com",
            email="inst-prof@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Dr. Kavita Iyer",
            email="inst-prof@example.com",
            employee_id="IN-PROF-201",
            specialization="Machine Learning",
        )
        self.student_user = user_model.objects.create_user(
            username="inst-prof-student@example.com",
            email="inst-prof-student@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            name="Student User",
            email="inst-prof-student@example.com",
            student_id="ST-IP-1",
        )
        self.course = Course.objects.create(
            title="Applied ML Systems",
            category="AI & ML",
            price="500.00",
            description="Practical machine learning.",
            instructor=self.instructor,
            is_published=True,
        )
        Enrollment.objects.create(student=self.student, course=self.course)

    def test_requires_authentication_and_instructor_profile(self):
        profile_url = reverse("accounts:instructor_profile")
        edit_url = reverse("accounts:instructor_profile_edit")

        self.assertRedirects(
            self.client.get(profile_url),
            f"{reverse('accounts:login')}?next={profile_url}",
        )
        self.assertRedirects(
            self.client.get(edit_url),
            f"{reverse('accounts:login')}?next={edit_url}",
        )

        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(profile_url).status_code, 403)
        self.assertEqual(self.client.get(edit_url).status_code, 403)

    def test_instructor_can_view_profile_and_teaching_summary(self):
        self.client.force_login(self.instructor_user)

        dash_resp = self.client.get(reverse("accounts:dashboard"))
        self.assertContains(dash_resp, reverse("accounts:instructor_profile"))
        self.assertContains(dash_resp, reverse("accounts:instructor_profile_edit"))

        resp = self.client.get(reverse("accounts:instructor_profile"))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, "accounts/instructor_profile.html")
        self.assertContains(resp, "Dr. Kavita Iyer")
        self.assertContains(resp, "inst-prof@example.com")
        self.assertContains(resp, "IN-PROF-201")
        self.assertContains(resp, "Machine Learning")
        self.assertContains(resp, "Applied ML Systems")

    def test_instructor_can_edit_profile_and_syncs_auth_user(self):
        self.client.force_login(self.instructor_user)
        edit_url = reverse("accounts:instructor_profile_edit")

        get_resp = self.client.get(edit_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTemplateUsed(get_resp, "accounts/instructor_profile_edit.html")

        post_resp = self.client.post(
            edit_url,
            {
                "name": "Prof. Kavita Nair",
                "email": "kavita.nair@example.com",
                "specialization": "Deep Learning",
                "employee_id": "TAMPERED-EMP",
            },
            follow=True,
        )
        self.assertRedirects(post_resp, reverse("accounts:instructor_profile"))
        self.assertContains(post_resp, "Your instructor profile has been updated.")

        self.instructor.refresh_from_db()
        self.instructor_user.refresh_from_db()
        self.assertEqual(self.instructor.name, "Prof. Kavita Nair")
        self.assertEqual(self.instructor.email, "kavita.nair@example.com")
        self.assertEqual(self.instructor.specialization, "Deep Learning")
        self.assertEqual(self.instructor.employee_id, "IN-PROF-201")
        self.assertEqual(self.instructor_user.email, "kavita.nair@example.com")
        self.assertEqual(self.instructor_user.username, "kavita.nair@example.com")

    def test_instructor_profile_edit_rejects_duplicate_email(self):
        self.client.force_login(self.instructor_user)
        resp = self.client.post(
            reverse("accounts:instructor_profile_edit"),
            {
                "name": "Dr. Kavita Iyer",
                "email": self.student.email,
                "specialization": "Machine Learning",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "An account with this email address already exists.")
        self.instructor.refresh_from_db()
        self.assertEqual(self.instructor.email, "inst-prof@example.com")


class DashboardStatsTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin_user = user_model.objects.create_user(
            username="stats-admin@example.com",
            email="stats-admin@example.com",
            password="StrongPassword-2026!",
            is_staff=True,
        )
        self.instructor_user = user_model.objects.create_user(
            username="stats-inst@example.com",
            email="stats-inst@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Stats Instructor",
            email=self.instructor_user.email,
            employee_id="IN-STATS-01",
            specialization="Data Science",
        )
        self.student1_user = user_model.objects.create_user(
            username="stats-st1@example.com",
            email="stats-st1@example.com",
            password="StrongPassword-2026!",
        )
        self.student1 = Student.objects.create(
            user=self.student1_user,
            name="Student One",
            email=self.student1_user.email,
            student_id="ST-STAT-1",
        )
        self.student2_user = user_model.objects.create_user(
            username="stats-st2@example.com",
            email="stats-st2@example.com",
            password="StrongPassword-2026!",
        )
        self.student2 = Student.objects.create(
            user=self.student2_user,
            name="Student Two",
            email=self.student2_user.email,
            student_id="ST-STAT-2",
        )
        self.course1 = Course.objects.create(
            title="Stats Course 1",
            category="Data",
            price="0.00",
            description="Course 1",
            instructor=self.instructor,
            is_published=True,
        )
        self.course2 = Course.objects.create(
            title="Stats Course 2",
            category="Data",
            price="100.00",
            description="Course 2",
            instructor=self.instructor,
            is_published=False,
        )
        from courses.models import CourseModule, Quiz, QuizAttempt

        mod1 = CourseModule.objects.create(course=self.course1, title="M1", position=1)
        mod2 = CourseModule.objects.create(course=self.course2, title="M2", position=1)
        self.quiz1 = Quiz.objects.create(course=self.course1, module=mod1, title="Quiz 1")
        self.quiz2 = Quiz.objects.create(course=self.course2, module=mod2, title="Quiz 2")

        # Student 1 enrolled in 2 courses (still 1 unique student across 2 enrollments), Student 2 in 1 course
        Enrollment.objects.create(student=self.student1, course=self.course1)
        Enrollment.objects.create(student=self.student1, course=self.course2)
        Enrollment.objects.create(student=self.student2, course=self.course1)
        QuizAttempt.objects.create(quiz=self.quiz1, student=self.student1, score=90, passed=True)

    def test_admin_instructor_and_student_dashboards_include_courses_quizzes_and_enrolled_students_stats(self):
        # Admin dashboard stats
        self.client.force_login(self.admin_user)
        admin_resp = self.client.get(reverse("accounts:dashboard"))
        self.assertEqual(admin_resp.status_code, 200)
        stats = admin_resp.context["admin_stats"]
        self.assertEqual(stats["courses"], 2)
        self.assertEqual(stats["published_courses"], 1)
        self.assertEqual(stats["quizzes"], 2)
        self.assertEqual(stats["quiz_attempts"], 1)
        self.assertEqual(stats["enrolled_students"], 2)
        self.assertEqual(stats["enrollments"], 3)
        self.assertContains(admin_resp, "Quizzes")
        self.assertContains(admin_resp, "Enrolled students")

        # Instructor account dashboard & Instructor Hub stats
        self.client.force_login(self.instructor_user)
        inst_dash = self.client.get(reverse("accounts:dashboard"))
        self.assertEqual(inst_dash.context["instructor_stats"]["courses"], 2)
        self.assertEqual(inst_dash.context["instructor_stats"]["quizzes"], 2)
        self.assertEqual(inst_dash.context["instructor_stats"]["enrolled_students"], 2)

        hub_resp = self.client.get(reverse("courses:instructor_dashboard"))
        self.assertEqual(hub_resp.context["total_courses"], 2)
        self.assertEqual(hub_resp.context["total_quizzes"], 2)
        self.assertEqual(hub_resp.context["enrolled_students_count"], 2)
        self.assertEqual(hub_resp.context["total_enrollments"], 3)

        inst_profile = self.client.get(reverse("accounts:instructor_profile"))
        self.assertEqual(inst_profile.context["total_quizzes"], 2)
        self.assertEqual(inst_profile.context["enrolled_students_count"], 2)

        # Student dashboard stats
        self.client.force_login(self.student1_user)
        stu_resp = self.client.get(reverse("accounts:dashboard"))
        self.assertEqual(stu_resp.context["student_stats"]["enrolled_courses"], 2)
        self.assertEqual(stu_resp.context["student_stats"]["quizzes_taken"], 1)


