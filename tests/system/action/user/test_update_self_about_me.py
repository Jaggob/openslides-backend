from openslides_backend.action.actions.user.update_self import ABOUT_ME_MAX_LENGTH
from tests.system.action.base import BaseActionTestCase


class UserUpdateSelfAboutMeTest(BaseActionTestCase):
    def setUp(self) -> None:
        """Logs in a participant of meeting 1 without any permissions."""
        super().setUp()
        self.create_meeting()
        meeting_user_ids: list[int] = []
        self.candidate_id = self.create_user(
            "candidate", [3], meeting_user_ids=meeting_user_ids
        )
        self.meeting_user_fqid = f"meeting_user/{meeting_user_ids[0]}"
        self.login(self.candidate_id)

    def test_only_own(self) -> None:
        meeting_user_ids: list[int] = []
        other_id = self.create_user("other", [3], meeting_user_ids=meeting_user_ids)
        other_fqid = f"meeting_user/{meeting_user_ids[0]}"
        self.set_models({other_fqid: {"about_me": "<p>Other</p>"}})
        response = self.request(
            "user.update_self",
            {"id": other_id, "meeting_id": 1, "about_me": "<p>Changed</p>"},
        )
        self.assert_status_code(response, 400)
        response = self.request(
            "user.update_self", {"meeting_id": 1, "about_me": "<p>Own</p>"}
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(other_fqid, {"about_me": "<p>Other</p>"})
        self.assert_model_exists(self.meeting_user_fqid, {"about_me": "<p>Own</p>"})

    def test_without_meeting_id(self) -> None:
        response = self.request("user.update_self", {"about_me": "<p>Hello</p>"})
        self.assert_status_code(response, 400)
        self.assertIn(
            "Missing meeting_id in instance, because meeting related fields used",
            response.json["message"],
        )

    def test_foreign_meeting(self) -> None:
        self.create_meeting(4)
        response = self.request(
            "user.update_self", {"meeting_id": 4, "about_me": "<p>Hello</p>"}
        )
        self.assert_status_code(response, 403)
        self.assertIn(
            "You can only change your own about_me in meetings you take part in.",
            response.json["message"],
        )
        self.assert_model_exists(f"user/{self.candidate_id}", {"meeting_ids": [1]})
        self.assert_model_exists("meeting/4", {"meeting_user_ids": None})

    def test_locked_out(self) -> None:
        self.set_models({self.meeting_user_fqid: {"locked_out": True}})
        response = self.request(
            "user.update_self", {"meeting_id": 1, "about_me": "<p>Hello</p>"}
        )
        self.assert_status_code(response, 403)
        self.assert_model_exists(self.meeting_user_fqid, {"about_me": None})

    def test_html_is_cleaned(self) -> None:
        response = self.request(
            "user.update_self",
            {
                "meeting_id": 1,
                "about_me": '<p onclick="alert(1)">Hi</p><script>alert(1)</script>',
            },
        )
        self.assert_status_code(response, 200)
        about_me = self.get_model(self.meeting_user_fqid)["about_me"]
        self.assertTrue(about_me.startswith("<p>Hi</p>"))
        self.assertNotIn("<script", about_me)
        self.assertNotIn("onclick", about_me)

    def test_max_length(self) -> None:
        longest = f"<p>{'a' * (ABOUT_ME_MAX_LENGTH - 7)}</p>"
        response = self.request(
            "user.update_self", {"meeting_id": 1, "about_me": longest}
        )
        self.assert_status_code(response, 200)
        response = self.request(
            "user.update_self",
            {"meeting_id": 1, "about_me": longest.replace("</p>", "a</p>")},
        )
        self.assert_status_code(response, 400)
        self.assertIn(
            f"Up to {ABOUT_ME_MAX_LENGTH} characters", response.json["message"]
        )
        self.assert_model_exists(self.meeting_user_fqid, {"about_me": longest})

    def test_max_length_of_cleaned_text(self) -> None:
        """Cleaning turns & into &amp; and < into &lt;."""
        count = ABOUT_ME_MAX_LENGTH // 5
        for text in ("&" * (count + 1), "< " * (count + 1)):
            response = self.request(
                "user.update_self", {"meeting_id": 1, "about_me": text}
            )
            self.assert_status_code(response, 400)
            self.assertIn("The text is too long.", response.json["message"])
        self.assert_model_exists(self.meeting_user_fqid, {"about_me": None})
        response = self.request(
            "user.update_self", {"meeting_id": 1, "about_me": "&" * count}
        )
        self.assert_status_code(response, 200)
        self.assert_model_exists(self.meeting_user_fqid, {"about_me": "&amp;" * count})

    def test_longer_text_of_before(self) -> None:
        """It can be corrected and shortened, but not extended."""
        old = f"<p>{'a' * (ABOUT_ME_MAX_LENGTH + 10)}</p>"
        self.set_models({self.meeting_user_fqid: {"about_me": old}})
        response = self.request(
            "user.update_self",
            {"meeting_id": 1, "about_me": old.replace("</p>", "a</p>")},
        )
        self.assert_status_code(response, 400)
        self.assert_model_exists(self.meeting_user_fqid, {"about_me": old})
        for text in (old.replace("aa</p>", "bb</p>"), old.replace("aa</p>", "</p>")):
            response = self.request(
                "user.update_self", {"meeting_id": 1, "about_me": text}
            )
            self.assert_status_code(response, 200)
            self.assert_model_exists(self.meeting_user_fqid, {"about_me": text})
