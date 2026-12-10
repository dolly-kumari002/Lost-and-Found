from django import forms
from django.conf import settings
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Claim, CustodyRecord, Handover, Item, ItemCategory, Location, PrivateDetail
from .image_processing import resize_and_clean_upload


class SignUpForm(UserCreationForm):
    first_name = forms.CharField(max_length=150, required=True)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        domain = email.rsplit("@", 1)[-1]
        if domain not in settings.COLLEGE_EMAIL_DOMAINS:
            allowed_domains = ", ".join(f"@{value}" for value in settings.COLLEGE_EMAIL_DOMAINS)
            raise forms.ValidationError(f"Use your college email address ({allowed_domains}).")
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class ActivationResendForm(forms.Form):
    email = forms.EmailField(label="College email address")


class ItemForm(forms.ModelForm):
    category = forms.ModelChoiceField(queryset=ItemCategory.objects.filter(is_active=True))
    location = forms.ModelChoiceField(queryset=Location.objects.filter(is_active=True))
    verification_question_one = forms.CharField(
        max_length=200,
        required=False,
        label="Private question 1",
        help_text="For found items, ask something only the owner is likely to know. Do not include the answer here.",
    )
    verification_answer_one = forms.CharField(
        min_length=3,
        required=False,
        label="Private answer 1",
        widget=forms.PasswordInput,
    )
    verification_question_two = forms.CharField(
        max_length=200,
        required=False,
        label="Private question 2",
    )
    verification_answer_two = forms.CharField(
        min_length=3,
        required=False,
        label="Private answer 2",
        widget=forms.PasswordInput,
    )

    class Meta:
        model = Item
        fields = ("title", "type", "category", "description", "location", "date_lost_found", "image")
        help_texts = {
            "title": "Use a general label. Found item titles are hidden publicly until the item is returned.",
            "description": "Keep it general. For found reports, this detail and photo are only shown to you and authorized campus staff.",
        }
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "date_lost_found": forms.DateInput(attrs={"type": "date"}),
            "image": forms.ClearableFileInput(attrs={"accept": "image/*", "capture": "environment"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].empty_label = "Choose a category"
        self.fields["location"].empty_label = "Choose a campus location"

    def clean_date_lost_found(self):
        from django.utils import timezone

        date_lost_found = self.cleaned_data["date_lost_found"]
        if date_lost_found > timezone.localdate():
            raise forms.ValidationError("The item date cannot be in the future.")
        return date_lost_found

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("type") == "found":
            required_fields = [
                "verification_question_one",
                "verification_answer_one",
                "verification_question_two",
                "verification_answer_two",
            ]
            for field_name in required_fields:
                if not cleaned_data.get(field_name):
                    self.add_error(field_name, "Both private questions and answers are required for found items.")
        return cleaned_data

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image:
            if image.size > 10 * 1024 * 1024:
                raise forms.ValidationError("Choose a photo smaller than 10 MB.")
            return resize_and_clean_upload(image)
        return image


class ClaimForm(forms.ModelForm):
    verification_answer_one = forms.CharField(
        min_length=3,
        label="Answer to private question 1",
        widget=forms.PasswordInput,
    )
    verification_answer_two = forms.CharField(
        min_length=3,
        label="Answer to private question 2",
        widget=forms.PasswordInput,
    )

    class Meta:
        model = Claim
        fields = ("message",)
        labels = {"message": "Ownership details"}
        widgets = {"message": forms.Textarea(attrs={"rows": 4, "placeholder": "Share details that help verify this is yours."})}

    def __init__(self, *args, verification_questions=(), **kwargs):
        super().__init__(*args, **kwargs)
        if verification_questions:
            self.fields["verification_answer_one"].label = verification_questions[0]
            self.fields["verification_answer_two"].label = verification_questions[1]


class PrivateDetailAdminForm(forms.ModelForm):
    answer_one = forms.CharField(required=False, widget=forms.PasswordInput, label="Private answer 1")
    answer_two = forms.CharField(required=False, widget=forms.PasswordInput, label="Private answer 2")

    class Meta:
        model = PrivateDetail
        fields = ("item", "question_one", "question_two")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["answer_one"].help_text = "Leave blank to keep the saved answer."
        self.fields["answer_two"].help_text = "Leave blank to keep the saved answer."
        if not self.instance.pk:
            self.fields["answer_one"].required = True
            self.fields["answer_two"].required = True
        found_items = Item.objects.filter(type="found")
        if self.instance.pk:
            found_items = found_items.filter(pk=self.instance.item_id)
        else:
            found_items = found_items.filter(private_detail__isnull=True)
        self.fields["item"].queryset = found_items

    def save(self, commit=True):
        private_detail = super().save(commit=False)
        answer_one = self.cleaned_data.get("answer_one")
        answer_two = self.cleaned_data.get("answer_two")
        if answer_one:
            private_detail.set_answer(1, answer_one)
        if answer_two:
            private_detail.set_answer(2, answer_two)
        if commit:
            private_detail.save()
        return private_detail


class HandoverAdminForm(forms.ModelForm):
    class Meta:
        model = Handover
        fields = ("item", "claim", "matched_lost_report", "location", "recipient_confirmation", "proof_image", "notes")
        labels = {"recipient_confirmation": "Recipient e-signature (type full name)"}
        help_texts = {
            "recipient_confirmation": "Enter the recipient's name as their sign-off, or attach a photo of signed handover proof.",
        }

    def clean_proof_image(self):
        proof_image = self.cleaned_data.get("proof_image")
        if proof_image:
            if proof_image.size > 10 * 1024 * 1024:
                raise forms.ValidationError("Choose a photo smaller than 10 MB.")
            return resize_and_clean_upload(proof_image)
        return proof_image


class CustodyRecordAdminForm(forms.ModelForm):
    event = forms.ChoiceField(choices=[("received", "Received"), ("moved", "Moved")])

    class Meta:
        model = CustodyRecord
        fields = ("item", "location", "event", "notes")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["item"].queryset = Item.objects.filter(type="found", status__in=("open", "claimed"))


class FoundItemSubmissionForm(forms.Form):
    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True),
        label="Campus Lost & Found location",
        empty_label="Choose where you handed it in",
    )
