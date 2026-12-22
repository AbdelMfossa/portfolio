"""
Middleware de tracking des visiteurs pour le portfolio.

Fonctionnalités :
- Enregistrement asynchrone via un pool borné (ThreadPoolExecutor) pour éviter
  les pics de threads et fermer proprement les connexions DB à la fin de chaque tâche.
- Déduplication par session pour les humains (fenêtre de 30 min) et en mémoire
  pour les bots (sans créer de lignes dans django_session).
- L'URL admin (définie dans .env via ADMIN_URL) est exclue du tracking.
- Géolocalisation via ip-api.com avec cache LRU borné.
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import ipaddress
import json
import logging
import os
import threading
import time
import urllib.request
from urllib.parse import urlparse

from django.conf import settings
from django.db import connection
from django.utils import timezone

from portfolio.utils import get_client_ip

logger = logging.getLogger(__name__)

try:
    from user_agents import parse as parse_ua
    HAS_UA = True
except ImportError:
    HAS_UA = False

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# En mode DEBUG (dev) → IP complète affichée pour faciliter les tests.
# En production (DEBUG=False) → IP anonymisée pour la conformité RGPD.
# Pour forcer l'anonymisation même en debug : VISITOR_ANONYMIZE_IP = True dans settings.py
# ANONYMIZE_IP = getattr(settings, 'VISITOR_ANONYMIZE_IP', not settings.DEBUG)
ANONYMIZE_IP = False  # False pour le dev local uniquement

# Fenêtre de déduplication : une même page n'est comptée qu'une fois
# par session dans cet intervalle de temps.
DEDUP_WINDOW_SECONDS = 30 * 60  # 30 minutes

# Patterns de User-Agent connus pour être des bots mais qui ne se déclarent pas comme tels
# (Go-http-client, curl, Python-requests, scrapers divers...)
KNOWN_BOT_UA_PATTERNS = (
    'go-http-client', 'python-requests', 'python-urllib',
    'curl/', 'wget/', 'httpx/', 'java/', 'okhttp/',
    'scrapy', 'crawler', 'spider', 'bot', 'headless',
    'phantomjs', 'selenium', 'playwright', 'puppeteer',
    'apache-httpclient', 'libwww-perl', 'axios/',
)

# URL admin récupérée depuis le .env pour être exclue du tracking
_ADMIN_URL_PREFIX = '/' + os.environ.get('ADMIN_URL', 'admin/')

# Cache LRU borné des résultats de géolocalisation (IP → dict)
_GEO_CACHE_MAX = 2048
_geo_cache: OrderedDict = OrderedDict()
_geo_lock = threading.Lock()

# Déduplication en mémoire pour les bots (évite de créer des sessions DB)
_BOT_DEDUP_MAX = 500
_bot_dedup: OrderedDict = OrderedDict()
_bot_dedup_lock = threading.Lock()

# Pool borné pour les écritures asynchrones (évite les pics de threads & connexions MySQL)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='visitor-log')


def _get_ignored_prefixes() -> tuple:
    """Retourne la liste des préfixes d'URL à ne pas loguer."""
    return (
        '/static/', '/media/', '/favicon', '/rosetta/', '/robots.txt',
        '/sitemap', '/__debug__', '/jsi18n/',
        _ADMIN_URL_PREFIX,  # URL admin dynamique depuis .env (ex: /url-ghost/)
    )


# ---------------------------------------------------------------------------
# Fonctions utilitaires
# ---------------------------------------------------------------------------

def _anonymize_ip(ip: str) -> str:
    """Masque les 2 derniers octets IPv4 ou la moitié d'une IPv6 (conformité RGPD).
    Le résultat reste une IP valide (ex. 41.202.0.0, 2001:db8:1:2::)."""
    if not ip:
        return ''
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ''
    prefix = 16 if addr.version == 4 else 64
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False).network_address)


def _get_client_ip(request) -> str:
    """IP réelle et validée du visiteur (cf. portfolio.utils.get_client_ip)."""
    return get_client_ip(request)


