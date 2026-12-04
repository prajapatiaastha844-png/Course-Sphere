from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import get_user_model

from .models import Student, Instructor


class EmailAuthenticationForm(AuthenticationForm):
    """Authentication form that uses email instead of username."""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"


class AdminRegistrationForm(forms.ModelForm):
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Password confirmation", widget=forms.PasswordInput)

    class Meta:
        model = get_user_model()
        fields = ("email", "first_name", "last_name")

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("Passwords don't match")
        return password2


class AdminUserForm(forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ("email", "is_active", "is_staff")


class AdminUserCreateForm(forms.ModelForm):
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Password confirmation", widget=forms.PasswordInput)

    class Meta:
        model = get_user_model()
        fields = ("email",)

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("Passwords don't match")
        return password2


class AdminStudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ("student_id",)


class AdminCourseForm(forms.Form):
    title = forms.CharField(max_length=200)
    description = forms.CharField(widget=forms.Textarea)
    price = forms.DecimalField()
    is_published = forms.BooleanField(required=False)


class AdminInstructorForm(forms.ModelForm):
    class Meta:
        model = Instructor
        fields = ("name", "employee_id", "specialization", "image")


class AdminOrderCreateForm(forms.Form):
    student = forms.ModelChoiceField(queryset=get_user_model().objects.all())
    courses = forms.ModelMultipleChoiceField(queryset=None)


class AdminOrderForm(forms.Form):
    status = forms.ChoiceField(choices=[("pending", "Pending"), ("success", "Success")])


class StudentRegistrationForm(forms.ModelForm):
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Password confirmation", widget=forms.PasswordInput)

    class Meta:
        model = get_user_model()
        fields = ("email", "first_name", "last_name")

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("Passwords don't match")
        return password2


class InstructorRegistrationForm(forms.ModelForm):
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Password confirmation", widget=forms.PasswordInput)

    class Meta:
        model = get_user_model()
        fields = ("email", "first_name", "last_name")

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("Passwords don't match")
        return password2


class StudentProfileForm(forms.ModelForm):
    """Self-service edit form for a student's own profile details."""

    class Meta:
        model = Student
        fields = ("name", "email", "image", "bio")
        labels = {
            "name": "Full Name",
            "email": "Email Address",
            "image": "Profile Picture",
            "bio": "Biography",
        }
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Enter your full name",
                    "required": True,
                }
            ),
            "email": forms.EmailInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "you@example.com",
                    "required": True,
                }
            ),
            "image": forms.ClearableFileInput(
                attrs={
                    "class": "form-control",
                    "accept": "image/*",
                }
            ),
            "bio": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Tell everyone a little about yourself...",
                }
            ),
        }


class InstructorProfileForm(forms.ModelForm):
    """Self-service edit form for an instructor's own profile details."""

    class Meta:
        model = Instructor
        fields = ("name", "email", "specialization", "image", "bio")
        labels = {
            "name": "Full Name",
            "email": "Email Address",
            "specialization": "Specialization",
            "image": "Profile Picture",
            "bio": "Biography",
        }
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Enter your full name",
                    "required": True,
                }
            ),
            "email": forms.EmailInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "you@example.com",
                    "required": True,
                }
            ),
            "specialization": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g., Python Development, Data Science",
                }
            ),
            "image": forms.ClearableFileInput(
                attrs={
                    "class": "form-control",
                    "accept": "image/*",
                }
            ),
            "bio": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Tell everyone a little about yourself...",
                }
            ),
        }


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField()


class OTPPasswordResetForm(forms.Form):
    email = forms.EmailField()
    otp = forms.RegexField(
        regex=r"^\d{6}$",
        label="One-time code",
        error_messages={"invalid": "Enter the 6-digit code from your email."},
    )