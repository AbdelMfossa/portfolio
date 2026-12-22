"""
Notifications asynchrones lors de la réception d'un nouveau message de contact.

Deux canaux indépendants sont supportés (activés automatiquement via .env) :
1. Bot Telegram : notification push instantanée sur téléphone/desktop.
2. Email SMTP (Gmail / Google Workspace) : avec `Reply-To` sur l'email du
   visiteur pour pouvoir lui répondre directement en un clic.

Principes d'architecture & sécurité appliqués :
- Exécution asynchrone dans un pool borné (`ThreadPoolExecutor`) :
  on ne bloque JAMAIS la réponse HTTP du visiteur le temps des appels réseau
  vers Telegram ou Gmail (qui peuvent prendre 1 à 4 secondes).
- Aucune instance ORM ni objet `request` n'est passé au thread : uniquement
  des chaînes de caractères simples (évite toute fuite de connexion MySQL).
- Isolation des pannes : si Telegram échoue, l'email est quand même envoyé
  (et inversement). Une erreur est loggée, jamais affichée au visiteur.
- Protection XSS / injection de balises Telegram : toutes les saisies
  utilisateur sont échappées avec `html.escape()`.
- Protection contre le spoofing / spam SMTP : `From` reste ton compte Gmail
  authentifié (respect SPF/DKIM), et seul `Reply-To` contient l'email du visiteur.
"""
from concurrent.futures import ThreadPoolExecutor
import html
import logging

import requests
from django.conf import settings
from django.core.mail import EmailMessage

logger = logging.getLogger(__name__)

# Pool borné à 2 threads : évite la création incontrôlée de threads en cas de pic
_notify_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='contact-notify')

# Telegram rejette tout message dépassant 4 096 caractères : on tronque l'aperçu
TELEGRAM_PREVIEW_MAX_LEN = 1500
TELEGRAM_TIMEOUT_SECONDS = 5


def _clean_header_line(value: str) -> str:
    """Supprime les sauts de ligne (protection contre l'injection d'en-têtes SMTP)."""
    return ' '.join(value.replace('\r', ' ').replace('\n', ' ').split())


def _send_telegram(name: str, email: str, subject: str, message: str, admin_url: str = '') -> None:
    """Envoie une notification formatée en HTML via l'API Bot Telegram."""
    if not settings.TELEGRAM_NOTIFICATIONS_ENABLED:
        return

    # Tronquer le message si très long pour rester sous la limite Telegram (4 096 car.)
    preview = message.strip()
    if len(preview) > TELEGRAM_PREVIEW_MAX_LEN:
        preview = preview[:TELEGRAM_PREVIEW_MAX_LEN] + '…'

    # SÉCURITÉ : toujours échapper les entrées utilisateur avec html.escape()
    # pour éviter qu'un visiteur n'injecte des balises <a>, <b> ou ne casse le parsing HTML.
    lines = [
        '📩 <b>Nouveau message de contact</b>',
        '',
        f'<b>De :</b> {html.escape(name)} ({html.escape(email)})',
        f'<b>Sujet :</b> {html.escape(subject)}',
        '',
        html.escape(preview),
    ]
    if admin_url:
        lines.extend(['', f'<a href="{html.escape(admin_url, quote=True)}">Ouvrir dans l\'admin</a>'])

    api_url = f'https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage'
    payload = {
        'chat_id': settings.TELEGRAM_CHAT_ID,
        'text': '\n'.join(lines),
        'parse_mode': 'HTML',
        # Évite que Telegram n'affiche un gros aperçu d'un lien éventuellement présent dans le message
        'disable_web_page_preview': True,
    }

    try:
        resp = requests.post(api_url, json=payload, timeout=TELEGRAM_TIMEOUT_SECONDS)
        if not resp.ok:
            # SÉCURITÉ : ne jamais logger `api_url` (qui contient le token secret du bot).
            # On récupère uniquement le code HTTP et la description renvoyée par Telegram.
            try:
                detail = resp.json().get('description', resp.reason)
            except ValueError:
                detail = resp.reason
            logger.warning("Échec notification Telegram (HTTP %s) : %s", resp.status_code, detail)
    except requests.RequestException as exc:
        logger.warning("Échec réseau notification Telegram : %s", type(exc).__name__)


def _send_email(name: str, email: str, subject: str, message: str, admin_url: str = '') -> None:
    """Envoie un email via SMTP Gmail avec `Reply-To` pointant vers le visiteur."""
    if not settings.EMAIL_NOTIFICATIONS_ENABLED:
        return

    safe_name = _clean_header_line(name)
    safe_subject = _clean_header_line(subject)

    body_lines = [
        'Tu as reçu un nouveau message depuis ton portfolio.',
        '',
        f'Nom   : {safe_name}',
        f'Email : {email}',
        f'Sujet : {safe_subject}',
        '-' * 50,
        message.strip(),
        '-' * 50,
    ]
    if admin_url:
        body_lines.append(f'Admin : {admin_url}')
    body_lines.append('')
    body_lines.append('Astuce : clique sur "Répondre" dans Gmail pour répondre directement au visiteur.')

    # SÉCURITÉ / DÉLIVRABILITÉ :
    # - from_email = ton adresse authentifiée (ne JAMAIS y mettre l'email du visiteur,
    #   sinon Gmail/SPF/DMARC le bloquera ou le marquera comme spam).
    # - reply_to   = l'adresse du visiteur, pour répondre en un clic.
    mail = EmailMessage(
        subject=f'[Portfolio] {safe_subject}',
        body='\n'.join(body_lines),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[settings.CONTACT_NOTIFICATION_EMAIL],
        reply_to=[email],
    )

    try:
        mail.send(fail_silently=False)
    except Exception as exc:
        logger.warning("Échec notification Email : %s", exc)


def _dispatch_notifications(name: str, email: str, subject: str, message: str, admin_url: str = '') -> None:
    """Exécute les deux canaux de façon indépendante dans le thread du pool."""
    _send_telegram(name, email, subject, message, admin_url)
    _send_email(name, email, subject, message, admin_url)


def notify_new_contact(contact_message, admin_url: str = '') -> None:
    """
    Point d'entrée appelé par la vue `contact` juste après `form.save()`.

    Ne fait rien si aucun canal n'est configuré (pratique en dev et en tests).
    Sinon, soumet l'envoi au pool asynchrone pour rendre la main immédiatement.
    """
    if not (settings.TELEGRAM_NOTIFICATIONS_ENABLED or settings.EMAIL_NOTIFICATIONS_ENABLED):
        return

    # On extrait uniquement des types simples (str) avant de changer de thread
    _notify_executor.submit(
        _dispatch_notifications,
        contact_message.name,
        contact_message.email,
        contact_message.subject,
        contact_message.message,
        admin_url,
    )