def _parse_user_agent(ua_string: str) -> tuple:
    """Retourne (browser, browser_version, os_name, device_type)."""
    browser = browser_version = os_name = device_type = ''
    if HAS_UA and ua_string:
        ua = parse_ua(ua_string)
        browser = ua.browser.family or ''
        browser_version = ua.browser.version_string or ''
        os_name = ua.os.family or ''
        if ua.is_bot:
            device_type = 'bot'
        elif ua.is_mobile:
            device_type = 'mobile'
        elif ua.is_tablet:
            device_type = 'tablet'
        elif ua.is_pc:
            device_type = 'desktop'
        else:
            device_type = 'other'

    if device_type != 'bot':
        ua_lower = ua_string.lower()
        if any(pattern in ua_lower for pattern in KNOWN_BOT_UA_PATTERNS):
            device_type = 'bot'
            if not browser:
                browser = ua_string.split('/')[0][:50] if ua_string else 'Bot inconnu'

    return browser, browser_version, os_name, device_type


def _get_geo(ip: str) -> dict:
    """
    Géolocalise une IP via ip-api.com (gratuit, sans clé API) avec cache LRU borné.

    - En mode DEBUG : retourne des données fictives pour les IPs locales (127.x, 192.168.x…)
      afin de tester l'interface admin sans serveur de production.
    - En production : les IPs locales retournent un dict vide (aucune requête réseau faite).
    """
    if not ip:
        return {}

    is_local = ip.startswith(('127.', '192.168.', '10.', '::1'))
    if is_local:
        if settings.DEBUG:
            return {
                'country':      'Local (Dev)',
                'country_code': 'XX',
                'region':       'Localhost',
                'city':         'Développement',
            }
        return {}

    with _geo_lock:
        if ip in _geo_cache:
            _geo_cache.move_to_end(ip)
            return _geo_cache[ip]

    try:
        url = f"http://ip-api.com/json/{ip}?fields=status,country,countryCode,regionName,city"
        with urllib.request.urlopen(url, timeout=2) as resp:
            data = json.loads(resp.read())
            if data.get('status') == 'success':
                result = {
                    'country':      data.get('country', ''),
                    'country_code': data.get('countryCode', ''),
                    'region':       data.get('regionName', ''),
                    'city':         data.get('city', ''),
                }
                with _geo_lock:
                    _geo_cache[ip] = result
                    _geo_cache.move_to_end(ip)
                    if len(_geo_cache) > _GEO_CACHE_MAX:
                        _geo_cache.popitem(last=False)
                return result
    except Exception:
        pass
    return {}


def _get_referrer_domain(referrer: str) -> str:
    """Extrait le domaine (sans www.) depuis une URL référente."""
    try:
        parsed = urlparse(referrer)
        domain = parsed.netloc.lower()
        if domain.startswith('www.'):
            domain = domain[4:]
        return domain
    except Exception:
        return ''


def _compute_session_hash(raw_ip: str, ua_string: str) -> str:
    """Génère une clé de session anonyme à partir de l'IP + User-Agent."""
    raw = f"{raw_ip}{ua_string}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


# ---------------------------------------------------------------------------
# Déduplication
# ---------------------------------------------------------------------------

def _should_log_bot(raw_ip: str, path: str) -> bool:
    """Déduplique les visites de bots en mémoire sans créer de session en base."""
    key = (raw_ip, path)
    now_ts = time.time()
    with _bot_dedup_lock:
        last_ts = _bot_dedup.get(key)
        if last_ts and (now_ts - last_ts) < DEDUP_WINDOW_SECONDS:
            return False
        _bot_dedup[key] = now_ts
        _bot_dedup.move_to_end(key)
        if len(_bot_dedup) > _BOT_DEDUP_MAX:
            _bot_dedup.popitem(last=False)
    return True


