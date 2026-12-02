from decimal import Decimal
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
import razorpay

from accounts.models import Enrollment, Instructor, Student
from .forms import CourseContentForm
from .models import Cart, Course, CourseContent, Order
from .validators import (
    ALLOWED_NOTES_EXTENSIONS,
    MAX_NOTES_FILE_SIZE_BYTES,
    MAX_NOTES_FILE_SIZE_MB,
    validate_notes_file_extension,
    validate_notes_file_size,
)


class CartModelTests(TestCase):
    def test_cart_item_links_student_and_course(self):
        student = Student.objects.create(
            name="Student Example",
            email="cart-student@example.com",
            student_id="CART-ST-001",
        )
        course = Course.objects.create(
            title="Cart Course",
            category="Technology",
            price=Decimal("10.00"),
            description="A course in the student's cart.",
        )

        cart_item = Cart.objects.create(student=student, course=course, quantity=2)

        self.assertEqual(cart_item.student, student)
        self.assertEqual(cart_item.course, course)
        self.assertEqual(cart_item.quantity, 2)
        self.assertEqual(student.cart_items.get(), cart_item)
        self.assertEqual(course.cart_items.get(), cart_item)


class CartViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="cart-student@example.com",
            email="cart-student@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.user,
            name="Cart Student",
            email=self.user.email,
            student_id="CART-VIEW-ST-001",
        )
        self.course = Course.objects.create(
            title="Cart View Course",
            category="Technology",
            price=Decimal("10.00"),
            description="A published course.",
            is_published=True,
        )
        self.client.force_login(self.user)

    def test_student_can_add_course_once_and_view_cart(self):
        add_url = reverse("courses:add_to_cart", kwargs={"pk": self.course.pk})

        response = self.client.post(add_url)
        self.assertRedirects(response, reverse("courses:cart"))

        response = self.client.post(add_url)
        self.assertRedirects(response, reverse("courses:cart"))
        self.assertEqual(Cart.objects.filter(student=self.student).count(), 1)

        response = self.client.get(reverse("courses:cart"))
        self.assertContains(response, self.course.title)
        self.assertEqual(response.context["total_price"], Decimal("10.00"))

    def test_student_can_remove_course_from_cart(self):
        cart_item = Cart.objects.create(student=self.student, course=self.course)

        response = self.client.post(
            reverse("courses:remove_from_cart", kwargs={"pk": cart_item.pk})
        )

        self.assertRedirects(response, reverse("courses:cart"))
        self.assertFalse(Cart.objects.filter(pk=cart_item.pk).exists())

    def test_student_cannot_remove_another_students_cart_item(self):
        another_student = Student.objects.create(
            name="Another Student",
            email="another-cart-student@example.com",
            student_id="CART-VIEW-ST-002",
        )
        cart_item = Cart.objects.create(
            student=another_student,
            course=self.course,
        )

        response = self.client.post(
            reverse("courses:remove_from_cart", kwargs={"pk": cart_item.pk})
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Cart.objects.filter(pk=cart_item.pk).exists())

    def test_student_can_remove_course_by_course_pk(self):
        Cart.objects.create(student=self.student, course=self.course)

        response = self.client.post(
            reverse("courses:remove_course_from_cart", kwargs={"pk": self.course.pk})
        )

        self.assertRedirects(response, reverse("courses:cart"))
        self.assertFalse(Cart.objects.filter(student=self.student, course=self.course).exists())

    def test_add_and_remove_respect_safe_next_redirect(self):
        next_url = reverse("courses:course_detail", kwargs={"pk": self.course.pk})
        response = self.client.post(
            reverse("courses:add_to_cart", kwargs={"pk": self.course.pk}),
            {"next": next_url},
        )
        self.assertRedirects(response, next_url)

        response = self.client.post(
            reverse("courses:remove_course_from_cart", kwargs={"pk": self.course.pk}),
            {"next": next_url},
        )
        self.assertRedirects(response, next_url)

    def test_course_detail_and_list_reflect_cart_status(self):
        detail_url = reverse("courses:course_detail", kwargs={"pk": self.course.pk})
        list_url = reverse("courses:course_list")

        response = self.client.get(detail_url)
        self.assertFalse(response.context["in_cart"])
        self.assertContains(response, "Add to cart")

        Cart.objects.create(student=self.student, course=self.course)

        response = self.client.get(detail_url)
        self.assertTrue(response.context["in_cart"])
        self.assertContains(response, "Remove from cart")

        response = self.client.get(list_url)
        self.assertIn(self.course.pk, response.context["cart_course_ids"])
        self.assertContains(response, "In cart")


class CourseModelTests(TestCase):
    def test_course_fields_and_instructor_relationship(self):
        instructor = Instructor.objects.create(
            name="Instructor Example",
            email="instructor@example.com",
            employee_id="IN-001",
            specialization="Mathematics",
        )
        course = Course.objects.create(
            title="Algebra Basics",
            category="Mathematics",
            price=Decimal("19.99"),
            description="An introduction to algebra.",
            instructor=instructor,
        )

        self.assertEqual(str(course), "Algebra Basics")
        self.assertEqual(course.instructor, instructor)
        self.assertEqual(course.level, Course.Level.BEGINNER)
        self.assertFalse(course.is_published)

    def test_negative_price_is_rejected_by_model_validation(self):
        course = Course(
            title="Free Course",
            category="General",
            price=Decimal("-0.01"),
            description="This price should be rejected.",
        )

        with self.assertRaises(ValidationError):
            course.full_clean()

    def test_course_content_links_to_course_and_is_deleted_with_it(self):
        course = Course.objects.create(
            title="Course With Content",
            category="Technology",
            price=Decimal("10.00"),
            description="A course with lesson content.",
        )
        content = CourseContent.objects.create(
            course=course,
            title="Introduction",
            content="Welcome to the course.",
            video_url="https://example.com/intro",
            position=1,
        )

        self.assertEqual(course.contents.get(), content)
        self.assertEqual(str(content), "Course With Content - Introduction")
        self.assertEqual(content.video_url, "https://example.com/intro")
        self.assertEqual(content.position, 1)

        course.delete()
        self.assertFalse(CourseContent.objects.filter(pk=content.pk).exists())


class InstructorCourseViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="instructor@example.com",
            email="instructor@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.user,
            name="Instructor Example",
            email=self.user.email,
            employee_id="IN-COURSE-001",
            specialization="Technology",
        )
        self.client.force_login(self.user)
        self.add_url = reverse("courses:add_course")
        self.course = Course.objects.create(
            title="Course to Manage",
            category="Technology",
            price=Decimal("25.00"),
            level=Course.Level.BEGINNER,
            description="A course for update and delete tests.",
            instructor=self.instructor,
        )

    def test_instructor_can_create_course_and_view_it_on_dashboard(self):
        response = self.client.post(
            self.add_url,
            {
                "title": "Python Fundamentals",
                "category": "Programming",
                "price": "49.99",
                "level": Course.Level.BEGINNER,
                "description": "Learn Python from the ground up.",
                "is_published": "on",
            },
        )

        self.assertRedirects(response, reverse("courses:instructor_dashboard"))
        course = Course.objects.get(title="Python Fundamentals")
        self.assertEqual(course.instructor, self.instructor)
        self.assertEqual(course.price, Decimal("49.99"))
        self.assertEqual(course.level, Course.Level.BEGINNER)
        self.assertTrue(course.is_published)

        dashboard = self.client.get(reverse("courses:instructor_dashboard"))
        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, course.title)
        self.assertContains(dashboard, "Add New Course")

    def test_dashboard_displays_all_and_only_the_instructors_courses(self):
        another_course = Course.objects.create(
            title="Another Instructor Course",
            category="Technology",
            price=Decimal("10.00"),
            description="A second course belonging to this instructor.",
            instructor=self.instructor,
        )
        other_user = get_user_model().objects.create_user(
            username="dashboard-other-instructor@example.com",
            password="StrongPassword-2026!",
        )
        other_instructor = Instructor.objects.create(
            user=other_user,
            name="Other Instructor",
            email=other_user.email,
            employee_id="IN-DASHBOARD-002",
            specialization="Science",
        )
        other_course = Course.objects.create(
            title="Not This Instructors Course",
            category="Science",
            price=Decimal("20.00"),
            description="A course belonging to another instructor.",
            is_published=True,
            instructor=other_instructor,
        )

        response = self.client.get(reverse("courses:instructor_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {course.pk for course in response.context["courses"]},
            {self.course.pk, another_course.pk},
        )
        self.assertContains(response, self.course.title)
        self.assertContains(response, another_course.title)
        self.assertNotContains(response, other_course.title)

    def test_instructor_can_add_notes_file_and_video_url_to_their_course(self):
        notes_file = SimpleUploadedFile(
            "python-notes.txt",
            b"Python notes",
            content_type="text/plain",
        )
        content_url = reverse(
            "courses:add_course_content",
            kwargs={"pk": self.course.pk},
        )

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    content_url,
                    {
                        "title": "Python Introduction",
                        "content": "",
                        "notes_file": notes_file,
                        "video_url": "https://example.com/python",
                        "position": 1,
                    },
                )

        self.assertRedirects(response, reverse("courses:instructor_dashboard"))
        content = CourseContent.objects.get(title="Python Introduction")
        self.assertEqual(content.course, self.course)
        self.assertEqual(content.video_url, "https://example.com/python")
        self.assertEqual(content.position, 1)
        self.assertTrue(content.notes_file.name.endswith("python-notes.txt"))

    def test_instructor_cannot_add_content_to_another_instructors_course(self):
        other_user = get_user_model().objects.create_user(
            username="content-other-instructor@example.com",
            password="StrongPassword-2026!",
        )
        other_instructor = Instructor.objects.create(
            user=other_user,
            name="Other Instructor",
            email=other_user.email,
            employee_id="IN-CONTENT-002",
            specialization="Science",
        )
        other_course = Course.objects.create(
            title="Protected Content Course",
            category="Science",
            price=Decimal("10.00"),
            description="A course owned by another instructor.",
            instructor=other_instructor,
        )

        response = self.client.get(
            reverse("courses:add_course_content", kwargs={"pk": other_course.pk})
        )

        self.assertEqual(response.status_code, 404)

    def test_instructor_cannot_create_course_with_negative_price(self):
        response = self.client.post(
            self.add_url,
            {
                "title": "Invalid Course",
                "category": "Programming",
                "price": "-1.00",
                "level": Course.Level.BEGINNER,
                "description": "This course has an invalid price.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Course price cannot be negative.")
        self.assertContains(response, "Could not create the course")
        self.assertFalse(Course.objects.filter(title="Invalid Course").exists())

    def test_user_without_instructor_profile_cannot_add_course(self):
        student_user = get_user_model().objects.create_user(
            username="student@example.com",
            password="StrongPassword-2026!",
        )
        self.client.force_login(student_user)

        response = self.client.get(self.add_url)

        self.assertEqual(response.status_code, 403)

    def test_instructor_can_update_their_course(self):
        response = self.client.post(
            reverse("courses:edit_course", kwargs={"pk": self.course.pk}),
            {
                "title": "Updated Course",
                "category": "Programming",
                "price": "39.99",
                "level": Course.Level.ADVANCED,
                "description": "Updated course description.",
                "is_published": "on",
            },
        )

        self.assertRedirects(response, reverse("courses:instructor_dashboard"))
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, "Updated Course")
        self.assertEqual(self.course.category, "Programming")
        self.assertEqual(self.course.price, Decimal("39.99"))
        self.assertEqual(self.course.level, Course.Level.ADVANCED)
        self.assertEqual(self.course.description, "Updated course description.")
        self.assertTrue(self.course.is_published)

    def test_instructor_cannot_update_another_instructors_course(self):
        other_user = get_user_model().objects.create_user(
            username="other-instructor@example.com",
            password="StrongPassword-2026!",
        )
        other_instructor = Instructor.objects.create(
            user=other_user,
            name="Other Instructor",
            email=other_user.email,
            employee_id="IN-COURSE-002",
            specialization="Science",
        )
        other_course = Course.objects.create(
            title="Other Instructor Course",
            category="Science",
            price=Decimal("15.00"),
            description="This course belongs to another instructor.",
            instructor=other_instructor,
        )

        response = self.client.post(
            reverse("courses:edit_course", kwargs={"pk": other_course.pk}),
            {"title": "Unauthorized Update"},
        )

        self.assertEqual(response.status_code, 404)
        other_course.refresh_from_db()
        self.assertEqual(other_course.title, "Other Instructor Course")

    def test_instructor_must_confirm_before_deleting_their_course(self):
        response = self.client.get(
            reverse("courses:delete_course", kwargs={"pk": self.course.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "courses/course_confirm_delete.html")
        self.assertContains(response, self.course.title)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())

    def test_instructor_can_delete_their_course_with_post(self):
        response = self.client.post(
            reverse("courses:delete_course", kwargs={"pk": self.course.pk})
        )

        self.assertRedirects(response, reverse("courses:instructor_dashboard"))
        self.assertFalse(Course.objects.filter(pk=self.course.pk).exists())

    def test_instructor_cannot_delete_another_instructors_course(self):
        other_user = get_user_model().objects.create_user(
            username="other-delete-instructor@example.com",
            password="StrongPassword-2026!",
        )
        other_instructor = Instructor.objects.create(
            user=other_user,
            name="Other Instructor",
            email=other_user.email,
            employee_id="IN-COURSE-003",
            specialization="Science",
        )
        other_course = Course.objects.create(
            title="Protected Course",
            category="Science",
            price=Decimal("15.00"),
            description="This course must not be deleted.",
            instructor=other_instructor,
        )

        response = self.client.post(
            reverse("courses:delete_course", kwargs={"pk": other_course.pk})
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Course.objects.filter(pk=other_course.pk).exists())


class CourseListViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="student@example.com",
            email="student@example.com",
            password="StrongPassword-2026!",
        )
        Student.objects.create(
            user=self.user,
            name="Student Example",
            email=self.user.email,
            student_id="ST-001",
        )
        self.url = reverse("courses:course_list")

    def test_student_sees_published_courses_only(self):
        Course.objects.create(
            title="Published course",
            category="Science",
            price=Decimal("10.00"),
            description="Available to students.",
            is_published=True,
        )
        Course.objects.create(
            title="Draft course",
            category="Science",
            price=Decimal("20.00"),
            description="Not yet available.",
        )
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "courses/course_list.html")
        self.assertContains(response, "Published course")
        self.assertNotContains(response, "Draft course")

    def test_search_matches_title_or_category_without_showing_drafts(self):
        Course.objects.create(
            title="Math Foundations",
            category="Science",
            price=Decimal("10.00"),
            description="A course matching the title.",
            is_published=True,
        )
        Course.objects.create(
            title="Creative Arts",
            category="Mathematics",
            price=Decimal("20.00"),
            description="A course matching the category.",
            is_published=True,
        )
        Course.objects.create(
            title="Math Draft",
            category="Mathematics",
            price=Decimal("30.00"),
            description="An unpublished course.",
        )
        Course.objects.create(
            title="Chemistry",
            category="Science",
            price=Decimal("40.00"),
            description="Does not match the search.",
            is_published=True,
        )
        self.client.force_login(self.user)

        response = self.client.get(self.url, {"q": "MATH"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Math Foundations")
        self.assertContains(response, "Creative Arts")
        self.assertNotContains(response, "Math Draft")
        self.assertNotContains(response, "Chemistry")
        self.assertContains(response, 'value="MATH"')

    def test_search_with_no_matches_shows_clear_search_action(self):
        self.client.force_login(self.user)

        response = self.client.get(self.url, {"q": "No such course"})

        self.assertContains(response, "No courses match")
        self.assertContains(response, "Clear search")
        self.assertNotContains(response, "There are no published courses yet.")

    def test_category_and_level_filters_combine_with_search(self):
        matching_course = Course.objects.create(
            title="Python for Analytics",
            category="Technology",
            level=Course.Level.ADVANCED,
            price=Decimal("10.00"),
            description="Learn analytics with Python.",
            is_published=True,
        )
        Course.objects.create(
            title="Python for Beginners",
            category="Technology",
            level=Course.Level.BEGINNER,
            price=Decimal("15.00"),
            description="Start learning Python.",
            is_published=True,
        )
        Course.objects.create(
            title="Python for Analytics",
            category="Science",
            level=Course.Level.ADVANCED,
            price=Decimal("20.00"),
            description="A different category.",
            is_published=True,
        )
        self.client.force_login(self.user)

        response = self.client.get(
            self.url,
            {"q": "python", "category": "Technology", "level": "advanced"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["courses"]), [matching_course])
        self.assertContains(response, 'value="Technology" selected')
        self.assertContains(response, 'value="advanced" selected')
        self.assertContains(response, "All categories")
        self.assertContains(response, "All levels")

    def test_pagination_keeps_search_and_filter_parameters(self):
        for index in range(10):
            Course.objects.create(
                title=f"Python Course {index:02}",
                category="Technology",
                level=Course.Level.BEGINNER,
                price=Decimal("10.00"),
                description="A published Python course.",
                is_published=True,
            )
        self.client.force_login(self.user)

        response = self.client.get(
            self.url,
            {
                "q": "python",
                "category": "Technology",
                "level": "beginner",
                "page": "2",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].number, 2)
        self.assertEqual(response.context["page_obj"].paginator.count, 10)
        self.assertContains(
            response,
            "q=python&amp;category=Technology&amp;level=beginner&amp;page=1",
        )
        self.assertContains(response, "Python Course 09")
        self.assertNotContains(response, "Python Course 00")

    def test_course_list_requires_student_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={self.url}",
        )

    def test_non_student_cannot_view_course_list(self):
        non_student = get_user_model().objects.create_user(
            username="instructor@example.com",
            password="StrongPassword-2026!",
        )
        self.client.force_login(non_student)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)


class CourseDetailViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="student@example.com",
            email="student@example.com",
            password="StrongPassword-2026!",
        )
        Student.objects.create(
            user=self.user,
            name="Student Example",
            email=self.user.email,
            student_id="ST-002",
        )
        instructor = Instructor.objects.create(
            name="Instructor Example",
            email="instructor@example.com",
            employee_id="IN-002",
            specialization="Data science",
        )
        self.course = Course.objects.create(
            title="Python Analytics",
            category="Technology",
            level=Course.Level.INTERMEDIATE,
            price=Decimal("89.00"),
            description="Learn to analyze data with Python.\nBuild useful projects.",
            instructor=instructor,
            is_published=True,
        )
        self.url = reverse("courses:course_detail", kwargs={"pk": self.course.pk})

    def test_student_sees_published_course_details(self):
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "courses/course_detail.html")
        self.assertContains(response, "Python Analytics")
        self.assertContains(response, "Technology")
        self.assertContains(response, "Intermediate")
        self.assertContains(response, "Instructor Example")
        self.assertContains(response, "Data science")
        self.assertContains(response, "89.00")
        self.assertContains(response, "Build useful projects.")

    def test_unpublished_course_is_not_available_in_detail_view(self):
        draft = Course.objects.create(
            title="Unpublished course",
            category="Technology",
            price=Decimal("10.00"),
            description="This course is not published.",
        )
        self.client.force_login(self.user)

        response = self.client.get(
            reverse("courses:course_detail", kwargs={"pk": draft.pk})
        )

        self.assertEqual(response.status_code, 404)

    def test_detail_view_requires_a_student_login(self):
        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={self.url}",
        )

        non_student = get_user_model().objects.create_user(
            username="instructor@example.com",
            password="StrongPassword-2026!",
        )
        self.client.force_login(non_student)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)


class RazorpayCheckoutTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="rzp-student@example.com",
            email="rzp-student@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.user,
            name="RZP Student",
            email=self.user.email,
            student_id="RZP-ST-001",
        )
        self.course = Course.objects.create(
            title="Razorpay Masterclass",
            category="Fintech",
            price=Decimal("49.99"),
            description="Learn payment gateway integrations.",
            is_published=True,
        )
        self.client.force_login(self.user)

    def test_checkout_with_empty_cart_redirects_to_courses(self):
        response = self.client.get(reverse("courses:checkout"))
        self.assertRedirects(response, reverse("courses:course_list"))

    @patch("courses.views.get_razorpay_client")
    def test_checkout_creates_order_and_renders_page(self, mock_client_getter):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {"id": "order_test_rzp123"}
        mock_client_getter.return_value = mock_client

        Cart.objects.create(student=self.student, course=self.course)

        response = self.client.get(reverse("courses:checkout"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "courses/checkout.html")
        self.assertContains(response, "Pay with Razorpay")
        self.assertContains(response, "order_test_rzp123")

        order = Order.objects.get(student=self.student)
        self.assertEqual(order.razorpay_order_id, "order_test_rzp123")
        self.assertEqual(order.total_amount, Decimal("49.99"))
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertIn(self.course, order.courses.all())

    @patch("courses.views.get_razorpay_client")
    def test_payment_callback_success_updates_order_and_clears_cart(self, mock_client_getter):
        mock_client = MagicMock()
        mock_client.utility.verify_payment_signature.return_value = True
        mock_client_getter.return_value = mock_client

        Cart.objects.create(student=self.student, course=self.course)
        order = Order.objects.create(
            student=self.student,
            total_amount=Decimal("49.99"),
            currency="INR",
            razorpay_order_id="order_test_success_999",
            status=Order.Status.PENDING,
        )
        order.courses.add(self.course)

        response = self.client.post(
            reverse("courses:payment_callback"),
            {
                "razorpay_order_id": "order_test_success_999",
                "razorpay_payment_id": "pay_test_payment_123",
                "razorpay_signature": "valid_signature_abc",
            },
        )

        self.assertRedirects(
            response,
            reverse("courses:order_success", kwargs={"pk": order.pk}),
        )

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SUCCESS)
        self.assertEqual(order.razorpay_payment_id, "pay_test_payment_123")
        self.assertEqual(order.razorpay_signature, "valid_signature_abc")

        # Cart should be cleared of the purchased course
        self.assertFalse(Cart.objects.filter(student=self.student).exists())

    @patch("courses.views.get_razorpay_client")
    def test_payment_callback_invalid_signature_marks_order_failed(self, mock_client_getter):
        mock_client = MagicMock()
        mock_client.utility.verify_payment_signature.side_effect = (
            razorpay.errors.SignatureVerificationError("Signature mismatch")
        )
        mock_client_getter.return_value = mock_client

        Cart.objects.create(student=self.student, course=self.course)
        order = Order.objects.create(
            student=self.student,
            total_amount=Decimal("49.99"),
            currency="INR",
            razorpay_order_id="order_test_fail_000",
            status=Order.Status.PENDING,
        )
        order.courses.add(self.course)

        response = self.client.post(
            reverse("courses:payment_callback"),
            {
                "razorpay_order_id": "order_test_fail_000",
                "razorpay_payment_id": "pay_test_bad_123",
                "razorpay_signature": "invalid_signature",
            },
        )

        self.assertRedirects(response, reverse("courses:cart"))

        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.FAILED)
        # Cart item should still remain
        self.assertTrue(Cart.objects.filter(student=self.student).exists())

    def test_order_success_view_accessible_by_student(self):
        order = Order.objects.create(
            student=self.student,
            total_amount=Decimal("49.99"),
            currency="INR",
            razorpay_order_id="order_success_view_test",
            razorpay_payment_id="pay_test_view_123",
            status=Order.Status.SUCCESS,
        )
        order.courses.add(self.course)

        response = self.client.get(
            reverse("courses:order_success", kwargs={"pk": order.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "courses/order_success.html")
        self.assertContains(response, "Payment Successful!")
        self.assertContains(response, self.course.title)


class CourseClassroomAndContentManagementTests(TestCase):
    def setUp(self):
        self.student_user = get_user_model().objects.create_user(
            username="classroom-student@example.com",
            email="classroom-student@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            name="Classroom Student",
            email=self.student_user.email,
            student_id="CLASS-ST-001",
        )
        self.instructor_user = get_user_model().objects.create_user(
            username="classroom-instructor@example.com",
            email="classroom-instructor@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Classroom Instructor",
            email=self.instructor_user.email,
            employee_id="CLASS-IN-001",
            specialization="Web Development",
        )
        self.course = Course.objects.create(
            title="Full-Stack Web Development",
            category="Programming",
            price=Decimal("0.00"),
            instructor=self.instructor,
            is_published=True,
        )
        self.content1 = CourseContent.objects.create(
            course=self.course,
            title="HTML Basics",
            content="Introduction to semantic HTML.",
            video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            position=1,
        )
        self.content2 = CourseContent.objects.create(
            course=self.course,
            title="CSS Layouts",
            content="Flexbox and CSS Grid.",
            video_url="https://youtu.be/dQw4w9WgXcQ",
            position=2,
        )

    def test_youtube_embed_url_and_filename_property(self):
        self.assertEqual(
            self.content1.youtube_embed_url,
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
        )
        self.assertEqual(
            self.content2.youtube_embed_url,
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
        )

    def test_student_can_enroll_in_free_course(self):
        self.client.force_login(self.student_user)
        response = self.client.get(
            reverse("courses:enroll_free", kwargs={"pk": self.course.pk})
        )
        self.assertRedirects(
            response,
            reverse("courses:course_learn", kwargs={"pk": self.course.pk}),
        )
        from accounts.models import Enrollment
        self.assertTrue(
            Enrollment.objects.filter(student=self.student, course=self.course).exists()
        )

    def test_enrolled_student_can_access_classroom(self):
        from accounts.models import Enrollment
        Enrollment.objects.create(student=self.student, course=self.course)

        self.client.force_login(self.student_user)
        response = self.client.get(
            reverse("courses:course_learn", kwargs={"pk": self.course.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "courses/course_learn.html")
        self.assertContains(response, "HTML Basics")
        self.assertContains(response, "https://www.youtube.com/embed/dQw4w9WgXcQ")

    def test_unenrolled_student_redirected_with_message(self):
        self.client.force_login(self.student_user)
        response = self.client.get(
            reverse("courses:course_learn", kwargs={"pk": self.course.pk})
        )
        self.assertRedirects(
            response,
            reverse("courses:course_detail", kwargs={"pk": self.course.pk}),
        )

    def test_instructor_can_edit_and_delete_course_content(self):
        self.client.force_login(self.instructor_user)

        # Edit lesson
        edit_url = reverse(
            "courses:edit_course_content",
            kwargs={"course_pk": self.course.pk, "content_pk": self.content1.pk},
        )
        edit_response = self.client.post(
            edit_url,
            {
                "title": "HTML5 Advanced Basics",
                "content": "Updated HTML content.",
                "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "position": 1,
            },
        )
        self.assertRedirects(edit_response, reverse("courses:instructor_dashboard"))
        self.content1.refresh_from_db()
        self.assertEqual(self.content1.title, "HTML5 Advanced Basics")

        # Delete lesson
        delete_url = reverse(
            "courses:delete_course_content",
            kwargs={"course_pk": self.course.pk, "content_pk": self.content2.pk},
        )
        delete_response = self.client.post(delete_url)
        self.assertRedirects(delete_response, reverse("courses:instructor_dashboard"))
        self.assertFalse(CourseContent.objects.filter(pk=self.content2.pk).exists())

    def test_instructor_can_view_manage_course_contents_page(self):
        self.client.force_login(self.instructor_user)
        url = reverse("courses:manage_course_contents", kwargs={"pk": self.course.pk})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "courses/manage_course_contents.html")
        self.assertContains(response, self.course.title)
        self.assertContains(response, self.content1.title)
        self.assertContains(response, self.content2.title)
        self.assertEqual(list(response.context["contents"]), [self.content1, self.content2])

    def test_instructor_cannot_manage_another_instructors_course_contents(self):
        other_user = get_user_model().objects.create_user(
            username="other-instructor-contents@example.com",
            password="StrongPassword-2026!",
        )
        Instructor.objects.create(
            user=other_user,
            name="Other Instructor",
            email=other_user.email,
            employee_id="OTHER-IN-99",
            specialization="Design",
        )
        self.client.force_login(other_user)
        url = reverse("courses:manage_course_contents", kwargs={"pk": self.course.pk})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

    def test_student_cannot_access_manage_course_contents(self):
        self.client.force_login(self.student_user)
        url = reverse("courses:manage_course_contents", kwargs={"pk": self.course.pk})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 403)


class CourseContentUploadValidationTests(TestCase):
    def setUp(self):
        self.temp_media = TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)
        self.instructor_user = get_user_model().objects.create_user(
            username="upload-instructor@example.com",
            email="upload-instructor@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Upload Instructor",
            email=self.instructor_user.email,
            employee_id="UP-IN-001",
            specialization="Computer Science",
        )
        self.course = Course.objects.create(
            title="Upload Test Course",
            category="CS",
            price=Decimal("0.00"),
            instructor=self.instructor,
            is_published=True,
        )

    def test_validator_accepts_valid_extensions(self):
        for ext in ["pdf", "doc", "docx", "txt", "PDF", "TXT"]:
            file = SimpleUploadedFile(f"lecture.{ext}", b"Hello notes content")
            validate_notes_file_extension(file)

    def test_validator_rejects_unallowed_extensions(self):
        for ext in ["exe", "py", "sh", "zip", "png", "mp4"]:
            file = SimpleUploadedFile(f"script.{ext}", b"echo hello")
            with self.assertRaises(ValidationError) as ctx:
                validate_notes_file_extension(file)
            self.assertIn("Unsupported file extension", str(ctx.exception))

    def test_validator_accepts_valid_file_size(self):
        file = SimpleUploadedFile("notes.pdf", b"x" * 1024)
        validate_notes_file_size(file)

    def test_validator_rejects_file_exceeding_10mb(self):
        oversized = SimpleUploadedFile("big.pdf", b"x" * (11 * 1024 * 1024))
        with self.assertRaises(ValidationError) as ctx:
            validate_notes_file_size(oversized)
        self.assertIn("10 MB or smaller", str(ctx.exception))

    def test_validator_rejects_empty_file(self):
        empty_file = SimpleUploadedFile("empty.pdf", b"")
        with self.assertRaises(ValidationError) as ctx:
            validate_notes_file_size(empty_file)
        self.assertIn("cannot be empty", str(ctx.exception))

    def test_form_validation_valid_file(self):
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            valid_file = SimpleUploadedFile("notes.pdf", b"%PDF-1.4 test notes", content_type="application/pdf")
            form = CourseContentForm(
                data={"title": "Lesson 1", "position": 1},
                files={"notes_file": valid_file},
            )
            self.assertTrue(form.is_valid(), form.errors)

    def test_form_validation_rejects_invalid_extension(self):
        bad_file = SimpleUploadedFile("malware.exe", b"binarycontent", content_type="application/x-msdownload")
        form = CourseContentForm(
            data={"title": "Lesson 1", "position": 1},
            files={"notes_file": bad_file},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("notes_file", form.errors)
        self.assertTrue(any("Unsupported file extension" in err for err in form.errors["notes_file"]))

    def test_form_validation_rejects_oversized_file(self):
        big_file = SimpleUploadedFile("huge.pdf", b"x" * (11 * 1024 * 1024), content_type="application/pdf")
        form = CourseContentForm(
            data={"title": "Lesson 1", "position": 1},
            files={"notes_file": big_file},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("notes_file", form.errors)
        self.assertTrue(any("10 MB or smaller" in err for err in form.errors["notes_file"]))

    def test_form_validation_rejects_empty_file(self):
        empty_file = SimpleUploadedFile("empty.txt", b"", content_type="text/plain")
        form = CourseContentForm(
            data={"title": "Lesson 1", "position": 1},
            files={"notes_file": empty_file},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("notes_file", form.errors)
        self.assertTrue(any("empty" in err.lower() for err in form.errors["notes_file"]))

    def test_view_upload_valid_notes_file(self):
        self.client.force_login(self.instructor_user)
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            pdf_file = SimpleUploadedFile("syllabus.pdf", b"%PDF sample syllabus data", content_type="application/pdf")
            response = self.client.post(
                reverse("courses:add_course_content", kwargs={"pk": self.course.pk}),
                {
                    "title": "Course Syllabus",
                    "position": 1,
                    "notes_file": pdf_file,
                },
            )
            self.assertRedirects(response, reverse("courses:instructor_dashboard"))
            content = CourseContent.objects.get(course=self.course, title="Course Syllabus")
            self.assertTrue(content.notes_file.name.endswith(".pdf"))
            self.assertEqual(content.filename, "syllabus.pdf")

    def test_view_upload_rejects_invalid_file_extension(self):
        self.client.force_login(self.instructor_user)
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            bad_file = SimpleUploadedFile("script.py", b"print('hack')", content_type="text/x-python")
            response = self.client.post(
                reverse("courses:add_course_content", kwargs={"pk": self.course.pk}),
                {
                    "title": "Bad Lesson",
                    "position": 1,
                    "notes_file": bad_file,
                },
            )
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, "courses/course_content_form.html")
            self.assertContains(response, "Unsupported file extension")
            self.assertFalse(CourseContent.objects.filter(course=self.course, title="Bad Lesson").exists())

    def test_view_upload_rejects_oversized_file(self):
        self.client.force_login(self.instructor_user)
        with override_settings(MEDIA_ROOT=self.temp_media.name):
            big_file = SimpleUploadedFile("oversized.pdf", b"x" * (11 * 1024 * 1024), content_type="application/pdf")
            response = self.client.post(
                reverse("courses:add_course_content", kwargs={"pk": self.course.pk}),
                {
                    "title": "Heavy Lesson",
                    "position": 1,
                    "notes_file": big_file,
                },
            )
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, "courses/course_content_form.html")
            self.assertContains(response, "10 MB or smaller")
            self.assertFalse(CourseContent.objects.filter(course=self.course, title="Heavy Lesson").exists())


class CourseSphereFullPlatformTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.instructor_user = user_model.objects.create_user(
            username="full-inst@example.com",
            email="full-inst@example.com",
            password="StrongPassword-2026!",
        )
        self.instructor = Instructor.objects.create(
            user=self.instructor_user,
            name="Dr. Vikram Mehta",
            email=self.instructor_user.email,
            employee_id="IN-FULL-01",
            specialization="Software Engineering",
        )
        self.other_instructor_user = user_model.objects.create_user(
            username="other-inst@example.com",
            email="other-inst@example.com",
            password="StrongPassword-2026!",
        )
        self.other_instructor = Instructor.objects.create(
            user=self.other_instructor_user,
            name="Other Instructor",
            email=self.other_instructor_user.email,
            employee_id="IN-FULL-02",
            specialization="Design",
        )
        self.student_user = user_model.objects.create_user(
            username="full-student@example.com",
            email="full-student@example.com",
            password="StrongPassword-2026!",
        )
        self.student = Student.objects.create(
            user=self.student_user,
            name="Ananya Roy",
            email=self.student_user.email,
            student_id="ST-FULL-01",
        )
        self.unenrolled_user = user_model.objects.create_user(
            username="outsider-student@example.com",
            email="outsider-student@example.com",
            password="StrongPassword-2026!",
        )
        self.unenrolled_student = Student.objects.create(
            user=self.unenrolled_user,
            name="Outsider Student",
            email=self.unenrolled_user.email,
            student_id="ST-FULL-02",
        )
        self.course = Course.objects.create(
            title="Full Stack Django Mastery",
            category="Web Development",
            price=Decimal("1000.00"),
            level=Course.Level.INTERMEDIATE,
            description="Complete Django course with modules, quizzes, and certificates.",
            instructor=self.instructor,
            is_published=True,
        )

    def test_instructor_can_manage_modules_and_assign_lessons(self):
        self.client.force_login(self.instructor_user)

        add_module_url = reverse("courses:add_course_module", kwargs={"pk": self.course.pk})
        response = self.client.post(
            add_module_url,
            {
                "title": "Module 1: Models & ORM",
                "description": "Learn Django ORM thoroughly.",
                "position": 1,
            },
        )
        self.assertRedirects(
            response,
            reverse("courses:manage_course_contents", kwargs={"pk": self.course.pk}),
        )
        from .models import CourseModule

        module = CourseModule.objects.get(course=self.course, title="Module 1: Models & ORM")

        # Edit module
        self.client.post(
            reverse(
                "courses:edit_course_module",
                kwargs={"course_pk": self.course.pk, "module_pk": module.pk},
            ),
            {
                "title": "Module 1: Django ORM Deep Dive",
                "description": "Updated description.",
                "position": 1,
            },
        )
        module.refresh_from_db()
        self.assertEqual(module.title, "Module 1: Django ORM Deep Dive")

        # Add lesson inside module
        self.client.post(
            reverse("courses:add_course_content", kwargs={"pk": self.course.pk}),
            {
                "module": str(module.pk),
                "title": "QuerySets Explained",
                "content": "Detailed article on QuerySets.",
                "position": 1,
            },
        )
        lesson = CourseContent.objects.get(course=self.course, title="QuerySets Explained")
        self.assertEqual(lesson.module, module)

        # Other instructor cannot create module on this course
        self.client.force_login(self.other_instructor_user)
        self.assertEqual(self.client.post(add_module_url, {"title": "Hack", "position": 1}).status_code, 404)

    @patch("courses.views.get_razorpay_client")
    def test_promo_code_cart_discount_and_checkout(self, mock_client_getter):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {"id": "order_mock_promo_test"}
        mock_client.utility.verify_payment_signature.return_value = True
        mock_client_getter.return_value = mock_client
        from datetime import timedelta
        from django.utils import timezone
        from .models import Order, PromoCode

        now = timezone.now()
        promo = PromoCode.objects.create(
            code="SAVE25",
            discount_percent=25,
            max_uses=5,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=5),
            is_active=True,
        )
        expired_promo = PromoCode.objects.create(
            code="OLD50",
            discount_percent=50,
            max_uses=5,
            valid_from=now - timedelta(days=10),
            valid_until=now - timedelta(days=1),
            is_active=True,
        )

        self.client.force_login(self.student_user)
        Cart.objects.create(student=self.student, course=self.course)

        # Expired promo rejected
        self.client.post(reverse("courses:apply_promo_code"), {"code": expired_promo.code})
        self.assertNotIn("applied_promo_code", self.client.session)

        # Valid promo applied
        cart_resp = self.client.post(
            reverse("courses:apply_promo_code"),
            {"code": "save25"},
            follow=True,
        )
        self.assertEqual(self.client.session["applied_promo_code"], "SAVE25")
        self.assertContains(cart_resp, "750.00")

        # Checkout creates discounted order
        checkout_resp = self.client.get(reverse("courses:checkout"))
        self.assertEqual(checkout_resp.status_code, 200)
        order = Order.objects.get(student=self.student)
        self.assertEqual(order.promo_code, promo)
        self.assertEqual(order.discount_amount, Decimal("250.00"))
        self.assertEqual(order.total_amount, Decimal("750.00"))

        # Successful callback enrolls student and increments promo usage
        order.razorpay_order_id = "order_mock_promo_test"
        order.save(update_fields=["razorpay_order_id"])
        callback_resp = self.client.post(
            reverse("courses:payment_callback"),
            {
                "razorpay_order_id": order.razorpay_order_id,
                "razorpay_payment_id": "pay_mock_promo_test",
                "razorpay_signature": "sig_mock_promo_test",
            },
        )
        self.assertRedirects(
            callback_resp,
            reverse("courses:order_success", kwargs={"pk": order.pk}),
        )
        promo.refresh_from_db()
        self.assertEqual(promo.times_used, 1)
        self.assertTrue(
            Enrollment.objects.filter(student=self.student, course=self.course).exists()
        )
        self.assertNotIn("applied_promo_code", self.client.session)

    def test_hundred_percent_promo_enrolls_immediately_without_razorpay(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Order, PromoCode

        now = timezone.now()
        PromoCode.objects.create(
            code="FREE100",
            discount_percent=100,
            max_uses=2,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=2),
            is_active=True,
        )
        self.client.force_login(self.student_user)
        Cart.objects.create(student=self.student, course=self.course)
        self.client.post(reverse("courses:apply_promo_code"), {"code": "FREE100"})

        response = self.client.get(reverse("courses:checkout"))
        order = Order.objects.get(student=self.student)
        self.assertRedirects(
            response,
            reverse("courses:order_success", kwargs={"pk": order.pk}),
        )
        self.assertEqual(order.status, Order.Status.SUCCESS)
        self.assertEqual(order.total_amount, Decimal("0.00"))
        self.assertTrue(
            Enrollment.objects.filter(student=self.student, course=self.course).exists()
        )

    def test_progress_tracking_unlocks_dynamic_pdf_certificate(self):
        from .models import CourseCertificate

        Enrollment.objects.create(student=self.student, course=self.course)
        lesson1 = CourseContent.objects.create(
            course=self.course, title="Lesson 1", content="Text 1", position=1
        )
        lesson2 = CourseContent.objects.create(
            course=self.course, title="Lesson 2", content="Text 2", position=2
        )

        self.client.force_login(self.student_user)

        # Cannot download certificate before 100% completion
        early_cert = self.client.get(
            reverse("courses:download_certificate", kwargs={"pk": self.course.pk})
        )
        self.assertRedirects(
            early_cert,
            reverse("courses:course_learn", kwargs={"pk": self.course.pk}),
        )

        # Complete lesson 1 -> 50%
        self.client.post(
            reverse(
                "courses:toggle_lesson_progress",
                kwargs={"pk": self.course.pk, "content_id": lesson1.pk},
            )
        )
        learn_resp = self.client.get(
            reverse("courses:course_learn", kwargs={"pk": self.course.pk})
        )
        self.assertEqual(learn_resp.context["progress_percent"], 50)
        self.assertIsNone(learn_resp.context["certificate"])

        # Complete lesson 2 -> 100% and unlock certificate
        self.client.post(
            reverse(
                "courses:toggle_lesson_progress",
                kwargs={"pk": self.course.pk, "content_id": lesson2.pk},
            )
        )
        cert = CourseCertificate.objects.get(student=self.student, course=self.course)
        self.assertIsNotNone(cert)

        # Dashboard shows 100% progress and certificate link
        dash_resp = self.client.get(reverse("accounts:dashboard"))
        self.assertContains(dash_resp, "2/2 (100%)")
        self.assertContains(
            dash_resp,
            reverse("courses:download_certificate", kwargs={"pk": self.course.pk}),
        )

        # Download PDF certificate
        pdf_resp = self.client.get(
            reverse("courses:download_certificate", kwargs={"pk": self.course.pk})
        )
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-1.4"))
        self.assertIn(b"Ananya Roy", pdf_resp.content)
        self.assertIn(b"Full Stack Django Mastery", pdf_resp.content)

    def test_module_quiz_creation_instant_grading_and_score_history(self):
        from .models import Choice, CourseModule, Question, Quiz, QuizAttempt

        module = CourseModule.objects.create(
            course=self.course, title="Module 1: Views", position=1
        )
        self.client.force_login(self.instructor_user)
        manage_url = reverse(
            "courses:manage_module_quiz",
            kwargs={"course_pk": self.course.pk, "module_pk": module.pk},
        )
        self.client.post(
            manage_url,
            {"save_quiz": "1", "title": "Views Assessment", "pass_score": 60},
        )
        quiz = Quiz.objects.get(module=module)

        self.client.post(
            manage_url,
            {
                "add_question": "1",
                "text": "Which HTTP method is used for idempotent reads?",
                "position": 1,
                "choice_1": "GET",
                "choice_2": "POST",
                "choice_3": "DELETE",
                "choice_4": "",
                "correct_choice": "1",
            },
        )
        self.client.post(
            manage_url,
            {
                "add_question": "1",
                "text": "Which decorator restricts a view to POST?",
                "position": 2,
                "choice_1": "@require_GET",
                "choice_2": "@require_POST",
                "choice_3": "",
                "choice_4": "",
                "correct_choice": "2",
            },
        )
        questions = list(Question.objects.filter(quiz=quiz).order_by("position"))
        self.assertEqual(len(questions), 2)

        # Enrolled student takes quiz: 1/2 -> 50% (fail), then 2/2 -> 100% (pass)
        Enrollment.objects.create(student=self.student, course=self.course)
        self.client.force_login(self.student_user)
        take_url = reverse(
            "courses:take_quiz",
            kwargs={"pk": self.course.pk, "quiz_pk": quiz.pk},
        )

        q1_wrong = Choice.objects.get(question=questions[0], text="POST")
        q2_right = Choice.objects.get(question=questions[1], is_correct=True)
        fail_resp = self.client.post(
            take_url,
            {f"question_{questions[0].pk}": q1_wrong.pk, f"question_{questions[1].pk}": q2_right.pk},
        )
        self.assertEqual(fail_resp.status_code, 200)
        self.assertContains(fail_resp, "50%")
        self.assertContains(fail_resp, "Not Passed Yet")

        q1_right = Choice.objects.get(question=questions[0], is_correct=True)
        pass_resp = self.client.post(
            take_url,
            {f"question_{questions[0].pk}": q1_right.pk, f"question_{questions[1].pk}": q2_right.pk},
        )
        self.assertEqual(pass_resp.status_code, 200)
        self.assertContains(pass_resp, "100%")
        self.assertContains(pass_resp, "Passed!")
        self.assertContains(pass_resp, "Your Score History")
        self.assertEqual(QuizAttempt.objects.filter(quiz=quiz, student=self.student).count(), 2)

    def test_course_reviews_and_lesson_qa_threads(self):
        from .models import CourseReview, LessonComment

        lesson = CourseContent.objects.create(
            course=self.course, title="Async Views", content="Lesson notes", position=1
        )

        # Unenrolled student cannot review or comment
        self.client.force_login(self.unenrolled_user)
        self.assertEqual(
            self.client.post(
                reverse("courses:submit_course_review", kwargs={"pk": self.course.pk}),
                {"rating": 5, "comment": "Fake review"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse(
                    "courses:post_lesson_comment",
                    kwargs={"pk": self.course.pk, "content_id": lesson.pk},
                ),
                {"body": "Unenrolled question"},
            ).status_code,
            403,
        )

        # Enrolled student submits 5-star review and updates it
        Enrollment.objects.create(student=self.student, course=self.course)
        self.client.force_login(self.student_user)
        self.client.post(
            reverse("courses:submit_course_review", kwargs={"pk": self.course.pk}),
            {"rating": 5, "comment": "Super clear explanations!"},
        )
        review = CourseReview.objects.get(course=self.course, student=self.student)
        self.assertEqual(review.rating, 5)

        detail_resp = self.client.get(
            reverse("courses:course_detail", kwargs={"pk": self.course.pk})
        )
        self.assertContains(detail_resp, "5.0 / 5.0")
        self.assertContains(detail_resp, "Super clear explanations!")

        # Student posts a Q&A question on lesson
        comment_url = reverse(
            "courses:post_lesson_comment",
            kwargs={"pk": self.course.pk, "content_id": lesson.pk},
        )
        self.client.post(comment_url, {"body": "Does Django 6 support async ORM queries?"})
        parent_comment = LessonComment.objects.get(lesson=lesson, author=self.student_user)

        # Instructor replies in thread
        self.client.force_login(self.instructor_user)
        self.client.post(
            comment_url,
            {
                "parent_id": str(parent_comment.pk),
                "body": "Yes, using aget(), afilter(), and async iteration!",
            },
        )
        learn_resp = self.client.get(
            reverse(
                "courses:course_learn_lesson",
                kwargs={"pk": self.course.pk, "content_id": lesson.pk},
            )
        )
        self.assertContains(learn_resp, "Does Django 6 support async ORM queries?")
        self.assertContains(learn_resp, "Yes, using aget(), afilter(), and async iteration!")
        self.assertContains(learn_resp, "Instructor")


