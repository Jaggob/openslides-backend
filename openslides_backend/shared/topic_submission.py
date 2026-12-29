import re
from typing import Any

from ..permissions.permission_helper import has_perm
from ..permissions.permissions import Permissions
from ..services.database.interface import Database, GetManyRequest
from .exceptions import MissingPermission
from .patterns import collection_from_fqid, fqid_from_collection_and_id, id_from_fqid

# Participants may fill in the text of topics whose agenda items carry a tag with this
# name. The client uses the same name.
PLACEHOLDER_TAG_NAME = "Kann von Teilnehmenden ausgefüllt werden"

# Html without anything visible, e.g. empty paragraphs. The client uses the same rule.
EMPTY_HTML = re.compile(
    r"(?:\s|&nbsp;|<(?!(?:img|iframe|video)\b)[^>]*>)*", re.IGNORECASE
)


def is_empty_html(text: str | None) -> bool:
    return not text or bool(EMPTY_HTML.fullmatch(text))


def check_submission_permissions(
    datastore: Database, user_id: int, meeting_id: int
) -> None:
    for permission in (Permissions.AgendaItem.CAN_SEE, Permissions.Motion.CAN_CREATE):
        if not has_perm(datastore, user_id, permission, meeting_id):
            raise MissingPermission(permission)


def get_topic_placeholders(
    datastore: Database, meeting_id: int
) -> list[dict[str, Any]]:
    """
    Returns id and title of the tagged topics that have neither text nor attachments, in
    the order of the agenda. They may be internal or hidden. Left out are those
    - with children or polls, which would disappear together with the submitted topic,
    - on a projector, which would show the text before it is released.
    """

    def get_models(
        collection: str, ids: list[int], fields: list[str]
    ) -> dict[int, dict[str, Any]]:
        return datastore.get_many(
            [GetManyRequest(collection, ids, fields)], lock_result=False
        ).get(collection, {})

    def get_position(item_id: int | None) -> list[tuple[int, int]]:
        if not item_id:
            return []
        item = items[item_id]
        return [
            *get_position(item.get("parent_id")),
            (item.get("weight") or 0, item_id),
        ]

    meeting = datastore.get(
        fqid_from_collection_and_id("meeting", meeting_id),
        ["tag_ids", "agenda_item_ids"],
        lock_result=False,
    )
    tags = get_models("tag", meeting.get("tag_ids") or [], ["name", "tagged_ids"])
    tagged_fqids = {
        fqid
        for tag in tags.values()
        if tag["name"] == PLACEHOLDER_TAG_NAME
        for fqid in tag.get("tagged_ids") or []
    }
    if not tagged_fqids:
        return []

    items = get_models(
        "agenda_item",
        meeting.get("agenda_item_ids") or [],
        [
            "content_object_id",
            "parent_id",
            "child_ids",
            "weight",
        ],
    )
    item_ids = {
        id_from_fqid(item["content_object_id"]): id_
        for id_, item in items.items()
        if fqid_from_collection_and_id("agenda_item", id_) in tagged_fqids
        and collection_from_fqid(item["content_object_id"]) == "topic"
        and not item.get("child_ids")
    }
    topics = get_models(
        "topic",
        list(item_ids),
        [
            "title",
            "text",
            "attachment_meeting_mediafile_ids",
            "poll_ids",
            "projection_ids",
        ],
    )
    projections = get_models(
        "projection",
        [id_ for topic in topics.values() for id_ in topic.get("projection_ids") or []],
        ["content_object_id", "current_projector_id"],
    )
    projected_fqids = {
        projection["content_object_id"]
        for projection in projections.values()
        if projection.get("current_projector_id")
    }
    return [
        {"id": id_, "title": topics[id_]["title"]}
        for id_ in sorted(topics, key=lambda id_: get_position(item_ids[id_]))
        if is_empty_html(topics[id_].get("text"))
        and not topics[id_].get("attachment_meeting_mediafile_ids")
        and not topics[id_].get("poll_ids")
        and fqid_from_collection_and_id("topic", id_) not in projected_fqids
    ]
