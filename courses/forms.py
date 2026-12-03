from decimal import Decimal
from django import forms
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model

from .models import (
    Course,
    CourseContent,
    CourseModule,
    CourseReview,
    LessonComment,
    Order,
    Quiz,
)
from accounts.models import Enrollment, Student
from .models import ContactMessage
from .validators import (
    ALLOWED_NOTES_EXTENSIONS,
    validate_notes_file_extension,
    validate_notes_file_size,
)


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = [
            "title",
            "category",
            "price",
            "level",
            "description",
            "is_published",
        ]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. Complete Full-Stack Web Development",
                    "required": True,
                }
            ),
            "category": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. Web Development, Data Science, AI",
                    "required": True,
                }
            ),
            "price": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "0.00",
                    "min": "0",
                    "step": "0.01",
                    "required": True,
                }
            ),
            "level": forms.Select(
                attrs={
                    "class": "form-control",
                    "required": True,
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 5,
                    "placeholder": "Describe what students will learn in this course...",
                    "required": True,
                }
            ),
            "is_published": forms.CheckboxInput(
                attrs={
                    "class": "form-checkbox",
                }
            ),
        }
        labels = {
            "title": "Course Title",
            "category": "Category",
            "price": "Price (₹)",
            "level": "Skill Level",
            "description": "Course Description",
            "is_published": "Publish immediately (visible to students)",
        }
        help_texts = {
            "price": "Enter 0 for a free course.",
            "is_published": "Unchecked courses remain in draft mode and won't appear in public listings.",
        }

    def clean_price(self):
        price = self.cleaned_data.get("price")
        if price is not None and price < Decimal("0.00"):
            raise ValidationError("Course price cannot be negative.")
        return price


class CourseContentForm(forms.ModelForm):
    content = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 5,
                "placeholder": "Write key takeaways, code examples, lecture notes, or an overview of this lesson...",
            }
        ),
    )

    class Meta:
        model = CourseContent
        fields = ["module", "title", "content", "notes_file", "video_url", "position"]
        widgets = {
            "module": forms.Select(
                attrs={
                    "class": "form-control",
                }
            ),
            "title": forms.TextInput(
                attrs={
                    "class": "form-control form-control-lg",
                    "placeholder": "e.g. Introduction to Django REST Framework",
                }
            ),
            "notes_file": forms.FileInput(
                attrs={
                    "class": "form-control",
                    "accept": ".pdf,.doc,.docx,.txt",
                }
            ),
            "video_url": forms.URLInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "https://www.youtube.com/watch?v=... or direct MP4 link",
                }
            ),
            "position": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": "0",
                    "placeholder": "1",
                }
            ),
        }
        labels = {
            "module": "Module / Section (Optional)",
            "content": "Lecture Content / Notes",
            "notes_file": "Notes file (PDF, DOC, DOCX, or TXT)",
            "video_url": "Video URL",
            "position": "Lesson position",
        }
        help_texts = {
            "module": "Group this lesson under a course module.",
            "notes_file": "Allowed formats: PDF, DOC, DOCX, TXT. Maximum file size: 10 MB.",
            "video_url": "Direct video link or YouTube lecture URL.",
            "position": "Order in which this lesson appears in the syllabus (e.g. 1, 2, 3).",
        }

    def __init__(self, *args, course=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["module"].required = False
        self.fields["module"].empty_label = "No module (General)"
        target_course = course or getattr(self.instance, "course", None)
        if target_course is not None:
            self.fields["module"].queryset = CourseModule.objects.filter(
                course=target_course
            )
        else:
            self.fields["module"].queryset = CourseModule.objects.none()

    def clean(self):
        cleaned_data = super().clean()
        if not any(
            (
                cleaned_data.get("content"),
                cleaned_data.get("notes_file"),
                cleaned_data.get("video_url"),
            )
        ):
            raise ValidationError("Add notes, upload a notes file, or provide a video URL.")
        return cleaned_data

    def clean_notes_file(self):
        notes_file = self.cleaned_data.get("notes_file")
        if notes_file:
            validate_notes_file_size(notes_file)
            validate_notes_file_extension(notes_file)
        return notes_file


class CourseModuleForm(forms.ModelForm):
    class Meta:
        model = CourseModule
        fields = ["title", "description", "position"]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. Module 1: Fundamentals",
                    "required": True,
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Brief overview of what this module covers...",
                }
            ),
            "position": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": "0",
                    "placeholder": "1",
                }
            ),
        }


