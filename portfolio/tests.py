from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import ContactMessage

VALID_DATA = {
    'name': 'Jean Test',
    'email': 'jean@example.com',
    'subject': 'Projet',
    'message': 'Bonjour, je souhaite discuter.',
}


@override_settings(
    RECAPTCHA_ENABLED=True,
    RECAPTCHA_SITE_KEY='site-key-test',
    RECAPTCHA_SECRET_KEY='secret-key-test',
)
class ContactRecaptchaTests(TestCase):
    def _post(self, data, google_response=None):
        with mock.patch('portfolio.forms.requests.post') as post:
            post.return_value.json.return_value = google_response or {}
            post.return_value.raise_for_status.return_value = None
            resp = self.client.post(reverse('contact'), data)
        return resp, post

    def test_page_includes_invisible_recaptcha(self):
        resp = self.client.get(reverse('contact'))
        self.assertContains(resp, 'data-size="invisible"')
        self.assertContains(resp, 'data-sitekey="site-key-test"')
        self.assertContains(resp, 'recaptcha/api.js')

    def test_missing_token_is_rejected(self):
        resp, post = self._post(VALID_DATA)
        self.assertEqual(resp.status_code, 200)
        post.assert_not_called()
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_invalid_token_is_rejected(self):
        data = {**VALID_DATA, 'g-recaptcha-response': 'bad'}
        resp, post = self._post(data, {'success': False, 'error-codes': ['invalid-input-response']})
        post.assert_called_once()
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_valid_token_saves_message(self):
        data = {**VALID_DATA, 'g-recaptcha-response': 'good'}
        resp, post = self._post(data, {'success': True})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ContactMessage.objects.count(), 1)
        self.assertEqual(post.call_args.kwargs['data']['secret'], 'secret-key-test')


@override_settings(RECAPTCHA_ENABLED=False)
class ContactWithoutRecaptchaTests(TestCase):
    def test_form_works_when_recaptcha_disabled(self):
        resp = self.client.post(reverse('contact'), VALID_DATA)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ContactMessage.objects.count(), 1)
        self.assertNotContains(self.client.get(reverse('contact')), 'recaptcha/api.js')
