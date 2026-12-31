from datetime import datetime, timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.db import transaction, IntegrityError
from django.db.models import Q, F, Count, Sum
from itertools import groupby
from django.utils.dateparse import parse_date

from django.urls import reverse
from django.conf import settings

import json, base64, io, qrcode
import urllib.request
import urllib.error

from .forms import (
    CustomerRegistrationForm,
    MotorcycleForm,
    AppointmentForm,
    ServiceRecordForm,
    ServiceCompletionForm,
    SparePartForm,
    StockInForm,
    StockAdjustmentForm,
    ServicePartFormSet,
    ServiceBillReviewForm,
)

from .models import (
    Customer,
    Motorcycle,
    Appointment,
    ServiceRecord,
    SparePart,
    ServicePart,
    StockTransaction,
    ServicePaymentSummary,
    Payment,
    Invoice,
    Notification,
)

from .trie import (
    SparePartTrie, 
    SearchTrie,
)

#imports for the pdf geenration
from io import BytesIO
from django.core.files.base import ContentFile
from html import escape

from django.http import HttpResponse

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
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

            if user.is_staff:
                return redirect('admin_dashboard')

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

    # Staff members should see the admin dashboard.
    if request.user.is_staff:
        return render(
            request,
            'service/admin_dashboard.html'
        )

    # Retrieve the customer connected to the logged-in account.
    customer = Customer.objects.filter(
        user=request.user
    ).first()

    # Default unread notification count.
    unread_notification_count = 0

    # Retrieve unread notification count for registered customers.
    if customer:
        unread_notification_count = Notification.objects.filter(
            customer=customer,
            is_read=False
        ).count()

    return render(
        request,
        'service/dashboard.html',
        {
            'customer': customer,
            'unread_notification_count': unread_notification_count,
        }
    )


# ==========================================
# CUSTOMER NOTIFICATIONS
# ==========================================

@login_required(login_url='login')
def customer_notifications(request):

    # Only customers can access this page.
    if request.user.is_staff:
        return redirect('dashboard')

    # Retrieve the customer connected to the logged-in account.
    customer = Customer.objects.filter(
        user=request.user
    ).first()

    # Default values.
    notifications = Notification.objects.none()
    unread_notification_count = 0

    if customer:

        # Retrieve all notifications belonging to this customer.
        notifications = Notification.objects.filter(
            customer=customer
        ).select_related(
            'appointment',
            'service_record',
            'motorcycle',
            'invoice'
        ).order_by('-created_at')

        # Count unread notifications.
        unread_notification_count = notifications.filter(
            is_read=False
        ).count()

    return render(
        request,
        'service/customer_notifications.html',
        {
            'customer': customer,
            'notifications': notifications,
            'unread_notification_count': unread_notification_count,
        }
    )

# Mark as read
@login_required(login_url='login')
def mark_notification_read(request, notification_id):

    # Only POST requests are allowed.
    if request.method != 'POST':
        return redirect('customer_notifications')

    # Find only notifications belonging to the logged-in customer.
    notification = get_object_or_404(
        Notification,
        id=notification_id,
        customer__user=request.user
    )

    # Mark notification as read.
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=['is_read'])

    return redirect('customer_notifications')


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

        # Retrieve completed service records.
        records = list(records)

        # Retrieve paid invoices belonging to these records.
        invoices_by_record = Invoice.objects.filter(
            service_record_id__in=[
                record.id for record in records
            ],
            payment_status='paid'
        ).in_bulk(
            field_name='service_record_id'
        )

        # Safely attach invoices to their service records.
        for record in records:
            record.history_invoice = invoices_by_record.get(
                record.id
            )

    else:
        records = []

    return render(
        request,
        'service/service_history.html',
        {'records': records}
    )


# ==========================================
# CUSTOMER VIEW / DOWNLOAD INVOICE
# ==========================================

@login_required(login_url='login')
def customer_view_invoice(request, invoice_id):

    # Retrieve the logged-in customer's account.
    customer = Customer.objects.filter(
        user=request.user
    ).first()

    if not customer:
        messages.error(
            request,
            'Customer account not found.'
        )
        return redirect('service_history')

    # Retrieve only this customer's paid invoice.
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            'service_record'
        ),
        pk=invoice_id,
        payment_status='paid',
        service_record__status='completed',
        service_record__motorcycle__customer=customer
    )

    record = invoice.service_record

    # Verify that a completed payment exists.
    payment = Payment.objects.filter(
        payment_summary__service_record=record,
        status='completed'
    ).order_by(
        '-paid_at',
        '-created_at'
    ).first()

    if not payment:
        messages.error(
            request,
            'No verified completed payment was found.'
        )
        return redirect('service_history')

    # Check whether the PDF has already been generated.
    if (
        not invoice.pdf_file
        or not invoice.pdf_file.storage.exists(
            invoice.pdf_file.name
        )
    ):
        messages.error(
            request,
            'The invoice PDF has not been generated yet. '
            'Please contact the service center.'
        )
        return redirect('service_history')

    # Read the permanently saved PDF.
    invoice.pdf_file.open('rb')
    pdf_content = invoice.pdf_file.read()
    invoice.pdf_file.close()

    response = HttpResponse(
        pdf_content,
        content_type='application/pdf'
    )

    # View or download depending on the requested mode.
    display_mode = request.GET.get('view') == '1'

    disposition = (
        'inline' if display_mode else 'attachment'
    )

    response['Content-Disposition'] = (
        f'{disposition}; filename="{invoice.invoice_number}.pdf"'
    )

    return response



# ==========================================
# ADMIN DASHBOARD
# ==========================================

