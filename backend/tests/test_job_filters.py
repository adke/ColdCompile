import unittest

from backend.core.job_filters import is_relevant_software_job, job_filter_reason


class JobFilterTests(unittest.TestCase):
    def test_accepts_software_engineering_roles(self) -> None:
        accepted_titles = [
            "Agent Developer",
            "Software Engineer",
            "Software Developer",
            "Software Engineer New Grad",
            "Machine Learning Engineer",
            "AI Engineer",
            "New College Grad Software Engineer (Backend)",
            "SW/Agentic Engineer, Early Career",
            "iOS Software Engineer, Airbnb - New Grad",
            "Platform Engineer",
            "Data Engineer",
        ]

        for title in accepted_titles:
            with self.subTest(title=title):
                self.assertTrue(is_relevant_software_job(title), job_filter_reason(title))

    def test_rejects_unrelated_and_internship_roles(self) -> None:
        rejected_titles = [
            "Assistant Project Scientist",
            "Field Services Engineer",
            "Electrical Engineer",
            "Data Center Security Specialist",
            "Controls Engineer",
            "Customer Support Engineer",
            "Electrical Coordinator",
            "Civil Engineering Intern",
            "Firmware Engineer",
            "Firmware Intern [Summer 2026]",
            "Embedded Software Engineer",
            "Embedded Systems Software Developer",
            "Software Engineer Internship (Technical Operations Team) - Summer 2026",
            "Graduate Engineer",
            "Applied Scientist II, Amazon Stores Economics and Science (SEAS)",
            "Telecommunication Designer",
            "UX Researcher, Systems & AI Enablement",
            "Data Scientist - Team Participatory System Dynamics",
            "Substation Electrical Coordinator - Power",
            "Cleanroom Technician - 2nd Shift",
        ]

        for title in rejected_titles:
            with self.subTest(title=title):
                self.assertFalse(is_relevant_software_job(title))

    def test_rejects_internship_employment_type_even_with_good_title(self) -> None:
        self.assertFalse(
            is_relevant_software_job(
                "Software Engineer",
                employment_type="Internship",
            )
        )

    def test_rejects_structured_internship_description(self) -> None:
        self.assertFalse(
            is_relevant_software_job(
                "Software Engineer",
                description="Employment type: Internship",
            )
        )

    def test_allows_new_grad_description_that_mentions_past_internships(self) -> None:
        self.assertTrue(
            is_relevant_software_job(
                "Software Engineer, New Grad",
                description="Candidates may have previous internship experience.",
                employment_type="Full-time",
            )
        )


if __name__ == "__main__":
    unittest.main()
