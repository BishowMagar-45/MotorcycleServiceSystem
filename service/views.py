from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.models import User
from .forms import CustomerRegistrationForm, MotorcycleForm, AppointmentForm, ServiceRecordForm
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from .models import Customer, Motorcycle, Appointment, ServiceRecord

# Create your views here.

def home(request):
    return render(request, 'service/home.html')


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

            return render(
                request,
                'service/register.html',
                {'form': CustomerRegistrationForm(),
                 'success': True}
            )

    else:
        form = CustomerRegistrationForm()

    return render(
        request,
        'service/register.html',
        {'form': form}
    )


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


def customer_logout(request):
    logout(request)
    return redirect('home')


@login_required(login_url='login')
def customer_dashboard(request):
    customer = Customer.objects.filter(user=request.user).first()

    return render(request, 'service/dashboard.html', {
        'customer': customer
    })


@login_required(login_url='login')
def my_motorcycles(request):

    customer = Customer.objects.filter(user=request.user).first()

    if customer:
        motorcycles = Motorcycle.objects.filter(customer=customer)
    else:
        motorcycles = Motorcycle.objects.none()

    return render(request, 'service/my_motorcycles.html', {
        'motorcycles': motorcycles
    })

@login_required(login_url='login')
def add_motorcycle(request):

    customer = Customer.objects.filter(user=request.user).first()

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

@login_required(login_url='login')
def book_appointment(request):

    customer = Customer.objects.filter(user=request.user).first()

    if not customer:
        return redirect('dashboard')

    # Get only motorcycles belonging to this customer
    motorcycles = Motorcycle.objects.filter(customer=customer)

    if request.method == 'POST':
        form = AppointmentForm(request.POST)

        # Restrict motorcycle choices to the logged-in customer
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

@login_required(login_url='login')
def my_appointments(request):

    customer = Customer.objects.filter(user=request.user).first()

    if customer:
        appointments = Appointment.objects.filter(
            motorcycle__customer=customer
        ).order_by('-appointment_date', '-appointment_time')
    else:
        appointments = Appointment.objects.none()

    return render(request, 'service/my_appointments.html', {
        'appointments': appointments
    })


@login_required(login_url='login')
def service_history(request):
    customer = Customer.objects.filter(user=request.user).first()

    if customer:
        records = ServiceRecord.objects.filter(
            motorcycle__customer=customer
        ).order_by('-created_at')
    else:
        records = ServiceRecord.objects.none()

    return render(
        request,
        'service/service_history.html',
        {'records': records}
    )

# Admin appointment view
@login_required(login_url='login')
def admin_appointments(request):

    # Allow only admin/staff users
    if not request.user.is_staff:
        return redirect('dashboard')

    appointments = Appointment.objects.select_related(
        'motorcycle',
        'motorcycle__customer'
    ).order_by('-appointment_date', '-appointment_time')

    return render(
        request,
        'service/admin_appointments.html',
        {'appointments': appointments}
    )

# Admin appointment status update view
@login_required(login_url='login')
def update_appointment_status(request, appointment_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method == 'POST':
        appointment = get_object_or_404(
            Appointment,
            id=appointment_id
        )

        new_status = request.POST.get('status')

        if new_status in ['confirmed', 'cancelled']:
            appointment.status = new_status
            appointment.save()

    return redirect('admin_appointments')

# Admin service record view
@login_required(login_url='login')
def admin_service_records(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    records = ServiceRecord.objects.select_related(
        'motorcycle',
        'motorcycle__customer'
    ).order_by('-created_at')

    return render(
        request,
        'service/admin_service_records.html',
        {'records': records}
    )


@login_required(login_url='login')
def add_service_record(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method == 'POST':
        form = ServiceRecordForm(request.POST)

        if form.is_valid():
            form.save() # Store service record in SQLite
            return redirect('admin_service_records')

    else:
        form = ServiceRecordForm()

    return render(
        request,
        'service/add_service_record.html',
        {'form': form}
    )

# Admin edit service record view
@login_required(login_url='login')
def edit_service_record(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    record = get_object_or_404(ServiceRecord, id=record_id)

    if request.method == 'POST':
        form = ServiceRecordForm(request.POST, instance=record)

        if form.is_valid():
            form.save()
            return redirect('admin_service_records')

    else:
        form = ServiceRecordForm(instance=record)

    return render(
        request,
        'service/edit_service_record.html',
        {'form': form}
    )

# Delete view
@login_required(login_url='login')
def delete_service_record(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method == 'POST':
        record = get_object_or_404(ServiceRecord, id=record_id)
        record.delete()

    return redirect('admin_service_records')

# Admin service status (pending, in progress, completed)
@login_required(login_url='login')
def update_service_status(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method == 'POST':
        record = get_object_or_404(
            ServiceRecord,
            id=record_id
        )

        new_status = request.POST.get('status')

        valid_statuses = dict(ServiceRecord.STATUS_CHOICES)

        if new_status in valid_statuses:
            record.status = new_status
            record.save()

    return redirect('admin_service_records')