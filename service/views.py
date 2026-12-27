from datetime import datetime, timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.db import transaction
from django.db.models import Q
from itertools import groupby

from .forms import (
    CustomerRegistrationForm,
    MotorcycleForm,
    AppointmentForm,
    ServiceRecordForm,
    ServiceCompletionForm
)

from .models import (
    Customer,
    Motorcycle,
    Appointment,
    ServiceRecord
)




# ==========================================
# HOME
# ==========================================

def home(request):
    return render(request, 'service/home.html')


# ==========================================
# CUSTOMER REGISTRATION
# ==========================================

def register(request):

    if request.method == 'POST':
        form = CustomerRegistrationForm(request.POST)

        if form.is_valid():

            user = User.objects.create_user(
                username=form.cleaned_data['username'],
                email=form.cleaned_data['email'],
                password=form.cleaned_data['password']
            )

            customer = form.save(commit=False)
            customer.user = user
            customer.save()

            return redirect('login')

    else:
        form = CustomerRegistrationForm()

    return render(
        request,
        'service/register.html',
        {'form': form}
    )


# ==========================================
# LOGIN
# ==========================================

def customer_login(request):

    if request.method == 'POST':

        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:
            login(request, user)
            return redirect('home')

        else:
            return render(request, 'service/login.html', {
                'error': 'Invalid username or password.'
            })

    return render(request, 'service/login.html')


# ==========================================
# LOGOUT
# ==========================================

def customer_logout(request):
    logout(request)
    return redirect('home')


# ==========================================
# DASHBOARD
# ==========================================

@login_required(login_url='login')
def customer_dashboard(request):

    if request.user.is_staff:
        return render(request, 'service/admin_dashboard.html')

    customer = Customer.objects.filter(
        user=request.user
    ).first()

    return render(request, 'service/dashboard.html', {
        'customer': customer
    })


# ==========================================
# CUSTOMER MOTORCYCLES
# ==========================================

@login_required(login_url='login')
def my_motorcycles(request):

    customer = Customer.objects.filter(
        user=request.user
    ).first()

    if customer:
        motorcycles = Motorcycle.objects.filter(
            customer=customer
        )
    else:
        motorcycles = Motorcycle.objects.none()

    return render(request, 'service/my_motorcycles.html', {
        'motorcycles': motorcycles
    })


@login_required(login_url='login')
def add_motorcycle(request):

    customer = Customer.objects.filter(
        user=request.user
    ).first()

    if not customer:
        return redirect('dashboard')

    if request.method == 'POST':
        form = MotorcycleForm(request.POST)

        if form.is_valid():
            motorcycle = form.save(commit=False)
            motorcycle.customer = customer
            motorcycle.save()

            return redirect('my_motorcycles')

    else:
        form = MotorcycleForm()

    return render(request, 'service/add_motorcycle.html', {
        'form': form
    })


# ==========================================
# BOOK APPOINTMENT
# ==========================================

@login_required(login_url='login')
def book_appointment(request):

    if request.user.is_staff:
        return redirect('dashboard')

    # Expire old pending appointments before checking availability
    expire_overdue_appointments()

    customer = Customer.objects.filter(
        user=request.user
    ).first()

    if not customer:
        return redirect('dashboard')

    motorcycles = Motorcycle.objects.filter(
        customer=customer
    )

    if request.method == 'POST':
        form = AppointmentForm(request.POST)

        form.fields['motorcycle'].queryset = motorcycles

        if form.is_valid():
            appointment = form.save(commit=False)
            appointment.save()

            return redirect('my_appointments')

    else:
        form = AppointmentForm()
        form.fields['motorcycle'].queryset = motorcycles

    return render(request, 'service/book_appointment.html', {
        'form': form
    })



# ==========================================
# CUSTOMER APPOINTMENTS
# ==========================================

