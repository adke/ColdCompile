import unittest

from backend.core.nodes import (
    _mentions_target_as_past_company,
    _without_target_employment_claim_sentences,
)


class EmailPromptGuardTests(unittest.TestCase):
    def test_flags_target_company_as_past_employer(self) -> None:
        text = (
            "During my time at Giga as a solutions engineer, I built a prompt "
            "library in React and TypeScript that reduced agent workflow time by 30%."
        )

        self.assertTrue(_mentions_target_as_past_company(text, "Giga"))

    def test_allows_target_company_as_fit_connection(self) -> None:
        text = (
            "During my internship at Boosted.ai, I built Pydantic AI tooling "
            "that helped users act twice as fast. That experience maps well "
            "to the engineering challenges at Giga."
        )

        self.assertFalse(_mentions_target_as_past_company(text, "Giga"))

    def test_resume_summary_flags_recipient_company_employment_claims(self) -> None:
        summary = (
            "At Giga, as a Solutions Engineer, I built a prompt library similar "
            "to my work at Boosted.ai."
        )

        self.assertTrue(_mentions_target_as_past_company(summary, "Giga"))

    def test_resume_summary_allows_target_company_fit_mentions(self) -> None:
        summary = (
            "At Boosted.ai, I built Pydantic AI tooling that helped users act "
            "twice as fast. That agent workflow experience maps well to Giga's "
            "deployment infrastructure."
        )

        self.assertFalse(_mentions_target_as_past_company(summary, "Giga"))

    def test_allows_allowed_internship_company(self) -> None:
        summary = (
            "At Boosted.ai, as a Software Engineer Intern, I built Pydantic AI "
            "tooling that helped users access stock insights twice as fast."
        )

        self.assertFalse(_mentions_target_as_past_company(summary, "Boosted.ai"))

    def test_removes_unsafe_resume_summary_sentence(self) -> None:
        summary = (
            "At Giga, as a Solutions Engineer, I built a prompt library. "
            "At Boosted.ai, I built Pydantic AI tooling that helped users act "
            "twice as fast."
        )

        self.assertEqual(
            _without_target_employment_claim_sentences(summary, "Giga"),
            "At Boosted.ai, I built Pydantic AI tooling that helped users act twice as fast.",
        )

    def test_removes_only_target_employment_claim_from_email(self) -> None:
        paragraph = (
            "During my time at Giga as a solutions engineer, I built a prompt library. "
            "That 30% workflow reduction maps well to Giga's agent infrastructure work."
        )

        self.assertEqual(
            _without_target_employment_claim_sentences(paragraph, "Giga"),
            "That 30% workflow reduction maps well to Giga's agent infrastructure work.",
        )


if __name__ == "__main__":
    unittest.main()
