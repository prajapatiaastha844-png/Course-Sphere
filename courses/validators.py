import os
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator


ALLOWED_NOTES_EXTENSIONS = ["pdf", "doc", "docx", "txt"]
MAX_NOTES_FILE_SIZE_MB = 10
MAX_NOTES_FILE_SIZE_BYTES = MAX_NOTES_FILE_SIZE_MB * 1024 * 1024


def validate_notes_file_extension(value):
    """Validates that the uploaded notes file has an allowed extension."""
    if not value or not hasattr(value, "name"):
        return
    ext = os.path.splitext(value.name)[1].lower().lstrip(".")
    if ext and ext not in ALLOWED_NOTES_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file extension '.{ext}'. Allowed formats are: {', '.join(ALLOWED_NOTES_EXTENSIONS)}."
        )


def validate_notes_file_size(value):
    """Validates that the uploaded notes file does not exceed the maximum allowed size and is not empty."""
    if not value or not hasattr(value, "size"):
        return
    if value.size > MAX_NOTES_FILE_SIZE_BYTES:
        raise ValidationError(
            f"Notes file must be {MAX_NOTES_FILE_SIZE_MB} MB or smaller."
        )
    if value.size == 0:
        raise ValidationError("The uploaded notes file cannot be empty.")
