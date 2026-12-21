import logging

import requests
from django import forms
from django.conf import settings
from .models import ContactMessage
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)

RECAPTCHA_VERIFY_URL = 'https://www.google.com/recaptcha/api/siteverify'


def verify_recaptcha(token, remote_ip=None):
    """Vérifie un jeton reCAPTCHA auprès de Google. Retourne True si valide."""
    if not token:
        return False
    payload = {'secret': settings.RECAPTCHA_SECRET_KEY, 'response': token}
    if remote_ip:
        payload['remoteip'] = remote_ip
    try:
        resp = requests.post(RECAPTCHA_VERIFY_URL, data=payload, timeout=5)
        resp.raise_for_status()
        result = resp.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Vérification reCAPTCHA impossible : %s", exc)
        return False
    if not result.get('success'):
        logger.info("reCAPTCHA refusé : %s", result.get('error-codes'))
        return False
    return True


class ContactForm(forms.ModelForm):
    def __init__(self, *args, remote_ip=None, **kwargs):
        self.remote_ip = remote_ip
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        if settings.RECAPTCHA_ENABLED:
            token = self.data.get('g-recaptcha-response', '')
            if not verify_recaptcha(token, self.remote_ip):
                raise forms.ValidationError(
                    _("La vérification anti-robot a échoué. Veuillez réessayer."),
                    code='recaptcha',
                )
        return cleaned_data

    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'subject', 'message']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 transition-all outline-none',
                'placeholder': _('Votre nom complet')
            }),
            'email': forms.EmailInput(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 transition-all outline-none',
                'placeholder': 'email@exemple.com'
            }),
            'subject': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 transition-all outline-none',
                'placeholder': _('Le sujet de votre message')
            }),
            'message': forms.Textarea(attrs={
                'class': 'w-full px-4 py-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white focus:ring-2 focus:ring-blue-500 transition-all outline-none min-h-[150px]',
                'placeholder': _('Comment puis-je vous aider ?')
            }),
        }
