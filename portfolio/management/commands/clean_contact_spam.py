"""
Détecte (et supprime sur demande) les messages de contact envoyés par des bots.

  python manage.py clean_contact_spam            # simulation : liste ce qui serait supprimé
  python manage.py clean_contact_spam --delete   # suppression effective

Les messages conservés sont affichés pour une vérification manuelle.
"""
import re
from collections import Counter

from django.core.management.base import BaseCommand

from portfolio.models import ContactMessage

LINK_SPAM = re.compile(
    r'telegra\.ph|come\.ac|bit\.ly|tinyurl\.com|t\.me/|cutt\.ly|rebrand\.ly|is\.gd|goo\.su|myxa\.cc',
    re.I)
MONEY_SPAM = re.compile(
    r'promo code|jackpot|per month|lamborghini|rolls-royce|casino|crypto|bitcoin|earn \$', re.I)
SPAM_DOMAINS = {'formtests.info', 'immenseignite.info', 'freeb2bdata.org', 'notlettersmail.com',
                'fextemp.com', 'merepost.com'}
OWN_DOMAIN = 'abdelmfossa.com'
# Même nom utilisé pour au moins N messages -> campagne automatisée
MASS_SENDER_THRESHOLD = 5


def spam_reasons(msg, name_counts):
    reasons = []
    text = f"{msg.subject} {msg.message}"
    domain = msg.email.rsplit('@', 1)[-1].lower()

    if LINK_SPAM.search(text):
        reasons.append('lien de redirection (telegra.ph, raccourcisseur...)')
    if MONEY_SPAM.search(text):
        reasons.append('arnaque financière')
    if domain in SPAM_DOMAINS:
        reasons.append(f'domaine connu de spam ({domain})')
    if domain == OWN_DOMAIN:
        reasons.append(f'usurpation du domaine {OWN_DOMAIN}')
    if ' ' not in msg.message.strip() and len(msg.message.strip()) >= 15:
        reasons.append('message incohérent (aucun espace)')
    if re.search(r'\d{5,}', msg.name) and re.search(r'\d{5,}', msg.subject):
        reasons.append('nom/sujet générés (suites de chiffres)')
    if re.search(r'https?://|www\.|<a |\* \* \*', msg.name, re.I):
        reasons.append('lien ou balise dans le champ nom')
    if re.search(r'\b[a-zA-Z]{20,}\b', text):
        reasons.append('charabia (mot de 20+ lettres)')
    if name_counts[msg.name] >= MASS_SENDER_THRESHOLD:
        reasons.append(f'envoi de masse ({name_counts[msg.name]} messages au nom de "{msg.name}")')
    return reasons


class Command(BaseCommand):
    help = "Détecte et supprime les messages de contact de bots (simulation par défaut)."

    def add_arguments(self, parser):
        parser.add_argument('--delete', action='store_true', help="Supprimer réellement les messages détectés.")
        parser.add_argument('--show-kept', action='store_true', default=True,
                            help="Afficher les messages conservés (par défaut).")

    def handle(self, *args, **opts):
        messages = list(ContactMessage.objects.all())
        name_counts = Counter(m.name for m in messages)

        spam, kept, by_reason = [], [], Counter()
        for m in messages:
            reasons = spam_reasons(m, name_counts)
            if reasons:
                spam.append(m)
                by_reason[reasons[0]] += 1
            else:
                kept.append(m)

        self.stdout.write(f"Messages : {len(messages)} | spam détecté : {len(spam)} | conservés : {len(kept)}\n")
        self.stdout.write("Motif principal de détection :")
        for reason, n in by_reason.most_common():
            self.stdout.write(f"  {n:4d}  {reason}")

        if opts['show_kept']:
            self.stdout.write("\nMessages CONSERVÉS (à vérifier) :")
            for m in kept:
                excerpt = ' '.join(m.message.split())[:110]
                self.stdout.write(f"  #{m.pk} [{m.created_at:%Y-%m-%d}] {m.name} <{m.email}> — {m.subject[:60]}\n"
                                  f"        {excerpt}")

        if opts['delete']:
            deleted, _ = ContactMessage.objects.filter(pk__in=[m.pk for m in spam]).delete()
            self.stdout.write(self.style.SUCCESS(f"\n{deleted} messages supprimés."))
        else:
            self.stdout.write(self.style.WARNING("\nSimulation : rien n'a été supprimé. Relance avec --delete pour supprimer."))
