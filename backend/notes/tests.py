"""A note belongs to the person who wrote it."""

from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from access_codes.models import SubscriptionCode, SubscriptionCodeAcceptance
from bots.models import Bot, BotGroup

from .models import Note

NOTES_URL = '/api/notes/'


def make_user(name, role):
    users = get_user_model().objects
    user = users.create_user(
        email=f'{name}@example.com', name=name, password='local-test',
        external_user_id=users.count() + 1,
    )
    user._cached_role = role
    return user


class NotePrivacyTests(APITestCase):
    def setUp(self):
        self.teacher = make_user('teacher', 'CREATOR')
        self.author = make_user('author', 'SB_USER')
        self.classmate = make_user('classmate', 'SB_USER')
        self.outsider = make_user('outsider', 'SB_USER')
        group = BotGroup.objects.create(owner=self.teacher, title='National parks')
        self.bot = Bot.objects.create(
            user=self.teacher, bot_group=group, title='Ranger', subject='Parks', topic='Trails'
        )
        code = SubscriptionCode.objects.create(
            code='PARKS', bot_group=group, created_by=self.teacher
        )
        for student in (self.author, self.classmate):
            SubscriptionCodeAcceptance.objects.create(subscription_code=code, user=student)
        self.note = Note.objects.create(
            bot=self.bot, user=self.author, title='Zion', content='Bring water'
        )
        self.note_url = f'{NOTES_URL}{self.note.public_id}/'

    def _as(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def _titles(self, user, url):
        body = self._as(user).get(url).json()
        return [note['title'] for note in (body if isinstance(body, list) else body['results'])]

    def test_only_the_author_sees_a_note(self):
        for url in (NOTES_URL, f'{NOTES_URL}?botId={self.bot.pk}'):
            with self.subTest(url=url):
                self.assertEqual(self._titles(self.author, url), ['Zion'])
                for other in (self.classmate, self.teacher):
                    self.assertEqual(self._titles(other, url), [])

    def test_the_panel_gets_the_notes_of_one_bot(self):
        other_bot = Bot.objects.create(
            user=self.teacher, bot_group=self.bot.bot_group, title='Guide', subject='Parks', topic='Maps'
        )
        Note.objects.create(bot=other_bot, user=self.author, title='Acadia', content='Sunrise')

        for name in ('botId', 'bot_id'):
            with self.subTest(name=name):
                url = f'{NOTES_URL}?{name}={self.bot.pk}'
                self.assertEqual(self._titles(self.author, url), ['Zion'])

    def test_only_the_author_changes_a_note(self):
        for other in (self.classmate, self.teacher):
            client = self._as(other)
            self.assertEqual(client.get(self.note_url).status_code, 404)
            self.assertEqual(client.patch(self.note_url, {'title': 'x'}).status_code, 404)
            self.assertEqual(client.delete(self.note_url).status_code, 404)

        changed = self._as(self.author).patch(self.note_url, {'title': 'Zion, day 2'})
        self.assertEqual(changed.json()['title'], 'Zion, day 2')
        self.assertEqual(self._as(self.author).delete(self.note_url).status_code, 204)

    def test_writing_a_note_needs_access_to_the_bot(self):
        body = {'bot_id': self.bot.pk, 'title': 'Acadia', 'content': 'Sunrise'}

        self.assertEqual(self._as(self.classmate).post(NOTES_URL, body).status_code, 201)
        self.assertEqual(self._as(self.outsider).post(NOTES_URL, body).status_code, 400)
        self.assertEqual(self._titles(self.classmate, NOTES_URL), ['Acadia'])

    def test_whoever_sees_a_bot_can_write_notes_on_it(self):
        self.bot.bot_group.collaborators.add(self.outsider)
        body = {'bot_id': self.bot.pk, 'title': 'Acadia', 'content': 'Sunrise'}
        for user in (self.teacher, self.outsider):
            with self.subTest(user=user.name):
                self.assertEqual(self._as(user).post(NOTES_URL, body).status_code, 201)
                self.assertEqual(self._titles(user, NOTES_URL), ['Acadia'])