@login_required(login_url='login')
def my_appointments(request):

    expire_overdue_appointments()

    customer = Customer.objects.filter(
        user=request.user
    ).first()

    if customer:
        appointments = Appointment.objects.filter(
            motorcycle__customer=customer
        ).select_related(
            'motorcycle',
            'servicerecord'
        ).order_by(
            '-appointment_date',
            '-appointment_time'
        )

        # Prepare customer-facing appointment status.
        for appointment in appointments:

            service_record = getattr(
                appointment,
                'servicerecord',
                None
            )

            appointment.service_record_for_display = service_record

            if (
                appointment.status == 'confirmed'
                and service_record
                and service_record.status == 'in_progress'
            ):
                appointment.display_status = 'In Progress'
                appointment.display_status_class = 'in-progress'

            else:
                appointment.display_status = appointment.get_status_display()
                appointment.display_status_class = appointment.status

            # Cancellation is available only before servicing starts.
            appointment.can_cancel = (
                appointment.status in ['pending', 'confirmed']
                and not (
                    service_record
                    and service_record.status in ['in_progress', 'completed']
                )
            )

    else:
        appointments = Appointment.objects.none()

    return render(request, 'service/my_appointments.html', {
        'appointments': appointments
    })




# ==========================================
# CUSTOMER CANCEL APPOINTMENT
# ==========================================

@login_required(login_url='login')
def cancel_appointment(request, appointment_id):

    if request.user.is_staff:
        return redirect('dashboard')

    if request.method != 'POST':
        return redirect('my_appointments')

    customer = Customer.objects.filter(
        user=request.user
    ).first()

    if not customer:
        return redirect('dashboard')

    with transaction.atomic():

        appointment = get_object_or_404(
            Appointment.objects.select_for_update(),
            id=appointment_id,
            motorcycle__customer=customer
        )

        if appointment.status not in ['pending', 'confirmed']:
            return redirect('my_appointments')

        # Check whether servicing has started
        service_record = ServiceRecord.objects.filter(
            appointment=appointment
        ).first()

        if service_record and service_record.status in [
            'in_progress',
            'completed'
        ]:
            return redirect('my_appointments')

        appointment.status = 'cancelled'
        appointment.save(update_fields=['status'])

    return redirect('my_appointments')


# ==========================================
# AUTOMATIC APPOINTMENT EXPIRY
# ==========================================

def expire_overdue_appointments():

    now = timezone.localtime()
    current_timezone = timezone.get_current_timezone()

    pending_appointments = Appointment.objects.filter(
        status='pending'
    ).only(
        'id',
        'appointment_date',
        'appointment_time'
    )

    expired_ids = []

    for appointment in pending_appointments:

        # Each appointment slot lasts one hour
        appointment_end = (
            datetime.combine(
                appointment.appointment_date,
                appointment.appointment_time
            ) + timedelta(hours=1)
        )

        appointment_end = timezone.make_aware(
            appointment_end,
            current_timezone
        )

        if appointment_end <= now:
            expired_ids.append(appointment.id)

    if expired_ids:
        Appointment.objects.filter(
            id__in=expired_ids,
            status='pending'
        ).update(status='expired')



# ==========================================
# CUSTOMER SERVICE HISTORY
# ==========================================

@login_required(login_url='login')
def service_history(request):

    customer = Customer.objects.filter(
        user=request.user
    ).first()

    if customer:
        records = ServiceRecord.objects.select_related(
            'motorcycle',
            'motorcycle__customer'
        ).filter(
            motorcycle__customer=customer,
            status='completed'
        ).order_by(
            '-service_date',
            '-created_at'
        )
    else:
        records = ServiceRecord.objects.none()

    return render(
        request,
        'service/service_history.html',
        {'records': records}
    )

# ==========================================
# ADMIN APPOINTMENTS
# ==========================================

