"""The level of a skill that ads ask for (app/processing/proficiency.py), with lines from real ads."""

import pytest

from app.processing.proficiency import Observation, ProficiencyCues, ad_observation, required_level, source_of

CUES = ProficiencyCues.load()


def level(text, skill, other=()):
    start = text.index(skill)
    spans = [(text.index(o), text.index(o) + len(o)) for o in other]
    found = CUES.stated_level(text, start, start + len(skill), spans)
    return (found.level, found.cue) if found else None


@pytest.mark.parametrize("text, skill, expected", [
    ("Exposure to Azure or GCP cloud services", "GCP", ("BEGINNER", "Exposure to")),
    ("Understanding of databases and REST APIs", "REST APIs", ("BEGINNER", "Understanding of")),
    ("Working knowledge of C# and SQL", "SQL", ("INTERMEDIATE", "Working knowledge")),
    ("Good understanding of SDLC and Agile/Scrum", "SDLC", ("INTERMEDIATE", "Good understanding of")),
    ("Proficiency in Microsoft Office applications", "Microsoft Office", ("INTERMEDIATE", "Proficiency")),
    ("Strong proficiency in MS Office, particularly Excel and reporting tools", "Excel",
     ("ADVANCED", "Strong proficiency")),
    ("Strong leadership, communication, analytical, and problem-solving skills", "problem-solving",
     ("ADVANCED", "Strong")),
    ("Excellent communication skills in both English and Sinhala.", "Sinhala", ("ADVANCED", "Excellent")),
    ("Good knowledge of React, Node.js and MongoDB", "MongoDB", ("INTERMEDIATE", "Good")),
    ("3+ years of experience in Java and Spring Boot", "Spring Boot",
     ("INTERMEDIATE", "3+ years of experience in")),
    ("5 years of hands-on experience with Python", "Python",
     ("ADVANCED", "5 years of hands-on experience with")),
    ("1 year of experience in Excel", "Excel", ("BEGINNER", "1 year of experience in")),
    ("Advanced Excel skills", "Advanced Excel", ("ADVANCED", "Advanced")),
])
def test_a_level_word_before_the_skill(text, skill, expected):
    assert level(text, skill) == expected


@pytest.mark.parametrize("text, skill", [
    ("Strong organizational skills and the ability to work independently", "work independently"),
    ("Knowledge of Node.js and MongoDB. Excellent communication skills", "MongoDB"),  # the next sentence
    ("No experience in sales required", "sales"),
    ("Passed G.C.E. Advanced Level with Mathematics", "Mathematics"),
    ("Python. Excellent", "Python"),  # after the skill doesn't count
    ("Communication skills", "Communication"),
])
def test_no_level(text, skill):
    assert level(text, skill) is None


def test_a_level_word_inside_another_skill_is_not_a_level():
    text = "Experience in deep learning frameworks such as TensorFlow"
    assert level(text, "TensorFlow", other=["deep learning"]) == ("INTERMEDIATE", "Experience in")
    text = "Knowledge of advanced excel and Power BI"
    assert level(text, "Power BI", other=["advanced excel"]) is None


def test_the_excerpt_is_the_sentence_with_the_cue_and_the_skill():
    text = "We are hiring.\nRequirements: Working knowledge of SQL Server and T-SQL. Good team player."
    start = text.index("T-SQL")
    found = CUES.stated_level(text, start, start + 5)
    assert found.excerpt == "Requirements: Working knowledge of SQL Server and T-SQL."


def test_one_ad_stating_two_levels_is_ambiguous():
    text = "Basic Excel is needed.\nAdvanced Excel is an advantage."
    mentions = [("Basic Excel"[6:], 6, 11), ("Advanced Excel", text.index("Advanced"), text.index("Advanced") + 14)]
    assert ad_observation(CUES, text, mentions, "topjobs", "1", "ABC") == (None, True)


def test_a_mention_at_the_wrong_position_is_skipped():
    text = "Working knowledge of SQL"
    assert ad_observation(CUES, text, [("Excel", 21, 24)], "topjobs", "1", "ABC") == (None, False)
    obs, _ = ad_observation(CUES, text, [("SQL", 21, 24)], "topjobs", "1", "ABC (Pvt) Ltd")
    assert (obs.level, obs.source, obs.excerpt) == ("INTERMEDIATE", "company:abc (pvt) ltd", text)


def obs(job_id, level, company):
    return Observation("topjobs", job_id, source_of("topjobs", job_id, company), level, "cue", f"ad {job_id}")


def test_two_independent_ads_must_state_the_same_level():
    # Salma's example: two INTERMEDIATE and one ADVANCED → INTERMEDIATE, from the two INTERMEDIATE ads.
    result = required_level([obs("1", "INTERMEDIATE", "A"), obs("2", "ADVANCED", "B"), obs("3", "INTERMEDIATE", "C")],
                            CUES)
    assert (result.level, result.score, result.contested) == ("INTERMEDIATE", 0.6667, False)
    assert [o.job_id for o in result.supporting] == ["1", "3"]
    assert result.support == {"INTERMEDIATE": 2, "ADVANCED": 1}


def test_conflicting_levels_are_not_averaged():
    assert required_level([obs("1", "INTERMEDIATE", "A"), obs("2", "ADVANCED", "B")], CUES).level is None
    tie = required_level([obs(str(i), lvl, c) for i, (lvl, c) in enumerate(
        [("INTERMEDIATE", "A"), ("INTERMEDIATE", "B"), ("ADVANCED", "C"), ("ADVANCED", "D")])], CUES)
    assert (tie.level, tie.score, tie.contested, tie.supporting) == (None, None, True, ())
    most = required_level([obs(str(i), lvl, c) for i, (lvl, c) in enumerate(
        [("ADVANCED", "A"), ("ADVANCED", "B"), ("ADVANCED", "E"), ("INTERMEDIATE", "C"), ("INTERMEDIATE", "D")])], CUES)
    assert (most.level, most.score, most.contested, len(most.supporting)) == ("ADVANCED", 1.0, True, 3)


def test_ads_of_one_company_count_once():
    assert required_level([obs("1", "BEGINNER", "ABC Ltd"), obs("2", "BEGINNER", " abc  ltd ")], CUES).level is None
    two = required_level([obs("1", "BEGINNER", None), obs("2", "BEGINNER", None)], CUES)  # no company: each counts
    assert (two.level, two.score) == ("BEGINNER", 0.3333)


def test_the_scale_must_have_three_levels_above_zero():
    with pytest.raises(ValueError):
        ProficiencyCues({"BEGINNER": 0.0, "INTERMEDIATE": 0.5, "ADVANCED": 1.0}, {}, {})
    with pytest.raises(ValueError):
        ProficiencyCues({"BEGINNER": 0.3, "ADVANCED": 1.0}, {}, {})
    assert CUES.scale == {"BEGINNER": 0.3333, "INTERMEDIATE": 0.6667, "ADVANCED": 1.0}
    assert CUES.min_supporting_ads == 2
