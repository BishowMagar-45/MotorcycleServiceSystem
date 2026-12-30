
from service.models import Customer, Notification


def customer_unread_notification_count(request):

    unread_count = 0

    if request.user.is_authenticated and not request.user.is_staff:

        customer = Customer.objects.filter(
            user=request.user
        ).first()

        if customer:
            unread_count = Notification.objects.filter(
                customer=customer,
                is_read=False
            ).count()

    return {
        'unread_notification_count': unread_count
    }
