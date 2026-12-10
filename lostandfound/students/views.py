import mimetypes
import smtplib
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils import timezone
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .forms import ActivationResendForm, ClaimForm, FoundItemSubmissionForm, ItemForm, SignUpForm
from .matching import refresh_matches_for_item
from .models import (
    Claim,
    CustodyRecord,
    Handover,
    Item,
    ItemCategory,
    Location,
    MatchSuggestion,
    PrivateDetail,
    StaffRole,
    VerificationChallenge,
)


def is_authorized_campus_staff(user):
    return user.is_authenticated and user.is_staff and (
        user.is_superuser
        or StaffRole.objects.filter(user=user, role__in=("security", "campus_admin")).exists()
    )


def item_photo(request, pk):
    item = get_object_or_404(Item, pk=pk)
    if not item.image:
        raise Http404
    if item.type == "found" and item.user_id != getattr(request.user, "id", None) and not is_authorized_campus_staff(request.user):
        raise Http404
    return private_photo_response(item.image)


@login_required
def handover_proof(request, pk):
    if not is_authorized_campus_staff(request.user):
        raise Http404
    handover = get_object_or_404(Handover, pk=pk)
    if not handover.proof_image:
        raise Http404
    return private_photo_response(handover.proof_image)


def private_photo_response(image):
    try:
        photo = image.open("rb")
    except (OSError, ValueError):
        raise Http404
    image_path = Path(image.name)
    filename = f"{slugify(image_path.stem) or 'campus-proof'}{image_path.suffix.lower()}"
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    response = FileResponse(photo, content_type=content_type)
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def home(request):
    items = Item.objects.filter(status="open").select_related("category", "location").order_by("-created_at", "-id")
    query = request.GET.get("q", "").strip()
    item_type = request.GET.get("type", "")
    category_id = request.GET.get("category", "")
    location_id = request.GET.get("location", "")
    if query:
        items = items.filter(
            (Q(type="lost") & (Q(title__icontains=query) | Q(description__icontains=query)))
            | Q(category__name__icontains=query)
            | Q(location__name__icontains=query)
        )
    if item_type in ["lost", "found"]:
        items = items.filter(type=item_type)
    if category_id.isdigit():
        items = items.filter(category_id=category_id)
    if location_id.isdigit():
        location = Location.objects.filter(pk=location_id).first()
        if location:
            location_ids = [location.id]
            parent_ids = [location.id]
            while parent_ids:
                child_ids = list(
                    Location.objects.filter(parent_id__in=parent_ids).values_list("id", flat=True)
                )
                location_ids.extend(child_ids)
                parent_ids = child_ids
            items = items.filter(location_id__in=location_ids)
    categories = ItemCategory.objects.filter(is_active=True)
    locations = Location.objects.filter(is_active=True)
    paginator = Paginator(items, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    if request.GET.get("partial") == "1":
        return JsonResponse({
            "html": render_to_string("students/_item_cards.html", {"items": page_obj.object_list}, request=request),
            "next_page": page_obj.next_page_number() if page_obj.has_next() else None,
        })

    next_page_url = None
    if page_obj.has_next():
        query_params = request.GET.copy()
        query_params["page"] = page_obj.next_page_number()
        query_params.pop("partial", None)
        next_page_url = "?" + query_params.urlencode()

    return render(request, "students/home.html", {
        "items": page_obj.object_list,
        "page_obj": page_obj,
        "total_items": paginator.count,
        "next_page_url": next_page_url,
        "query": query,
        "selected_type": item_type,
        "selected_category": category_id,
        "selected_location": location_id,
        "categories": categories,
        "locations": locations,
    })


def item_detail(request, pk):
    item = get_object_or_404(Item.objects.select_related("user", "category", "location"), pk=pk)
    existing_claim = None
    if request.user.is_authenticated:
        existing_claim = Claim.objects.filter(item=item, user=request.user).first()
    existing_claim_verified = bool(
        existing_claim
        and VerificationChallenge.objects.filter(
            claim=existing_claim, passed=True, verified_both=True
        ).exists()
    )
    can_see_private = item.user_id == getattr(request.user, "id", None) or is_authorized_campus_staff(request.user)
    submission_form = None
    if (
        item.user_id == getattr(request.user, "id", None)
        and item.type == "found"
        and item.custody_status == "unconfirmed"
        and item.status in ("open", "claimed")
    ):
        submission_form = FoundItemSubmissionForm()
    if item.status != "open":
        suggestions = MatchSuggestion.objects.none()
    elif item.type == "lost":
        suggestions = MatchSuggestion.objects.filter(
            lost_item=item, found_item__status="open"
        ).select_related("found_item", "found_item__category", "found_item__location")
    else:
        suggestions = MatchSuggestion.objects.filter(
            found_item=item, lost_item__status="open"
        ).select_related("lost_item", "lost_item__category", "lost_item__location")
    return render(request, "students/item_detail.html", {
        "item": item,
        "existing_claim": existing_claim,
        "existing_claim_verified": existing_claim_verified,
        "can_see_private": can_see_private,
        "submission_form": submission_form,
        "suggestions": suggestions,
    })


@login_required
def report_item(request):
    if request.method == "POST":
        form = ItemForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                item = form.save(commit=False)
                item.user = request.user
                item.save()
                if item.type == "found":
                    private_detail = PrivateDetail(
                        item=item,
                        question_one=form.cleaned_data["verification_question_one"],
                        question_two=form.cleaned_data["verification_question_two"],
                    )
                    private_detail.set_answer(1, form.cleaned_data["verification_answer_one"])
                    private_detail.set_answer(2, form.cleaned_data["verification_answer_two"])
                    private_detail.save()
                    CustodyRecord.objects.create(
                        item=item,
                        recorded_by=request.user,
                        location=item.location,
                        event="reported",
                        notes="Location where the item was reported found; physical custody still needs confirmation.",
                    )
                refresh_matches_for_item(item)
            messages.success(request, "Your report is now live.")
            return redirect("item_detail", pk=item.pk)
    else:
        form = ItemForm()
    return render(request, "students/item_form.html", {"form": form})


@login_required
@require_POST
def submit_found_item(request, pk):
    item = get_object_or_404(Item, pk=pk)
    if item.user_id != request.user.id or item.type != "found":
        messages.error(request, "Only the person who posted this found item can mark it as submitted.")
        return redirect("item_detail", pk=pk)
    if item.status not in ("open", "claimed"):
        messages.error(request, "This item can no longer be submitted to campus custody.")
        return redirect("item_detail", pk=pk)

    form = FoundItemSubmissionForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose the campus Lost & Found location where you handed in the item.")
        return redirect("item_detail", pk=pk)

    with transaction.atomic():
        item = Item.objects.select_for_update().get(pk=pk)
        if item.user_id != request.user.id or item.custody_status != "unconfirmed":
            messages.error(request, "This item has already been submitted or its status changed.")
            return redirect("item_detail", pk=pk)
        if item.status not in ("open", "claimed"):
            messages.error(request, "This item can no longer be submitted to campus custody.")
            return redirect("item_detail", pk=pk)

        location = form.cleaned_data["location"]
        item.custody_status = "submitted"
        item.submitted_location = location
        item.save(update_fields=["custody_status", "submitted_location"])
        CustodyRecord.objects.create(
            item=item,
            recorded_by=request.user,
            location=location,
            event="submitted",
            notes="The person who posted the found item confirmed handing it in to campus Lost & Found.",
        )

    messages.success(request, "The found item is now marked as submitted to campus Lost & Found.")
    return redirect("item_detail", pk=pk)


@login_required
def submit_claim(request, pk):
    item = get_object_or_404(Item, pk=pk)
    if item.type != "found":
        messages.error(request, "Claims can only be submitted on found-item reports.")
        return redirect("item_detail", pk=pk)
    if item.user_id == request.user.id:
        messages.error(request, "You can’t claim an item you reported.")
        return redirect("item_detail", pk=pk)
    existing_claim = Claim.objects.filter(item=item, user=request.user).first()
    existing_claim_verified = bool(
        existing_claim
        and VerificationChallenge.objects.filter(
            claim=existing_claim, passed=True, verified_both=True
        ).exists()
    )
    legacy_approved_recheck = bool(
        existing_claim
        and existing_claim.status == "approved"
        and item.status == "claimed"
        and not existing_claim_verified
    )
    if item.status != "open" and not legacy_approved_recheck:
        messages.error(request, "This report is no longer open for claims.")
        return redirect("item_detail", pk=pk)
    if existing_claim and (
        existing_claim.status != "pending"
        or existing_claim_verified
    ) and not legacy_approved_recheck:
        messages.info(request, "You have already submitted a claim for this report.")
        return redirect("item_detail", pk=pk)
    private_detail = getattr(item, "private_detail", None)
    if private_detail is None:
        messages.error(request, "This report is missing private verification questions. Please contact campus staff.")
        return redirect("item_detail", pk=pk)

    failed_attempts = VerificationChallenge.objects.filter(
        item=item,
        user=request.user,
        passed=False,
        created_at__gte=timezone.now() - timedelta(hours=24),
    ).count()
    if failed_attempts >= 5:
        messages.error(request, "You have reached the verification attempt limit for this item today.")
        return redirect("item_detail", pk=pk)

    session_key = f"claim_form_open_{item.id}"
    questions = (private_detail.question_one, private_detail.question_two)
    if request.method == "POST":
        if not request.session.get(session_key):
            messages.error(request, "Please open the claim form again to get a new verification question.")
            return redirect("item_detail", pk=pk)
        form = ClaimForm(request.POST, verification_questions=questions)
        if form.is_valid():
            request.session.pop(session_key, None)
            answer_one = form.cleaned_data["verification_answer_one"]
            answer_two = form.cleaned_data["verification_answer_two"]
            if not (
                private_detail.answer_matches(1, answer_one)
                and private_detail.answer_matches(2, answer_two)
            ):
                challenge_questions = f"1: {questions[0]} | 2: {questions[1]}"
                VerificationChallenge.objects.create(
                    item=item,
                    user=request.user,
                    question=challenge_questions,
                    passed=False,
                    verified_both=False,
                )
                messages.error(request, "One or both answers did not match. You can try again.")
                return redirect("item_detail", pk=pk)

            try:
                with transaction.atomic():
                    locked_item = Item.objects.select_for_update().get(pk=pk)
                    allowed_status = locked_item.status == "open" or (
                        legacy_approved_recheck and locked_item.status == "claimed"
                    )
                    if not allowed_status:
                        messages.error(request, "This report is no longer open for claims.")
                        return redirect("item_detail", pk=pk)
                    claim = existing_claim if legacy_approved_recheck else Claim.objects.filter(
                        item=locked_item, user=request.user, status="pending"
                    ).first()
                    if claim is None:
                        claim = form.save(commit=False)
                        claim.item = locked_item
                        claim.user = request.user
                    else:
                        claim.message = form.cleaned_data["message"]
                    claim.save()
                    VerificationChallenge.objects.create(
                        item=locked_item,
                        user=request.user,
                        claim=claim,
                        question=f"1: {questions[0]} | 2: {questions[1]}",
                        passed=True,
                        verified_both=True,
                    )
            except IntegrityError:
                messages.info(request, "You have already submitted a claim for this report.")
            else:
                if legacy_approved_recheck:
                    messages.success(request, "Your verification is complete. Campus staff can proceed with handover.")
                else:
                    messages.success(request, "Your verification passed. Your claim was sent to campus staff for review.")
            return redirect("item_detail", pk=pk)
    else:
        request.session[session_key] = True
        form = ClaimForm(verification_questions=questions)
    return render(request, "students/claim_form.html", {
        "form": form,
        "item": item,
        "verification_questions": questions,
    })


@login_required
def dashboard(request):
    return render(request, "students/dashboard.html", {
        "items": Item.objects.filter(user=request.user),
        "claims": Claim.objects.filter(user=request.user).select_related("item"),
    })


def register(request):
    if request.user.is_authenticated:
        return redirect("home")
    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            user.is_active = False
            user.save()
            try:
                send_activation_email(request, user)
            except (OSError, smtplib.SMTPException):
                messages.error(request, "Your account was created, but the verification email could not be sent. Try resending it later.")
                return redirect("resend_activation")
            messages.success(request, "Check your college email for a verification link before logging in.")
            return redirect("login")
    else:
        form = SignUpForm()
    return render(request, "registration/register.html", {"form": form})


def send_activation_email(request, user):
    user_id = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    activation_url = request.build_absolute_uri(
        reverse("activate_account", kwargs={"user_id": user_id, "token": token})
    )
    send_mail(
        "Verify your Campus Lost & Found account",
        f"Open this link to verify your college email and activate your account:\n\n{activation_url}",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


def activate_account(request, user_id, token):
    try:
        decoded_user_id = force_str(urlsafe_base64_decode(user_id))
        user = User.objects.get(pk=decoded_user_id)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user and not user.is_active and default_token_generator.check_token(user, token):
        user.is_active = True
        user.save(update_fields=["is_active"])
        login(request, user)
        messages.success(request, "Your college email is verified. You can now use your account.")
        return redirect("home")

    messages.error(request, "That verification link is invalid or has expired. Request a new one.")
    return redirect("resend_activation")


def resend_activation(request):
    if request.method == "POST":
        form = ActivationResendForm(request.POST)
        if form.is_valid():
            user = User.objects.filter(email__iexact=form.cleaned_data["email"].strip()).first()
            if user and not user.is_active:
                try:
                    send_activation_email(request, user)
                except (OSError, smtplib.SMTPException):
                    messages.error(request, "The email could not be sent right now. Check the email settings and try again.")
                    return render(request, "registration/resend_activation.html", {"form": form})
            messages.success(request, "If that address has an inactive account, a new verification link has been sent.")
            return redirect("login")
    else:
        form = ActivationResendForm()
    return render(request, "registration/resend_activation.html", {"form": form})
