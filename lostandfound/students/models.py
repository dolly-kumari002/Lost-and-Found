from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .private_storage import private_upload_storage


class StaffRole(models.Model):
    ROLE_CHOICES = [("security", "Security personnel"), ("campus_admin", "Campus administrator")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="campus_staff_role")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)

    def clean(self):
        if self.user_id and not self.user.is_staff:
            raise ValidationError("A staff role can only be assigned to a Django staff account.")

    def __str__(self):
        return f"{self.user} — {self.get_role_display()}"


class RetentionPolicy(models.Model):
    unclaimed_days = models.PositiveIntegerField(default=90)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_policy(cls):
        policy, _ = cls.objects.get_or_create(pk=1)
        return policy

    def __str__(self):
        return f"Unclaimed item retention: {self.unclaimed_days} days"


class ItemCategory(models.Model):
    name = models.CharField(max_length=80, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "item categories"

    def __str__(self):
        return self.name


class Location(models.Model):
    name = models.CharField(max_length=120)
    parent = models.ForeignKey(
        "self", on_delete=models.SET_NULL, blank=True, null=True, related_name="children"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("name", "parent")

    def __str__(self):
        if self.parent:
            return f"{self.parent.name} — {self.name}"
        return self.name


class Item(models.Model):
    TYPE_CHOICES = [("lost", "Lost"), ("found", "Found")]
    STATUS_CHOICES = [
        ("open", "Open"),
        ("claimed", "Claimed"),
        ("returned", "Returned"),
        ("closed", "Closed"),
    ]
    CUSTODY_STATUS_CHOICES = [
        ("unconfirmed", "Custody unconfirmed"),
        ("submitted", "Submitted to campus Lost & Found"),
        ("returned", "Returned to claimant"),
        ("disposed", "Disposed"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="items")
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    category = models.ForeignKey(ItemCategory, on_delete=models.PROTECT, related_name="items")
    type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="items")
    image = models.ImageField(upload_to="items/", storage=private_upload_storage, blank=True, null=True)
    date_lost_found = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="open")
    custody_status = models.CharField(max_length=12, choices=CUSTODY_STATUS_CHOICES, default="unconfirmed")
    submitted_location = models.ForeignKey(
        Location,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="submitted_items",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class Claim(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    ]

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="claims")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="claims")
    message = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["item", "user"], name="one_claim_per_user_and_item"),
            models.UniqueConstraint(
                fields=["item"],
                condition=Q(status="approved"),
                name="one_approved_claim_per_item",
            ),
        ]

    def __str__(self):
        return f"Claim for {self.item} by {self.user}"


class CustodyRecord(models.Model):
    EVENT_CHOICES = [
        ("reported", "Report created"),
        ("submitted", "Submitted to campus Lost & Found"),
        ("received", "Received"),
        ("moved", "Moved"),
        ("handover", "Handed over"),
        ("disposed", "Disposed"),
    ]

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="custody_records")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="custody_records")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="custody_records")
    event = models.CharField(max_length=12, choices=EVENT_CHOICES)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.item} — {self.get_event_display()} at {self.location}"


class Handover(models.Model):
    item = models.OneToOneField(Item, on_delete=models.PROTECT, related_name="handover")
    claim = models.OneToOneField("Claim", on_delete=models.PROTECT, related_name="handover")
    matched_lost_report = models.ForeignKey(
        Item, on_delete=models.PROTECT, blank=True, null=True, related_name="completed_handovers"
    )
    supervised_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="supervised_handovers")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="handovers")
    recipient_confirmation = models.CharField(max_length=150, blank=True)
    proof_image = models.ImageField(upload_to="handovers/", storage=private_upload_storage, blank=True, null=True)
    notes = models.TextField(blank=True)
    completed_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.claim_id and self.item_id and self.claim.item_id != self.item_id:
            raise ValidationError("The selected claim must belong to the selected item.")
        if self.matched_lost_report_id:
            lost_report = self.matched_lost_report
            if lost_report.type != "lost" or lost_report.status != "open":
                raise ValidationError("Choose an open lost-item report to close with this handover.")
            if self.claim_id and lost_report.user_id != self.claim.user_id:
                raise ValidationError("The lost report must belong to the person receiving the item.")
        if self.claim_id and self.claim.status != "approved":
            raise ValidationError("Only an approved claim can be handed over.")
        if self.claim_id and not VerificationChallenge.objects.filter(
            claim_id=self.claim_id, passed=True, verified_both=True
        ).exists():
            raise ValidationError("The claimant must pass both private questions before handover.")
        if self.item_id and self.item.status != "claimed":
            raise ValidationError("The item must have an approved claim before handover.")
        if not self.recipient_confirmation.strip() and not self.proof_image:
            raise ValidationError("Enter the recipient's confirmed name or upload a proof photo.")

    def __str__(self):
        return f"Handover of {self.item} to {self.claim.user}"


class DisposalRecord(models.Model):
    METHOD_CHOICES = [("donated", "Donated"), ("recycled", "Recycled"), ("destroyed", "Destroyed")]

    item = models.OneToOneField(Item, on_delete=models.PROTECT, related_name="disposal_record")
    disposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="disposal_records")
    method = models.CharField(max_length=12, choices=METHOD_CHOICES)
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="disposal_records")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.item_id:
            item = self.item
            if item.type != "found" or item.status != "open":
                raise ValidationError("Only open found items can be disposed.")
            retention_days = RetentionPolicy.get_policy().unclaimed_days
            reported_date = timezone.localdate(item.created_at)
            age_days = (timezone.localdate() - reported_date).days
            if age_days < retention_days:
                raise ValidationError(f"This item is not due for disposal until it is {retention_days} days old.")

    def __str__(self):
        return f"Disposal of {self.item} — {self.get_method_display()}"


class MatchSuggestion(models.Model):
    lost_item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="lost_matches")
    found_item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="found_matches")
    score = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-score", "-created_at"]
        unique_together = ("lost_item", "found_item")

    def __str__(self):
        return f"{self.lost_item} may match {self.found_item} (score {self.score}/100)"

    @property
    def match_reasons(self):
        from .matching import get_match_reasons

        return get_match_reasons(self.lost_item, self.found_item)


class PrivateDetail(models.Model):
    item = models.OneToOneField(Item, on_delete=models.CASCADE, related_name="private_detail")
    question_one = models.CharField(max_length=200)
    answer_one_encrypted = models.TextField()
    question_two = models.CharField(max_length=200)
    answer_two_encrypted = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def set_answer(self, question_number, answer):
        from .privacy import encrypt_answer

        field_name = "answer_one_encrypted" if question_number == 1 else "answer_two_encrypted"
        setattr(self, field_name, encrypt_answer(answer))

    def answer_matches(self, question_number, answer):
        from .privacy import answers_match, decrypt_answer

        field_name = "answer_one_encrypted" if question_number == 1 else "answer_two_encrypted"
        saved_answer = getattr(self, field_name)
        return answers_match(decrypt_answer(saved_answer), answer)

    def get_question(self, question_number):
        field_name = "question_one" if question_number == 1 else "question_two"
        return getattr(self, field_name)

    def __str__(self):
        return f"Private verification details for {self.item}"


class VerificationChallenge(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="verification_attempts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="verification_attempts")
    claim = models.ForeignKey(
        Claim, on_delete=models.SET_NULL, blank=True, null=True, related_name="verification_challenges"
    )
    question = models.TextField()
    passed = models.BooleanField(default=False)
    verified_both = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        result = "passed" if self.passed else "failed"
        return f"Verification {result} for {self.item} by {self.user}"
