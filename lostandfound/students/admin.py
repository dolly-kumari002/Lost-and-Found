from datetime import timedelta

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .forms import CustodyRecordAdminForm, HandoverAdminForm, PrivateDetailAdminForm
from .matching import refresh_matches_for_item
from .models import (
    Claim,
    CustodyRecord,
    DisposalRecord,
    Handover,
    Item,
    ItemCategory,
    Location,
    MatchSuggestion,
    PrivateDetail,
    RetentionPolicy,
    StaffRole,
    VerificationChallenge,
)


def staff_role(user):
    if user.is_superuser:
        return "campus_admin"
    return StaffRole.objects.filter(user=user).values_list("role", flat=True).first()


def can_manage(user):
    return user.is_superuser or staff_role(user) == "campus_admin"


def can_handle_items(user):
    return user.is_superuser or staff_role(user) in {"security", "campus_admin"}


class CampusAdminOnly:
    def has_module_permission(self, request):
        return can_manage(request.user)

    def has_view_permission(self, request, obj=None):
        return can_manage(request.user)

    def has_add_permission(self, request):
        return can_manage(request.user)

    def has_change_permission(self, request, obj=None):
        return can_manage(request.user)

    def has_delete_permission(self, request, obj=None):
        return can_manage(request.user)


class StaffWorkflowAccess:
    def has_module_permission(self, request):
        return can_handle_items(request.user)

    def has_view_permission(self, request, obj=None):
        return can_handle_items(request.user)


@admin.register(StaffRole)
class StaffRoleAdmin(CampusAdminOnly, admin.ModelAdmin):
    list_display = ("user", "role")
    list_filter = ("role",)
    search_fields = ("user__username", "user__email")


@admin.register(RetentionPolicy)
class RetentionPolicyAdmin(CampusAdminOnly, admin.ModelAdmin):
    list_display = ("unclaimed_days",)

    def has_add_permission(self, request):
        return can_manage(request.user) and not RetentionPolicy.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ItemCategory)
