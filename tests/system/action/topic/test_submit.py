from typing import Any

from openslides_backend.permissions.permissions import Permissions
from tests.system.action.base import BaseActionTestCase

# Written out on purpose: the client looks for exactly the same name.
TAG_NAME = "Berichte können eingereicht werden"


class TopicSubmitActionTest(BaseActionTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.create_meeting()
        self.create_topic(10, 1, {"title": "Berichte"})
        self.create_topic(20, 1, {"title": "Wahlen"})
        self.set_models(
            {
                "tag/1": {
                    "name": TAG_NAME,
                    "meeting_id": 1,
                    "tagged_ids": ["agenda_item/10"],
                },
                "tag/2": {
                    "name": "Anderes",
                    "meeting_id": 1,
                    "tagged_ids": ["agenda_item/10", "agenda_item/20"],
                },
            }
        )

    def login_as_delegate(
        self,
        permissions: list[Any] = [
            Permissions.AgendaItem.CAN_SEE,
            Permissions.Motion.CAN_CREATE,
        ],
        first_name: str | None = "Erika",
        last_name: str | None = "Muster",
    ) -> int:
        user_id = self.create_user("delegate", [3])
        self.set_models(
            {f"user/{user_id}": {"first_name": first_name, "last_name": last_name}}
        )
        self.set_group_permissions(3, permissions)
        self.login(user_id)
        return user_id

    def submit(self, **data: Any) -> Any:
        return self.request(
            "topic.submit",
            {"title": "Bericht Finanzen", "agenda_parent_id": 10, **data},
        )

    def test_submit(self) -> None:
        self.login_as_delegate()
        response = self.submit(text="<p>Text</p>")
        self.assert_status_code(response, 200)
        self.assertEqual(response.json["results"][0][0]["id"], 21)
        self.assert_model_exists(
            "topic/21",
            {"title": "Bericht Finanzen", "text": "<p>Text</p>", "meeting_id": 1},
        )
        self.assert_model_exists(
            "agenda_item/21",
            {
                "parent_id": 10,
                "type": "hidden",
                "is_hidden": True,
                "content_object_id": "topic/21",
                "comment": "Eingereicht von Erika Muster",
            },
        )
        self.assert_model_exists(
            "list_of_speakers/21", {"content_object_id": "topic/21"}
        )
        self.assert_model_exists("topic/10", {"title": "Berichte"})

    def test_parent_with_other_id_than_its_topic(self) -> None:
        self.login_as_delegate()
        self.set_models(
            {
                "topic/50": {"title": "Berichte", "meeting_id": 1},
                "agenda_item/60": {"meeting_id": 1, "content_object_id": "topic/50"},
                "list_of_speakers/70": {
                    "meeting_id": 1,
                    "content_object_id": "topic/50",
                },
                "tag/1": {"tagged_ids": ["agenda_item/10", "agenda_item/60"]},
            }
        )
        response = self.submit(agenda_parent_id=60)
        self.assert_status_code(response, 200)
        self.assert_model_exists(
            "agenda_item/61", {"parent_id": 60, "content_object_id": "topic/51"}
        )

    def test_embedded_content_is_escaped(self) -> None:
        self.login_as_delegate()
        response = self.submit(text='<iframe src="https://example.com"></iframe>')
        self.assert_status_code(response, 200)
        self.assertNotIn("<iframe", self.get_model("topic/21")["text"])

    def test_parent_without_tag(self) -> None:
        self.login_as_delegate()
        self.create_topic(30, 1)
        for parent_id in (20, 30):
            response = self.submit(agenda_parent_id=parent_id)
            self.assert_status_code(response, 400)
            self.assertIn("not open for submissions", response.json["message"])

    def test_child_of_open_parent_is_not_open(self) -> None:
        self.login_as_delegate()
        self.assert_status_code(self.submit(), 200)
        response = self.submit(agenda_parent_id=21)
        self.assert_status_code(response, 400)
        self.assertIn("not open for submissions", response.json["message"])

    def test_internal_or_hidden_parent(self) -> None:
        self.login_as_delegate()
        for data in (
            {"type": "internal", "is_internal": True, "is_hidden": False},
            {"type": "hidden", "is_internal": False, "is_hidden": True},
        ):
            self.set_models({"agenda_item/10": data})
            response = self.submit()
            self.assert_status_code(response, 400)
            self.assertIn("not open for submissions", response.json["message"])

    def test_similar_tag_name(self) -> None:
        self.login_as_delegate()
        for name in (TAG_NAME.lower(), f"{TAG_NAME} ", "Berichte"):
            self.set_models({"tag/1": {"name": name}})
            response = self.submit()
            self.assert_status_code(response, 400)
            self.assertIn("not open for submissions", response.json["message"])

    def test_submit_multiple(self) -> None:
        self.login_as_delegate()
        response = self.request_multi(
            "topic.submit",
            [
                {"title": "Bericht 1", "agenda_parent_id": 10},
                {"title": "Bericht 2", "agenda_parent_id": 10},
            ],
        )
        self.assert_status_code(response, 200)
        for id_ in (21, 22):
            self.assert_model_exists(f"agenda_item/{id_}", {"parent_id": 10})

    def test_submit_multiple_with_closed_parent(self) -> None:
        self.login_as_delegate()
        response = self.request_multi(
            "topic.submit",
            [
                {"title": "Bericht 1", "agenda_parent_id": 10},
                {"title": "Bericht 2", "agenda_parent_id": 20},
            ],
        )
        self.assert_status_code(response, 400)
        self.assert_model_not_exists("topic/21")

    def test_submitter_without_name(self) -> None:
        self.login_as_delegate(first_name=None, last_name=None)
        self.assert_status_code(self.submit(), 200)
        self.assert_model_exists(
            "agenda_item/21", {"comment": "Eingereicht von delegate"}
        )

    def test_parent_required(self) -> None:
        self.login_as_delegate()
        response = self.request("topic.submit", {"title": "Bericht"})
        self.assert_status_code(response, 400)

    def test_no_control_over_agenda_fields(self) -> None:
        self.login_as_delegate()
        for field, value in {
            "agenda_type": "hidden",
            "agenda_weight": 1,
            "agenda_comment": "x",
            "agenda_tag_ids": [1],
            "attachment_mediafile_ids": [1],
            "files": [{"filename": "a.pdf", "file": "eA=="}],
            "meeting_id": 1,
        }.items():
            response = self.submit(**{field: value})
            self.assert_status_code(response, 400)
            self.assertIn("must not contain", response.json["message"])
        self.assert_model_not_exists("topic/21")

    def test_missing_permissions(self) -> None:
        self.login_as_delegate([Permissions.AgendaItem.CAN_SEE])
        response = self.submit()
        self.assert_status_code(response, 403)
        self.assertIn("motion.can_create", response.json["message"])
        self.set_group_permissions(3, [Permissions.Motion.CAN_CREATE])
        response = self.submit()
        self.assert_status_code(response, 403)
        self.assertIn("agenda_item.can_see", response.json["message"])

    def test_anonymous(self) -> None:
        self.set_anonymous(
            permissions=[Permissions.AgendaItem.CAN_SEE, Permissions.Motion.CAN_CREATE]
        )
        response = self.request(
            "topic.submit", {"title": "Bericht", "agenda_parent_id": 10}, anonymous=True
        )
        self.assert_status_code(response, 403)
        self.assertIn("Anonymous is not allowed", response.json["message"])

    def test_other_meeting(self) -> None:
        self.login_as_delegate()
        self.create_meeting(4)
        self.create_topic(40, 4)
        self.set_models(
            {
                "tag/3": {
                    "name": TAG_NAME,
                    "meeting_id": 4,
                    "tagged_ids": ["agenda_item/40"],
                }
            }
        )
        response = self.submit(agenda_parent_id=40)
        self.assert_status_code(response, 403)

    def test_delegate_cannot_change_agenda(self) -> None:
        self.login_as_delegate()
        self.assert_status_code(self.submit(), 200)
        for action, data in (
            ("topic.create", {"meeting_id": 1, "title": "x"}),
            ("topic.update", {"id": 10, "title": "x"}),
            ("topic.update", {"id": 21, "title": "x"}),
            ("topic.delete", {"id": 10}),
            ("topic.delete", {"id": 21}),
            ("agenda_item.update", {"id": 10, "closed": True}),
            ("agenda_item.delete", {"id": 21}),
            (
                "mediafile.upload",
                {
                    "title": "x",
                    "owner_id": "meeting/1",
                    "filename": "a.pdf",
                    "file": "eA==",
                },
            ),
        ):
            response = self.request(action, data)
            self.assert_status_code(response, 403)
        self.assert_model_exists("topic/10", {"title": "Berichte"})
        self.assert_model_exists("topic/21", {"title": "Bericht Finanzen"})
