"""Notes a person keeps next to their chats with a bot. Only the author sees them."""

from rest_framework import permissions, serializers, viewsets

from access_codes.utils import user_has_bot_access
from bots.models import Bot
from users.authentication import JWTAuthentication

from .models import Note
from .serializers import NoteSerializer


class NoteViewSet(viewsets.ModelViewSet):
    """The user's own notes; ``?botId=`` or ``?bot_id=`` keeps those on one bot."""

    serializer_class = NoteSerializer
    authentication_classes = [JWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    lookup_field = 'public_id'

    def get_queryset(self):
        notes = Note.objects.filter(user=self.request.user)
        params = self.request.query_params
        bot_id = params.get('botId') or params.get('bot_id')
        return notes.filter(bot_id=bot_id) if bot_id else notes

    def perform_create(self, serializer):
        bot_id = self.request.data.get('bot_id')
        if not bot_id:
            raise serializers.ValidationError({'bot_id': 'This field is required.'})

        bot = Bot.objects.filter(id=bot_id).first()
        if bot is None or not user_has_bot_access(self.request.user, bot):
            raise serializers.ValidationError({'bot_id': 'No Bot matches the given query.'})
        serializer.save(bot=bot, user=self.request.user)
