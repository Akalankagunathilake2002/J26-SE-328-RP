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
    ("3+ years in Java and Spring Boot", "Spring Boot"),  # a bare year count states no level on its own
    ("Minimum 5 years for this senior Python role", "Python"),  # (years-based inference removed, 9 Dec 2026)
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


def _mentions(text, word):
    """Every position of ``word`` in ``text``, as (text, start, end) mentions."""
    out, i = [], text.find(word)
    while i >= 0:
        out.append((word, i, i + len(word)))
        i = text.find(word, i + 1)
    return out


def test_non_qualifying_ads_count_towards_neither_the_threshold_nor_the_mean():
    """Salma's review (11 Dec 2026): an ambiguous ad, a negated mention, and an ad with no level cue at all
    must not become detections — not counted towards the minimum, and not averaged in. Only the two ads
    that genuinely state a level should decide the result."""
    non_qualifying = {
        "1": "Basic Python knowledge is useful. Advanced Python expertise is required.",  # ambiguous: 2 levels
        "2": "No experience in Python is necessary; we will train you.",  # negated: states no level
        "3": "Python is used daily here by the whole engineering team.",  # no level cue nearby
    }
    qualifying = {
        "4": "Good knowledge of Python is required for this role.",  # INTERMEDIATE
        "5": "Good knowledge of Python is also required for this one.",  # INTERMEDIATE
    }
    companies = {"1": "A", "2": "B", "3": "C", "4": "D", "5": "E"}

    def observe(texts):
        found, ambiguous = [], 0
        for job_id, text in texts.items():
            o, amb = ad_observation(CUES, text, _mentions(text, "Python"), "topjobs", job_id, companies[job_id])
            ambiguous += amb
            if o is not None:
                found.append(o)
        return found, ambiguous

    only_non_qualifying, ambiguous_count = observe(non_qualifying)
    assert only_non_qualifying == []  # none of the three produced a detection
    assert ambiguous_count == 1  # only the genuinely ambiguous one is counted as such
    below_threshold = required_level(only_non_qualifying, CUES)
    assert (below_threshold.level, below_threshold.score, below_threshold.support) == (None, None, {})

    all_observations, _ = observe({**non_qualifying, **qualifying})
    assert len(all_observations) == 2  # the 3 non-qualifying ads contributed nothing, only ads 4 and 5 did
    result = required_level(all_observations, CUES)
    assert (result.level, result.score) == ("INTERMEDIATE", 0.6667)  # the mean of just those two, not five
    assert result.support == {"INTERMEDIATE": 2}
    assert {o.job_id for o in result.supporting} == {"4", "5"}


def obs(job_id, level, company):
    return Observation("topjobs", job_id, source_of("topjobs", job_id, company), level, "cue", f"ad {job_id}")


# --- required_level: aggregation agreed with C03, corrected 9 Dec 2026 (mean of qualifying detections,
# nearest level, a tie going to the lower one; at least 2 detections in total, any mix of levels) --------


def test_fewer_than_the_minimum_detections_leaves_it_null():
    empty = required_level([], CUES)
    assert (empty.level, empty.score, empty.supporting, empty.support) == (None, None, (), {})
    one = required_level([obs("1", "ADVANCED", "A")], CUES)
    assert (one.level, one.score, one.supporting) == (None, None, ())
    assert one.support == {"ADVANCED": 1}  # still reported, even though there's no level
    two = required_level([obs("1", "ADVANCED", "A"), obs("2", "ADVANCED", "B")], CUES)
    assert two.level == "ADVANCED"  # 2 is enough
    assert CUES.min_detections == 2


def test_ads_of_one_company_count_as_one_detection():
    # Same company, same level: one detection, below the minimum, so still NULL.
    one_source = required_level([obs("1", "BEGINNER", "ABC Ltd"), obs("2", "BEGINNER", " abc  ltd ")], CUES)
    assert one_source.level is None
    assert one_source.support == {"BEGINNER": 1}
    # No company name: each ad is its own source.
    two = required_level([obs("1", "BEGINNER", None), obs("2", "BEGINNER", None)], CUES)
    assert (two.level, two.score) == ("BEGINNER", 0.3333)


def test_mixed_levels_are_averaged_to_the_nearest_level():
    # Two INTERMEDIATE and one ADVANCED: the mean (0.7778) is nearest INTERMEDIATE, not a plain
    # majority vote returning the untouched INTERMEDIATE score (0.6667) — the mean itself is kept.
    result = required_level(
        [obs("1", "INTERMEDIATE", "A"), obs("2", "ADVANCED", "B"), obs("3", "INTERMEDIATE", "C")], CUES)
    assert (result.level, result.score, result.contested) == ("INTERMEDIATE", 0.7778, False)
    assert {o.job_id for o in result.supporting} == {"1", "2", "3"}  # every detection, not just INTERMEDIATE's
    assert result.support == {"INTERMEDIATE": 2, "ADVANCED": 1}


def test_averaging_is_not_a_majority_vote():
    # Two BEGINNER and one ADVANCED: BEGINNER has more detections, but the mean (0.5555) is nearest
    # INTERMEDIATE, which none of the ads stated on its own.
    result = required_level(
        [obs("1", "BEGINNER", "A"), obs("2", "BEGINNER", "B"), obs("3", "ADVANCED", "C")], CUES)
    assert (result.level, result.score) == ("INTERMEDIATE", 0.5555)
    assert result.support == {"BEGINNER": 2, "ADVANCED": 1}


def test_an_exact_tie_goes_to_the_lower_level():
    # One BEGINNER (0.3333) and one INTERMEDIATE (0.6667): the mean is exactly 0.5, equidistant
    # (0.1667) from both, so BEGINNER (the lower one) is chosen, and it's reported as contested.
    result = required_level([obs("1", "BEGINNER", "A"), obs("2", "INTERMEDIATE", "B")], CUES)
    assert (result.level, result.score, result.contested) == ("BEGINNER", 0.5, True)
    assert result.support == {"BEGINNER": 1, "INTERMEDIATE": 1}
    # A clear majority is not contested.
    clear = required_level([obs("1", "ADVANCED", "A"), obs("2", "ADVANCED", "B"), obs("3", "BEGINNER", "C")], CUES)
    assert clear.contested is False


def test_the_intermediate_advanced_tie_goes_to_the_lower_level_too():
    # One INTERMEDIATE (0.6667) and one ADVANCED (1.0): the mean is exactly 0.83335, equidistant from both,
    # so INTERMEDIATE (the lower one) wins. Found by Salma's review (11 Dec 2026): rounding the mean to 4
    # decimals before this comparison nudges it to 0.8334, which is a hair closer to ADVANCED, so the level
    # must be chosen on the unrounded mean; only the stored score is rounded.
    result = required_level([obs("1", "INTERMEDIATE", "A"), obs("2", "ADVANCED", "B")], CUES)
    assert (result.level, result.score, result.contested) == ("INTERMEDIATE", 0.8334, True)
    assert result.support == {"INTERMEDIATE": 1, "ADVANCED": 1}


def test_the_scale_must_have_three_levels_above_zero():
    with pytest.raises(ValueError):
        ProficiencyCues({"BEGINNER": 0.0, "INTERMEDIATE": 0.5, "ADVANCED": 1.0}, {})
    with pytest.raises(ValueError):
        ProficiencyCues({"BEGINNER": 0.3, "ADVANCED": 1.0}, {})
    assert CUES.scale == {"BEGINNER": 0.3333, "INTERMEDIATE": 0.6667, "ADVANCED": 1.0}
    assert CUES.min_detections == 2