class ItemCategoryAdmin(CampusAdminOnly, admin.ModelAdmin):
    list_display = ("name", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(Location)
class LocationAdmin(CampusAdminOnly, admin.ModelAdmin):
    list_display = ("name", "parent", "is_active")
    list_filter = ("parent", "is_active")
    search_fields = ("name", "parent__name")


@admin.register(MatchSuggestion)
class MatchSuggestionAdmin(CampusAdminOnly, admin.ModelAdmin):
    list_display = ("lost_item", "found_item", "score", "created_at")
    list_filter = ("created_at",)
    search_fields = ("lost_item__title", "found_item__title")
    readonly_fields = ("lost_item", "found_item", "score", "created_at")


@admin.register(PrivateDetail)
class PrivateDetailAdmin(CampusAdminOnly, admin.ModelAdmin):
    form = PrivateDetailAdminForm
    list_display = ("item", "created_at")
    search_fields = ("item__title",)
    fields = ("item", "question_one", "answer_one", "question_two", "answer_two", "created_at")
    readonly_fields = ("created_at",)


@admin.register(VerificationChallenge)
class VerificationChallengeAdmin(StaffWorkflowAccess, admin.ModelAdmin):
    list_display = ("item", "user", "passed", "verified_both", "created_at")
    list_filter = ("passed", "verified_both", "created_at")
    search_fields = ("item__title", "user__username")
    readonly_fields = ("item", "user", "claim", "question", "passed", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return can_handle_items(request.user)

    def has_delete_permission(self, request, obj=None):
        return False


class DisposalDueFilter(admin.SimpleListFilter):
    title = "disposal status"
    parameter_name = "disposal_due"

    def lookups(self, request, model_admin):
        return (("yes", "Due for disposal"),)

    def queryset(self, request, queryset):
        if self.value() == "yes":
            days = RetentionPolicy.get_policy().unclaimed_days
            cutoff = timezone.localdate() - timedelta(days=days)
            return queryset.filter(
                type="found",
                status="open",
                created_at__date__lte=cutoff,
                disposal_record__isnull=True,
            )
        return queryset


@admin.register(Item)
class ItemAdmin(StaffWorkflowAccess, admin.ModelAdmin):
    list_display = ("title", "type", "category", "location", "status", "custody_status", "user", "date_lost_found")
    list_filter = ("type", "status", "category", "location", DisposalDueFilter)
    search_fields = ("title", "description", "location__name", "user__username")
    readonly_fields = ("status", "custody_status", "submitted_location", "created_at", "photo_preview")

    def has_add_permission(self, request):
        return False

    def get_fields(self, request, obj=None):
        fields = list(super().get_fields(request, obj))
        if obj and obj.image:
            fields = [field for field in fields if field != "image"]
            fields.append("photo_preview")
        return fields

    @admin.display(description="Uploaded photo")
    def photo_preview(self, obj):
        if not obj or not obj.image:
            return "No photo uploaded"
        return format_html('<a href="{}">View protected photo</a>', reverse("item_photo", args=[obj.pk]))

    def has_change_permission(self, request, obj=None):
        return can_handle_items(request.user)

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj:
            fields.extend(("type", "user"))
        if staff_role(request.user) == "security" and not request.user.is_superuser:
            fields.extend(field.name for field in self.model._meta.fields)
        return tuple(set(fields))

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        refresh_matches_for_item(obj)


@admin.register(Claim)
class ClaimAdmin(StaffWorkflowAccess, admin.ModelAdmin):
    list_display = ("item", "user", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("item__title", "user__username", "message")
    readonly_fields = ("item", "user", "message", "status", "created_at")
    actions = ("approve_claims", "reject_claims")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return can_handle_items(request.user)

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Approve selected claims that passed both questions")
    def approve_claims(self, request, queryset):
        selected_pending_ids = list(queryset.filter(status="pending").values_list("id", flat=True))
        verified_claims = queryset.filter(
            status="pending",
            verification_challenges__passed=True,
            verification_challenges__verified_both=True,
        ).distinct()
        approved_count = 0
        for claim in verified_claims:
            try:
                with transaction.atomic():
                    item = Item.objects.select_for_update().get(pk=claim.item_id)
                    if item.status != "open" or Claim.objects.filter(item=item, status="approved").exists():
                        continue

                    claim.status = "approved"
                    claim.save(update_fields=["status"])
                    item.status = "claimed"
                    item.save(update_fields=["status"])
                    Claim.objects.filter(item=item, status="pending").exclude(pk=claim.pk).update(status="rejected")
                    refresh_matches_for_item(item)
                    approved_count += 1
            except IntegrityError:
                continue
        skipped_count = len(selected_pending_ids) - approved_count
        self.message_user(
            request,
            f"Approved {approved_count} verified claim(s); {skipped_count} claim(s) were skipped.",
            messages.SUCCESS,
        )

    @admin.action(description="Reject selected pending claims")
    def reject_claims(self, request, queryset):
        rejected_count = queryset.filter(status="pending").update(status="rejected")
        self.message_user(request, f"Rejected {rejected_count} pending claim(s).", messages.SUCCESS)


@admin.register(CustodyRecord)
class CustodyRecordAdmin(StaffWorkflowAccess, admin.ModelAdmin):
    form = CustodyRecordAdminForm
    list_display = ("item", "event", "location", "recorded_by", "created_at")
    list_filter = ("event", "location", "created_at")
    search_fields = ("item__title", "notes")
    readonly_fields = ("recorded_by", "created_at")

    def has_add_permission(self, request):
        return can_handle_items(request.user)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if not change:
            obj.recorded_by = request.user
        with transaction.atomic():
            item = Item.objects.select_for_update().get(pk=obj.item_id)
            super().save_model(request, obj, form, change)
            item.custody_status = "submitted"
            item.submitted_location = obj.location
            item.save(update_fields=["custody_status", "submitted_location"])


@admin.register(Handover)
class HandoverAdmin(StaffWorkflowAccess, admin.ModelAdmin):
    form = HandoverAdminForm
    list_display = ("item", "claim", "supervised_by", "location", "completed_at")
    search_fields = ("item__title", "claim__user__username")
    readonly_fields = ("supervised_by", "completed_at", "proof_link")

    def get_fields(self, request, obj=None):
        if obj:
            return (
                "item", "claim", "location", "recipient_confirmation", "proof_link",
                "matched_lost_report", "notes", "supervised_by", "completed_at",
            )
        return super().get_fields(request, obj)

    @admin.display(description="Photo proof")
    def proof_link(self, obj):
        if not obj or not obj.proof_image:
            return "No photo proof uploaded"
        url = reverse("handover_proof", args=[obj.pk])
        return format_html('<a href="{}">View protected proof</a>', url)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.base_fields["claim"].queryset = Claim.objects.filter(status="approved")
        form.base_fields["item"].queryset = Item.objects.filter(status="claimed")
        form.base_fields["matched_lost_report"].queryset = Item.objects.filter(type="lost", status="open")
        return form

    def has_add_permission(self, request):
        return can_handle_items(request.user)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if change:
            raise PermissionDenied("Completed handovers cannot be edited.")
        with transaction.atomic():
            item = Item.objects.select_for_update().get(pk=obj.item_id)
            obj.item = item
            obj.supervised_by = request.user
            obj.full_clean()
            obj.save()
            item.status = "returned"
            item.custody_status = "returned"
            item.save(update_fields=["status", "custody_status"])
            CustodyRecord.objects.create(
                item=item,
                recorded_by=request.user,
                location=obj.location,
                event="handover",
                notes=f"Handed to {obj.claim.user}. {obj.notes}".strip(),
            )
            refresh_matches_for_item(item)
            if obj.matched_lost_report_id:
                lost_report = Item.objects.select_for_update().get(pk=obj.matched_lost_report_id)
                lost_report.status = "returned"
                lost_report.save(update_fields=["status"])
                refresh_matches_for_item(lost_report)


@admin.register(DisposalRecord)
class DisposalRecordAdmin(StaffWorkflowAccess, admin.ModelAdmin):
    list_display = ("item", "method", "location", "disposed_by", "created_at")
    list_filter = ("method", "created_at")
    search_fields = ("item__title", "notes")
    readonly_fields = ("disposed_by", "created_at")

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        days = RetentionPolicy.get_policy().unclaimed_days
        cutoff = timezone.localdate() - timedelta(days=days)
        form.base_fields["item"].queryset = Item.objects.filter(
            type="found",
            status="open",
            created_at__date__lte=cutoff,
            disposal_record__isnull=True,
        )
        return form

    def has_add_permission(self, request):
        return can_handle_items(request.user)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if change:
            raise PermissionDenied("Disposal records cannot be edited.")
        with transaction.atomic():
            item = Item.objects.select_for_update().get(pk=obj.item_id)
            obj.item = item
            obj.disposed_by = request.user
            obj.full_clean()
            obj.save()
            item.status = "closed"
            item.custody_status = "disposed"
            item.save(update_fields=["status", "custody_status"])
            CustodyRecord.objects.create(
                item=item,
                recorded_by=request.user,
                location=obj.location,
                event="disposed",
                notes=f"{obj.get_method_display()}. {obj.notes}".strip(),
            )
            refresh_matches_for_item(item)
