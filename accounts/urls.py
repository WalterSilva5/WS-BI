from django.urls import path

from accounts import views

urlpatterns = [
    path("login/", views.entrar, name="login"),
    path("login", views.entrar),
    path("logout/", views.sair, name="logout"),
    path("logout", views.sair),
]
