"""Visit notes (problem 9) — owner: Delton.

The clinician types short notes. clinical.notes.sort_into_sections() puts each piece under complaint,
history, examination or plan and marks what's missing. The clinician edits and signs. Nothing is
invented, and a signed note can no longer be changed.
"""

from datetime import timedelta

from django.contrib import messages
from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from clinical.models import ClinicalNote, NoteStatus, Visit
from clinical.notes import SECTION_LABELS, SECTIONS, missing_sections, sort_into_sections
from core.audit import log
from core.permissions import role_required
from core.roles import Role

CLINICIANS = (Role.DOCTOR, Role.NURSE)
LIST_DAYS = 14


def _sections_for_display(sections: dict[str, str]) -> list[dict]:
    return [
        {
            "key": key,
            "label": SECTION_LABELS[key],
            "text": sections.get(key, ""),
            "missing": not sections.get(key, "").strip(),
        }
        for key in SECTIONS
    ]


@role_required(*CLINICIANS)
def visit_notes(request: HttpRequest) -> HttpResponse:
    mine = request.GET.get("mine") == "1"
    since = timezone.now() - timedelta(days=LIST_DAYS)
    visits = (
        Visit.objects.filter(time__gte=since)
        .select_related("patient", "clinic", "clinician")
        .prefetch_related(Prefetch("notes", queryset=ClinicalNote.objects.order_by("-created_at")))
        .order_by("-time")
    )
    if mine:
        visits = visits.filter(clinician=request.user)
    rows = []
    for visit in visits[:100]:
        notes = list(visit.notes.all())
        rows.append({"visit": visit, "note": notes[0] if notes else None, "count": len(notes)})
    waiting = sum(1 for r in rows if r["note"] and r["note"].status == NoteStatus.DRAFT)
    return render(
        request,
        "clinical/visit_notes.html",
        {"rows": rows, "mine": mine, "waiting": waiting, "days": LIST_DAYS},
    )


@role_required(*CLINICIANS)
def note_start(request: HttpRequest, visit_id: int) -> HttpResponse:
    visit = get_object_or_404(Visit.objects.select_related("patient", "clinic", "clinician"), pk=visit_id)
    draft = visit.notes.filter(status=NoteStatus.DRAFT).order_by("-created_at").first()
    if request.method == "GET" and draft is not None:
        return redirect("clinical:note_edit", note_id=draft.pk)

    if request.method == "POST":
        raw = request.POST.get("raw_text", "").strip()
        if not raw:
            messages.error(request, "Type your notes first.")
        else:
            sorted_note = sort_into_sections(raw)
            note = ClinicalNote.objects.create(visit=visit, raw_text=raw, sections=sorted_note.sections)
            log(request.user, "clinical.note_drafted", obj=note, visit_id=visit.pk, missing=sorted_note.missing)
            return redirect("clinical:note_edit", note_id=note.pk)

    return render(
        request,
        "clinical/note_start.html",
        {
            "visit": visit,
            "raw_text": request.POST.get("raw_text", ""),
            "signed_notes": visit.notes.filter(status=NoteStatus.SIGNED),
        },
    )


@require_POST
@role_required(*CLINICIANS)
def note_preview(request: HttpRequest) -> HttpResponse:
    """HTMX: live sorting preview while the clinician types. Saves nothing."""
    sorted_note = sort_into_sections(request.POST.get("raw_text", ""))
    return render(request, "clinical/_note_preview.html", {"sections": _sections_for_display(sorted_note.sections)})


@role_required(*CLINICIANS)
def note_edit(request: HttpRequest, note_id: int) -> HttpResponse:
    note = get_object_or_404(
        ClinicalNote.objects.select_related("visit__patient", "visit__clinic", "visit__clinician", "signed_by"),
        pk=note_id,
    )
    signed = note.status == NoteStatus.SIGNED

    if request.method == "POST":
        if signed:
            messages.error(request, "This note is signed and can't be changed.")
            return redirect("clinical:note_edit", note_id=note.pk)
        action = request.POST.get("action", "save")
        if action == "resort":
            raw = request.POST.get("raw_text", "").strip() or note.raw_text
            sorted_note = sort_into_sections(raw)
            note.raw_text, note.sections = raw, sorted_note.sections
            note.save(update_fields=["raw_text", "sections"])
            log(request.user, "clinical.note_resorted", obj=note, missing=sorted_note.missing)
            messages.success(request, "Sorted again from your notes. Your earlier edits to the sections were replaced.")
            return redirect("clinical:note_edit", note_id=note.pk)

        sections = {key: request.POST.get(f"section_{key}", "").strip() for key in SECTIONS}
        changed = [key for key in SECTIONS if sections[key] != (note.sections or {}).get(key, "")]
        note.sections = sections
        if action == "sign":
            note.status = NoteStatus.SIGNED
            note.signed_by = request.user
            note.signed_at = timezone.now()
            note.save(update_fields=["sections", "status", "signed_by", "signed_at"])
            log(
                request.user,
                "clinical.note_signed",
                obj=note,
                edited_sections=changed,
                missing=missing_sections(sections),
            )
            messages.success(request, "Note signed.")
            return redirect("clinical:visit_notes")
        note.save(update_fields=["sections"])
        if changed:
            log(request.user, "clinical.note_edited", obj=note, edited_sections=changed)
        messages.success(request, "Draft saved.")
        return redirect("clinical:note_edit", note_id=note.pk)

    sections = note.sections or {}
    return render(
        request,
        "clinical/note_edit.html",
        {
            "note": note,
            "visit": note.visit,
            "signed": signed,
            "sections": _sections_for_display(sections),
            "missing": [SECTION_LABELS[k] for k in missing_sections(sections)],
        },
    )
