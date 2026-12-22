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
    TELEGRAM_NOTIFICATIONS_ENABLED=False,
    EMAIL_NOTIFICATIONS_ENABLED=False,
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


@override_settings(
    RECAPTCHA_ENABLED=False,
    TELEGRAM_NOTIFICATIONS_ENABLED=False,
    EMAIL_NOTIFICATIONS_ENABLED=False,
)
class ContactWithoutRecaptchaTests(TestCase):
    def test_form_works_when_recaptcha_disabled(self):
        resp = self.client.post(reverse('contact'), VALID_DATA)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ContactMessage.objects.count(), 1)
        self.assertNotContains(self.client.get(reverse('contact')), 'recaptcha/api.js')


class ClientIpTests(TestCase):
    def setUp(self):
        from django.test import RequestFactory
        self.rf = RequestFactory()

    def _ip(self, **meta):
        from .utils import get_client_ip
        return get_client_ip(self.rf.get('/', **meta))

    def test_x_real_ip_is_used(self):
        self.assertEqual(self._ip(HTTP_X_REAL_IP='41.202.1.2', REMOTE_ADDR=''), '41.202.1.2')

    def test_x_forwarded_for_is_ignored(self):
        # Le premier élément de X-Forwarded-For est contrôlé par le client
        self.assertEqual(self._ip(HTTP_X_FORWARDED_FOR='1.2.3.4', HTTP_X_REAL_IP='41.202.1.2'), '41.202.1.2')

    def test_injected_value_is_rejected(self):
        self.assertEqual(self._ip(HTTP_X_REAL_IP='AWS_SECRET=${env:X}', REMOTE_ADDR=''), '')

    def test_falls_back_to_remote_addr(self):
        self.assertEqual(self._ip(REMOTE_ADDR='127.0.0.1'), '127.0.0.1')

    def test_anonymized_ip_is_still_valid(self):
        from .middleware import _anonymize_ip
        self.assertEqual(_anonymize_ip('41.202.33.44'), '41.202.0.0')
        self.assertEqual(_anonymize_ip('2001:db8:1:2:3:4:5:6'), '2001:db8:1:2::')
        self.assertEqual(_anonymize_ip('garbage'), '')


class PerformanceAndSecurityTests(TestCase):
    def test_projects_view_has_no_n_plus_one(self):
        from .models import Project, Tag
        tags = [Tag.objects.create(name=f'Tag{i}', slug=f'tag{i}') for i in range(4)]
        for i in range(6):
            p = Project.objects.create(
                title=f'Projet {i}', description='Desc', impact='Impact',
                status='production', is_active=True,
            )
            p.tags.set(tags)

        # Avec prefetch_related('tags'), seulement 3 requêtes (tags + projets + prefetch)
        # quel que soit le nombre de projets (avant : 2N + 2 requêtes).
        with self.assertNumQueries(3):
            resp = self.client.get(reverse('projects'), HTTP_USER_AGENT='python-requests/2.32.5')
        self.assertEqual(resp.status_code, 200)

    def test_bot_visit_does_not_create_session(self):
        from django.contrib.sessions.models import Session
        Session.objects.all().delete()
        resp = self.client.get(
            reverse('home'),
            HTTP_USER_AGENT='python-requests/2.32.5',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Session.objects.count(), 0)

    def test_shortlink_increment_clicks_atomic(self):
        from shortener.models import ShortLink
        link = ShortLink.objects.create(short_code='demo', target_url='https://example.com')
        link.increment_clicks()
        link.increment_clicks()
        link.refresh_from_db()
        self.assertEqual(link.clicks, 2)