@login_required(login_url='login')
def admin_appointments(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    expire_overdue_appointments()

    today = timezone.localdate()

    today_appointments = Appointment.objects.select_related(
        'motorcycle',
        'motorcycle__customer'
    ).filter(
        appointment_date=today
    ).order_by('appointment_time')

    upcoming_appointments = Appointment.objects.select_related(
        'motorcycle',
        'motorcycle__customer'
    ).filter(
        appointment_date__gt=today
    ).order_by('appointment_date', 'appointment_time')

    past_appointments = Appointment.objects.select_related(
        'motorcycle',
        'motorcycle__customer'
    ).filter(
        appointment_date__lt=today
    ).order_by('-appointment_date', '-appointment_time')

    return render(
        request,
        'service/admin_appointments.html',
        {
            'today_appointments': today_appointments,
            'upcoming_appointments': upcoming_appointments,
            'past_appointments': past_appointments,
        }
    )


# ==========================================
# ADMIN APPOINTMENT STATUS UPDATE
# ==========================================

@login_required(login_url='login')
def update_appointment_status(request, appointment_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method != 'POST':
        return redirect('admin_appointments')

    expire_overdue_appointments()

    with transaction.atomic():

        appointment = get_object_or_404(
            Appointment.objects.select_for_update(),
            id=appointment_id
        )

        new_status = request.POST.get('status')

        service_record = ServiceRecord.objects.filter(
            appointment=appointment
        ).first()

        if appointment.status == 'pending':

            allowed_statuses = ['confirmed', 'cancelled']

        elif appointment.status == 'confirmed':

            # Do not allow cancellation once servicing starts.
            if service_record and service_record.status in [
                'in_progress',
                'completed'
            ]:
                return redirect('admin_appointments')

            allowed_statuses = ['cancelled']

        else:
            allowed_statuses = []

        if new_status not in allowed_statuses:
            return redirect('admin_appointments')

        appointment.status = new_status
        appointment.save(update_fields=['status'])

    return redirect('admin_appointments')


# ==========================================
# ADMIN CURRENT SERVICE RECORDS
# ==========================================

@login_required(login_url='login')
def admin_service_records(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    records = ServiceRecord.objects.select_related(
        'motorcycle',
        'motorcycle__customer',
        'appointment'
    ).filter(
        status__in=['pending', 'in_progress']
    ).filter(
        Q(appointment__isnull=True) |
        Q(appointment__status='confirmed')
    ).order_by(
        '-service_date',
        '-created_at'
    )

    return render(
        request,
        'service/admin_service_records.html',
        {'records': records}
    )


# ==========================================
# ADMIN SERVICE RECORD HISTORY
# ==========================================

@login_required(login_url='login')
def admin_service_record_history(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    records = ServiceRecord.objects.select_related(
        'motorcycle',
        'motorcycle__customer',
        'appointment'
    ).filter(
        status='completed'
    ).exclude(
        appointment__status='cancelled'
    )

    # Search by customer name or motorcycle registration.
    search_query = request.GET.get('search', '').strip()

    if search_query:
        records = records.filter(
            Q(motorcycle__customer__name__icontains=search_query) |
            Q(motorcycle__registration_number__icontains=search_query) |
            Q(walkin_customer_name__icontains=search_query) |
            Q(walkin_registration_number__icontains=search_query)
        )

    # Date filters
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')

    if start_date:
        records = records.filter(
            service_date__gte=start_date
        )

    if end_date:
        records = records.filter(
            service_date__lte=end_date
        )

    # Newest service date first.
    records = records.order_by(
        '-service_date',
        '-created_at'
    )

    # Group completed records by service date.
    grouped_records = []

    for service_date, date_records in groupby(
        records,
        key=lambda record: record.service_date
    ):

        grouped_records.append({
            'date': service_date,
            'records': list(date_records)
        })

    return render(
        request,
        'service/admin_service_record_history.html',
        {
            'grouped_records': grouped_records,
            'search_query': search_query,
            'start_date': start_date,
            'end_date': end_date,
        }
    )



# ==========================================
# ADD SERVICE RECORD
# ==========================================

@login_required(login_url='login')
def add_service_record(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method == 'POST':

        form = ServiceRecordForm(request.POST)

        if form.is_valid():

            appointment = form.cleaned_data.get('appointment')

            with transaction.atomic():

                if appointment:

                    appointment = Appointment.objects.select_for_update().get(
                        pk=appointment.pk
                    )

                    if appointment.status != 'confirmed':

                        form.add_error(
                            'appointment',
                            'This appointment is no longer confirmed.'
                        )

                    elif ServiceRecord.objects.filter(
                        appointment=appointment
                    ).exists():

                        form.add_error(
                            'appointment',
                            'A service record already exists for this appointment.'
                        )

                if not form.errors:
                    form.save()
                    return redirect('admin_service_records')

    else:
        form = ServiceRecordForm()

    return render(
        request,
        'service/add_service_record.html',
        {'form': form}
    )

# ==========================================
# EDIT SERVICE RECORD
# ==========================================

@login_required(login_url='login')
def edit_service_record(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    record = get_object_or_404(
        ServiceRecord,
        id=record_id
    )

    if record.status not in ['pending', 'in_progress']:
        return redirect('admin_service_records')

    if record.appointment and record.appointment.status != 'confirmed':
        return redirect('admin_service_records')

    error = None

    if request.method == 'POST':

        with transaction.atomic():

            appointment = None

            if record.appointment_id:
                appointment = Appointment.objects.select_for_update().filter(
                    pk=record.appointment_id
                ).first()

            record = get_object_or_404(
                ServiceRecord.objects.select_for_update(),
                id=record_id
            )

            if record.status not in ['pending', 'in_progress']:
                return redirect('admin_service_records')

            if record.appointment_id:
                if not appointment or appointment.status != 'confirmed':
                    return redirect('admin_service_records')

            estimated_time = request.POST.get(
                'estimated_time', ''
            ).strip()

            if len(estimated_time) > 50:
                error = 'Estimated time cannot exceed 50 characters.'

            else:
                record.estimated_time = estimated_time
                record.save(update_fields=['estimated_time'])

                return redirect('admin_service_records')

    return render(
        request,
        'service/edit_service_record.html',
        {
            'record': record,
            'error': error
        }
    )


# ==========================================
# DELETE SERVICE RECORD
# ==========================================

@login_required(login_url='login')
def delete_service_record(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method != 'POST':
        return redirect('admin_service_records')

    with transaction.atomic():

        record = get_object_or_404(
            ServiceRecord,
            id=record_id
        )

        appointment = None

        if record.appointment_id:
            appointment = Appointment.objects.select_for_update().filter(
                pk=record.appointment_id
            ).first()

        record = get_object_or_404(
            ServiceRecord.objects.select_for_update(),
            id=record_id
        )

        if record.status not in ['pending', 'in_progress']:
            return redirect('admin_service_records')

        if record.appointment_id:
            if not appointment or appointment.status != 'confirmed':
                return redirect('admin_service_records')

        record.delete()

    return redirect('admin_service_records')

# ==========================================
# UPDATE SERVICE STATUS
# ==========================================

@login_required(login_url='login')
def update_service_status(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method != 'POST':
        return redirect('admin_service_records')

    # Find the record first to identify its appointment.
    initial_record = get_object_or_404(
        ServiceRecord,
        id=record_id
    )

    with transaction.atomic():

        appointment = None

        # Lock the appointment first to protect against
        # simultaneous customer cancellation.
        if initial_record.appointment_id:

            appointment = Appointment.objects.select_for_update().filter(
                pk=initial_record.appointment_id
            ).first()

        record = get_object_or_404(
            ServiceRecord.objects.select_for_update(),
            id=record_id
        )

        # Do not allow management if the appointment
        # is no longer confirmed.
        if record.appointment_id:

            if not appointment or appointment.status != 'confirmed':
                return redirect('admin_service_records')

        new_status = request.POST.get('status')

        # Only Pending -> In Progress is allowed here.
        if record.status == 'pending' and new_status == 'in_progress':

            record.status = 'in_progress'
            record.save(update_fields=['status'])

        # Do not allow direct completion or reopening.
        else:
            return redirect('admin_service_records')

    return redirect('admin_service_records')

# ==========================================
# COMPLETE SERVICE RECORD
# ==========================================

@login_required(login_url='login')
def complete_service_record(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    initial_record = get_object_or_404(
        ServiceRecord,
        id=record_id
    )

    # Only In Progress records can be completed.
    if initial_record.status != 'in_progress':
        return redirect('admin_service_records')

    # Check appointment status before displaying the form.
    if initial_record.appointment_id:
        if initial_record.appointment.status != 'confirmed':
            return redirect('admin_service_records')

    if request.method == 'POST':

        with transaction.atomic():

            appointment = None

            if initial_record.appointment_id:
                appointment = Appointment.objects.select_for_update().filter(
                    pk=initial_record.appointment_id
                ).first()

            record = get_object_or_404(
                ServiceRecord.objects.select_for_update(),
                id=record_id
            )

            # Check the status again inside the transaction.
            if record.status != 'in_progress':
                return redirect('admin_service_records')

            if record.appointment_id:
                if not appointment or appointment.status != 'confirmed':
                    return redirect('admin_service_records')

            form = ServiceCompletionForm(
                request.POST,
                instance=record
            )

            if form.is_valid():

                completed_record = form.save(commit=False)
                completed_record.status = 'completed'
                completed_record.save()

                # Complete the linked appointment as well.
                if appointment:
                    appointment.status = 'completed'
                    appointment.save(update_fields=['status'])

                return redirect('admin_service_record_history')

    else:
        form = ServiceCompletionForm(instance=initial_record)

    return render(
        request,
        'service/complete_service_record.html',
        {
            'form': form,
            'record': initial_record
        }
    )