@login_required(login_url='login')
def admin_dashboard(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    today = timezone.localdate()

    # ==========================================
    # DASHBOARD DATE FILTER
    # ==========================================

    selected_filter = request.GET.get('filter', 'today')

    if selected_filter not in ['today', 'overall']:
        selected_filter = 'today'

    # ==========================================
    # MAIN STATISTICS
    # ==========================================

    if selected_filter == 'today':

        total_appointments = Appointment.objects.filter(
            appointment_date=today
        ).count()

        total_service_records = ServiceRecord.objects.filter(
            service_date=today
        ).count()

        total_customers = Customer.objects.filter(
            created_at__date=today
        ).count()

        total_motorcycles = Motorcycle.objects.filter(
            created_at__date=today
        ).count()

    else:

        total_appointments = Appointment.objects.count()

        total_service_records = ServiceRecord.objects.count()

        total_customers = Customer.objects.count()

        total_motorcycles = Motorcycle.objects.count()


    # ==========================================
    # APPOINTMENT AND WALK-IN CUSTOMERS
    # ==========================================

    if selected_filter == 'today':

        appointment_customers = ServiceRecord.objects.filter(
            service_date=today,
            appointment__isnull=False
        ).count()

        walkin_customers = ServiceRecord.objects.filter(
            service_date=today,
            appointment__isnull=True
        ).count()

    else:

        appointment_customers = ServiceRecord.objects.filter(
            appointment__isnull=False
        ).count()

        walkin_customers = ServiceRecord.objects.filter(
            appointment__isnull=True
        ).count()

    # Active services are independent of the date filter.
    active_services = ServiceRecord.objects.filter(
        status__in=['pending', 'in_progress']
    ).count()

    # ==========================================
    # LOW STOCK PARTS
    # ==========================================

    low_stock_parts = SparePart.objects.filter(
        is_active=True,
        quantity_in_stock__lte=F('minimum_stock_level')
    ).order_by(
        'quantity_in_stock'
    )[:5]

    low_stock_count = SparePart.objects.filter(
        is_active=True,
        quantity_in_stock__lte=F('minimum_stock_level')
    ).count()

    
    # ==========================================
    # APPOINTMENT TREND
    # ==========================================

    # Calculate the Sunday of the current week.
    sunday_offset = (today.weekday() + 1) % 7
    start_date = today - timedelta(days=sunday_offset)

    appointment_counts = Appointment.objects.filter(
        appointment_date__gte=start_date,
        appointment_date__lte=today
    ).values(
        'appointment_date'
    ).annotate(
        total=Count('id')
    )

    appointment_count_map = {
        item['appointment_date']: item['total']
        for item in appointment_counts
    }

    appointment_chart_labels = []
    appointment_chart_data = []

    for day_offset in range(7):

        chart_date = start_date + timedelta(days=day_offset)

        appointment_chart_labels.append(
            chart_date.strftime('%a')
        )

        # Future days remain empty.
        if chart_date <= today:
            appointment_chart_data.append(
                appointment_count_map.get(chart_date, 0)
            )
        else:
            appointment_chart_data.append(None)



    # ==========================================
    # COMPLETED SERVICES TREND
    # APPOINTMENT VS WALK-IN CUSTOMERS
    # ==========================================

    # Completed services from appointment customers.
    appointment_service_counts = ServiceRecord.objects.filter(
        status='completed',
        service_date__gte=start_date,
        service_date__lte=today,
        appointment__isnull=False
    ).values(
        'service_date'
    ).annotate(
        total=Count('id')
    )

    appointment_service_map = {
        item['service_date']: item['total']
        for item in appointment_service_counts
    }

    # Completed services from walk-in customers.
    walkin_service_counts = ServiceRecord.objects.filter(
        status='completed',
        service_date__gte=start_date,
        service_date__lte=today,
        appointment__isnull=True
    ).values(
        'service_date'
    ).annotate(
        total=Count('id')
    )

    walkin_service_map = {
        item['service_date']: item['total']
        for item in walkin_service_counts
    }

    completed_service_chart_labels = []
    appointment_service_chart_data = []
    walkin_service_chart_data = []

    for day_offset in range(7):

        chart_date = start_date + timedelta(days=day_offset)

        completed_service_chart_labels.append(
            chart_date.strftime('%a')
        )

        # Future days remain empty.
        if chart_date <= today:

            appointment_service_chart_data.append(
                appointment_service_map.get(chart_date, 0)
            )

            walkin_service_chart_data.append(
                walkin_service_map.get(chart_date, 0)
            )

        else:

            appointment_service_chart_data.append(None)
            walkin_service_chart_data.append(None)

        # ==========================================
    # REVENUE TREND - CURRENT WEEK
    # SUNDAY TO SATURDAY
    # ==========================================

    revenue_counts = Payment.objects.filter(
        status='completed',
        paid_at__date__gte=start_date,
        paid_at__date__lte=today
    ).values(
        'paid_at__date'
    ).annotate(
        total=Sum('amount')
    )

    revenue_count_map = {
        item['paid_at__date']: item['total']
        for item in revenue_counts
    }

    revenue_chart_labels = []
    revenue_chart_data = []

    for day_offset in range(7):

        chart_date = start_date + timedelta(days=day_offset)

        revenue_chart_labels.append(
            chart_date.strftime('%a')
        )

        # Future days remain empty.
        if chart_date <= today:
            revenue_chart_data.append(
                float(revenue_count_map.get(chart_date, 0))
            )
        else:
            revenue_chart_data.append(None)

    # ==========================================
    # SERVICE STATUS CHART
    # ==========================================

    service_status_counts = ServiceRecord.objects.values(
        'status'
    ).annotate(
        total=Count('id')
    )

    service_status_map = {
        item['status']: item['total']
        for item in service_status_counts
    }

    service_chart_labels = [
        'Pending',
        'In Progress',
        'Completed'
    ]

    service_chart_data = [
        service_status_map.get('pending', 0),
        service_status_map.get('in_progress', 0),
        service_status_map.get('completed', 0)
    ]

    # ==========================================
    # RECENT APPOINTMENTS
    # ==========================================

    recent_appointments = Appointment.objects.select_related(
        'motorcycle',
        'motorcycle__customer'
    ).order_by(
        '-created_at'
    )[:5]

    # ==========================================
    # RECENT SERVICE RECORDS
    # ==========================================

    recent_service_records = ServiceRecord.objects.select_related(
        'motorcycle',
        'appointment'
    ).order_by(
        '-created_at'
    )[:5]

    # ==========================================
    # REVENUE OVERVIEW
    # ==========================================

    today_revenue = Payment.objects.filter(
        status='completed',
        paid_at__date=today
    ).aggregate(
        total=Sum('amount')
    )['total'] or 0

    total_revenue = Payment.objects.filter(
        status='completed'
    ).aggregate(
        total=Sum('amount')
    )['total'] or 0

        # ==========================================
    # DASHBOARD CHART DATA
    # ==========================================

    appointment_chart = {
        'labels': appointment_chart_labels,
        'data': appointment_chart_data
    }

    completed_services_chart = {
        'labels': completed_service_chart_labels,
        'appointment_data': appointment_service_chart_data,
        'walkin_data': walkin_service_chart_data
    }

    revenue_chart = {
        'labels': revenue_chart_labels,
        'data': revenue_chart_data
    }

    # ==========================================
    # DASHBOARD CONTEXT
    # ==========================================

    context = {
        'today': today,
        'admin_username': request.user.get_username(),
        'selected_filter': selected_filter,

        'total_appointments': total_appointments,
        'total_service_records': total_service_records,
        'total_customers': total_customers,
        'appointment_customers': appointment_customers,
        'walkin_customers': walkin_customers,
        'total_motorcycles': total_motorcycles,
        'active_services': active_services,

        'low_stock_parts': low_stock_parts,
        'low_stock_count': low_stock_count,

        'recent_appointments': recent_appointments,
        'recent_service_records': recent_service_records,

        'today_revenue': today_revenue,
        'total_revenue': total_revenue,

        'appointment_chart_data': appointment_chart,
        'completed_services_chart_data': completed_services_chart,
        'revenue_chart_data': revenue_chart,
    }

    return render(
        request,
        'service/admin_dashboard.html',
        context
    )



# ==========================================
# ADMIN APPOINTMENTS
# ==========================================

@login_required(login_url='login')
def admin_appointments(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    # Automatically expire overdue pending appointments.
    expire_overdue_appointments()

    today = timezone.localdate()

    # ==========================================
    # GET FILTER VALUES
    # ==========================================

    search_query = request.GET.get('search', '').strip()

    start_date_input = request.GET.get('start_date', '').strip()
    end_date_input = request.GET.get('end_date', '').strip()

    start_date = parse_date(start_date_input) if start_date_input else None
    end_date = parse_date(end_date_input) if end_date_input else None

    filters_active = bool(
        search_query or start_date or end_date
    )

    # ==========================================
    # BASE APPOINTMENT QUERYSET
    # ==========================================

    appointments = Appointment.objects.select_related(
        'motorcycle',
        'motorcycle__customer'
    )

    # ==========================================
    # DATE FILTER
    # ==========================================

    if start_date:
        appointments = appointments.filter(
            appointment_date__gte=start_date
        )

    if end_date:
        appointments = appointments.filter(
            appointment_date__lte=end_date
        )

    # ==========================================
    # SEARCH APPOINTMENTS
    # ==========================================

    if search_query:

        trie = SearchTrie()

        appointment_list = list(appointments)

        # Insert searchable fields into the existing Trie.
        for appointment in appointment_list:

            motorcycle = appointment.motorcycle
            customer = motorcycle.customer

            searchable_fields = [
                customer.name,
                customer.phone,
                motorcycle.registration_number,
                motorcycle.brand,
                motorcycle.model,
            ]

            for field in searchable_fields:
                trie.insert(field, appointment.id)

        search_words = search_query.lower().split()

        # Every search word must match at least one field.
        for word in search_words:

            matching_ids = trie.search(word)

            search_filter = (
                Q(pk__in=matching_ids) |
                Q(motorcycle__customer__name__icontains=word) |
                Q(motorcycle__customer__phone__icontains=word) |
                Q(motorcycle__registration_number__icontains=word) |
                Q(motorcycle__brand__icontains=word) |
                Q(motorcycle__model__icontains=word)
            )

            appointments = appointments.filter(search_filter)

    # ==========================================
    # SEPARATE APPOINTMENTS BY DATE CATEGORY
    # ==========================================

    today_appointments = appointments.filter(
        appointment_date=today
    ).order_by('appointment_time')

    upcoming_appointments = appointments.filter(
        appointment_date__gt=today
    ).order_by('appointment_date', 'appointment_time')

    past_appointments = appointments.filter(
        appointment_date__lt=today
    ).order_by('-appointment_date', '-appointment_time')

    # ==========================================
    # GROUP APPOINTMENTS BY DATE
    # ==========================================

    def group_appointments_by_date(queryset):

        grouped_appointments = {}

        for appointment in queryset:

            appointment_date = appointment.appointment_date

            if appointment_date not in grouped_appointments:
                grouped_appointments[appointment_date] = []

            grouped_appointments[appointment_date].append(
                appointment
            )

        groups = [
            {
                'date': appointment_date,
                'appointments': date_appointments,
            }
            for appointment_date, date_appointments
            in grouped_appointments.items()
        ]

        return groups

    today_groups = group_appointments_by_date(
        today_appointments
    )

    upcoming_groups = group_appointments_by_date(
        upcoming_appointments
    )

    past_groups = group_appointments_by_date(
        past_appointments
    )

    # ==========================================
    # RENDER PAGE
    # ==========================================

    return render(
        request,
        'service/admin_appointments.html',
        {
            'today_groups': today_groups,
            'upcoming_groups': upcoming_groups,
            'past_groups': past_groups,

            'today_count': today_appointments.count(),
            'upcoming_count': upcoming_appointments.count(),
            'past_count': past_appointments.count(),

            'search_query': search_query,
            'start_date': start_date_input,
            'end_date': end_date_input,

            'filters_active': filters_active,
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

        # Update appointment status.
        appointment.status = new_status
        appointment.save(update_fields=['status'])

        # ==========================================
        # CREATE CUSTOMER NOTIFICATION
        # ==========================================

        customer = appointment.motorcycle.customer

        # Only registered customers with login accounts
        # receive in-app notifications.
        if customer.user_id:

            if new_status == 'confirmed':

                notification_type = 'appointment_confirmed'
                title = 'Appointment Confirmed'

                message = (
                    'Your appointment has been confirmed by '
                    'Brothers Auto Point. '
                    f"Motorcycle: "
                    f"{appointment.motorcycle.registration_number}. "
                    f"Appointment Date: "
                    f"{appointment.appointment_date.strftime('%d %B %Y')}. "
                    f"Appointment Time: "
                    f"{appointment.appointment_time.strftime('%I:%M %p')}. "
                    'Please visit us at your scheduled time.'
                )

            else:

                notification_type = 'appointment_cancelled'
                title = 'Appointment Cancelled'

                message = (
                    'Your appointment has been cancelled by '
                    'Brothers Auto Point. '
                    f"Motorcycle: "
                    f"{appointment.motorcycle.registration_number}. "
                    f"Appointment Date: "
                    f"{appointment.appointment_date.strftime('%d %B %Y')}. "
                    'Please contact us if you need further assistance.'
                )

            # Prevent duplicate notifications.
            Notification.objects.get_or_create(
                customer=customer,
                notification_type=notification_type,
                appointment=appointment,
                defaults={
                    'title': title,
                    'message': message,
                    'motorcycle': appointment.motorcycle,
                }
            )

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

    # ==========================================
    # INITIAL COMPLETED RECORDS
    # ==========================================

    records = ServiceRecord.objects.select_related(
        'motorcycle',
        'motorcycle__customer',
        'appointment'
    ).filter(
        status='completed'
    )

    # ==========================================
    # SEARCH FILTER
    # ==========================================

    search_query = request.GET.get(
        'search',
        ''
    ).strip()

    if search_query:

        # Create Trie for prefix searching.
        trie = SearchTrie()

        # Insert searchable information.
        for record in records:

            if record.motorcycle:

                motorcycle = record.motorcycle

                trie.insert(
                    motorcycle.registration_number,
                    record.id
                )

                if motorcycle.customer:

                    trie.insert(
                        motorcycle.customer.name,
                        record.id
                    )

                    trie.insert(
                        motorcycle.customer.phone,
                        record.id
                    )

            # Insert walk-in customer information.
            trie.insert(
                record.walkin_customer_name,
                record.id
            )

            trie.insert(
                record.walkin_customer_phone,
                record.id
            )

            trie.insert(
                record.walkin_registration_number,
                record.id
            )

        # ==========================================
        # TRIE PREFIX SEARCH
        # ==========================================

        matching_ids = set()

        for word in search_query.lower().split():

            matching_ids.update(
                trie.search(word)
            )

        # ==========================================
        # PARTIAL SEARCH USING icontains
        # ==========================================

        records = records.filter(
            Q(
                motorcycle__customer__name__icontains=search_query
            ) |
            Q(
                motorcycle__customer__phone__icontains=search_query
            ) |
            Q(
                motorcycle__registration_number__icontains=search_query
            ) |
            Q(
                walkin_customer_name__icontains=search_query
            ) |
            Q(
                walkin_customer_phone__icontains=search_query
            ) |
            Q(
                walkin_registration_number__icontains=search_query
            ) |
            Q(
                id__in=matching_ids
            )
        )

    # ==========================================
    # DATE FILTER
    # ==========================================

    start_date_input = request.GET.get(
        'start_date',
        ''
    )

    end_date_input = request.GET.get(
        'end_date',
        ''
    )

    start_date = parse_date(start_date_input)
    end_date = parse_date(end_date_input)

    if start_date:
        records = records.filter(
            service_date__gte=start_date
        )

    if end_date:
        records = records.filter(
            service_date__lte=end_date
        )

    # ==========================================
    # ORDER RECORDS
    # ==========================================

    records = records.order_by(
        '-service_date',
        '-created_at'
    )

    # ==========================================
    # SEPARATE APPOINTMENT AND WALK-IN RECORDS
    # ==========================================

    appointment_records = records.filter(
        appointment__isnull=False
    )

    walkin_records = records.filter(
        appointment__isnull=True
    )

    # ==========================================
    # GROUP APPOINTMENT RECORDS BY DATE
    # ==========================================

    appointment_grouped_records = []

    for service_date, date_records in groupby(
        appointment_records,
        key=lambda record: record.service_date
    ):

        appointment_grouped_records.append({
            'date': service_date,
            'records': list(date_records)
        })

    # ==========================================
    # GROUP WALK-IN RECORDS BY DATE
    # ==========================================

    walkin_grouped_records = []

    for service_date, date_records in groupby(
        walkin_records,
        key=lambda record: record.service_date
    ):

        walkin_grouped_records.append({
            'date': service_date,
            'records': list(date_records)
        })

    # ==========================================
    # RENDER SERVICE RECORD HISTORY
    # ==========================================

    return render(
        request,
        'service/admin_service_record_history.html',
        {
            'service_categories': [
                {
                    'title': 'Appointment Customers',
                    'grouped_records': appointment_grouped_records,
                },
                {
                    'title': 'Walk-in Customers',
                    'grouped_records': walkin_grouped_records,
                },
            ],
            'search_query': search_query,
            'start_date': start_date_input,
            'end_date': end_date_input,
        }
    )

# ==========================================
# ADMIN INVOICE MANAGEMENT
# ==========================================

@login_required(login_url='login')
def admin_invoice_management(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    # ==========================================
    # COMMON SEARCH
    # ==========================================

    search_query = request.GET.get('q', '').strip()

    # ==========================================
    # UNPAID BILLS - INITIAL QUERYSET
    # ==========================================

    unpaid_bills = ServicePaymentSummary.objects.select_related(
        'service_record',
        'service_record__motorcycle',
        'service_record__motorcycle__customer',
        'service_record__appointment'
    ).prefetch_related(
        'payments'
    ).filter(
        payment_status='unpaid',
        service_record__status='completed'
    )

    # ==========================================
    # UNPAID BILLS - TRIE PREFIX SEARCH
    # ==========================================

    if search_query:

        unpaid_trie = SearchTrie()

        unpaid_records = ServicePaymentSummary.objects.select_related(
            'service_record',
            'service_record__motorcycle',
            'service_record__motorcycle__customer'
        ).filter(
            payment_status='unpaid',
            service_record__status='completed'
        )

        for bill in unpaid_records:

            record = bill.service_record

            if record.motorcycle_id:

                customer = record.motorcycle.customer

                # TRIE: Index registered customer details.
                unpaid_trie.insert(customer.name, bill.id)
                unpaid_trie.insert(customer.phone, bill.id)
                unpaid_trie.insert(
                    record.motorcycle.registration_number,
                    bill.id
                )

            else:

                # TRIE: Index walk-in customer details.
                unpaid_trie.insert(
                    record.walkin_customer_name, bill.id
                )
                unpaid_trie.insert(
                    record.walkin_customer_phone, bill.id
                )
                unpaid_trie.insert(
                    record.walkin_registration_number, bill.id
                )

        unpaid_prefix_ids = set()

        for word in search_query.lower().split():
            unpaid_prefix_ids.update(
                unpaid_trie.search(word)
            )

        # IContains: Match text appearing anywhere in the fields.
        unpaid_partial_query = Q()

        for word in search_query.split():

            unpaid_partial_query |= (
                Q(service_record__motorcycle__customer__name__icontains=word) |
                Q(service_record__motorcycle__customer__phone__icontains=word) |
                Q(service_record__motorcycle__registration_number__icontains=word) |
                Q(service_record__walkin_customer_name__icontains=word) |
                Q(service_record__walkin_customer_phone__icontains=word) |
                Q(service_record__walkin_registration_number__icontains=word)
            )

        unpaid_bills = unpaid_bills.filter(
            Q(id__in=unpaid_prefix_ids) |
            unpaid_partial_query
        )

    # ==========================================
    # UNPAID BILLS - DATE FILTER
    # ==========================================

    unpaid_start_input = request.GET.get('unpaid_start_date', '')
    unpaid_end_input = request.GET.get('unpaid_end_date', '')

    unpaid_start_date = parse_date(unpaid_start_input)
    unpaid_end_date = parse_date(unpaid_end_input)

    if unpaid_start_date:
        unpaid_bills = unpaid_bills.filter(
            service_record__service_date__gte=unpaid_start_date
        )

    if unpaid_end_date:
        unpaid_bills = unpaid_bills.filter(
            service_record__service_date__lte=unpaid_end_date
        )

    unpaid_bills = unpaid_bills.order_by(
        '-service_record__service_date',
        '-created_at'
    )

    # ==========================================
    # PAID INVOICES - INITIAL QUERYSET
    # ==========================================

    paid_invoices = Invoice.objects.select_related(
        'service_record',
        'service_record__motorcycle',
        'service_record__motorcycle__customer'
    ).filter(
        payment_status='paid'
    )

    # ==========================================
    # PAID INVOICES - TRIE PREFIX SEARCH
    # ==========================================

    if search_query:

        paid_trie = SearchTrie()

        paid_records_for_trie = Invoice.objects.select_related(
            'service_record',
            'service_record__motorcycle',
            'service_record__motorcycle__customer'
        ).filter(
            payment_status='paid'
        )

        for invoice in paid_records_for_trie:

            record = invoice.service_record

            if record.motorcycle_id:

                customer = record.motorcycle.customer

                # TRIE: Index registered customer details.
                paid_trie.insert(customer.name, invoice.id)
                paid_trie.insert(customer.phone, invoice.id)
                paid_trie.insert(
                    record.motorcycle.registration_number,
                    invoice.id
                )

            else:

                # TRIE: Index walk-in customer details.
                paid_trie.insert(
                    record.walkin_customer_name, invoice.id
                )
                paid_trie.insert(
                    record.walkin_customer_phone, invoice.id
                )
                paid_trie.insert(
                    record.walkin_registration_number, invoice.id
                )

            # TRIE: Also index the paid invoice number.
            paid_trie.insert(invoice.invoice_number, invoice.id)

        paid_prefix_ids = set()

        for word in search_query.lower().split():
            paid_prefix_ids.update(
                paid_trie.search(word)
            )

        # IContains: Match text appearing anywhere in the fields.
        paid_partial_query = Q()

        for word in search_query.split():

            paid_partial_query |= (
                Q(service_record__motorcycle__customer__name__icontains=word) |
                Q(service_record__motorcycle__customer__phone__icontains=word) |
                Q(service_record__motorcycle__registration_number__icontains=word) |
                Q(service_record__walkin_customer_name__icontains=word) |
                Q(service_record__walkin_customer_phone__icontains=word) |
                Q(service_record__walkin_registration_number__icontains=word) |
                Q(invoice_number__icontains=word)
            )

        paid_invoices = paid_invoices.filter(
            Q(id__in=paid_prefix_ids) |
            paid_partial_query
        )

    # ==========================================
    # PAID INVOICES - DATE FILTER
    # ==========================================

    paid_start_input = request.GET.get('paid_start_date', '')
    paid_end_input = request.GET.get('paid_end_date', '')

    paid_start_date = parse_date(paid_start_input)
    paid_end_date = parse_date(paid_end_input)

    if paid_start_date:
        paid_invoices = paid_invoices.filter(
            invoice_date__gte=paid_start_date
        )

    if paid_end_date:
        paid_invoices = paid_invoices.filter(
            invoice_date__lte=paid_end_date
        )

    paid_invoices = paid_invoices.order_by(
        '-invoice_date',
        '-issued_at'
    )

    # ==========================================
    # SHOW ONLY SECTIONS WITH SEARCH RESULTS
    # ==========================================

    show_unpaid_section = (
        not search_query or unpaid_bills.exists()
    )

    show_paid_section = (
        not search_query or paid_invoices.exists()
    )

    # ==========================================
    # RENDER INVOICE MANAGEMENT
    # ==========================================

    return render(
        request,
        'service/admin_invoice_management.html',
        {
            'unpaid_bills': unpaid_bills,
            'paid_invoices': paid_invoices,

            'search_query': search_query,

            'unpaid_start_date': unpaid_start_input,
            'unpaid_end_date': unpaid_end_input,

            'paid_start_date': paid_start_input,
            'paid_end_date': paid_end_input,

            'show_unpaid_section': show_unpaid_section,
            'show_paid_section': show_paid_section,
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

            # ==========================================
            # CREATE SERVICING STARTED NOTIFICATION
            # ==========================================

            if record.motorcycle_id:

                customer = record.motorcycle.customer

                # Only registered customers receive notifications.
                if customer.user_id:

                    estimated_time = (
                        record.estimated_time
                        if record.estimated_time
                        else 'Not specified yet'
                    )

                    Notification.objects.get_or_create(
                        customer=customer,
                        notification_type='service_started',
                        service_record=record,
                        defaults={
                            'title': 'Servicing Started',
                            'message': (
                                'Your motorcycle servicing has started '
                                'at Brothers Auto Point. '
                                f'Motorcycle: '
                                f'{record.motorcycle.registration_number}. '
                                f'Estimated servicing time: '
                                f'{estimated_time}. '
                                'We will notify you when your motorcycle '
                                'is ready for pickup.'
                            ),
                            'motorcycle': record.motorcycle,
                        }
                    )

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

        form = None
        formset = None

        try:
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

                # Check service status again inside the transaction.
                if record.status != 'in_progress':
                    return redirect('admin_service_records')

                # Appointment must still be confirmed.
                if record.appointment_id:
                    if not appointment or appointment.status != 'confirmed':
                        return redirect('admin_service_records')

                # Prevent duplicate payment summaries or invoices.
                if (
                    ServicePaymentSummary.objects.filter(
                        service_record=record
                    ).exists()
                    or Invoice.objects.filter(
                        service_record=record
                    ).exists()
                ):
                    return redirect('admin_service_record_history')

                form = ServiceCompletionForm(
                    request.POST,
                    instance=record
                )

                formset = ServicePartFormSet(
                    request.POST,
                    instance=record
                )

                if form.is_valid() and formset.is_valid():

                    # ==========================================
                    # STEP 1: VALIDATE ALL SELECTED SPARE PARTS
                    # ==========================================

                    selected_parts = []

                    for part_form in formset.forms:

                        if not part_form.cleaned_data:
                            continue

                        if part_form.cleaned_data.get('DELETE', False):
                            continue

                        spare_part = part_form.cleaned_data.get(
                            'spare_part'
                        )

                        quantity = part_form.cleaned_data.get(
                            'quantity_used'
                        )

                        if not spare_part or not quantity:
                            continue

                        # Retrieve the latest database record.
                        current_part = SparePart.objects.filter(
                            id=spare_part.id,
                            is_active=True
                        ).first()

                        if not current_part:
                            part_form.add_error(
                                'spare_part',
                                'This spare part is no longer available.'
                            )
                            raise ValueError(
                                'Invalid spare part selection.'
                            )

                        # Check available stock before making changes.
                        if current_part.quantity_in_stock < quantity:
                            part_form.add_error(
                                'quantity_used',
                                f'Insufficient stock. Available: '
                                f'{current_part.quantity_in_stock}.'
                            )
                            raise ValueError('Insufficient stock.')

                        selected_parts.append((
                            current_part,
                            quantity
                        ))

                    # ==========================================
                    # STEP 2: SAVE SERVICE COMPLETION DETAILS
                    # ==========================================

                    completed_record = form.save(commit=False)

                    # Do not mark completed until every operation succeeds.
                    completed_record.status = 'in_progress'
                    completed_record.save()

                    parts_total = 0

                    # ==========================================
                    # STEP 3: SAVE PARTS AND DEDUCT STOCK
                    # ==========================================

                    for spare_part, quantity in selected_parts:

                        # Save the actual part usage.
                        # Store the current selling price as historical price.
                        service_part = ServicePart.objects.create(
                            service_record=completed_record,
                            spare_part=spare_part,
                            quantity_used=quantity,
                            unit_price=spare_part.unit_price
                        )

                        # Calculate the cost of this part.
                        parts_total += (
                            spare_part.unit_price * quantity
                        )

                        # Deduct stock only if sufficient stock
                        # still exists at the time of the update.
                        updated_rows = SparePart.objects.filter(
                            id=spare_part.id,
                            is_active=True,
                            quantity_in_stock__gte=quantity
                        ).update(
                            quantity_in_stock=F('quantity_in_stock') - quantity
                        )

                        # If stock changed unexpectedly, roll back everything.
                        if updated_rows == 0:
                            raise ValueError(
                                f'Unable to deduct {spare_part.name}. '
                                'Stock may have changed. Please try again.'
                            )

                        # Get the updated stock quantity.
                        spare_part.refresh_from_db(
                            fields=['quantity_in_stock']
                        )

                        new_stock = spare_part.quantity_in_stock
                        previous_stock = new_stock + quantity

                        # Record the stock deduction.
                        # OneToOneField prevents duplicate transaction links.
                        StockTransaction.objects.create(
                            spare_part=spare_part,
                            service_part=service_part,
                            transaction_type='stock_used',
                            quantity=quantity,
                            previous_stock=previous_stock,
                            new_stock=new_stock,
                            reason=f'Used for service record #{record.id}',
                            created_by=request.user
                        )

                    # ==========================================
                    # STEP 4: CALCULATE SERVICE CHARGES
                    # ==========================================

                    labor_charge = form.cleaned_data['labor_charge']

                    # Extra charge starts at zero.
                    # Admin can add it during bill review.
                    extra_charge = 0

                    # ==========================================
                    # STEP 5: CREATE PAYMENT SUMMARY
                    # ==========================================

                    payment_summary = ServicePaymentSummary.objects.create(
                        service_record=completed_record,
                        labor_charge=labor_charge,
                        parts_charge=parts_total,
                        extra_charge=extra_charge,
                        extra_charge_description=''
                    )

                    # The model automatically calculates total_amount.
                    total_amount = payment_summary.total_amount

                    # ==========================================
                    # STEP 6: FINALIZE SERVICE RECORD
                    # ==========================================

                    # Keep the service cost synchronized.
                    completed_record.service_cost = total_amount

                    # Mark the service as completed.
                    completed_record.status = 'completed'

                    # Schedule the next reminder only for registered motorcycles.
                    if completed_record.motorcycle_id:

                        reminder_interval = settings.SERVICE_REMINDER_INTERVAL_SECONDS

                        completed_record.next_service_reminder_at = (
                            timezone.now() + timedelta(seconds=reminder_interval)
                        )

                    else:
                        completed_record.next_service_reminder_at = None

                    completed_record.save(
                        update_fields=[
                            'service_cost',
                            'status',
                            'next_service_reminder_at'
                        ]
                    )

                    # Complete the linked appointment.
                    if appointment:
                        appointment.status = 'completed'
                        appointment.save(
                            update_fields=['status']
                        )
                    # ==========================================
                    # CREATE MOTORCYCLE READY NOTIFICATION
                    # ==========================================

                    if completed_record.motorcycle_id:

                        customer = completed_record.motorcycle.customer

                        # Only registered customers receive notifications.
                        if customer.user_id:

                            Notification.objects.get_or_create(
                                customer=customer,
                                notification_type='service_ready',
                                service_record=completed_record,
                                defaults={
                                    'title': 'Motorcycle Ready for Pickup',
                                    'message': (
                                        'Your motorcycle servicing has '
                                        'been completed successfully '
                                        'at Brothers Auto Point. '
                                        f'Motorcycle: '
                                        f'{completed_record.motorcycle.registration_number}. '
                                        'Your motorcycle is now ready '
                                        'for pickup. Thank you for '
                                        'choosing us!'
                                    ),
                                    'motorcycle': completed_record.motorcycle,
                                }
                            )

                else:
                    return render(
                        request,
                        'service/complete_service_record.html',
                        {
                            'form': form,
                            'formset': formset,
                            'record': initial_record
                        }
                    )

        except ValueError as error:

            if formset:
                form.add_error(None, str(error))

            return render(
                request,
                'service/complete_service_record.html',
                {
                    'form': form,
                    'formset': formset,
                    'record': initial_record
                }
            )

        except IntegrityError:

            if form:
                form.add_error(
                    None,
                    'Unable to complete this service. '
                    'A payment summary, invoice, or stock transaction '
                    'may already exist.'
                )

            return render(
                request,
                'service/complete_service_record.html',
                {
                    'form': form,
                    'formset': formset,
                    'record': initial_record
                }
            )

        return redirect(
            'admin_service_bill_review',
            record_id=record_id
        )

    else:
        form = ServiceCompletionForm(
            instance=initial_record
        )

        formset = ServicePartFormSet(
            instance=initial_record
        )

    return render(
        request,
        'service/complete_service_record.html',
        {
            'form': form,
            'formset': formset,
            'record': initial_record
        }
    )



# ==========================================
# ADMIN SERVICE BILL REVIEW
# ==========================================

@login_required(login_url='login')
def admin_service_bill_review(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    payment_summary = get_object_or_404(
        ServicePaymentSummary.objects.select_related(
            'service_record'
        ),
        service_record_id=record_id
    )

    record = payment_summary.service_record

    if record.status != 'completed':
        return redirect('admin_service_records')

        # ==========================================
    # KHALTI PAYMENT STATUS RECONCILIATION
    # ==========================================

    returned_pidx = request.GET.get('pidx')

    if returned_pidx:

        # Only look up a Khalti payment belonging to this service bill.
        khalti_payment = Payment.objects.filter(
            payment_summary=payment_summary,
            payment_method='khalti',
            pidx=returned_pidx,
            status='pending'
        ).first()

        if khalti_payment:

            if not settings.KHALTI_SECRET_KEY:
                messages.error(
                    request,
                    'Khalti configuration is missing. '
                    'Payment status could not be checked.'
                )

            else:
                lookup_url = (
                    f"{settings.KHALTI_BASE_URL.rstrip('/')}"
                    "/epayment/lookup/"
                )

                lookup_payload = {
                    'pidx': khalti_payment.pidx
                }

                lookup_request = urllib.request.Request(
                    lookup_url,
                    data=json.dumps(lookup_payload).encode('utf-8'),
                    headers={
                        'Authorization': f'Key {settings.KHALTI_SECRET_KEY}',
                        'Content-Type': 'application/json',
                    },
                    method='POST'
                )

                try:
                    with urllib.request.urlopen(
                        lookup_request,
                        timeout=20
                    ) as response:

                        lookup_response = json.loads(
                            response.read().decode('utf-8')
                        )

                    khalti_status = (
                        lookup_response.get('status', '')
                        .strip()
                        .lower()
                    )

                    # A confirmed cancellation or expiry allows retry.
                    if khalti_status in ['user canceled', 'expired']:

                        khalti_payment.status = 'cancelled'

                        khalti_payment.save(
                            update_fields=['status']
                        )

                        messages.warning(
                            request,
                            'The Khalti payment was cancelled or expired. '
                            'You can now try another payment.'
                        )

                    elif khalti_status in [
                        'pending',
                        'initiated'
                    ]:

                        messages.info(
                            request,
                            'Khalti payment is still pending. '
                            'The bill remains locked.'
                        )

                    elif khalti_status == 'completed':

                        messages.info(
                            request,
                            'Khalti reports that this payment is completed. '
                            'The bill remains locked until payment '
                            'verification is implemented.'
                        )

                    else:

                        messages.warning(
                            request,
                            'Khalti returned an unresolved payment status. '
                            'The bill remains locked for safety.'
                        )

                except urllib.error.HTTPError as error:

                    try:
                        error_response = json.loads(
                            error.read().decode('utf-8')
                        )

                        khalti_status = (
                            error_response.get('status', '')
                            .strip()
                            .lower()
                        )

                        returned_pidx = error_response.get('pidx')

                        returned_amount = error_response.get('total_amount')

                        expected_amount = int(
                            khalti_payment.amount * 100
                        )

                        # Verify the response belongs to this payment.
                        if (
                            returned_pidx == khalti_payment.pidx
                            and returned_amount == expected_amount
                            and khalti_status in [
                                'user canceled',
                                'expired'
                            ]
                        ):

                            khalti_payment.status = 'cancelled'

                            khalti_payment.save(
                                update_fields=['status']
                            )

                            messages.warning(
                                request,
                                'Khalti payment was cancelled or expired. '
                                'You can now retry the payment.'
                            )

                        else:
                            messages.error(
                                request,
                                'Khalti returned an unexpected response. '
                                'The bill remains locked.'
                            )

                    except (json.JSONDecodeError, AttributeError, TypeError):
                        messages.error(
                            request,
                            'Could not read Khalti verification response. '
                            'The bill remains locked.'
                        )

                except (urllib.error.URLError, TimeoutError):
                    messages.error(
                        request,
                        'Could not connect to Khalti to verify the payment. '
                        'The bill remains locked.'
                    )

                except (json.JSONDecodeError, ValueError):
                    messages.error(
                        request,
                        'Khalti returned an invalid verification response. '
                        'The bill remains locked.'
                    )

    # ==========================================
    # CHECK WHETHER THE BILL IS LOCKED
    # ==========================================

    # Find an existing pending Khalti payment for this bill.
    pending_khalti_payment = Payment.objects.filter(
        payment_summary=payment_summary,
        payment_method='khalti',
        status='pending'
    ).order_by('-created_at').first()


    # Check whether the bill is locked.
    payment_locked = (
        payment_summary.payment_status == 'paid'
        or Payment.objects.filter(
            payment_summary=payment_summary,
            status__in=['pending', 'completed']
        ).exists()
    )

    if request.method == 'POST':

        action = request.POST.get('action')

        # ==========================================
        # CASH PAYMENT
        # ==========================================

        
        if action == 'confirm_cash_payment':

            try:
                with transaction.atomic():

                    summary = ServicePaymentSummary.objects.select_for_update().get(
                        pk=payment_summary.pk
                    )

                    # Prevent duplicate completed payments.
                    if (
                        summary.payment_status == 'paid'
                        or Payment.objects.filter(
                            payment_summary=summary,
                            status='completed'
                        ).exists()
                    ):
                        messages.error(
                            request,
                            'This service bill has already been paid.'
                        )

                        return redirect(
                            'admin_service_bill_review',
                            record_id=record_id
                        )

                    # Do not allow cash while Khalti is pending.
                    if Payment.objects.filter(
                        payment_summary=summary,
                        status='pending'
                    ).exists():
                        messages.error(
                            request,
                            'A payment is already pending. '
                            'Please resolve it before recording cash.'
                        )

                        return redirect(
                            'admin_service_bill_review',
                            record_id=record_id
                        )

                    if summary.total_amount <= 0:
                        messages.error(
                            request,
                            'A zero-value bill cannot be recorded as payment.'
                        )

                        return redirect(
                            'admin_service_bill_review',
                            record_id=record_id
                        )

                    paid_time = timezone.now()

                    # ==========================================
                    # CREATE CASH PAYMENT
                    # ==========================================

                    Payment.objects.create(
                        payment_summary=summary,
                        payment_method='cash',
                        amount=summary.total_amount,
                        status='completed',
                        created_by=request.user,
                        paid_at=paid_time
                    )

                    summary.payment_status = 'paid'
                    summary.paid_at = paid_time

                    summary.save(
                        update_fields=[
                            'payment_status',
                            'paid_at'
                        ]
                    )

                    # ==========================================
                    # CREATE FINAL INVOICE
                    # ==========================================

                    invoice, created = Invoice.objects.get_or_create(
                        service_record=record,
                        defaults={
                            'invoice_number': (
                                f"BAP-{paid_time.year}-{record.id:06d}"
                            ),
                            'labor_charge': summary.labor_charge,
                            'parts_charge': summary.parts_charge,
                            'extra_charge': summary.extra_charge,
                            'extra_charge_description': (
                                summary.extra_charge_description
                            ),
                            'total_amount': summary.total_amount,
                            'payment_status': 'paid',
                            'issued_at': paid_time,
                        }
                    )

                    # ==========================================
                    # CREATE INVOICE AVAILABLE NOTIFICATION
                    # ==========================================

                    if record.motorcycle_id:

                        customer = record.motorcycle.customer

                        # Only registered customers receive notifications.
                        if customer.user_id:

                            Notification.objects.get_or_create(
                                customer=customer,
                                notification_type='invoice_available',
                                invoice=invoice,
                                defaults={
                                    'title': 'Invoice Available',
                                    'message': (
                                        'Your payment has been received '
                                        'successfully at Brothers Auto Point. '
                                        f'Motorcycle: '
                                        f'{record.motorcycle.registration_number}. '
                                        f'Invoice Number: '
                                        f'{invoice.invoice_number}. '
                                        'Payment Status: Paid. '
                                        'Your invoice is now available. '
                                        'You can view or download it '
                                        'from your account.'
                                    ),
                                    'motorcycle': record.motorcycle,
                                }
                            )

                messages.success(
                    request,
                    'Cash payment recorded successfully! '
                    'The bill is now fully paid.'
                )

            except IntegrityError:
                messages.error(
                    request,
                    'Payment could not be recorded. '
                    'A completed payment may already exist.'
                )

            return redirect(
                'admin_service_bill_review',
                record_id=record_id
            )


        # ==========================================
        # SAVE BILL
        # ==========================================

        if payment_locked:

            form = ServiceBillReviewForm(
                initial={
                    'extra_charge': payment_summary.extra_charge,
                    'extra_charge_description':
                        payment_summary.extra_charge_description
                }
            )

            form.add_error(
                None,
                'This bill cannot be modified because payment '
                'is pending or completed.'
            )

            return render(
                request,
                'service/admin_bill_review.html',
                {
                    'form': form,
                    'payment_summary': payment_summary,
                    'record': record,
                    'payment_locked': True,
                    'pending_khalti_payment': pending_khalti_payment,
                }
            )

        form = ServiceBillReviewForm(request.POST)

        if form.is_valid():

            try:
                with transaction.atomic():

                    summary = ServicePaymentSummary.objects.select_for_update().get(
                        pk=payment_summary.pk
                    )

                    if Payment.objects.filter(
                        payment_summary=summary,
                        status__in=['pending', 'completed']
                    ).exists() or summary.payment_status == 'paid':

                        form.add_error(
                            None,
                            'Payment has started. The bill can no '
                            'longer be modified.'
                        )

                        raise ValueError('Payment already started.')

                    summary.extra_charge = form.cleaned_data[
                        'extra_charge'
                    ]

                    summary.extra_charge_description = (
                        form.cleaned_data[
                            'extra_charge_description'
                        ]
                    )

                    summary.save(
                        update_fields=[
                            'extra_charge',
                            'extra_charge_description'
                        ]
                    )

                    record.service_cost = summary.total_amount

                    record.save(
                        update_fields=['service_cost']
                    )

            except ValueError:
                return render(
                    request,
                    'service/admin_bill_review.html',
                    {
                        'form': form,
                        'payment_summary': payment_summary,
                        'record': record,
                        'payment_locked': True,
                        'pending_khalti_payment': pending_khalti_payment,
                    }
                )

            except IntegrityError:
                form.add_error(
                    None,
                    'Unable to update the bill. Please try again.'
                )

                return render(
                    request,
                    'service/admin_bill_review.html',
                    {
                        'form': form,
                        'payment_summary': payment_summary,
                        'record': record,
                        'payment_locked': True,
                        'pending_khalti_payment': pending_khalti_payment,
                    }
                )

            messages.success(
                request,
                'Bill updated successfully!'
            )

            return redirect(
                f"{reverse('admin_service_bill_review', kwargs={'record_id': record.id})}?show_payment=1"
            )

    else:

        form = ServiceBillReviewForm(
            initial={
                'extra_charge': payment_summary.extra_charge,
                'extra_charge_description':
                    payment_summary.extra_charge_description
            }
        )

    return render(
        request,
        'service/admin_bill_review.html',
        {
            'form': form,
            'payment_summary': payment_summary,
            'record': record,
            'payment_locked': payment_locked,
            'pending_khalti_payment': pending_khalti_payment,
            'show_payment': (
                request.GET.get('show_payment') == '1'
                and not payment_locked
            )
        }
    )


# ==========================================
# KHALTI QR PAYMENT PAGE
# ==========================================

@login_required(login_url='login')
def admin_khalti_qr_payment(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    payment_summary = get_object_or_404(
        ServicePaymentSummary.objects.select_related('service_record'),
        service_record_id=record_id
    )

    record = payment_summary.service_record

    if record.status != 'completed':
        return redirect('admin_service_records')

    if payment_summary.payment_status == 'paid':
        messages.info(request, 'This service bill has already been paid.')
        return redirect('admin_service_bill_review', record_id=record_id)

    payment = Payment.objects.filter(
        payment_summary=payment_summary,
        payment_method='khalti',
        status='pending'
    ).order_by('-created_at').first()

    if not payment or not payment.payment_url:
        messages.error(
            request,
            'No active Khalti payment session was found.'
        )
        return redirect('admin_service_bill_review', record_id=record_id)

    # Generate QR code from the saved Khalti payment URL.
    qr = qrcode.make(payment.payment_url)

    image_buffer = io.BytesIO()
    qr.save(image_buffer, format='PNG')

    qr_image = base64.b64encode(
        image_buffer.getvalue()
    ).decode('utf-8')

    return render(
        request,
        'service/admin_khalti_qr.html',
        {
            'record': record,
            'payment': payment,
            'payment_summary': payment_summary,
            'qr_image': qr_image,
        }
    )


# ==========================================
# INITIATE KHALTI PAYMENT
# ==========================================

@login_required(login_url='login')
def initiate_khalti_payment(request, record_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method != 'POST':
        return redirect('admin_service_bill_review', record_id=record_id)

    payment_summary = get_object_or_404(
        ServicePaymentSummary.objects.select_related('service_record'),
        service_record_id=record_id
    )

    record = payment_summary.service_record

    if record.status != 'completed':
        messages.error(request, 'This service record is not completed yet.')
        return redirect('admin_service_records')

    if payment_summary.payment_status == 'paid':
        messages.error(request, 'This service bill has already been paid.')
        return redirect('admin_service_bill_review', record_id=record_id)

    if payment_summary.total_amount <= 0:
        messages.error(request, 'A zero-value bill cannot be paid through Khalti.')
        return redirect('admin_service_bill_review', record_id=record_id)

    # Reuse an existing pending Khalti payment.
    existing_payment = Payment.objects.filter(
        payment_summary=payment_summary,
        payment_method='khalti',
        status='pending'
    ).order_by('-created_at').first()

    if existing_payment:

        if existing_payment.payment_url:
            return redirect(
                'admin_khalti_qr_payment',
                record_id=record_id
            )

        messages.error(
            request,
            'An existing Khalti payment has no payment URL. '
            'Please resolve that payment before trying again.'
        )

        return redirect(
            'admin_service_bill_review',
            record_id=record_id
        )

    if not settings.KHALTI_SECRET_KEY:
        messages.error(request, 'Khalti is not configured correctly.')
        return redirect('admin_service_bill_review', record_id=record_id)

    # Khalti requires the amount in paisa.
    amount_in_paisa = int(payment_summary.total_amount * 100)

    public_base_url = 'https://faceplate-coherence-sustained.ngrok-free.dev'

    return_url = (
        f"{public_base_url}"
        f"{reverse('admin_service_bill_review', kwargs={'record_id': record_id})}"
        f"?show_payment=1"
    )

    website_url = public_base_url + '/'

    payload = {
        'return_url': return_url,
        'website_url': website_url,
        'amount': amount_in_paisa,
        'purchase_order_id': (
            f'SERVICE-{record.id}-'
            f'{timezone.now().strftime("%Y%m%d%H%M%S")}'
        ),
        'purchase_order_name': f'Motorcycle Service #{record.id}',
    }

    api_url = (
        f"{settings.KHALTI_BASE_URL.rstrip('/')}/epayment/initiate/"
    )

    api_request = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Authorization': f'Key {settings.KHALTI_SECRET_KEY}',
            'Content-Type': 'application/json',
        },
        method='POST'
    )

    try:
        with urllib.request.urlopen(api_request, timeout=20) as response:
            khalti_response = json.loads(
                response.read().decode('utf-8')
            )

        pidx = khalti_response.get('pidx')
        payment_url = khalti_response.get('payment_url')

        if not pidx or not payment_url:
            messages.error(
                request,
                'Khalti did not return the required payment details.'
            )
            return redirect(
                'admin_service_bill_review',
                record_id=record_id
            )

        Payment.objects.create(
            payment_summary=payment_summary,
            payment_method='khalti',
            amount=payment_summary.total_amount,
            pidx=pidx,
            payment_url=payment_url,
            status='pending',
            created_by=request.user
        )

        messages.success(
            request,
            'Khalti payment session created successfully.'
        )

        # Open our QR payment page instead of redirecting to Khalti.
        return redirect(
            'admin_khalti_qr_payment',
            record_id=record_id
        )

    except urllib.error.HTTPError as error:
        messages.error(
            request,
            'Khalti could not initiate the payment. '
            'Please check the configuration and try again.'
        )

    except (urllib.error.URLError, TimeoutError):
        messages.error(
            request,
            'Could not connect to Khalti. '
            'Please check your internet connection and try again.'
        )

    except (json.JSONDecodeError, ValueError):
        messages.error(
            request,
            'Khalti returned an invalid response.'
        )

    return redirect(
        'admin_service_bill_review',
        record_id=record_id
    )



# ==========================================
# ADMIN DOWNLOAD INVOICE
# ==========================================

@login_required(login_url='login')
def admin_download_invoice(request, invoice_id):

    # Only staff members can download invoices.
    if not request.user.is_staff:
        return redirect('dashboard')

    # Retrieve only fully paid invoices.
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            'service_record__motorcycle__customer'
        ),
        pk=invoice_id,
        payment_status='paid'
    )

    record = invoice.service_record

    # Retrieve the completed payment.
    payment = Payment.objects.filter(
        payment_summary__service_record=record,
        status='completed'
    ).order_by(
        '-paid_at',
        '-created_at'
    ).first()

    if not payment:
        messages.error(
            request,
            'No verified completed payment was found for this invoice.'
        )
        return redirect(
            'admin_service_bill_review',
            record_id=record.id
        )

    # Generate or retrieve the existing PDF.
    return generate_or_get_invoice_pdf(
        request,
        invoice,
        payment
    )


# ==========================================
# SHARED INVOICE PDF GENERATION
# ==========================================

def generate_or_get_invoice_pdf(request, invoice, payment):

    record = invoice.service_record

    # =====================================
    # CHECK EXISTING SAVED PDF
    # =====================================

    if (
        invoice.pdf_file
        and invoice.pdf_file.storage.exists(invoice.pdf_file.name)
    ):
        invoice.pdf_file.open('rb')

        pdf_content = invoice.pdf_file.read()

        invoice.pdf_file.close()

        response = HttpResponse(
            pdf_content,
            content_type='application/pdf'
        )

        display_mode = request.GET.get('view') == '1'

        disposition = 'inline' if display_mode else 'attachment'

        response['Content-Disposition'] = (
            f'{disposition}; filename="{invoice.invoice_number}.pdf"'
        )

        return response

    # Retrieve individual spare parts used.
    service_parts = ServicePart.objects.filter(
        service_record=record
    ).select_related(
        'spare_part'
    ).order_by('id')

    # Create an in-memory PDF.
    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'InvoiceTitle',
        parent=styles['Title'],
        fontSize=20,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#26354A'),
        spaceAfter=5,
    )

    company_style = ParagraphStyle(
        'CompanyStyle',
        parent=styles['Normal'],
        fontSize=11,
        alignment=TA_CENTER,
        leading=15,
    )

    heading_style = ParagraphStyle(
        'SectionHeading',
        parent=styles['Heading2'],
        fontSize=11,
        textColor=colors.HexColor('#26354A'),
        spaceBefore=12,
        spaceAfter=7,
    )

    normal_style = ParagraphStyle(
        'InvoiceNormal',
        parent=styles['Normal'],
        fontSize=9,
        leading=13,
    )

    right_style = ParagraphStyle(
        'InvoiceRight',
        parent=normal_style,
        alignment=TA_RIGHT,
    )

    charge_header_style = ParagraphStyle(
        'ChargeHeader',
        parent=normal_style,
        fontName='Helvetica-Bold',
        textColor=colors.white,
    )

    charge_header_right_style = ParagraphStyle(
        'ChargeHeaderRight',
        parent=charge_header_style,
        alignment=TA_RIGHT,
    )

    story = []

    # =====================================
    # BUSINESS HEADER
    # =====================================

    story.append(
        Paragraph(
            'BROTHERS AUTO POINT PVT. LTD.',
            company_style
        )
    )

    story.append(
        Paragraph(
            'Gyaneshwor, Kathmandu, Nepal',
            company_style
        )
    )

    story.append(
        Paragraph(
            'PAN No.: 123456789',
            company_style
        )
    )

    story.append(Spacer(1, 10))

    story.append(
        Paragraph(
            'SERVICE INVOICE',
            title_style
        )
    )

    story.append(Spacer(1, 12))

    # =====================================
    # INVOICE INFORMATION
    # =====================================

    invoice_date = invoice.issued_at or invoice.invoice_date

    invoice_info = [
        [
            Paragraph(
                f'<b>Invoice Number:</b> '
                f'{escape(invoice.invoice_number)}',
                normal_style
            ),
            Paragraph(
                f'<b>Invoice Date:</b> '
                f'{invoice_date.strftime("%d %b %Y")}',
                right_style
            ),
        ],
        [
            Paragraph(
                f'<b>Service Record:</b> #{record.id}',
                normal_style
            ),
            Paragraph(
                '<b>Payment Status:</b> PAID',
                right_style
            ),
        ],
        [
            Paragraph(
                f'<b>Payment Method:</b> '
                f'{escape(payment.get_payment_method_display())}',
                normal_style
            ),
            Paragraph(
                f'<b>Service Date:</b> '
                f'{record.service_date.strftime("%d %b %Y")}',
                right_style
            ),
        ],
    ]

    info_table = Table(
        invoice_info,
        colWidths=[87 * mm, 87 * mm]
    )

    info_table.setStyle(
        TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ])
    )

    story.append(info_table)

    # =====================================
    # CUSTOMER AND MOTORCYCLE DETAILS
    # =====================================

    story.append(
        Paragraph('CUSTOMER INFORMATION', heading_style)
    )

    motorcycle = record.motorcycle

    if motorcycle:

        customer = motorcycle.customer

        customer_name = customer.name
        customer_phone = customer.phone
        customer_email = customer.email
        customer_address = customer.address

        registration_number = motorcycle.registration_number

        motorcycle_name = (
            f'{motorcycle.brand} {motorcycle.model}'
        )

    else:

        # Walk-in customer information.
        customer_name = record.walkin_customer_name
        customer_phone = record.walkin_customer_phone
        customer_email = 'Not provided'
        customer_address = 'Not provided'

        registration_number = record.walkin_registration_number

        motorcycle_name = (
            f'{record.walkin_brand} {record.walkin_model}'
        )

    customer_data = [
        [
            Paragraph(
                f'<b>Customer:</b> {escape(customer_name or "-")}',
                normal_style
            ),
            Paragraph(
                f'<b>Phone:</b> {escape(customer_phone or "-")}',
                normal_style
            ),
        ],
        [
            Paragraph(
                f'<b>Email:</b> {escape(customer_email or "-")}',
                normal_style
            ),
            Paragraph(
                f'<b>Address:</b> {escape(customer_address or "-")}',
                normal_style
            ),
        ],
        [
            Paragraph(
                f'<b>Motorcycle:</b> {escape(motorcycle_name or "-")}',
                normal_style
            ),
            Paragraph(
                f'<b>Registration:</b> '
                f'{escape(registration_number or "-")}',
                normal_style
            ),
        ],
    ]

    customer_table = Table(
        customer_data,
        colWidths=[87 * mm, 87 * mm]
    )

    customer_table.setStyle(
        TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, colors.lightgrey),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ])
    )

    story.append(customer_table)

    # =====================================
    # SERVICE DETAILS
    # =====================================

    story.append(
        Paragraph('SERVICE DETAILS', heading_style)
    )

    service_details = [
        [
            Paragraph('<b>Service Type</b>', normal_style),
            Paragraph(
                escape(record.service_type or '-'),
                normal_style
            ),
        ],
        [
            Paragraph('<b>Problem Found</b>', normal_style),
            Paragraph(
                escape(record.problem_found or '-'),
                normal_style
            ),
        ],
        [
            Paragraph('<b>Work Performed</b>', normal_style),
            Paragraph(
                escape(record.work_performed or '-'),
                normal_style
            ),
        ],
    ]

    service_table = Table(
        service_details,
        colWidths=[40 * mm, 134 * mm]
    )

    service_table.setStyle(
        TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, colors.lightgrey),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ])
    )

    story.append(service_table)

    # =====================================
    # ITEMIZED CHARGES
    # =====================================

    story.append(
        Paragraph('ITEMIZED CHARGES', heading_style)
    )

    charge_data = [
        [
            Paragraph('Description', charge_header_style),
            Paragraph('Quantity', charge_header_right_style),
            Paragraph('Unit Price', charge_header_right_style),
            Paragraph('Amount', charge_header_right_style),
        ],
        [
            Paragraph('Labor Charge', normal_style),
            Paragraph('-', right_style),
            Paragraph('-', right_style),
            Paragraph(
                f'Rs. {invoice.labor_charge:,.2f}',
                right_style
            ),
        ],
    ]

    for item in service_parts:

        line_total = (
            item.quantity_used * item.unit_price
        )

        part_name = item.spare_part.name

        charge_data.append([
            Paragraph(escape(part_name), normal_style),
            Paragraph(str(item.quantity_used), right_style),
            Paragraph(
                f'Rs. {item.unit_price:,.2f}',
                right_style
            ),
            Paragraph(
                f'Rs. {line_total:,.2f}',
                right_style
            ),
        ])

    charge_data.append([
        Paragraph('<b>Spare Parts Subtotal</b>', normal_style),
        Paragraph('-', right_style),
        Paragraph('-', right_style),
        Paragraph(
            f'<b>Rs. {invoice.parts_charge:,.2f}</b>',
            right_style
        ),
    ])

    if invoice.extra_charge > 0:

        charge_data.append([
            Paragraph(
                '<b>Additional Charge:</b> '
                + escape(
                    invoice.extra_charge_description or 'Extra work'
                ),
                normal_style
            ),
            Paragraph('-', right_style),
            Paragraph('-', right_style),
            Paragraph(
                f'Rs. {invoice.extra_charge:,.2f}',
                right_style
            ),
        ])

    charge_table = Table(
        charge_data,
        colWidths=[76 * mm, 25 * mm, 35 * mm, 38 * mm],
        repeatRows=1
    )

    charge_table.setStyle(
        TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#26354A')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.lightgrey),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ])
    )

    story.append(charge_table)

    # =====================================
    # PAYMENT SUMMARY
    # =====================================

    story.append(Spacer(1, 15))

    total_data = [
        [
            Paragraph('<b>Total Amount</b>', normal_style),
            Paragraph(
                f'<b>Rs. {invoice.total_amount:,.2f}</b>',
                right_style
            ),
        ],
        [
            Paragraph('<b>Amount Paid</b>', normal_style),
            Paragraph(
                f'Rs. {invoice.total_amount:,.2f}',
                right_style
            ),
        ],
        [
            Paragraph('<b>Balance Due</b>', normal_style),
            Paragraph('Rs. 0.00', right_style),
        ],
    ]

    total_table = Table(
        total_data,
        colWidths=[87 * mm, 87 * mm]
    )

    total_table.setStyle(
        TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#EAF1F8')),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.lightgrey),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ])
    )

    story.append(total_table)

    # =====================================
    # FOOTER
    # =====================================

    story.append(Spacer(1, 25))

    story.append(
        Paragraph(
            '<b>FULL PAYMENT RECEIVED</b>',
            ParagraphStyle(
                'PaidStyle',
                parent=normal_style,
                alignment=TA_CENTER,
                textColor=colors.HexColor('#16803C'),
                fontSize=12,
            )
        )
    )

    story.append(Spacer(1, 8))

    story.append(
        Paragraph(
            'Thank you for choosing Brothers Auto Point Pvt. Ltd. '
            'We appreciate your trust in our service.',
            ParagraphStyle(
                'ThankYouStyle',
                parent=normal_style,
                alignment=TA_CENTER,
            )
        )
    )

    # =====================================
    # GENERATE AND SAVE PDF PERMANENTLY
    # =====================================

    document.build(story)

    pdf = buffer.getvalue()
    buffer.close()

    # Save PDF against the existing invoice.
    invoice.pdf_file.save(
        f'{invoice.invoice_number}.pdf',
        ContentFile(pdf),
        save=True
    )

    # Return the generated PDF.
    response = HttpResponse(
        pdf,
        content_type='application/pdf'
    )

    display_mode = request.GET.get('view') == '1'

    disposition = 'inline' if display_mode else 'attachment'

    response['Content-Disposition'] = (
        f'{disposition}; filename="{invoice.invoice_number}.pdf"'
    )

    return response


