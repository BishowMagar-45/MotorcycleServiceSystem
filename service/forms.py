
from django import forms
from django.contrib.auth.models import User
from .models import Customer, Motorcycle, Appointment, ServiceRecord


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
            raise forms.ValidationError("Username already exists.")

        return username

    def clean(self):
        cleaned_data = super().clean()

        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', 'Passwords do not match.')

        return cleaned_data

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

class AppointmentForm(forms.ModelForm):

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
                attrs={'type': 'date'}
            ),

            'appointment_time': forms.TimeInput(
                attrs={'type': 'time'}
            ),

            'problem_description': forms.Textarea(
                attrs={'rows': 4}
            ),
        }

class ServiceRecordForm(forms.ModelForm):

    class Meta:
        model = ServiceRecord
        fields = [
            'motorcycle',
            'appointment',
            'service_type',
            'problem_found',
            'work_performed',
            'service_cost',
            'estimated_time',
            'status'
        ]

        widgets = {
            'problem_found': forms.Textarea(attrs={'rows': 3}),
            'work_performed': forms.Textarea(attrs={'rows': 3}),
        }