def _should_log(request, path: str) -> bool:
    """
    Retourne True uniquement si cette visite humaine doit être enregistrée.

    Logique : si la même session a déjà visité cette page dans les
    DEDUP_WINDOW_SECONDS dernières secondes, on renvoie False (doublon ignoré).
    Sinon, on mémorise la visite dans la session Django et on renvoie True.
    """
    if not hasattr(request, 'session'):
        return True

    now_ts = time.time()
    visited = request.session.get('_visited_pages', {})

    last_visit_ts = visited.get(path)
    if last_visit_ts and (now_ts - last_visit_ts) < DEDUP_WINDOW_SECONDS:
        return False

    visited[path] = now_ts

    if len(visited) > 50:
        oldest_key = min(visited, key=visited.get)
        del visited[oldest_key]

    request.session['_visited_pages'] = visited
    request.session.modified = True
    return True


# ---------------------------------------------------------------------------
# Enregistrement asynchrone
# ---------------------------------------------------------------------------

def _log_visit_async(path: str, raw_ip: str, ua_string: str, referrer: str,
                     language: str, browser: str, browser_version: str,
                     os_name: str, device_type: str):
    """
    Enregistre la visite en base de données dans un worker du pool.
    Ferme systématiquement la connexion DB du thread pour éviter toute fuite MySQL.
    """
    from portfolio.models import VisitorLog

    try:
        geo = _get_geo(raw_ip)
        stored_ip = raw_ip if not ANONYMIZE_IP else _anonymize_ip(raw_ip)

        VisitorLog.objects.create(
            page            = path[:300],
            ip_address      = stored_ip or None,
            session_key     = _compute_session_hash(raw_ip, ua_string),
            country         = geo.get('country', '')[:100],
            country_code    = geo.get('country_code', '')[:5],
            city            = geo.get('city', '')[:100],
            region          = geo.get('region', '')[:100],
            browser         = browser[:100],
            browser_version = browser_version[:30],
            os              = os_name[:100],
            device_type     = device_type or 'other',
            referrer        = referrer[:500],
            referrer_domain = _get_referrer_domain(referrer)[:150],
            language        = language,
            user_agent      = ua_string[:500],
            timestamp       = timezone.now(),
        )
    except Exception as exc:
        logger.debug("VisitorLog write skipped: %s", exc)
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# Middleware principal
# ---------------------------------------------------------------------------

class VisitorTrackingMiddleware:
    """
    Middleware Django léger pour le tracking des visiteurs.

    1. Laisse passer la requête normalement
    2. Vérifie exclusions, Content-Type, statut 200, méthode GET
    3. Détecte les bots avant toute écriture de session (évite de gonfler django_session)
    4. Soumet l'enregistrement au pool borné (ThreadPoolExecutor)
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        # 1) Exclure les chemins ignorés (statiques, admin, favicon…)
        path = request.path
        if any(path.startswith(p) for p in _get_ignored_prefixes()):
            return response

        # 2) Ne logger que les pages HTML (pas les images, JS, CSS…)
        content_type = response.get('Content-Type', '')
        if 'text/html' not in content_type:
            return response

        # 3) Ne logger que les succès (200 OK)
        if response.status_code != 200:
            return response

        # 4) GET uniquement
        if request.method != 'GET':
            return response

        # 5) Extraire les infos de la requête de façon synchrone
        raw_ip = _get_client_ip(request)
        ua_string = request.META.get('HTTP_USER_AGENT', '')
        referrer = request.META.get('HTTP_REFERER', '')
        language = request.META.get('HTTP_ACCEPT_LANGUAGE', '').split(',')[0][:20]
        browser, browser_version, os_name, device_type = _parse_user_agent(ua_string)

        # 6) Déduplication : bots en mémoire (pas de session DB), humains en session
        if device_type == 'bot':
            if not _should_log_bot(raw_ip, path):
                return response
        else:
            if not _should_log(request, path):
                return response

        # 7) Enregistrement asynchrone via le pool borné
        _executor.submit(
            _log_visit_async,
            path, raw_ip, ua_string, referrer, language,
            browser, browser_version, os_name, device_type,
        )

        return response
