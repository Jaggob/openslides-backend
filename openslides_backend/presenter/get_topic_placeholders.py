from typing import Any

import fastjsonschema

from ..shared.exceptions import AnonymousNotAllowed
from ..shared.schema import required_id_schema, schema_version
from ..shared.topic_submission import (
    check_submission_permissions,
    get_topic_placeholders,
)
from .base import BasePresenter
from .presenter import register_presenter

get_topic_placeholders_schema = fastjsonschema.compile(
    {
        "$schema": schema_version,
        "type": "object",
        "title": "get_topic_placeholders",
        "description": "get topics whose text can be submitted with topic.submit_text",
        "properties": {
            "meeting_id": required_id_schema,
        },
        "required": ["meeting_id"],
        "additionalProperties": False,
    }
)


@register_presenter("get_topic_placeholders")
class GetTopicPlaceholders(BasePresenter):
    """
    Lists the empty topics that participants may fill in. Those who may do so see the
    titles here even if the topics are not public yet.
    """

    schema = get_topic_placeholders_schema

    def get_result(self) -> Any:
        if self.auth.is_anonymous(self.user_id):
            raise AnonymousNotAllowed("get_topic_placeholders")
        check_submission_permissions(
            self.datastore, self.user_id, self.data["meeting_id"]
        )
        return get_topic_placeholders(self.datastore, self.data["meeting_id"])
