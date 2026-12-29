from typing import Any

from openslides_backend.permissions.permissions import Permissions
from openslides_backend.shared.topic_submission import is_empty_html
from tests.system.action.base import BaseActionTestCase

# Written out on purpose: the client looks for exactly the same name.
TAG_NAME = "Kann von Teilnehmenden ausgefüllt werden"
ERROR = "already has content or cannot be filled in"


class TopicSubmitTextActionTest(BaseActionTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.create_meeting()
        self.create_topic(10, 1, {"title": "Berichte"})
        self.create_topic(20, 1, {"title": "Bericht Finanzen"})
        self.set_models(
            {
                "agenda_item/20": {
                    "parent_id": 10,
                    "type": "internal",
                    "is_internal": True,
                    "item_number": "3.1",
                },
                "tag/1": {
                    "name": TAG_NAME,
                    "meeting_id": 1,
                    "tagged_ids": ["agenda_item/20"],
                },
            }
        )

    def login_as_delegate(self) -> None:
        user_id = self.create_user("delegate", [3])
        self.set_models(
            {f"user/{user_id}": {"first_name": "Erika", "last_name": "Muster"}}
        )
        self.set_group_permissions(
            3, [Permissions.AgendaItem.CAN_SEE, Permissions.Motion.CAN_CREATE]
        )
        self.login(user_id)

    def submit(self, **data: Any) -> Any:
        return self.request(
            "topic.submit_text", {"id": 20, "text": "<p>Text</p>", **data}
        )

    def assert_rejected(self, id_: int = 20) -> None:
        response = self.submit(id=id_)
        self.assert_status_code(response, 400)
        self.assertIn(ERROR, response.json["message"])

    def test_submit_text(self) -> None:
        self.login_as_delegate()
        self.assert_status_code(self.submit(), 200)
        self.assert_model_exists(
            "topic/20", {"title": "Bericht Finanzen", "text": "<p>Text</p>"}
        )
        self.assert_model_exists(
            "agenda_item/20",
            {
                "parent_id": 10,
                "type": "hidden",
                "is_internal": False,
                "is_hidden": True,
                "item_number": "3.1",
                "comment": "Eingereicht von Erika Muster",
            },
        )

    def test_hidden_before_release(self) -> None:
        self.login_as_delegate()
        for type_ in ("hidden", "common"):
            self.set_models(
                {
                    "topic/20": {"text": "<p> </p><p>&nbsp;<br></p>"},
                    "agenda_item/20": {
                        "type": type_,
                        "is_internal": False,
                        "is_hidden": type_ == "hidden",
                    },
                }
            )
            self.assert_status_code(self.submit(), 200)
            self.assert_model_exists(
                "agenda_item/20", {"type": "hidden", "is_hidden": True}
            )

    def test_keeps_comment(self) -> None:
        self.login_as_delegate()
        self.set_models({"agenda_item/20": {"comment": "x" * 256}})
        self.assert_status_code(self.submit(), 200)
        comment = self.get_model("agenda_item/20")["comment"]
        self.assertTrue(comment.startswith("Eingereicht von Erika Muster. xxx"))
        self.assertEqual(len(comment), 256)

    def test_only_once(self) -> None:
        self.login_as_delegate()
        self.assert_status_code(self.submit(), 200)
        response = self.submit(text="<p>Anderes</p>")
        self.assert_status_code(response, 400)
        self.assertIn(ERROR, response.json["message"])
        self.assert_model_exists("topic/20", {"text": "<p>Text</p>"})

    def test_existing_content(self) -> None:
        self.login_as_delegate()
        for text in ("<p>Alt</p>", '<p><img src="x"></p>', "<iframe></iframe>"):
            self.set_models({"topic/20": {"text": text}})
            self.assert_rejected()
            self.assert_model_exists("topic/20", {"text": text})

    def test_existing_attachment(self) -> None:
        self.login_as_delegate()
        self.set_models(
            {
                "mediafile/1": {"title": "a.pdf", "owner_id": "meeting/1"},
                "meeting_mediafile/11": {
                    "mediafile_id": 1,
                    "meeting_id": 1,
                    "is_public": True,
                    "attachment_ids": ["topic/20"],
                },
            }
        )
        self.assert_rejected()

    def test_topic_with_other_id_than_its_agenda_item(self) -> None:
        self.login_as_delegate()
        self.set_models(
            {
                "topic/50": {"title": "Bericht", "meeting_id": 1},
                "agenda_item/60": {
                    "meeting_id": 1,
                    "content_object_id": "topic/50",
                    "comment": "Notiz",
                },
                "list_of_speakers/70": {
                    "meeting_id": 1,
                    "content_object_id": "topic/50",
                },
                "tag/1": {"tagged_ids": ["agenda_item/60"]},
            }
        )
        self.assert_status_code(self.submit(id=50), 200)
        self.assert_model_exists(
            "agenda_item/60",
            {"type": "hidden", "comment": "Eingereicht von Erika Muster. Notiz"},
        )

    def test_not_tagged(self) -> None:
        self.login_as_delegate()
        self.create_topic(30, 1)
        self.set_models(
            {
                "agenda_item/30": {"parent_id": 10},
                "tag/2": {
                    "name": "Berichte können eingereicht werden",
                    "meeting_id": 1,
                    "tagged_ids": ["agenda_item/10"],
                },
            }
        )
        self.assert_rejected(10)
        self.assert_rejected(30)
        self.set_models({"tag/1": {"name": TAG_NAME.lower()}})
        self.assert_rejected()

    def test_children_do_not_disappear(self) -> None:
        self.login_as_delegate()
        self.create_topic(30, 1)
        self.set_models(
            {
                "agenda_item/20": {"type": "common", "is_internal": False},
                "agenda_item/30": {"parent_id": 20, "is_internal": False},
            }
        )
        self.assert_rejected()
        self.assert_model_exists("agenda_item/30", {"is_internal": False})

    def test_polls_do_not_disappear(self) -> None:
        self.login_as_delegate()
        self.set_models(
            {
                "poll/1": {
                    "title": "Entlastung",
                    "type": "analog",
                    "backend": "fast",
                    "pollmethod": "YNA",
                    "onehundred_percent_base": "YNA",
                    "content_object_id": "topic/20",
                    "meeting_id": 1,
                }
            }
        )
        self.assert_rejected()

    def test_text_never_appears_on_projector(self) -> None:
        self.login_as_delegate()
        projection = {
            "meeting_id": 1,
            "content_object_id": "topic/20",
            "current_projector_id": 1,
        }
        self.set_models({"projection/1": projection})
        self.assert_rejected()
        self.set_models(
            {"projection/1": {"current_projector_id": None, "history_projector_id": 1}}
        )
        self.assert_status_code(self.submit(), 200)

    def test_empty_text(self) -> None:
        self.login_as_delegate()
        for text in (None, "", "<p></p>", "<p>&nbsp;</p>"):
            response = self.submit(text=text)
            self.assert_status_code(response, 400)
            self.assertIn("The text is required", response.json["message"])
        self.assert_model_exists("agenda_item/20", {"type": "internal"})

    def test_embedded_content_is_escaped(self) -> None:
        self.login_as_delegate()
        response = self.submit(text='<iframe src="https://example.com"></iframe>')
        self.assert_status_code(response, 200)
        self.assertNotIn("<iframe", self.get_model("topic/20")["text"])

    def test_no_control_over_other_fields(self) -> None:
        self.login_as_delegate()
        for field in ("title", "agenda_type", "attachment_mediafile_ids", "meeting_id"):
            response = self.submit(**{field: "x"})
            self.assert_status_code(response, 400)
            self.assertIn("must not contain", response.json["message"])

    def test_missing_permissions(self) -> None:
        self.login_as_delegate()
        for permission, missing in (
            (Permissions.AgendaItem.CAN_SEE, "motion.can_create"),
            (Permissions.Motion.CAN_CREATE, "agenda_item.can_see"),
        ):
            self.set_group_permissions(3, [permission])
            response = self.submit()
            self.assert_status_code(response, 403)
            self.assertIn(missing, response.json["message"])

    def test_anonymous(self) -> None:
        self.set_anonymous(
            permissions=[Permissions.AgendaItem.CAN_SEE, Permissions.Motion.CAN_CREATE]
        )
        response = self.request(
            "topic.submit_text", {"id": 20, "text": "<p>Text</p>"}, anonymous=True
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
                },
            }
        )
        self.assert_status_code(self.submit(id=40), 403)

    def test_is_empty_html(self) -> None:
        for text in (
            None,
            "",
            " \n",
            "<p></p>",
            "<p><br>&nbsp;\xa0</p><ul><li></li></ul>",
        ):
            self.assertTrue(is_empty_html(text), text)
        for text in (
            "a",
            "<p>0</p>",
            '<p><img src="x"></p>',
            "<p>&amp;</p>",
            "<video>",
        ):
            self.assertFalse(is_empty_html(text), text)
