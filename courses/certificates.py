from io import BytesIO


def _pdf_escape(text):
    """Escape text for PDF literal strings using Latin-1 compatible bytes."""
    safe = (text or "").encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _centered_text_cmd(text, y, font_key, font_size, rgb=(0.06, 0.09, 0.16), page_width=842):
    """Return a PDF content stream snippet approximating horizontal centering."""
    approx_char_width = font_size * 0.50
    est_width = len(text) * approx_char_width
    x = max(54, (page_width - est_width) / 2.0)
    r, g, b = rgb
    return (
        f"BT /{font_key} {font_size} Tf {r:.3f} {g:.3f} {b:.3f} rg "
        f"1 0 0 1 {x:.2f} {y:.2f} Tm ({_pdf_escape(text)}) Tj ET\n"
    )


def generate_certificate_pdf(certificate):
    """Generate a landscape A4 PDF completion certificate for a CourseCertificate."""
    student_name = certificate.student.name
    student_id = certificate.student.student_id
    course_title = certificate.course.title
    instructor_name = (
        certificate.course.instructor.name
        if certificate.course.instructor
        else "CourseSphere Faculty"
    )
    issued_str = certificate.issued_at.strftime("%B %d, %Y")
    cert_id_str = str(certificate.certificate_id)

    stream_parts = [
        # Outer background tint
        "0.973 0.980 0.988 rg 0 0 842 595 re f\n",
        # Inner white card
        "1 1 1 rg 24 24 794 547 re f\n",
        # Outer navy border
        "0.118 0.161 0.231 RG 4 w 28 28 786 539 re S\n",
        # Inner blue accent border
        "0.145 0.388 0.922 RG 1.5 w 40 40 762 515 re S\n",
        # Top accent bar
        "0.145 0.388 0.922 rg 40 536 762 19 re f\n",
        _centered_text_cmd("COURSESPHERE", 495, "F2", 14, rgb=(0.145, 0.388, 0.922)),
        _centered_text_cmd("Certificate of Completion", 448, "F2", 32, rgb=(0.059, 0.090, 0.165)),
        _centered_text_cmd("This is to certify that", 398, "F1", 14, rgb=(0.392, 0.455, 0.545)),
        _centered_text_cmd(student_name, 352, "F2", 28, rgb=(0.118, 0.161, 0.231)),
        _centered_text_cmd(f"Student ID: {student_id}", 326, "F1", 11, rgb=(0.392, 0.455, 0.545)),
        _centered_text_cmd("has successfully completed 100% of the course", 286, "F1", 14, rgb=(0.392, 0.455, 0.545)),
        _centered_text_cmd(course_title, 244, "F2", 22, rgb=(0.145, 0.388, 0.922)),
        # Divider line
        "0.886 0.910 0.941 RG 1 w 140 205 m 702 205 l S\n",
        # Footer metadata (left, center, right)
        f"BT /F2 12 Tf 0.118 0.161 0.231 rg 1 0 0 1 90 155 Tm ({_pdf_escape(instructor_name)}) Tj ET\n",
        "BT /F1 10 Tf 0.392 0.455 0.545 rg 1 0 0 1 90 138 Tm (Course Instructor) Tj ET\n",
        f"BT /F2 12 Tf 0.118 0.161 0.231 rg 1 0 0 1 360 155 Tm ({_pdf_escape(issued_str)}) Tj ET\n",
        "BT /F1 10 Tf 0.392 0.455 0.545 rg 1 0 0 1 360 138 Tm (Date of Completion) Tj ET\n",
        f"BT /F1 9 Tf 0.392 0.455 0.545 rg 1 0 0 1 90 78 Tm (Verification ID: {_pdf_escape(cert_id_str)}) Tj ET\n",
    ]
    content_bytes = "".join(stream_parts).encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n"
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] "
            b"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> "
            b"/Contents 6 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        (
            f"6 0 obj\n<< /Length {len(content_bytes)} >>\nstream\n".encode("ascii")
            + content_bytes
            + b"\nendstream\nendobj\n"
        ),
    ]

    buf = BytesIO()
    buf.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)

    xref_offset = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))

    buf.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return buf.getvalue()
