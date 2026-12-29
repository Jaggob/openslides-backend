from typing import Any

from ....models.models import AgendaItem, Topic
from ....services.database.commands import GetManyRequest
from ....shared.exceptions import ActionException
from ....shared.patterns import fqid_from_collection_and_id
from ....shared.schema import required_id_schema
from ....shared.topic_submission import (
    check_submission_permissions,
    get_topic_placeholders,
    is_empty_html,
)
from ....shared.util import ALLOWED_HTML_TAGS_STRICT, validate_html
from ...action import Action
from ...generics.update import UpdateAction
from ...util.default_schema import DefaultSchema
from ...util.register import register_action
from ..agenda_item.update import AgendaItemUpdate
from .create import TopicCreate

# New topics may be added below agenda items carrying a tag with this name. The client uses
# the same name.
SUBMISSION_TAG_NAME = "Berichte können eingereicht werden"


class TopicSubmissionMixin(Action):
    """
    Lets participants without agenda permissions submit topics, e.g. reports. These are
    hidden until the agenda managers release them.
    """

    def check_permissions(self, instance: dict[str, Any]) -> None:
        self.assert_not_anonymous()
        check_submission_permissions(
            self.datastore, self.user_id, self.get_meeting_id(instance)
        )

    def get_submission_comment(self) -> str:
        user = self.datastore.get(
            fqid_from_collection_and_id("user", self.user_id),
            ["username", "first_name", "last_name"],
            lock_result=False,
        )
        names = [user.get("first_name"), user.get("last_name")]
        name = " ".join(name for name in names if name) or user["username"]
        return f"Eingereicht von {name}"


@register_action("topic.submit")
class TopicSubmit(TopicSubmissionMixin, TopicCreate):
    """
    Action to add a new topic below an agenda item that is open for submissions.
    """

    schema = DefaultSchema(Topic()).get_create_schema(
        required_properties=["title"],
        optional_properties=["text"],
        additional_required_fields={"agenda_parent_id": required_id_schema},
    )
    permission_model = AgendaItem()
    permission_id = "agenda_parent_id"

    def update_instance(self, instance: dict[str, Any]) -> dict[str, Any]:
        self.check_open_for_submissions(instance["agenda_parent_id"])
        instance["meeting_id"] = self.get_meeting_id(instance)
        if text := instance.get("text"):
            # Same rules as for motions: no embedded content from participants.
            instance["text"] = validate_html(text, ALLOWED_HTML_TAGS_STRICT)
        instance["agenda_type"] = AgendaItem.HIDDEN_ITEM
        instance["agenda_comment"] = self.get_submission_comment()
        return super().update_instance(instance)

    def check_open_for_submissions(self, agenda_item_id: int) -> None:
        parent = self.datastore.get(
            fqid_from_collection_and_id("agenda_item", agenda_item_id),
            ["tag_ids", "is_internal", "is_hidden"],
            lock_result=False,
        )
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


@register_action("topic.submit_text")
class TopicSubmitText(TopicSubmissionMixin, UpdateAction):
    """
    Action to fill in the text of a placeholder, i.e. an empty topic tagged for this. Its
    title and place in the agenda stay as they are.
    """

    model = Topic()
    schema = DefaultSchema(Topic()).get_update_schema(required_properties=["text"])

    def update_instance(self, instance: dict[str, Any]) -> dict[str, Any]:
        # The lock lets only one of several simultaneous submissions through.
        topic = self.datastore.get(
            fqid_from_collection_and_id("topic", instance["id"]),
            ["agenda_item_id", "meeting_id"],
        )
        if instance["id"] not in (
            placeholder["id"]
            for placeholder in get_topic_placeholders(
                self.datastore, topic["meeting_id"]
            )
        ):
            raise ActionException(
                "This agenda item already has content or cannot be filled in."
            )
        instance["text"] = validate_html(
            instance["text"] or "", ALLOWED_HTML_TAGS_STRICT
        )
        if is_empty_html(instance["text"]):
            raise ActionException("The text is required.")
        item = self.datastore.get(
            fqid_from_collection_and_id("agenda_item", topic["agenda_item_id"]),
            ["comment"],
        )
        comments = [self.get_submission_comment(), item.get("comment")]
        self.execute_other_action(
            AgendaItemUpdate,
            [
                {
                    "id": topic["agenda_item_id"],
                    "type": AgendaItem.HIDDEN_ITEM,
                    # The comment field holds 256 characters.
                    "comment": ". ".join(c for c in comments if c)[:256],
                }
            ],
        )
        return instance
