"""Forms for the student portal extensions."""

from django import forms

from academics.models import Programme, SchoolClass, Student, Term
from core.uploads import document_upload_validator
from finance.models import Invoice

from .models import (
    BankReferral,
    DetailChangeRequest,
    DocumentRequest,
    EmergencyContact,
    EmploymentApplication,
    EvaluationForm,
    EvaluationQuestion,
    GatewayOption,
    MealEligibility,
    MissingPaymentSearch,
    ProofOfPayment,
    QuickLink,
    ResidenceApplication,
    ResidenceRequest,
    StudentTask,
)


class StudentTaskForm(forms.ModelForm):
    class Meta:
        model = StudentTask
        fields = (
            "title", "description", "kind", "audience", "programme", "school_class",
            "student", "due_date", "link", "priority",
        )
        widgets = {"due_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["programme"].queryset = Programme.objects.all()
        self.fields["school_class"].queryset = SchoolClass.objects.all()
        self.fields["student"].queryset = Student.objects.select_related("user")


class QuickLinkForm(forms.ModelForm):
    class Meta:
        model = QuickLink
        fields = ("title", "description", "category", "url", "file", "is_active", "sort_order")


class ProofOfPaymentForm(forms.ModelForm):
    class Meta:
        model = ProofOfPayment
        fields = ("invoice", "reference", "amount", "paid_on", "bank", "file")
        widgets = {"paid_on": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, student=None, **kwargs):
        super().__init__(*args, **kwargs)
        if student is not None:
            self.fields["invoice"].queryset = Invoice.objects.filter(student=student)


class MissingPaymentSearchForm(forms.ModelForm):
    class Meta:
        model = MissingPaymentSearch
        fields = ("reference", "paid_on", "amount", "invoice", "note")
        widgets = {"paid_on": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, student=None, **kwargs):
        super().__init__(*args, **kwargs)
        if student is not None:
            self.fields["invoice"].queryset = Invoice.objects.filter(student=student)


class GatewayOptionForm(forms.ModelForm):
    class Meta:
        model = GatewayOption
        fields = ("code", "label", "enabled", "instructions")


class EvaluationFormForm(forms.ModelForm):
    class Meta:
        model = EvaluationForm
        fields = ("title", "description", "course", "lecturer", "term", "is_active", "closes_at")
        widgets = {"closes_at": forms.DateTimeInput(attrs={"type": "datetime-local"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["term"].queryset = Term.objects.all()


class EvaluationQuestionForm(forms.ModelForm):
    class Meta:
        model = EvaluationQuestion
        fields = ("text", "kind", "scale_max", "required", "sort_order")


class DocumentRequestForm(forms.ModelForm):
    class Meta:
        model = DocumentRequest
        fields = ("kind", "delivery", "note")


class ResidenceApplicationForm(forms.ModelForm):
    class Meta:
        model = ResidenceApplication
        fields = ("hostel_preference", "room_type", "preferred_from", "preferences", "note")
        widgets = {"preferred_from": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from boarding.models import Hostel

        self.fields["hostel_preference"].queryset = Hostel.objects.filter(is_active=True)


class ResidenceRequestForm(forms.ModelForm):
    class Meta:
        model = ResidenceRequest
        fields = ("kind", "application", "reason")

    def __init__(self, *args, student=None, **kwargs):
        super().__init__(*args, **kwargs)
        if student is not None:
            self.fields["application"].queryset = ResidenceApplication.objects.filter(student=student)


class EmergencyContactForm(forms.ModelForm):
    class Meta:
        model = EmergencyContact
        fields = ("label", "phone", "detail", "is_active", "sort_order")


class DetailChangeRequestForm(forms.ModelForm):
    class Meta:
        model = DetailChangeRequest
        fields = ("field", "current_value", "proposed_value", "document")


class BankReferralForm(forms.ModelForm):
    class Meta:
        model = BankReferral
        fields = ("partner", "note")


class EmploymentApplicationForm(forms.ModelForm):
    class Meta:
        model = EmploymentApplication
        fields = ("title", "employer", "detail")


class MealEligibilityForm(forms.ModelForm):
    class Meta:
        model = MealEligibility
        fields = ("student", "eligible", "valid_until")
        widgets = {"valid_until": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["student"].queryset = Student.objects.select_related("user")


class SupportingDocumentForm(forms.Form):
    """A small upload form reused by staff workflows."""

    document = forms.FileField(validators=[document_upload_validator], required=False)
