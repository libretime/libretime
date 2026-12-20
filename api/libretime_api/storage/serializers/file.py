from rest_framework import serializers

from ..models import File


class FileSerializer(serializers.ModelSerializer):
    class Meta:
        model = File
        fields = "__all__"
        # the delete stamp is written only by DELETE (#1163); a PUT/PATCH
        # must not forge or clear human intent
        read_only_fields = ("deleted_at", "deleted_by")
