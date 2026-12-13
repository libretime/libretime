import logging
import os

from django.db.models import DurationField, Sum
from django.http import HttpResponse
from django.utils import timezone
from django.utils.encoding import filepath_to_uri
from django_filters import rest_framework as filters
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException

from ...schedule.models import (
    Playlist,
    PlaylistContent,
    Schedule,
    SmartBlock,
    SmartBlockContent,
)
from ..models import File
from ..serializers import FileSerializer
from ..services import dispose_of_file_bytes

logger = logging.getLogger(__name__)


class FileInUse(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "The file is currently used"
    default_code = "file_in_use"


class FileViewSet(viewsets.ModelViewSet):
    queryset = File.objects.all()
    serializer_class = FileSerializer
    model_permission_name = "file"
    filter_backends = (filters.DjangoFilterBackend,)
    filterset_fields = ("md5", "genre")

    def get_queryset(self):
        # Soft-deleted files (#1163) leave the library — including md5
        # lookups, so re-importing a previously deleted file is not
        # blocked by its ghost — but stay addressable by id: calendar
        # rows and playout history must keep resolving their metadata.
        if self.action == "list":
            return File.objects.filter(deleted_at__isnull=True)
        return File.objects.all()

    # pylint: disable=invalid-name,unused-argument
    @action(detail=True, methods=["GET"])
    def download(self, request, pk=None):
        instance: File = self.get_object()

        if instance.deleted_at is not None:
            # the bytes were deliberately disposed of; the record lives on
            return HttpResponse(status=status.HTTP_410_GONE)

        response = HttpResponse()
        # HTTP headers must be USASCII encoded, or Nginx might not find the file and
        # will return a 404.
        redirect_uri = filepath_to_uri(os.path.join("/api/_media", instance.filepath))
        response["X-Accel-Redirect"] = redirect_uri
        return response

    def perform_destroy(self, instance: File):
        # The guard stays - a hole punched into a future grid is dead air at
        # showtime, which no delete button should be able to cause by
        # accident. It does now say *where*, though: the operator can
        # unschedule the listed shows and retry, instead of binary-searching
        # the calendar for whoever put this track somewhere. (Undoable force
        # delete becomes safe to build on top of the soft-delete stamp.)
        upcoming = (
            Schedule.objects.filter(file=instance, ends_at__gt=timezone.now())
            .select_related("instance__show")
            .order_by("starts_at")[:5]
        )
        if upcoming:
            where = "; ".join(
                f"'{u.instance.show.name}' on {u.starts_at:%Y-%m-%d %H:%M}"
                for u in upcoming
            )
            raise FileInUse(f"file is scheduled in the future: {where}")

        try:
            dispose_of_file_bytes(instance)
        except OSError as exception:
            raise APIException("could not delete file from storage") from exception

        # Soft delete: the row survives so playout history, calendar rows
        # and playlists remain resolvable (#1163). ``deleted_at`` is the
        # human-intent marker nothing ever re-flips; ``exists`` keeps
        # storage truth honest so the legacy library queries (which filter
        # on file_exists) hide the row without learning about deletion.
        # ``deleted_by`` records who — NULL for API-key/system callers.
        File.objects.filter(pk=instance.pk).update(
            deleted_at=timezone.now(),
            deleted_by=getattr(self.request.user, "pk", None),
            exists=False,
        )

        # Playlist and smart-block rows are forward-looking templates: the
        # old hard delete pruned them via ON DELETE CASCADE, and volunteers
        # rely on that ("deleted track vanishes from my playlist"). With
        # soft delete the cascade never fires, so the same pruning happens
        # deliberately here - otherwise an autoloaded playlist would keep
        # scheduling the deleted file and playout would punch a hole in the
        # show on the 410. Aired grids (cc_playlists) and playout history
        # reference the file row and are deliberately left untouched
        # (#1163).
        affected_playlists = set(
            PlaylistContent.objects.filter(file=instance).values_list(
                "playlist_id", flat=True
            )
        )
        PlaylistContent.objects.filter(file=instance).delete()

        affected_blocks = set(
            SmartBlockContent.objects.filter(file=instance).values_list(
                "block_id", flat=True
            )
        )
        SmartBlockContent.objects.filter(file=instance).delete()

        # The legacy PHP path recomputes cached template lengths after its
        # prune (updateBlockAndPlaylistLength); mirror it so deletes through
        # REST do not leave stale cc_playlists.length / cc_block.lptime.
        for playlist_id in affected_playlists:
            total = PlaylistContent.objects.filter(playlist_id=playlist_id).aggregate(
                total=Sum("length", output_field=DurationField())
            )["total"]
            Playlist.objects.filter(pk=playlist_id).update(length=total)
        for block_id in affected_blocks:
            total = SmartBlockContent.objects.filter(block_id=block_id).aggregate(
                total=Sum("length", output_field=DurationField())
            )["total"]
            SmartBlock.objects.filter(pk=block_id).update(length=total)
