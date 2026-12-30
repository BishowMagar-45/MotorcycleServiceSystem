from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.db.models import Q, F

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

    next_service_reminder_at = models.DateTimeField(
        null=True,
        blank=True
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


class ServicePaymentSummary(models.Model):

    PAYMENT_STATUS_CHOICES = [
        ('unpaid', 'Awaiting Payment'),
        ('paid', 'Paid'),
    ]

    service_record = models.OneToOneField(
        ServiceRecord,
        on_delete=models.CASCADE,
        related_name='payment_summary'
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

    extra_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    extra_charge_description = models.CharField(
        max_length=255,
        blank=True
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

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    paid_at = models.DateTimeField(
        null=True,
        blank=True
    )

    def save(self, *args, **kwargs):
        # Automatically calculate the total from all three charges.
        self.total_amount = (
            self.labor_charge +
            self.parts_charge +
            self.extra_charge
        )

        # Ensure total_amount is saved when update_fields is used.
        if kwargs.get('update_fields') is not None:
            kwargs['update_fields'] = set(kwargs['update_fields'])
            kwargs['update_fields'].add('total_amount')

        super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(labor_charge__gte=0),
                name='summary_labor_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(parts_charge__gte=0),
                name='summary_parts_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(extra_charge__gte=0),
                name='summary_extra_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name='summary_total_nonnegative'
            ),
            models.CheckConstraint(
                condition=(
                    Q(extra_charge=0) |
                    ~Q(extra_charge_description='')
                ),
                name='summary_extra_requires_description'
            ),
        ]

    def __str__(self):
        return f"Payment Summary - Service #{self.service_record.id}"


class SparePart(models.Model):
    name = models.CharField(max_length=100)

    part_number = models.CharField(
        max_length=50,
        unique=True
    )

    brand = models.CharField(
        max_length=100,
        blank=True
    )

    category = models.CharField(
        max_length=50,
        blank=True
    )

    description = models.TextField(blank=True)

    purchase_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    quantity_in_stock = models.PositiveIntegerField(
        default=0
    )

    minimum_stock_level = models.PositiveIntegerField(
        default=5
    )

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(purchase_price__gte=0),
                name='sparepart_purchase_price_nonnegative'
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0),
                name='sparepart_unit_price_nonnegative'
            ),
        ]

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

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['service_record', 'spare_part'],
                name='unique_part_per_service'
            ),
            models.CheckConstraint(
                condition=Q(quantity_used__gt=0),
                name='servicepart_quantity_positive'
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0),
                name='servicepart_unit_price_nonnegative'
            ),
        ]

    def __str__(self):
        return f"{self.spare_part.name} - {self.quantity_used}"

class StockTransaction(models.Model):

    TRANSACTION_TYPES = [
        ('stock_in', 'Stock Added'),
        ('stock_used', 'Stock Used'),
        ('adjustment', 'Stock Adjustment'),
        ('reversal', 'Stock Restored'),
    ]

    spare_part = models.ForeignKey(
        SparePart,
        on_delete=models.PROTECT,
        related_name='stock_transactions'
    )

    service_part = models.OneToOneField(
        ServicePart,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='stock_transaction'
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=TRANSACTION_TYPES
    )

    quantity = models.PositiveIntegerField()

    previous_stock = models.PositiveIntegerField()

    new_stock = models.PositiveIntegerField()

    reason = models.TextField(blank=True)

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name='stock_transaction_quantity_positive'
            ),
        ]

    def __str__(self):
        return (
            f"{self.spare_part.name} - "
            f"{self.get_transaction_type_display()} - "
            f"{self.quantity}"
        )

