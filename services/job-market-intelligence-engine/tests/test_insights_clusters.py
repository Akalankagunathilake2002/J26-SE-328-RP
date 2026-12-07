"""Skill clusters (app/insights/clusters.py): groups of skills asked for together, their quality, and the
hidden expectations between technical and other skills. No network, no database."""

import pytest

from app.insights.clusters import adjusted_rand, associations, clusters_by_sector, skill_clusters, skill_network
from tests.insight_ads import make_ad

DEVELOPER = ["Python", "Django", "SQL", "Git", "Degree"]
HR = ["Payroll", "Labour Law", "Excel", "Communication"]


@pytest.fixture
def ads():
    """8 developer ads, 8 HR ads, 2 ads asking for Python and Excel, and 3 flyers with no readable text."""
    ads = [make_ad(i, DEVELOPER) for i in range(8)]
    ads += [make_ad(10 + i, HR, sectors=("HR",), role="HR Executive / Officer") for i in range(8)]
    ads += [make_ad(20 + i, ["Python", "Excel"]) for i in range(2)]
    ads += [make_ad(30 + i, DEVELOPER, banner=True) for i in range(3)]
    return ads


def skill_sets(result):
    return sorted(({row["skill"] for row in cluster["skills"]} for cluster in result["clusters"]), key=sorted)


def test_skills_asked_for_together_form_a_cluster(ads):
    result = skill_clusters(ads)

    assert result["ads"] == 18  # the flyers are left out
    assert skill_sets(result) == [{"Communication", "Excel", "Labour Law", "Payroll"}, {"Django", "Git", "Python", "SQL"}]
    assert result["modularity"] == pytest.approx(0.5, abs=0.01)  # two equal groups with no link between them
    assert result["stability"] == 1.0  # every seed finds the same groups
    assert result["clear_structure"] is True
    developer = next(c for c in result["clusters"] if "Python" in c["label"] or "Django" in c["label"])
    assert developer["ads"] == 8 and developer["roles"] == [{"role": "Software Engineer / Developer", "ads": 8}]
    assert developer["sectors"] == [{"sector": "IT", "ads": 8}]
    # Qualifications are not skills that cluster.
    nodes = {node["skill"] for node in result["network"]["nodes"]}
    assert "Degree" not in nodes and "Degree" not in result["standalone"]
    assert skill_clusters(ads) == result  # seeded: the same result every time


def test_links_need_enough_shared_ads_and_more_than_chance(ads):
    graph, counts, total = skill_network(ads)
    assert total == 18 and counts["Python"] == 10
    assert not graph.has_edge("Python", "Excel")  # only 2 ads ask for both
    assert graph["Django"]["SQL"]["weight"] == pytest.approx(1.0)  # always together
    assert 0 < graph["Python"]["Django"]["weight"] < 1  # Python is also asked for without Django


def test_a_skill_in_every_ad_links_to_nothing(ads):
    """In IT ads Python is everywhere, so asking for it says nothing about the other skills."""
    it = clusters_by_sector(ads, ["IT"])["IT"]
    assert skill_sets(it) == [{"Django", "Git", "SQL"}]
    assert it["standalone"] == ["Python"]


def test_no_links_no_clusters():
    result = skill_clusters([make_ad(i, ["Python"]) for i in range(6)])
    assert result["clusters"] == [] and result["modularity"] is None and result["standalone"] == ["Python"]
    assert result["clear_structure"] is False


def test_hidden_expectations(ads):
    rows = associations(ads)
    assert [(row["skill"], row["also"]) for row in rows] == [
        ("Excel", "Communication"), ("Excel", "Labour Law"), ("Excel", "Payroll"),
    ]
    assert rows[0]["confidence"] == 0.8 and rows[0]["base_rate"] == pytest.approx(8 / 18, abs=1e-4)
    assert rows[0]["lift"] == pytest.approx(1.8)


@pytest.mark.parametrize("first, second, expected", [
    ([0, 0, 1, 1], [0, 0, 1, 1], 1.0),
    ([0, 0, 1, 1], [5, 5, 3, 3], 1.0),  # the group names don't matter
    ([0, 0, 1, 1], [0, 0, 1, 2], 0.5714),  # scikit-learn's adjusted_rand_score gives the same values
    ([0, 0, 1, 1], [0, 1, 0, 1], -0.5),
])
def test_adjusted_rand(first, second, expected):
    as_dict = lambda labels: dict(enumerate(labels))  # noqa: E731
    assert adjusted_rand(as_dict(first), as_dict(second)) == pytest.approx(expected, abs=1e-4)


def test_a_family_holds_the_finer_clusters():
    """Web and cloud skills are linked through ads that ask for both: one family at the broad resolution, two
    clusters at the detailed one."""
    plan = [(10, ["HTML", "CSS", "JavaScript", "React"]), (10, ["AWS", "Docker", "Linux", "Python"]),
            (6, ["React", "JavaScript", "AWS", "Docker"]), (40, HR)]
    ads = [make_ad(f"{n}-{i}", skills) for n, (count, skills) in enumerate(plan) for i in range(count)]

    result = skill_clusters(ads, resolutions=(0.2, 1.0))

    assert result["resolution"] == 1.0 and result["stability"] == 1.0
    clusters = {c["label"].split(" · ")[0]: c for c in result["clusters"]}
    assert set(clusters) == {"AWS", "JavaScript", "Communication"}
    software = clusters["AWS"]["family"]
    assert clusters["JavaScript"]["family"] == software != clusters["Communication"]["family"]
    family = next(f for f in result["families"] if f["id"] == software)
    assert family["size"] == 8 and sorted(family["clusters"]) == sorted([clusters["AWS"]["id"], clusters["JavaScript"]["id"]])
    assert result["family_modularity"] < result["modularity"]  # the broad split is coarser


def test_a_split_that_leaves_single_skills_is_not_used():
    """At a high resolution a tight group of skills breaks into single skills: the split before it is kept."""
    ads = [make_ad(i, HR) for i in range(6)] + [make_ad(10 + i, ["Python", "SQL", "Git"]) for i in range(6)]
    result = skill_clusters(ads, resolutions=(1.0, 3.0))
    assert result["resolution"] == 1.0 and [c["size"] for c in result["clusters"]] == [4, 3]
