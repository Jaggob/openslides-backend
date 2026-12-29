from typing import Any

from openslides_backend.permissions.permissions import Permissions

from .base import BasePresenterTestCase


class TestGetTopicPlaceholders(BasePresenterTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.create_meeting()
        # 10 (30 internal, 20 with text), 40 hidden, 50 (60), 70 not tagged.
        # 10 and 50 are no placeholders because of their children.
        for id_, parent_id, weight in (
            (10, None, 2),
            (20, 10, 2),
            (30, 10, 1),
            (40, None, 3),
            (50, None, 1),
            (60, 50, 9),
            (70, None, 4),
        ):
            self.create_topic(id_, 1, {"title": f"Topic {id_}"})
            self.set_models(
                {f"agenda_item/{id_}": {"parent_id": parent_id, "weight": weight}}
            )
        self.set_models(
            {
                "agenda_item/30": {"type": "internal", "is_internal": True},
                "agenda_item/40": {"type": "hidden", "is_hidden": True},
                "topic/20": {"text": "<p>Text</p>"},
                "tag/1": {
                    "name": "Kann von Teilnehmenden ausgefüllt werden",
                    "meeting_id": 1,
                    "tagged_ids": [f"agenda_item/{id_}" for id_ in range(10, 70, 10)],
                },
            }
        )

    def login_as_delegate(self) -> None:
        self.login(self.create_user("delegate", [3]))
        self.set_group_permissions(
            3, [Permissions.AgendaItem.CAN_SEE, Permissions.Motion.CAN_CREATE]
        )

    def call(self, meeting_id: int = 1) -> tuple[int, Any]:
        return self.request("get_topic_placeholders", {"meeting_id": meeting_id})

    def test_placeholders_in_agenda_order(self) -> None:
        self.login_as_delegate()
        status_code, data = self.call()
        self.assertEqual(status_code, 200)
        self.assertEqual(
            data,
            [{"id": id_, "title": f"Topic {id_}"} for id_ in (60, 30, 40)],
        )

    def test_no_placeholders(self) -> None:
        self.create_meeting(4)
        self.assertEqual(self.call(4), (200, []))
        self.set_models({"tag/1": {"name": "Berichte können eingereicht werden"}})
        self.assertEqual(self.call(), (200, []))

    def test_missing_permissions(self) -> None:
        self.login_as_delegate()
        for permission in (
            Permissions.AgendaItem.CAN_SEE,
            Permissions.Motion.CAN_CREATE,
        ):
            self.set_group_permissions(3, [permission])
            self.assertEqual(self.call()[0], 403)

    def test_other_meeting(self) -> None:
        self.create_meeting(4)
        self.login_as_delegate()
        self.assertEqual(self.call(4)[0], 403)

    def test_anonymous(self) -> None:
        self.set_models({"meeting/1": {"enable_anonymous": True}})
        self.client.auth_data = {}
        status_code, data = self.call()
        self.assertEqual(status_code, 403)
        self.assertIn("Anonymous is not allowed", data["message"])
