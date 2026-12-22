from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import Article, Event, Project, Video


class StaticViewSitemap(Sitemap):
    """
    Sitemap multilingue (FR + EN avec balises xhtml:link hreflang) sans doublon.
    Chaque page principale expose un `lastmod` dynamique basé sur le contenu actif.
    """
    priority = 0.8
    changefreq = 'weekly'
    i18n = True
    alternates = True
    x_default = True

    def items(self):
        return ['home', 'projects', 'blog', 'events', 'videos', 'contact', 'legal']

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        if item == 'home':
            return 1.0
        if item == 'legal':
            return 0.3
        return 0.8

    def lastmod(self, item):
        if item == 'projects':
            obj = Project.objects.filter(is_active=True).order_by('-created_at').first()
            return obj.created_at if obj else None
        if item == 'blog':
            obj = Article.objects.filter(is_active=True).order_by('-published_date').first()
            return obj.published_date if obj else None
        if item == 'events':
            obj = Event.objects.filter(is_active=True).order_by('-date').first()
            return obj.date if obj else None
        if item == 'videos':
            obj = Video.objects.filter(is_active=True).order_by('-published_date').first()
            return obj.published_date if obj else None
        return None


class ProjectSitemap(Sitemap):
    """Sitemap dédié aux pages détail de chaque projet actif (/projects/<slug>/)."""
    priority = 0.9
    changefreq = 'monthly'
    i18n = True
    alternates = True
    x_default = True

    def items(self):
        return Project.objects.filter(is_active=True)

    def lastmod(self, obj):
        return obj.created_at
