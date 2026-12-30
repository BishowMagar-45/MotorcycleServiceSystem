from django import forms
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import time
from django.forms import inlineformset_factory, BaseInlineFormSet

from .models import (
    Customer,
    Motorcycle,
    Appointment,
    ServiceRecord,
    SparePart,
    ServicePart,
)


# ==========================================
# CUSTOMER REGISTRATION FORM
# ==========================================

class CustomerRegistrationForm(forms.ModelForm):

    username = forms.CharField(max_length=150)

    password = forms.CharField(
        widget=forms.PasswordInput
    )

    confirm_password = forms.CharField(
        widget=forms.PasswordInput
    )

    class Meta:
        model = Customer
        fields = ['name', 'email', 'phone', 'address']

    def clean_username(self):
        username = self.cleaned_data['username']

        if User.objects.filter(username=username).exists():
            raise forms.ValidationError(
                "Username already exists."
            )

        return username

    def clean(self):
        cleaned_data = super().clean()

        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password and confirm_password and password != confirm_password:
            self.add_error(
                'confirm_password',
                'Passwords do not match.'
            )

        return cleaned_data


# ==========================================
# MOTORCYCLE FORM
# ==========================================

class MotorcycleForm(forms.ModelForm):

    class Meta:
        model = Motorcycle
        fields = [
            'registration_number',
            'brand',
            'model',
            'engine_number',
            'current_km'
        ]


# ==========================================
# APPOINTMENT SLOTS
# ==========================================

APPOINTMENT_SLOTS = [
    (time(10, 0), '10:00 AM - 11:00 AM'),
    (time(11, 0), '11:00 AM - 12:00 PM'),
    (time(12, 0), '12:00 PM - 1:00 PM'),
    (time(13, 0), '1:00 PM - 2:00 PM'),
    (time(14, 0), '2:00 PM - 3:00 PM'),
    (time(15, 0), '3:00 PM - 4:00 PM'),
    (time(16, 0), '4:00 PM - 5:00 PM'),
]


# ==========================================
# APPOINTMENT FORM
# ==========================================

class AppointmentForm(forms.ModelForm):

    appointment_time = forms.TypedChoiceField(
        choices=APPOINTMENT_SLOTS,
        coerce=lambda value: time.fromisoformat(value),
        label="Appointment Time",
        empty_value=None
    )

    class Meta:
        model = Appointment

        fields = [
            'motorcycle',
            'appointment_date',
            'appointment_time',
            'problem_description'
        ]

        widgets = {
            'appointment_date': forms.DateInput(
                attrs={
                    'type': 'date',
                    'min': timezone.localdate().isoformat()
                }
            ),

            'problem_description': forms.Textarea(
                attrs={'rows': 4}
            ),
        }

    def clean_appointment_date(self):
        appointment_date = self.cleaned_data.get(
            'appointment_date'
        )

        if appointment_date and appointment_date < timezone.localdate():
            raise forms.ValidationError(
                "You cannot book an appointment for a past date."
            )

        return appointment_date

    def clean_appointment_time(self):
        appointment_time = self.cleaned_data.get(
            'appointment_time'
        )

        appointment_date = self.cleaned_data.get(
            'appointment_date'
        )

        motorcycle = self.cleaned_data.get('motorcycle')

        if not appointment_time or not appointment_date or not motorcycle:
            return appointment_time

        now = timezone.localtime()

        current_minutes = now.hour * 60 + now.minute

        selected_minutes = (
            appointment_time.hour * 60
            + appointment_time.minute
        )

        if (
            appointment_date == now.date()
            and selected_minutes <= current_minutes
        ):
            raise forms.ValidationError(
                "This appointment time has already passed. "
                "Please select a future time."
            )

        existing_appointments = Appointment.objects.filter(
            motorcycle=motorcycle,
            appointment_date=appointment_date,
            appointment_time=appointment_time,
            status__in=['pending', 'confirmed']
        )

        if self.instance.pk:
            existing_appointments = existing_appointments.exclude(
                pk=self.instance.pk
            )

        if existing_appointments.exists():
            raise forms.ValidationError(
                "This motorcycle already has an active appointment "
                "for this date and time."
            )

        slot_count = Appointment.objects.filter(
            appointment_date=appointment_date,
            appointment_time=appointment_time,
            status__in=['pending', 'confirmed']
        ).exclude(
            pk=self.instance.pk
        ).count()

        if slot_count >= 2:
            raise forms.ValidationError(
                "This appointment slot is full. "
                "Please select another time."
            )

        return appointment_time



# ==========================================
# SERVICE RECORD FORM - INITIAL CREATION
# ==========================================