class Payment(models.Model):

    PAYMENT_METHOD_CHOICES = [
        ('cash', 'Cash'),
        ('khalti', 'Khalti'),
    ]

    PAYMENT_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('cancelled', 'Cancelled'),
    ]

    payment_summary = models.ForeignKey(
        ServicePaymentSummary,
        on_delete=models.PROTECT,
        related_name='payments',
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    # Khalti payment identifier.
    # Cash payments do not need this.
    pidx = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True
    )

    payment_url = models.URLField(
        max_length=500,
        blank=True
    )

    gateway_transaction_id = models.CharField(
        max_length=100,
        blank=True
    )

    status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default='pending'
    )

    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    paid_at = models.DateTimeField(
        null=True,
        blank=True
    )

    class Meta:
        ordering = ['-created_at']

        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=0),
                name='payment_amount_nonnegative'
            ),
            models.UniqueConstraint(
                fields=['payment_summary'],
                condition=Q(status='completed'),
                name='one_completed_payment_per_summary'
            ),
        ]

    def __str__(self):
        return (
            f"Service #{self.payment_summary.service_record.id} - "
            f"{self.get_payment_method_display()} - "
            f"{self.amount}"
        )

class Invoice(models.Model):
    PAYMENT_STATUS_CHOICES = [
        ('unpaid', 'Unpaid'),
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

    extra_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )

    extra_charge_description = models.CharField(
        max_length=255,
        blank=True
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

    # Actual final invoice issue date.
    issued_at = models.DateTimeField(
        null=True,
        blank=True
    )

    pdf_file = models.FileField(
        upload_to='invoices/',
        blank=True,
        null=True
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(extra_charge__gte=0),
                name='invoice_extra_charge_nonnegative'
            ),

            models.CheckConstraint(
                condition=(
                    Q(extra_charge=0) |
                    ~Q(extra_charge_description='')
                ),
                name='invoice_extra_charge_requires_description'
            ),
        ]

    def __str__(self):
        return self.invoice_number



class Notification(models.Model):

    NOTIFICATION_TYPES = [
        ('appointment_confirmed', 'Appointment Confirmed'),
        ('appointment_cancelled', 'Appointment Cancelled'),
        ('service_started', 'Servicing Started'),
        ('service_ready', 'Motorcycle Ready for Pickup'),
        ('invoice_available', 'Invoice Available'),
        ('service_due', 'Next Servicing Due'),
    ]

    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name='notifications'
    )

    title = models.CharField(max_length=150)

    message = models.TextField()

    notification_type = models.CharField(
        max_length=30,
        choices=NOTIFICATION_TYPES
    )

    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications'
    )

    service_record = models.ForeignKey(
        ServiceRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications'
    )

    motorcycle = models.ForeignKey(
        Motorcycle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications'
    )

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications'
    )

    is_read = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

        constraints = [
            models.UniqueConstraint(
                fields=['customer', 'notification_type', 'appointment'],
                condition=Q(
                    notification_type='appointment_confirmed',
                    appointment__isnull=False
                ),
                name='unique_appointment_confirmation_notification'
            ),
            models.UniqueConstraint(
                fields=['customer', 'notification_type', 'appointment'],
                condition=Q(
                    notification_type='appointment_cancelled',
                    appointment__isnull=False
                ),
                name='unique_appointment_cancellation_notification'
            ),
            models.UniqueConstraint(
                fields=['customer', 'notification_type', 'service_record'],
                condition=Q(
                    notification_type__in=[
                        'service_started',
                        'service_ready',
                    ],
                    service_record__isnull=False
                ),
                name='unique_service_event_notification'
            ),
            models.UniqueConstraint(
                fields=['customer', 'notification_type', 'invoice'],
                condition=Q(
                    notification_type='invoice_available',
                    invoice__isnull=False
                ),
                name='unique_invoice_notification'
            ),
            models.UniqueConstraint(
                fields=[
                    'customer',
                    'notification_type',
                    'service_record'
                ],
                condition=Q(
                    notification_type='service_due',
                    service_record__isnull=False
                ),
                name='unique_service_due_notification'
            ),
        ]

    def __str__(self):
        return f"{self.customer.name} - {self.title}"
