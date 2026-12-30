
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from service.models import ServiceRecord, Notification


class Command(BaseCommand):

    help = 'Send notifications for motorcycles due for servicing.'

    def handle(self, *args, **options):

        current_time = timezone.now()

        due_records = ServiceRecord.objects.select_related(
            'motorcycle',
            'motorcycle__customer',
            'motorcycle__customer__user'
        ).filter(
            status='completed',
            motorcycle__isnull=False,
            motorcycle__customer__user__isnull=False,
            next_service_reminder_at__lte=current_time
        ).order_by('next_service_reminder_at')

        notifications_created = 0
        skipped_records = 0

        for record in due_records:

            motorcycle = record.motorcycle
            customer = motorcycle.customer

            # Check whether a newer completed service
            # exists for this motorcycle.
            newer_service_exists = ServiceRecord.objects.filter(
                motorcycle_id=motorcycle.id,
                status='completed'
            ).exclude(
                id=record.id
            ).filter(
                Q(created_at__gt=record.created_at) |
                Q(
                    created_at=record.created_at,
                    id__gt=record.id
                )
            ).exists()

            # Ignore outdated reminder cycles.
            if newer_service_exists:
                skipped_records += 1
                continue

            # Create only one notification per service cycle.
            notification, created = Notification.objects.get_or_create(
                customer=customer,
                notification_type='service_due',
                service_record=record,
                defaults={
                    'title': 'Motorcycle Servicing Due',

                    'message': (
                        'Your motorcycle is due for its next servicing. '
                        f'Motorcycle: {motorcycle.registration_number}. '
                        'Please contact Brothers Auto Point to '
                        'schedule your next servicing.'
                    ),

                    'motorcycle': motorcycle,
                }
            )

            if created:
                notifications_created += 1

                self.stdout.write(
                    self.style.SUCCESS(
                        f'Reminder sent to {customer.name} '
                        f'for {motorcycle.registration_number}.'
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(
                f'Completed. Notifications created: '
                f'{notifications_created}. '
                f'Outdated reminders skipped: {skipped_records}.'
            )
        )
