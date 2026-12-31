"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from service import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name = 'home'),
    path('register/', views.register, name='register'),
    path('login/', views.customer_login, name='login'),
    path('logout/', views.customer_logout, name='logout'),
    path('dashboard/', views.customer_dashboard, name='dashboard'),
    path('admin-dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('customer-notifications/',views.customer_notifications,name='customer_notifications'),
    path('mark-notification-read/<int:notification_id>/',views.mark_notification_read,name='mark_notification_read'),
    path('my-motorcycles/', views.my_motorcycles, name='my_motorcycles'),
    path('add-motorcycle/', views.add_motorcycle, name='add_motorcycle'),
    path('book-appointment/', views.book_appointment, name='book_appointment'),
    path('my-appointments/', views.my_appointments, name='my_appointments'),
    path('cancel-appointment/<int:appointment_id>/',views.cancel_appointment,name='cancel_appointment'),
    path('service-history/',views.service_history,name='service_history'),
    path('customer-invoice/<int:invoice_id>/',views.customer_view_invoice,name='customer_view_invoice'),
    path('admin-appointments/',views.admin_appointments,name='admin_appointments'),
    path('update-appointment/<int:appointment_id>/',views.update_appointment_status,name='update_appointment_status'),
    path('admin-service-records/',views.admin_service_records,name='admin_service_records'),
    path('admin-service-record-history/',views.admin_service_record_history,name='admin_service_record_history'),
    path('admin-invoice-management/',views.admin_invoice_management,name='admin_invoice_management'),
    path('add-service-record/',views.add_service_record,name='add_service_record'),
    path('edit-service-record/<int:record_id>/',views.edit_service_record,name='edit_service_record'),
    path('complete-service-record/<int:record_id>/',views.complete_service_record,name='complete_service_record'),
    path('update-service-status/<int:record_id>/',views.update_service_status,name='update_service_status'),
    path('admin-service-bill-review/<int:record_id>/',views.admin_service_bill_review,name='admin_service_bill_review'),
    path('admin-khalti-qr/<int:record_id>/',views.admin_khalti_qr_payment,name='admin_khalti_qr_payment'),
    path('initiate-khalti-payment/<int:record_id>/',views.initiate_khalti_payment,name='initiate_khalti_payment'),
    path('admin-invoice/<int:invoice_id>/',views.admin_download_invoice,name='admin_download_invoice'),
    path('delete-service-record/<int:record_id>/',views.delete_service_record,name='delete_service_record'),
    path('admin-spare-parts/',views.admin_spare_parts,name='admin_spare_parts'),
    path('add-spare-part/',views.add_spare_part,name='add_spare_part'),
    path('edit-spare-part/<int:part_id>/',views.edit_spare_part,name='edit_spare_part'),
    path('toggle-spare-part-status/<int:part_id>/',views.toggle_spare_part_status,name='toggle_spare_part_status'),
    path('stock-in/',views.stock_in,name='stock_in'),
    path('stock-adjustment/', views.stock_adjustment, name='stock_adjustment'),
    path('admin-stock-transaction-history/',views.admin_stock_transaction_history,name='admin_stock_transaction_history'),
]