class ServiceRecordForm(forms.ModelForm):

    service_mode = forms.ChoiceField(
        choices=[
            ('appointment', 'Appointment Based'),
            ('walk_in', 'Walk-in Service')
        ],
        label="Service Source"
    )

    appointment = forms.ModelChoiceField(
        queryset=Appointment.objects.none(),
        required=False,
        empty_label="Select a confirmed appointment"
    )

    walkin_customer_name = forms.CharField(
        max_length=100,
        required=False,
        label="Customer Name"
    )

    walkin_customer_phone = forms.CharField(
        max_length=20,
        required=False,
        label="Customer Phone"
    )

    walkin_registration_number = forms.CharField(
        max_length=20,
        required=False,
        label="Motorcycle Registration Number"
    )

    walkin_brand = forms.CharField(
        max_length=50,
        required=False,
        label="Motorcycle Brand"
    )

    walkin_model = forms.CharField(
        max_length=100,
        required=False,
        label="Motorcycle Model"
    )

    class Meta:
        model = ServiceRecord
        fields = [
            'estimated_time',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        existing_appointments = ServiceRecord.objects.exclude(
            appointment__isnull=True
        ).values_list(
            'appointment_id',
            flat=True
        )

        self.fields['appointment'].queryset = (
            Appointment.objects.filter(
                status='confirmed',
                appointment_date=timezone.localdate()
            ).exclude(
                id__in=existing_appointments
            ).select_related(
                'motorcycle',
                'motorcycle__customer'
            )
        )

        self.initial['service_mode'] = 'appointment'

    def clean(self):
        cleaned_data = super().clean()

        service_mode = cleaned_data.get('service_mode')
        appointment = cleaned_data.get('appointment')

        if service_mode == 'appointment':

            if not appointment:
                self.add_error(
                    'appointment',
                    'Please select a confirmed appointment.'
                )

            else:
                if appointment.status != 'confirmed':
                    self.add_error(
                        'appointment',
                        'Only confirmed appointments can be selected.'
                    )

                if ServiceRecord.objects.filter(
                    appointment=appointment
                ).exists():
                    self.add_error(
                        'appointment',
                        'A service record already exists for this appointment.'
                    )

        elif service_mode == 'walk_in':

            required_fields = [
                'walkin_customer_name',
                'walkin_customer_phone',
                'walkin_registration_number',
                'walkin_brand',
                'walkin_model',
            ]

            for field in required_fields:
                if not cleaned_data.get(field):
                    self.add_error(
                        field,
                        'This field is required for walk-in servicing.'
                    )

        return cleaned_data

    def save(self, commit=True):

        record = super().save(commit=False)

        service_mode = self.cleaned_data['service_mode']

        if service_mode == 'appointment':

            appointment = self.cleaned_data['appointment']

            record.appointment = appointment
            record.motorcycle = appointment.motorcycle

            record.walkin_customer_name = ''
            record.walkin_customer_phone = ''
            record.walkin_registration_number = ''
            record.walkin_brand = ''
            record.walkin_model = ''

        else:

            record.appointment = None
            record.motorcycle = None

            record.walkin_customer_name = (
                self.cleaned_data['walkin_customer_name']
            )

            record.walkin_customer_phone = (
                self.cleaned_data['walkin_customer_phone']
            )

            record.walkin_registration_number = (
                self.cleaned_data['walkin_registration_number']
            )

            record.walkin_brand = (
                self.cleaned_data['walkin_brand']
            )

            record.walkin_model = (
                self.cleaned_data['walkin_model']
            )

        if not record.pk:
            record.status = 'pending'

        if commit:
            record.save()
            self.save_m2m()

        return record


# ==========================================
# SERVICE COMPLETION FORM
# ==========================================

class ServiceCompletionForm(forms.ModelForm):

    # Labour charge is entered separately from ServiceRecord.service_cost.
    # It will be stored in the Invoice model later.
    labor_charge = forms.DecimalField(
        min_value=0,
        max_digits=10,
        decimal_places=2,
        required=True,
        error_messages={
            'min_value': 'Labour charge cannot be negative.',
            'required': 'Please enter the labour charge.',
        }
    )

    class Meta:
        model = ServiceRecord

        fields = [
            'service_type',
            'problem_found',
            'work_performed',
        ]

        widgets = {
            'problem_found': forms.Textarea(
                attrs={'rows': 3}
            ),
            'work_performed': forms.Textarea(
                attrs={'rows': 3}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['service_type'].required = True
        self.fields['problem_found'].required = True
        self.fields['work_performed'].required = True


# ==========================================
# SERVICE PART FORM
# ==========================================

class ServicePartForm(forms.ModelForm):

    quantity_used = forms.IntegerField(
        min_value=1,
        required=True,
        error_messages={
            'min_value': 'Quantity must be at least 1.',
            'required': 'Please enter the quantity used.',
        }
    )

    class Meta:
        model = ServicePart

        # Unit price is intentionally excluded.
        # The server will obtain the actual selling price
        # from the SparePart database record.
        fields = [
            'spare_part',
            'quantity_used',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Only active spare parts can be selected.
        self.fields['spare_part'].queryset = SparePart.objects.filter(
            is_active=True
        ).order_by('name')


# ==========================================
# SERVICE PART FORMSET
# ==========================================

class BaseServicePartFormSet(BaseInlineFormSet):

    def clean(self):
        super().clean()

        selected_parts = set()

        for form in self.forms:

            if not hasattr(form, 'cleaned_data'):
                continue

            # Ignore empty forms and forms marked for deletion.
            if form.cleaned_data.get('DELETE', False):
                continue

            spare_part = form.cleaned_data.get('spare_part')

            if not spare_part:
                continue

            # Prevent selecting the same spare part twice.
            if spare_part.id in selected_parts:
                raise forms.ValidationError(
                    'The same spare part cannot be added more than once.'
                )

            selected_parts.add(spare_part.id)


# ==========================================
# SERVICE PART INLINE FORMSET
# ==========================================

ServicePartFormSet = inlineformset_factory(
    ServiceRecord,
    ServicePart,
    form=ServicePartForm,
    formset=BaseServicePartFormSet,
    fields=['spare_part', 'quantity_used'],
    extra=1,
    can_delete=True,
    min_num=0,
    validate_min=False,
)

# ==========================================
# SPARE PART FORM
# ==========================================

class SparePartForm(forms.ModelForm):

    class Meta:
        model = SparePart

        fields = [
            'name',
            'part_number',
            'brand',
            'category',
            'description',
            'purchase_price',
            'unit_price',
            'minimum_stock_level',
        ]

        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }

    def clean_part_number(self):
        part_number = self.cleaned_data['part_number'].strip().upper()

        existing_part = SparePart.objects.filter(
            part_number__iexact=part_number
        ).exclude(
            pk=self.instance.pk
        )

        if existing_part.exists():
            raise forms.ValidationError(
                "A spare part with this part number already exists."
            )

        return part_number


# ==========================================
# STOCK IN FORM
# ==========================================

class StockInForm(forms.Form):

    spare_part = forms.ModelChoiceField(
        queryset=SparePart.objects.all(),
        empty_label="Select Spare Part"
    )

    quantity = forms.IntegerField(
        min_value=1,
        error_messages={
            'min_value': 'Quantity must be at least 1.',
            'required': 'Please enter the quantity received.',
        }
    )

    reason = forms.CharField(
        required=True,
        max_length=500,
        widget=forms.Textarea(attrs={
            'rows': 3,
            'placeholder': 'Example: New purchase from supplier'
        })
    )



# ==========================================
# STOCK ADJUSTMENT FORM
# ==========================================

class StockAdjustmentForm(forms.Form):

    ADJUSTMENT_CHOICES = [
        ('increase', 'Increase Stock'),
        ('decrease', 'Decrease Stock'),
    ]

    spare_part = forms.ModelChoiceField(
        queryset=SparePart.objects.all(),
        empty_label="Select Spare Part"
    )

    adjustment_type = forms.ChoiceField(
        choices=ADJUSTMENT_CHOICES
    )

    quantity = forms.IntegerField(
        min_value=1,
        error_messages={
            'min_value': 'Quantity must be at least 1.',
            'required': 'Please enter the adjustment quantity.',
        }
    )

    reason = forms.CharField(
        required=True,
        max_length=500,
        widget=forms.Textarea(attrs={
            'rows': 3,
            'placeholder': 'Example: 2 units damaged during storage'
        })
    )

    def clean_reason(self):
        reason = self.cleaned_data['reason'].strip()

        if not reason:
            raise forms.ValidationError(
                'Please provide a reason for the stock adjustment.'
            )

        return reason


# ==========================================
# SERVICE BILL REVIEW FORM
# ==========================================

class ServiceBillReviewForm(forms.Form):

    extra_charge = forms.DecimalField(
        min_value=0,
        max_digits=10,
        decimal_places=2,
        required=True,
        initial=0,
        label="Additional Charge",
        error_messages={
            'min_value': 'Additional charge cannot be negative.',
            'required': 'Please enter the additional charge.',
        }
    )

    extra_charge_description = forms.CharField(
        max_length=255,
        required=False,
        label="Reason for Additional Charge",
        widget=forms.Textarea(attrs={
            'rows': 3,
            'placeholder': 'Example: Additional repair work'
        })
    )

    def clean(self):
        cleaned_data = super().clean()

        extra_charge = cleaned_data.get('extra_charge')
        description = cleaned_data.get(
            'extra_charge_description'
        )

        if extra_charge and extra_charge > 0:

            if not description or not description.strip():
                self.add_error(
                    'extra_charge_description',
                    'Please provide a reason for the additional charge.'
                )

        if description:
            cleaned_data['extra_charge_description'] = description.strip()

        return cleaned_data