# ==========================================
# CUSTOMER VIEW / DOWNLOAD INVOICE
# ==========================================

@login_required(login_url='login')
def customer_view_invoice(request, invoice_id):

    # Find the customer account of the logged-in user.
    customer = Customer.objects.filter(
        user=request.user
    ).first()

    if not customer:
        return redirect('dashboard')

    # Retrieve only invoices belonging to this customer.
    invoice = get_object_or_404(
        Invoice.objects.select_related(
            'service_record__motorcycle__customer'
        ),
        pk=invoice_id,
        payment_status='paid',
        service_record__status='completed',
        service_record__motorcycle__customer=customer
    )

    record = invoice.service_record

    # Verify that a completed payment exists.
    payment = Payment.objects.filter(
        payment_summary__service_record=record,
        status='completed'
    ).order_by(
        '-paid_at',
        '-created_at'
    ).first()

    if not payment:
        messages.error(
            request,
            'A verified payment was not found for this invoice.'
        )
        return redirect('service_history')

    # Generate or retrieve the existing invoice PDF.
    return generate_or_get_invoice_pdf(
        request,
        invoice,
        payment
    )


# ==========================================
# ADMIN SPARE PARTS MANAGEMENT
# ==========================================

@login_required(login_url='login')
def admin_spare_parts(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    parts = SparePart.objects.all().order_by('name')

    # Search
    search_query = request.GET.get('q', '').strip()

    if search_query:
        parts = parts.filter(
            Q(name__icontains=search_query) |
            Q(part_number__icontains=search_query) |
            Q(brand__icontains=search_query) |
            Q(category__icontains=search_query)
        )

    # Active / inactive filter
    status = request.GET.get('status', 'active')

    if status == 'active':
        parts = parts.filter(is_active=True)
    elif status == 'inactive':
        parts = parts.filter(is_active=False)

    # Stock level filter
    stock_status = request.GET.get('stock_status', '')

    if stock_status == 'out':
        parts = parts.filter(quantity_in_stock=0)

    elif stock_status == 'low':
        parts = parts.filter(
            quantity_in_stock__gt=0,
            quantity_in_stock__lte=F('minimum_stock_level')
        )

    elif stock_status == 'sufficient':
        parts = parts.filter(
            quantity_in_stock__gt=F('minimum_stock_level')
        )

    return render(
        request,
        'service/admin_spare_parts.html',
        {
            'parts': parts,
            'search_query': search_query,
            'status': status,
            'stock_status': stock_status,
        }
    )


# ==========================================
# ADD SPARE PART
# ==========================================

@login_required(login_url='login')
def add_spare_part(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    form = SparePartForm(request.POST or None)

    if request.method == 'POST':
        if form.is_valid():
            form.save()
            return redirect('admin_spare_parts')

    return render(
        request,
        'service/add_spare_part.html',
        {'form': form}
    )


# ==========================================
# EDIT SPARE PART
# ==========================================

@login_required(login_url='login')
def edit_spare_part(request, part_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    part = get_object_or_404(SparePart, id=part_id)

    form = SparePartForm(
        request.POST or None,
        instance=part
    )

    if request.method == 'POST':
        if form.is_valid():
            form.save()
            return redirect('admin_spare_parts')

    return render(
        request,
        'service/edit_spare_part.html',
        {
            'form': form,
            'part': part,
        }
    )


# ==========================================
# ACTIVATE / DEACTIVATE SPARE PART
# ==========================================

@login_required(login_url='login')
def toggle_spare_part_status(request, part_id):

    if not request.user.is_staff:
        return redirect('dashboard')

    if request.method != 'POST':
        return redirect('admin_spare_parts')

    part = get_object_or_404(SparePart, id=part_id)

    part.is_active = not part.is_active
    part.save(update_fields=['is_active'])

    return redirect('admin_spare_parts')



# ==========================================
# STOCK IN
# ==========================================

@login_required(login_url='login')
def stock_in(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    form = StockInForm(request.POST or None)

    if request.method == 'POST':

        if form.is_valid():

            spare_part = form.cleaned_data['spare_part']
            quantity = form.cleaned_data['quantity']
            reason = form.cleaned_data['reason'].strip()

            try:

                with transaction.atomic():
                    # F() performs the stock increase directly

                    # This helps prevent lost updates when
                    # multiple admins add stock simultaneously.

                    updated_rows = SparePart.objects.filter(
                        id=spare_part.id
                    ).update(
                        quantity_in_stock=F('quantity_in_stock') + quantity
                    )

                    # Ensure the spare part still exists.
                    # If it does not, no transaction is recorded.

                    if updated_rows == 0:
                        form.add_error(
                            'spare_part',
                            'This spare part no longer exists.'
                        )
                        return render(
                            request,
                            'service/stock_in.html',
                            {'form': form}
                        )

                    # Get the updated stock from the database.
                    spare_part.refresh_from_db(
                        fields=['quantity_in_stock']
                    )

                    new_stock = spare_part.quantity_in_stock
                    previous_stock = new_stock - quantity


                    StockTransaction.objects.create(
                        spare_part=spare_part,
                        transaction_type='stock_in',
                        quantity=quantity,
                        previous_stock=previous_stock,
                        new_stock=new_stock,
                        reason=reason,
                        created_by=request.user,
                    )


                return redirect('admin_spare_parts')

            except Exception:
                form.add_error(
                    None,
                    'Unable to update stock. Please try again.'
                )

    return render(
        request,
        'service/stock_in.html',
        {'form': form}
    )



# ==========================================
# STOCK ADJUSTMENT
# ==========================================

@login_required(login_url='login')
def stock_adjustment(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    form = StockAdjustmentForm(request.POST or None)

    if request.method == 'POST':

        if form.is_valid():

            spare_part = form.cleaned_data['spare_part']
            adjustment_type = form.cleaned_data['adjustment_type']
            quantity = form.cleaned_data['quantity']
            reason = form.cleaned_data['reason']

            try:

                with transaction.atomic():

                    # Increase stock using a database-level calculation.
                    if adjustment_type == 'increase':

                        updated_rows = SparePart.objects.filter(
                            id=spare_part.id
                        ).update(
                            quantity_in_stock=F('quantity_in_stock') + quantity
                        )

                    # Decrease stock only when enough quantity is available.
                    # This condition prevents stock from becoming negative,
                    # even if another request changes the stock simultaneously.
                    else:

                        updated_rows = SparePart.objects.filter(
                            id=spare_part.id,
                            quantity_in_stock__gte=quantity
                        ).update(
                            quantity_in_stock=F('quantity_in_stock') - quantity
                        )

                    # Check whether the stock update succeeded.
                    if updated_rows == 0:

                        if not SparePart.objects.filter(
                            id=spare_part.id
                        ).exists():

                            form.add_error(
                                'spare_part',
                                'This spare part no longer exists.'
                            )

                        else:

                            form.add_error(
                                'quantity',
                                'Insufficient stock for this decrease.'
                            )

                        return render(
                            request,
                            'service/stock_adjustment.html',
                            {'form': form}
                        )

                    # Retrieve the updated stock value.
                    spare_part.refresh_from_db(
                        fields=['quantity_in_stock']
                    )

                    new_stock = spare_part.quantity_in_stock

                    # Calculate the previous stock.
                    if adjustment_type == 'increase':
                        previous_stock = new_stock - quantity
                    else:
                        previous_stock = new_stock + quantity

                    # Record the adjustment in stock transaction history.
                    StockTransaction.objects.create(
                        spare_part=spare_part,
                        transaction_type='adjustment',
                        quantity=quantity,
                        previous_stock=previous_stock,
                        new_stock=new_stock,
                        reason=f"{adjustment_type.title()}: {reason}",
                        created_by=request.user,
                    )

                return redirect('admin_spare_parts')

            except Exception:
                form.add_error(
                    None,
                    'Unable to adjust stock. Please try again.'
                )

    return render(
        request,
        'service/stock_adjustment.html',
        {'form': form}
    )



# ==========================================
# ADMIN STOCK TRANSACTION HISTORY
# ==========================================

@login_required(login_url='login')
def admin_stock_transaction_history(request):

    if not request.user.is_staff:
        return redirect('dashboard')

    # Start with all transactions, including those belonging
    # to inactive spare parts.
    transactions = StockTransaction.objects.select_related(
        'spare_part',
        'created_by'
    ).all()

    # ==========================================
    # TRIE PREFIX SEARCH + PARTIAL SEARCH
    # ==========================================

    search_query = request.GET.get('q', '').strip()

    if search_query:

        # Create a Trie containing all spare-part names
        # and part numbers.
        spare_part_trie = SparePartTrie()

        spare_parts = SparePart.objects.only(
            'id',
            'name',
            'part_number'
        )

        for part in spare_parts:

            spare_part_trie.insert(
                part.name,
                part.id
            )

            spare_part_trie.insert(
                part.part_number,
                part.id
            )

        # Use the Trie algorithm to find prefix matches.
        # Each search word is checked separately.
        prefix_part_ids = set()

        for word in search_query.lower().split():
            prefix_part_ids.update(
                spare_part_trie.search(word)
            )

        # Use Django ORM for partial matching.
        # This also finds text appearing anywhere in a name
        # or part number.
        partial_query = Q()

        for word in search_query.split():

            partial_query |= (
                Q(spare_part__name__icontains=word) |
                Q(spare_part__part_number__icontains=word)
            )

        # Combine Trie prefix matches and partial matches.
        # The OR condition avoids duplicate transactions.
        transactions = transactions.filter(
            Q(spare_part_id__in=prefix_part_ids) |
            partial_query
        )

    # ==========================================
    # TRANSACTION TYPE FILTER
    # ==========================================

    transaction_type = request.GET.get(
        'transaction_type',
        ''
    )

    valid_transaction_types = [
        choice[0]
        for choice in StockTransaction.TRANSACTION_TYPES
    ]

    if transaction_type in valid_transaction_types:

        transactions = transactions.filter(
            transaction_type=transaction_type
        )

    else:
        transaction_type = ''

    # ==========================================
    # DATE FILTER
    # ==========================================

    start_date_input = request.GET.get('start_date', '')
    end_date_input = request.GET.get('end_date', '')

    start_date = parse_date(start_date_input)
    end_date = parse_date(end_date_input)

    if start_date:
        transactions = transactions.filter(
            created_at__date__gte=start_date
        )

    if end_date:
        transactions = transactions.filter(
            created_at__date__lte=end_date
        )

    # Show newest transactions first.
    transactions = transactions.order_by('-created_at')

    return render(
        request,
        'service/admin_stock_transaction_history.html',
        {
            'transactions': transactions,
            'search_query': search_query,
            'transaction_type': transaction_type,
            'transaction_types': StockTransaction.TRANSACTION_TYPES,
            'start_date': start_date_input,
            'end_date': end_date_input,
        }
    )