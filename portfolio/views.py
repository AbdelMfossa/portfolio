from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse
from django.contrib import messages
from django.conf import settings
from django.urls import reverse
from django.utils.translation import gettext as _
from .forms import ContactForm
from .notifications import notify_new_contact
from .utils import get_client_ip
from .models import Tag, Project, Article, Event, Video, Certification, Skill, Experience

def home(request):
    projects = Project.objects.filter(status='production', is_active=True).prefetch_related('tags')[:2]
    articles = Article.objects.filter(is_active=True)[:3]
    recent_videos = Video.objects.filter(is_active=True)[:3]
    events = Event.objects.filter(is_active=True)[:3]
    certifications = Certification.objects.filter(is_active=True).prefetch_related('tags')
    skills = Skill.objects.filter(is_active=True)
    experiences = Experience.objects.all()
    
    return render(request, 'portfolio/index.html', {
        'projects': projects,
        'articles': articles,
        'videos': recent_videos,
        'events': events,
        'certifications': certifications,
        'skills': skills,
        'experiences': experiences,
    })

def projects(request):
    projects_list = Project.objects.filter(is_active=True).prefetch_related('tags')
    tags = Tag.objects.filter(projects__is_active=True).distinct()
    return render(request, 'portfolio/projects.html', {
        'projects': projects_list,
        'tags': tags
    })

def project_detail(request, slug):
    project = get_object_or_404(
        Project.objects.prefetch_related('tags'),
        slug=slug,
        is_active=True,
    )
    other_projects = (
        Project.objects.filter(is_active=True)
        .exclude(pk=project.pk)
        .prefetch_related('tags')[:2]
    )
    return render(request, 'portfolio/project_detail.html', {
        'project': project,
        'other_projects': other_projects,
    })

def blog(request):
    articles_list = Article.objects.filter(is_active=True).prefetch_related('tags')
    return render(request, 'portfolio/blog.html', {'articles': articles_list})

def events(request):
    events_list = Event.objects.filter(is_active=True)
    return render(request, 'portfolio/events.html', {'events': events_list})

def videos(request):
    base_qs = Video.objects.filter(is_active=True).prefetch_related('tags')
    featured_video = base_qs.filter(is_featured=True).first() or base_qs.first()
    videos_list = base_qs.exclude(id=featured_video.id) if featured_video else base_qs.none()

    return render(request, 'portfolio/videos.html', {
        'featured_video': featured_video,
        'videos': videos_list
    })

def contact(request):
    if request.method == 'POST':
        form = ContactForm(request.POST, remote_ip=get_client_ip(request))
        if form.is_valid():
            contact_msg = form.save()
            # Lien direct vers le message dans l'admin (construit de façon synchrone
            # tant que `request` est actif, puis passé au pool de notifications)
            admin_url = request.build_absolute_uri(
                reverse('admin:portfolio_contactmessage_change', args=[contact_msg.pk])
            )
            notify_new_contact(contact_msg, admin_url=admin_url)
            messages.success(request, _("Merci ! Votre message a été envoyé avec succès."))
            return redirect('contact')
        else:
            if form.has_error('__all__', 'recaptcha'):
                messages.error(request, form.non_field_errors()[0])
            else:
                messages.error(request, _("Une erreur est survenue. Veuillez vérifier les champs du formulaire."))
    else:
        form = ContactForm()
        
    return render(request, 'portfolio/contact.html', {
        'form': form,
        'recaptcha_enabled': settings.RECAPTCHA_ENABLED,
        'recaptcha_site_key': settings.RECAPTCHA_SITE_KEY,
    })

def legal(request):
    return render(request, 'portfolio/legal.html')

def trigger_error(request):
    """Fonction temporaire pour simuler une erreur 500"""
    raise Exception("Simulated Server Error")

def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        f"Sitemap: {request.scheme}://{request.get_host()}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")
