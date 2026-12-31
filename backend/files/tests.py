"""Changing a bot's files leaves everything saved in the meantime alone."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APITestCase

from bots.models import Bot, BotGroup


class BotFileListTests(APITestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            email='owner@example.com', name='Owner', password='local-test', external_user_id=1
        )
        self.owner._cached_role = 'CREATOR'
        self.group = BotGroup.objects.create(owner=self.owner, title='National parks')
        self.bot = Bot.objects.create(
            user=self.owner, bot_group=self.group, title='Ranger', subject='Parks',
            topic='Trails', dare_file_ids=[30, 1, 20],
        )
        self.files_url = f'/api/files/bots/{self.bot.pk}/'
        self.bot_url = f'/api/bot-groups/{self.group.pk}/bots/{self.bot.pk}/'
        self.client.force_authenticate(self.owner, token='local-token')

    def _edit_meanwhile(self, *args, **kwargs):
        """Another request renames the bot and removes a file while DARE is busy."""
        Bot.objects.filter(pk=self.bot.pk).update(title='Guide', dare_file_ids=[30, 20])
        return [{'id': 9}, {'id': 5}]

    def _assert_bot(self, title, file_ids):
        self.bot.refresh_from_db()
        self.assertEqual((self.bot.title, self.bot.dare_file_ids), (title, file_ids))

    def test_an_upload_keeps_what_was_saved_while_it_ran(self):
        with patch('files.views.files_client.upload_files', side_effect=self._edit_meanwhile):
            response = self.client.post(
                self.files_url, {'files': [SimpleUploadedFile('map.txt', b'map')]},
                format='multipart',
            )

        self.assertEqual(response.status_code, 201)
        self._assert_bot('Guide', [30, 20, 9, 5])

    def test_a_save_keeps_the_files_and_spend_added_while_dare_checked_the_model(self):
        def meanwhile(*args, **kwargs):
            Bot.objects.filter(pk=self.bot.pk).update(dare_file_ids=[30, 1, 20, 9], budget_used=3)

        with patch('bots.views.BotModelCheckService.check', side_effect=meanwhile):
            response = self.client.patch(self.bot_url, {'title': 'Guide'}, format='json')

        self.assertEqual(response.status_code, 200)
        self._assert_bot('Guide', [30, 1, 20, 9])
        self.assertEqual(self.bot.budget_used, 3)

    def test_attaching_keeps_what_was_saved_while_dare_checked_the_files(self):
        with patch('bots.views.files_client.get_file_content', side_effect=self._edit_meanwhile):
            response = self.client.post(
                f'{self.bot_url}attach_files/', {'file_ids': [9, 20]}, format='json'
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['fileIds'], [30, 20, 9])
        self._assert_bot('Guide', [30, 20, 9])

    def test_a_removed_file_leaves_the_others_in_order(self):
        self.assertEqual(self.client.delete(f'{self.files_url}1/').status_code, 204)
        self._assert_bot('Ranger', [30, 20])
