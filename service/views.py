from django.shortcuts import render
from django.contrib.auth.models import User
from .forms import CustomerRegistrationForm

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