class ContactNotificationTests(TestCase):
    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        EMAIL_NOTIFICATIONS_ENABLED=True,
        DEFAULT_FROM_EMAIL='owner@gmail.com',
        CONTACT_NOTIFICATION_EMAIL='owner@gmail.com',
        TELEGRAM_NOTIFICATIONS_ENABLED=True,
        TELEGRAM_BOT_TOKEN='123:TEST-TOKEN',
        TELEGRAM_CHAT_ID='999888',
    )
    def test_telegram_and_email_are_sent_safely(self):
        from django.core import mail
        from .notifications import _dispatch_notifications

        with mock.patch('portfolio.notifications.requests.post') as post:
            post.return_value.raise_for_status.return_value = None
            _dispatch_notifications(
                name='Alice <script>',
                email='alice@example.com',
                subject='Projet Cloud',
                message='Bonjour <b>Abdel</b> !',
                admin_url='https://abdelmfossa.com/secret/portfolio/contactmessage/1/change/',
            )

        # 1) Vérification Telegram : HTML échappé + timeout défini
        post.assert_called_once()
        tg_url = post.call_args.args[0]
        tg_payload = post.call_args.kwargs['json']
        self.assertIn('123:TEST-TOKEN/sendMessage', tg_url)
        self.assertEqual(tg_payload['chat_id'], '999888')
        self.assertEqual(tg_payload['parse_mode'], 'HTML')
        self.assertIn('Alice &lt;script&gt;', tg_payload['text'])
        self.assertIn('&lt;b&gt;Abdel&lt;/b&gt;', tg_payload['text'])
        self.assertEqual(post.call_args.kwargs['timeout'], 5)

        # 2) Vérification Email : From = propriétaire, Reply-To = visiteur
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.from_email, 'owner@gmail.com')
        self.assertEqual(sent.to, ['owner@gmail.com'])
        self.assertEqual(sent.reply_to, ['alice@example.com'])
        self.assertEqual(sent.subject, '[Portfolio] Projet Cloud')
        self.assertIn('https://abdelmfossa.com/secret/portfolio/contactmessage/1/change/', sent.body)

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        EMAIL_NOTIFICATIONS_ENABLED=True,
        DEFAULT_FROM_EMAIL='owner@gmail.com',
        CONTACT_NOTIFICATION_EMAIL='owner@gmail.com',
        TELEGRAM_NOTIFICATIONS_ENABLED=True,
        TELEGRAM_BOT_TOKEN='123:TEST-TOKEN',
        TELEGRAM_CHAT_ID='999888',
    )
    def test_telegram_failure_does_not_block_email(self):
        import requests
        from django.core import mail
        from .notifications import _dispatch_notifications

        with mock.patch('portfolio.notifications.requests.post', side_effect=requests.Timeout('timeout')):
            _dispatch_notifications('Bob', 'bob@example.com', 'Test', 'Message')

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].reply_to, ['bob@example.com'])

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        EMAIL_NOTIFICATIONS_ENABLED=False,
        TELEGRAM_NOTIFICATIONS_ENABLED=False,
    )
    def test_disabled_channels_do_nothing(self):
        from django.core import mail
        from .notifications import _dispatch_notifications

        with mock.patch('portfolio.notifications.requests.post') as post:
            _dispatch_notifications('Bob', 'bob@example.com', 'Test', 'Message')
        post.assert_not_called()
        self.assertEqual(len(mail.outbox), 0)


class SeoTests(TestCase):
    def test_canonical_strips_query_params_and_includes_hreflang(self):
        resp = self.client.get('/projects/?utm_source=linkedin', HTTP_USER_AGENT='python-requests/2.32.5')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '<link rel="canonical" href="http://testserver/projects/">')
        self.assertContains(resp, '<meta property="og:url" content="http://testserver/projects/">')
        self.assertContains(resp, 'hreflang="fr" href="http://testserver/projects/"')
        self.assertContains(resp, 'hreflang="en" href="http://testserver/en/projects/"')
        self.assertContains(resp, 'hreflang="x-default" href="http://testserver/projects/"')
        self.assertContains(resp, '<meta property="og:locale" content="fr_FR">')

    def test_english_page_uses_valid_og_locale(self):
        resp = self.client.get('/en/projects/', HTTP_USER_AGENT='python-requests/2.32.5')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '<meta property="og:locale" content="en_US">')

    def test_sitemap_is_multilingual_and_has_no_duplicates(self):
        import xml.etree.ElementTree as ET
        resp = self.client.get('/sitemap.xml')
        self.assertEqual(resp.status_code, 200)
        root = ET.fromstring(resp.content)
        ns = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        locs = [el.text for el in root.findall('.//sm:loc', ns)]
        self.assertEqual(len(locs), len(set(locs)), f"Doublons dans sitemap: {locs}")
        self.assertTrue(any('/en/projects/' in u for u in locs))
        self.assertTrue(any(u.endswith('/projects/') for u in locs))

    def test_favicon_root_redirects_permanently(self):
        resp = self.client.get('/favicon.ico')
        self.assertEqual(resp.status_code, 301)
        self.assertIn('favicon/favicon.ico', resp['Location'])


    def test_project_detail_and_sitemap(self):
        from .models import Project
        p = Project.objects.create(
            title='Mon Super Projet',
            description='Description complète du projet.',
            impact='Gain de 40% de temps',
            status='production',
            is_active=True,
        )
        self.assertEqual(p.slug, 'mon-super-projet')

        resp = self.client.get(p.get_absolute_url(), HTTP_USER_AGENT='python-requests/2.32.5')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Mon Super Projet')
        self.assertContains(resp, 'hreflang="en" href="http://testserver/en/projects/mon-super-projet/"')
        self.assertContains(resp, '"@type": "CreativeWork"')

        sitemap_resp = self.client.get('/sitemap.xml')
        self.assertContains(sitemap_resp, '/projects/mon-super-projet/')
        self.assertContains(sitemap_resp, '/en/projects/mon-super-projet/')

    def test_legal_page_and_static_tailwind(self):
        resp_fr = self.client.get('/legal/', HTTP_USER_AGENT='python-requests/2.32.5')
        self.assertEqual(resp_fr.status_code, 200)
        self.assertContains(resp_fr, 'Mentions légales')
        self.assertContains(resp_fr, 'portfolio/css/tailwind.css')
        self.assertNotContains(resp_fr, 'cdn.tailwindcss.com')

        resp_en = self.client.get('/en/legal/', HTTP_USER_AGENT='python-requests/2.32.5')
        self.assertEqual(resp_en.status_code, 200)
        self.assertContains(resp_en, 'Legal Notice & Privacy Policy')
