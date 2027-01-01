from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from voice.constants import VoiceProvider, VoiceTeamRole
from voice.models import VoiceAgent, VoiceTeam, VoiceTeamMembership


class VoiceTeamAccessTests(APITestCase):
    def setUp(self):
        self.manager = self._user('manager@example.com')
        self.outsider = self._user('outsider@example.com')
        self.supervisor = self._user('supervisor@example.com', role='SUPERVISOR')
        self.team = VoiceTeam.objects.create(name='Biology', created_by=self.manager)
        self.manager_row = VoiceTeamMembership.objects.create(
            team=self.team, user=self.manager, role=VoiceTeamRole.MANAGER
        )
        provider = patch('voice.api.views.get_voice_provider')
        provider.start()
        self.addCleanup(provider.stop)

    def _user(self, email, role='CREATOR'):
        user = get_user_model().objects.create_user(
            email=email, name=email, password='test-password'
        )
        user._cached_role = role
        return user

    def _agent(self, owner, team=None):
        return VoiceAgent.objects.create(
            user=owner, team=team, name='Exam', voice_provider=VoiceProvider.MISTRAL_VOICE
        )

    def _patch_agent(self, user, agent, data):
        self.client.force_authenticate(user)
        return self.client.patch(f'/api/voice/agents/{agent.pk}/', data, format='json')

    def _member(self, user, agent, action, data):
        self.client.force_authenticate(user)
        return self.client.post(
            f'/api/voice/agents/{agent.pk}/{action}-member/', {'scope': 'team', **data}, format='json'
        )

    def test_only_a_team_manager_moves_an_agent_into_the_team(self):
        for user, expected in (
            (self.outsider, 403), (self.manager, 200), (self.supervisor, 200),
        ):
            agent = self._agent(user)
            response = self._patch_agent(user, agent, {'team': self.team.pk})
            agent.refresh_from_db()
            self.assertEqual(response.status_code, expected, user.email)
            self.assertEqual(agent.team_id == self.team.pk, expected == 200, user.email)

    def test_only_a_team_manager_creates_an_agent_in_the_team(self):
        data = {
            'name': 'Exam', 'team': self.team.pk, 'system_prompt': 'Ask.',
            'voice_provider': VoiceProvider.MISTRAL_VOICE,
        }
        for user, expected in ((self.outsider, 403), (self.manager, 201)):
            self.client.force_authenticate(user)
            response = self.client.post('/api/voice/agents/', data, format='json')
            self.assertEqual(response.status_code, expected, response.data)

    def test_an_owner_who_does_not_manage_the_team_can_edit_and_take_the_agent_out(self):
        agent = self._agent(self.outsider, self.team)
        kept = self._patch_agent(self.outsider, agent, {'name': 'New', 'team': self.team.pk})
        self.assertEqual(kept.status_code, 200)
        self.assertEqual(self._patch_agent(self.outsider, agent, {'team': None}).status_code, 200)

    def test_owning_an_agent_in_a_team_does_not_give_control_of_its_members(self):
        agent = self._agent(self.outsider, self.team)
        added = self._member(
            self.outsider, agent, 'add', {'email': self.outsider.email, 'role': 'manager'}
        )
        removed = self._member(
            self.outsider, agent, 'remove', {'membership_id': self.manager_row.pk}
        )
        self.assertEqual((added.status_code, removed.status_code), (403, 403))
        self.assertEqual(list(self.team.memberships.all()), [self.manager_row])

    def test_a_team_manager_adds_and_removes_members(self):
        agent = self._agent(self.manager, self.team)
        added = self._member(
            self.manager, agent, 'add', {'email': self.outsider.email, 'role': 'reviewer'}
        )
        self.assertEqual(added.status_code, 201)
        removed = self._member(self.manager, agent, 'remove', {'membership_id': added.data['id']})
        self.assertEqual(removed.status_code, 204)

    def test_a_copy_stays_in_the_team_only_for_its_manager(self):
        for user, team_id in ((self.outsider, None), (self.manager, self.team.pk)):
            agent = self._agent(user, self.team)
            self.client.force_authenticate(user)
            copied = self.client.post(f'/api/voice/agents/{agent.pk}/clone/')
            self.assertEqual(copied.status_code, 201)
            self.assertEqual(copied.data['team'], team_id)

    def test_people_choose_from_the_teams_they_manage(self):
        for user, teams in (
            (self.outsider, []), (self.manager, [self.team.pk]), (self.supervisor, [self.team.pk]),
        ):
            self.client.force_authenticate(user)
            listed = self.client.get('/api/voice/agents/my_teams/')
            self.assertEqual([team['id'] for team in listed.data], teams, user.email)
