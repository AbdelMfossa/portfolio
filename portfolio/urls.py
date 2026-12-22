from django.conf import settings
from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('projects/', views.projects, name='projects'),
    path('projects/<slug:slug>/', views.project_detail, name='project_detail'),
    path('blog/', views.blog, name='blog'),
    path('events/', views.events, name='events'),
    path('videos/', views.videos, name='videos'),
    path('contact/', views.contact, name='contact'),
    path('legal/', views.legal, name='legal'),
]

if settings.DEBUG:
    urlpatterns += [
        path('trigger-error/', views.trigger_error),
    ]