class PromoCodeApplyForm(forms.Form):
    code = forms.CharField(
        max_length=50,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Enter promo code (e.g. SAVE20)",
            }
        ),
    )


class QuizForm(forms.ModelForm):
    class Meta:
        model = Quiz
        fields = ["title", "pass_score"]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. Module 1 Checkpoint Quiz",
                    "required": True,
                }
            ),
            "pass_score": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": "1",
                    "max": "100",
                }
            ),
        }
        labels = {
            "title": "Quiz Title",
            "pass_score": "Passing Score (%)",
        }

    def clean_pass_score(self):
        score = self.cleaned_data.get("pass_score")
        if score is not None and not (1 <= score <= 100):
            raise ValidationError("Passing score must be between 1 and 100.")
        return score


class QuizQuestionForm(forms.Form):
    text = forms.CharField(
        label="Question",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Enter the multiple-choice question...",
                "required": True,
            }
        ),
    )
    position = forms.IntegerField(
        min_value=0,
        initial=1,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
    )
    choice_1 = forms.CharField(
        max_length=300,
        label="Option A",
        widget=forms.TextInput(attrs={"class": "form-control", "required": True}),
    )
    choice_2 = forms.CharField(
        max_length=300,
        label="Option B",
        widget=forms.TextInput(attrs={"class": "form-control", "required": True}),
    )
    choice_3 = forms.CharField(
        max_length=300,
        required=False,
        label="Option C (Optional)",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    choice_4 = forms.CharField(
        max_length=300,
        required=False,
        label="Option D (Optional)",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    correct_choice = forms.ChoiceField(
        label="Correct Option",
        choices=[
            ("1", "Option A"),
            ("2", "Option B"),
            ("3", "Option C"),
            ("4", "Option D"),
        ],
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    def clean(self):
        cleaned_data = super().clean()
        selected = cleaned_data.get("correct_choice")
        if selected:
            choice_text = (cleaned_data.get(f"choice_{selected}") or "").strip()
            if not choice_text:
                self.add_error(
                    "correct_choice",
                    "The selected correct option cannot be empty.",
                )
        return cleaned_data


class CourseReviewForm(forms.ModelForm):
    rating = forms.TypedChoiceField(
        coerce=int,
        choices=[
            (5, "5 Stars - Excellent"),
            (4, "4 Stars - Very Good"),
            (3, "3 Stars - Good"),
            (2, "2 Stars - Fair"),
            (1, "1 Star - Poor"),
        ],
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    class Meta:
        model = CourseReview
        fields = ["rating", "comment"]
        widgets = {
            "comment": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Share your experience with this course...",
                }
            ),
        }


class LessonCommentForm(forms.ModelForm):
    class Meta:
        model = LessonComment
        fields = ["body"]
        labels = {"body": "Question or Reply"}
        widgets = {
            "body": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Ask the instructor a question or reply to a thread...",
                    "required": True,
                }
            ),
        }


class AdminCourseForm(CourseForm):
    class Meta(CourseForm.Meta):
        fields = (*CourseForm.Meta.fields, "instructor")


class AdminOrderForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ("status", "total_amount", "currency", "courses")


class AdminOrderCreateForm(AdminOrderForm):
    class Meta(AdminOrderForm.Meta):
        fields = ("student", *AdminOrderForm.Meta.fields)


class ContactMessageForm(forms.ModelForm):
    """Form for students to contact instructors."""

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].required = False
        self.fields["subject"].required = False
        if user is not None and user.is_authenticated and not user.is_staff:
            student_profile = (
                Student.objects.filter(user=user)
                .select_related("user")
                .first()
            )
            if student_profile:
                enrolled_course_ids = Enrollment.objects.filter(
                    student=student_profile
                ).values_list("course_id", flat=True)
                self.fields["course"].queryset = Course.objects.filter(
                    pk__in=enrolled_course_ids
                )
            else:
                self.fields["course"].queryset = Course.objects.none()
        else:
            self.fields["course"].queryset = Course.objects.none()

    class Meta:
        model = ContactMessage
        fields = ("course", "subject", "message", "priority")
        labels = {
            "course": "Course (optional)",
            "subject": "Subject",
            "message": "Message",
            "priority": "Priority",
        }
        widgets = {
            "course": forms.Select(
                attrs={
                    "class": "form-control",
                }
            ),
            "subject": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. Question about course content",
                }
            ),
            "message": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 5,
                    "placeholder": "Write your message to the instructor...",
                    "required": True,
                }
            ),
            "priority": forms.Select(
                attrs={
                    "class": "form-control",
                }
            ),
        }
