import os
from django.contrib import admin
from django.urls import path, include
from django.contrib.sitemaps.views import sitemap
from portfolio.sitemaps import StaticViewSitemap, ProjectSitemap, EventSitemap
from portfolio.feeds import LatestArticlesFeed
from portfolio.views import robots_txt

from django.contrib.staticfiles.storage import staticfiles_storage
from django.http import Http404
from django.views.generic.base import RedirectView

# On récupère l'URL secrète depuis le .env, avec 'admin/' comme fallback de sécurité
ADMIN_URL = os.getenv('ADMIN_URL', 'admin/')

def admin_honeypot(request):
    """Leurre pour les robots cherchant l'URL admin par défaut"""
    raise Http404()


class FaviconRedirectView(RedirectView):
    """Redirige /favicon.ico vers le fichier statique (résolu à la requête, compatible ManifestStaticFilesStorage)."""
    permanent = True

    def get_redirect_url(self, *args, **kwargs):
        return staticfiles_storage.url('portfolio/images/favicon/favicon.ico')

from django.conf import settings
from django.conf.urls.static import static

from django.conf.urls.i18n import i18n_patterns

sitemaps = {
    'static': StaticViewSitemap,
    'projects': ProjectSitemap,
    'events': EventSitemap,
}

urlpatterns = [
    # Si ADMIN_URL est différent du classique 'admin/', on bloque le chemin classique
    path('admin/', admin_honeypot) if ADMIN_URL != 'admin/' else path('__placeholder__/', admin_honeypot),
    path(f'{ADMIN_URL}rosetta/', include('rosetta.urls')),
    path(f'{ADMIN_URL}', admin.site.urls),
    path('i18n/', include('django.conf.urls.i18n')),
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),
    path('robots.txt', robots_txt, name='robots_txt'),
    path('favicon.ico', FaviconRedirectView.as_view(), name='favicon'),
    path('feed/', LatestArticlesFeed(), name='article_feed'),
]

urlpatterns += i18n_patterns(
    path('', include('portfolio.urls')),
    path('', include('shortener.urls')),
    prefix_default_language=False
)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
