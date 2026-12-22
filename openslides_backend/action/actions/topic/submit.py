from typing import Any

from ....models.models import Topic
from ....permissions.permission_helper import has_perm
from ....permissions.permissions import Permissions
from ....services.database.commands import GetManyRequest
from ....shared.exceptions import ActionException, MissingPermission
from ....shared.patterns import fqid_from_collection_and_id
from ....shared.schema import required_id_schema
from ....shared.util import ALLOWED_HTML_TAGS_STRICT, validate_html
from ...action import original_instances
from ...util.default_schema import DefaultSchema
from ...util.register import register_action
from ...util.typing import ActionData
from .create import TopicCreate

# Agenda items carrying a tag with this name accept submissions. The client uses the same name.
SUBMISSION_TAG_NAME = "Berichte können eingereicht werden"


@register_action("topic.submit")
class TopicSubmit(TopicCreate):
    """
    Action for participants without agenda permissions to add a new topic, e.g. a report,
    below an agenda item that is open for submissions. Existing agenda items are never changed.
    """

    schema = DefaultSchema(Topic()).get_create_schema(
        required_properties=["title"],
        optional_properties=["text"],
        additional_required_fields={"agenda_parent_id": required_id_schema},
    )

    def get_meeting_id(self, instance: dict[str, Any]) -> int:
        return self.get_parent(instance)["meeting_id"]

    def check_permissions(self, instance: dict[str, Any]) -> None:
        self.assert_not_anonymous()
        meeting_id = self.get_meeting_id(instance)
        for permission in (
            Permissions.AgendaItem.CAN_SEE,
            Permissions.Motion.CAN_CREATE,
        ):
            if not has_perm(self.datastore, self.user_id, permission, meeting_id):
                raise MissingPermission(permission)

    @original_instances
    def get_updated_instances(self, action_data: ActionData) -> ActionData:
        for instance in action_data:
            self.check_open_for_submissions(instance)
            instance["meeting_id"] = self.get_meeting_id(instance)
        return action_data

    def update_instance(self, instance: dict[str, Any]) -> dict[str, Any]:
        if text := instance.get("text"):
            # Same rules as for motions: no embedded content from participants.
            instance["text"] = validate_html(text, ALLOWED_HTML_TAGS_STRICT)
        instance["agenda_comment"] = f"Eingereicht von {self.get_submitter_name()}"
        return super().update_instance(instance)

    def get_parent(self, instance: dict[str, Any]) -> dict[str, Any]:
        return self.datastore.get(
            fqid_from_collection_and_id("agenda_item", instance["agenda_parent_id"]),
            ["meeting_id", "tag_ids", "is_internal", "is_hidden"],
            lock_result=False,
        )

    def check_open_for_submissions(self, instance: dict[str, Any]) -> None:
        parent = self.get_parent(instance)
        tags = self.datastore.get_many(
            [GetManyRequest("tag", parent.get("tag_ids") or [], ["name"])],
            lock_result=False,
        ).get("tag", {})
        if (
            parent.get("is_internal")
            or parent.get("is_hidden")
            or not any(tag["name"] == SUBMISSION_TAG_NAME for tag in tags.values())
        ):
            raise ActionException("This agenda item is not open for submissions.")

    def get_submitter_name(self) -> str:
        user = self.datastore.get(
            fqid_from_collection_and_id("user", self.user_id),
            ["username", "first_name", "last_name"],
            lock_result=False,
        )
        names = [user.get("first_name"), user.get("last_name")]
        return " ".join(name for name in names if name) or user["username"]
