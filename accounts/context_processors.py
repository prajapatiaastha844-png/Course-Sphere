from .models import Admin, Instructor, Student
from courses.models import Cart


def site_context(request):
    """Provides global site-wide context such as current user role and cart count."""
    if not hasattr(request, "user") or not request.user.is_authenticated:
        return {"current_user_role": None, "navbar_cart_count": 0}

    if request.user.is_staff:
        return {"current_user_role": "Admin", "navbar_cart_count": 0}

    student = Student.objects.filter(user=request.user).first()
    if student:
        return {
            "current_user_role": "Student",
            "navbar_cart_count": Cart.objects.filter(student=student).count(),
            "student_profile": student,
        }

    instructor = Instructor.objects.filter(user=request.user).first()
    if instructor:
        return {
            "current_user_role": "Instructor",
            "navbar_cart_count": 0,
            "instructor_profile": instructor,
        }

    return {"current_user_role": None, "navbar_cart_count": 0}
