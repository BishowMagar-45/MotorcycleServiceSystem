from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

class Customer(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True
    )

    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20)
    email = models.EmailField(unique=True)
    address = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)


class Motorcycle(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE)
    registration_number = models.CharField(max_length=20)
    brand = models.CharField(max_length=50)
    model = models.CharField(max_length=100)
    engine_number = models.CharField(max_length=100)
    current_km = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self):
        return f"{self.brand} {self.model} - {self.registration_number}"

class Appointment(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('cancelled', 'Cancelled'),
        ('completed', 'Completed'),
        ('expired', 'Expired'),
    ]

    motorcycle = models.ForeignKey(
        Motorcycle,
        on_delete=models.CASCADE
    )

    appointment_date = models.DateField()
    appointment_time = models.TimeField()
    problem_description = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=['appointment_date', 'appointment_time', 'status'],
                name='appointment_slot_idx'
            )
        ]

    def __str__(self):
        return f"{self.motorcycle.registration_number} - {self.appointment_date}"


class ServiceRecord(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
    ]

    # Appointment-based records use this relationship.
    # Walk-in records leave it empty.
    motorcycle = models.ForeignKey(
        Motorcycle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    appointment = models.OneToOneField(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    # Walk-in customer details
    walkin_customer_name = models.CharField(
        max_length=100,
        blank=True
    )

    walkin_customer_phone = models.CharField(
        max_length=20,
        blank=True
    )

    # Walk-in motorcycle details
    walkin_registration_number = models.CharField(
        max_length=20,
        blank=True
    )

    walkin_brand = models.CharField(
        max_length=50,
        blank=True
    )

    walkin_model = models.CharField(
        max_length=100,
        blank=True
    )

    service_date = models.DateField(
        default=timezone.localdate
    )

    service_type = models.CharField(max_length=100)
    problem_found = models.TextField(blank=True)
    work_performed = models.TextField(blank=True)

    service_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    estimated_time = models.CharField(
        max_length=50,
        blank=True,
        null=True
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending'
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        if self.motorcycle:
            motorcycle_name = self.motorcycle.registration_number
        else:
            motorcycle_name = self.walkin_registration_number

        return f"{motorcycle_name} - {self.service_type}"

class SparePart(models.Model):
    name = models.CharField(max_length=100)
    part_number = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)

    quantity_in_stock = models.PositiveIntegerField(default=0)

    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.part_number})"

class ServicePart(models.Model):
    service_record = models.ForeignKey(
        ServiceRecord,
        on_delete=models.CASCADE
    )

    spare_part = models.ForeignKey(
        SparePart,
        on_delete=models.PROTECT
    )

    quantity_used = models.PositiveIntegerField(default=1)

    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    def __str__(self):
        return f"{self.spare_part.name} - {self.quantity_used}"


class Invoice(models.Model):
    PAYMENT_STATUS_CHOICES = [
        ('unpaid', 'Unpaid'),
        ('partial', 'Partially Paid'),
        ('paid', 'Paid'),
    ]

    service_record = models.OneToOneField(
        ServiceRecord,
        on_delete=models.CASCADE
    )

    invoice_number = models.CharField(
        max_length=20,
        unique=True
    )

    labor_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    parts_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default='unpaid'
    )

    invoice_date = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.invoice_number
