from django.urls import path

from . import views


app_name = "courses"

urlpatterns = [
    path("", views.course_list, name="course_list"),
    path("cart/", views.cart, name="cart"),
    path("cart/apply-promo/", views.apply_promo_code, name="apply_promo_code"),
    path("cart/remove-promo/", views.remove_promo_code, name="remove_promo_code"),
    path("checkout/", views.checkout, name="checkout"),
    path("payment/callback/", views.payment_callback, name="payment_callback"),
    path("order/<int:pk>/success/", views.order_success, name="order_success"),
    path("<int:pk>/add-to-cart/", views.add_to_cart, name="add_to_cart"),
    path("<int:pk>/remove-from-cart/", views.remove_course_from_cart, name="remove_course_from_cart"),
    path("cart/<int:pk>/remove/", views.remove_from_cart, name="remove_from_cart"),
    path("instructor/dashboard/", views.instructor_dashboard, name="instructor_dashboard"),
    path("add/", views.add_course, name="add_course"),
    path("<int:pk>/contents/", views.manage_course_contents, name="manage_course_contents"),
    path("<int:pk>/manage-contents/", views.manage_course_contents, name="manage_contents"),
    path("<int:pk>/contents/list/", views.manage_course_contents, name="course_contents"),
    path("<int:pk>/modules/add/", views.add_course_module, name="add_course_module"),
    path("<int:course_pk>/modules/<int:module_pk>/edit/", views.edit_course_module, name="edit_course_module"),
    path("<int:course_pk>/modules/<int:module_pk>/delete/", views.delete_course_module, name="delete_course_module"),
    path("<int:course_pk>/modules/<int:module_pk>/quiz/", views.manage_module_quiz, name="manage_module_quiz"),
    path("<int:course_pk>/modules/<int:module_pk>/quiz/questions/<int:question_pk>/delete/", views.delete_quiz_question, name="delete_quiz_question"),
    path("<int:pk>/content/add/", views.add_course_content, name="add_course_content"),
    path("<int:course_pk>/content/<int:content_pk>/edit/", views.edit_course_content, name="edit_course_content"),
    path("<int:course_pk>/content/<int:content_pk>/delete/", views.delete_course_content, name="delete_course_content"),
    path("<int:pk>/edit/", views.edit_course, name="edit_course"),
    path("<int:pk>/delete/", views.delete_course, name="delete_course"),
    path("<int:pk>/learn/", views.course_learn, name="course_learn"),
    path("<int:pk>/learn/<int:content_id>/", views.course_learn, name="course_learn_lesson"),
    path("<int:pk>/learn/<int:content_id>/toggle-progress/", views.toggle_lesson_progress, name="toggle_lesson_progress"),
    path("<int:pk>/learn/<int:content_id>/comment/", views.post_lesson_comment, name="post_lesson_comment"),
    path("<int:course_pk>/contact-instructor/", views.contact_instructor, name="contact_instructor"),
    path("<int:pk>/quiz/<int:quiz_pk>/", views.take_quiz, name="take_quiz"),
    path("<int:pk>/certificate/", views.download_certificate, name="download_certificate"),
    path("<int:pk>/review/", views.submit_course_review, name="submit_course_review"),
    path("<int:pk>/enroll-free/", views.enroll_free, name="enroll_free"),
    path("<int:pk>/", views.course_detail, name="course_detail"),
]
