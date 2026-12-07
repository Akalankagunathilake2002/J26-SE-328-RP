"""Skill clusters: skills that employers ask for together (the TAF's "clustering skills that appear together").

1. **Network.** Every skill asked for in at least ``MIN_SKILL_ADS`` readable ads is a node. Two skills are
   linked when at least ``MIN_PAIR_ADS`` ads ask for both and they appear together more often than chance:
   the link's weight is their normalised pointwise mutual information (NPMI, 0–1), so common skills such as
   "Communication" don't link to everything just because they are common. Links below ``MIN_NPMI`` are
   dropped as noise. Qualifications are left out.
2. **Clusters.** Louvain community detection (networkx, weighted) splits the network into groups of skills
   that are asked for together. Each split runs with ``SEEDS`` different random seeds and the one with the
   highest modularity is kept. It is done at each of the ``RESOLUTIONS`` (higher: smaller groups):
   - families: the broad split (resolution 1, the standard modularity);
   - clusters: the most detailed split whose seeds still agree (stability at least ``MIN_STABILITY``) and
     that leaves no skill on its own (a high resolution can break a tight group into single skills), each
     in the family that holds most of its skills.
3. **Quality.** Modularity (how clearly the groups separate; above 0.3 is usually a clear structure) and
   stability: the mean adjusted Rand index between the splits of the different seeds (1 = the same groups
   every time). ``clear_structure`` is both: modularity at least 0.3 and stability at least 0.7. Small
   samples (a sector with few ads) often aren't clear: show them with a caution.
4. **Hidden expectations.** Association rules between a technical skill and a skill of another kind:
   "ads asking for X also ask for Y in 60% of cases, against 20% of all ads" (confidence and lift).

On the 486 ads collected by 6 December 2026 this gives 3 families (business, software, HR; stability 0.98)
and 9 clusters (resolution 2, stability 0.73), such as cloud and DevOps, web development, and networking and
security.

Small data gives few, small clusters; the numbers say how much data each result rests on.
"""

from __future__ import annotations

import math
from collections import Counter
from itertools import combinations

import networkx as nx

from app.insights.model import InsightAd

MIN_SKILL_ADS = 5
MIN_PAIR_ADS = 3
MIN_NPMI = 0.1
SEEDS = range(10)
RESOLUTIONS = (1.0, 1.5, 2.0)
MIN_STABILITY = 0.7
CLEAR_MODULARITY = 0.3  # with MIN_STABILITY: the groups are clear enough to show without a caution
MAX_LINKS = 150  # links returned for drawing the network
TECHNICAL = ("Technical", "Tool")


def skill_network(ads: list[InsightAd], min_skill_ads: int = MIN_SKILL_ADS,
                  min_pair_ads: int = MIN_PAIR_ADS) -> tuple[nx.Graph, Counter, int]:
    """The co-occurrence network of the readable ads, the number of ads per skill, and the number of ads."""
    docs = [ad.skill_names() for ad in ads if ad.has_text]
    docs = [doc for doc in docs if doc]
    total = len(docs)
    counts = Counter(skill for doc in docs for skill in doc)
    kept = {skill for skill, n in counts.items() if n >= min_skill_ads}
    pairs = Counter(pair for doc in docs for pair in combinations(sorted(doc & kept), 2))
    graph = nx.Graph()
    graph.add_nodes_from(sorted(kept))
    for (a, b), together in pairs.items():
        if together < min_pair_ads:
            continue
        p_ab, p_a, p_b = together / total, counts[a] / total, counts[b] / total
        if p_ab >= 1:  # both in every ad: nothing to learn
            continue
        npmi = math.log(p_ab / (p_a * p_b)) / -math.log(p_ab)
        if npmi >= MIN_NPMI:
            graph.add_edge(a, b, weight=npmi, ads=together, lift=p_ab / (p_a * p_b))
    return graph, counts, total


def skill_clusters(ads: list[InsightAd], min_skill_ads: int = MIN_SKILL_ADS, min_pair_ads: int = MIN_PAIR_ADS,
                   seeds=SEEDS, resolutions=RESOLUTIONS) -> dict:
    graph, counts, total = skill_network(ads, min_skill_ads, min_pair_ads)
    linked = graph.subgraph([node for node in graph if graph.degree(node) > 0]).copy()
    result = {
        "ads": total,
        "min_skill_ads": min_skill_ads,
        "min_pair_ads": min_pair_ads,
        "min_npmi": MIN_NPMI,
        "skills": graph.number_of_nodes(),
        "linked_skills": linked.number_of_nodes(),
        "links": linked.number_of_edges(),
        "resolution": None,
        "modularity": None,
        "stability": None,
        "clear_structure": False,
        "families": [],
        "clusters": [],
        "standalone": sorted((node for node in graph if graph.degree(node) == 0), key=lambda s: (-counts[s], s)),
        "network": {"nodes": [], "links": []},
        "associations": associations(ads),
    }
    if linked.number_of_edges() == 0:
        return result
    levels = [(resolution, *_split(linked, resolution, seeds)) for resolution in resolutions]
    broad = levels[0]
    resolution, groups, modularity, stability = next(
        (level for level in reversed(levels) if level[3] >= MIN_STABILITY and min(map(len, level[1])) > 1), broad)
    family_of = {node: number for number, group in enumerate(broad[1], start=1) for node in group}

    clusters, cluster_of = [], {}
    for number, group in enumerate(groups, start=1):
        sub = linked.subgraph(group)
        members = _central_first(sub, counts)
        family = Counter(family_of[node] for node in group).most_common(1)[0][0]
        cluster_of.update(dict.fromkeys(group, number))
        clusters.append({
            "id": number,
            "family": family,
            "label": " · ".join(members[:3]),
            "size": len(group),
            "density": round(nx.density(sub), 4) if len(group) > 1 else 1.0,
            "skills": [{"skill": s, "ads": counts[s], "share": round(counts[s] / total, 4),
                        "strength": round(sub.degree(s, weight="weight"), 4)} for s in members],
            **_cluster_ads(ads, set(group)),
        })
    families = [
        {"id": number, "label": " · ".join(_central_first(linked.subgraph(group), counts)[:3]), "size": len(group),
         "clusters": [c["id"] for c in clusters if c["family"] == number]}
        for number, group in enumerate(broad[1], start=1)
    ]
    result.update(
        resolution=resolution,
        modularity=round(modularity, 4),
        stability=round(stability, 4),
        clear_structure=modularity >= CLEAR_MODULARITY and stability >= MIN_STABILITY,
        family_modularity=round(broad[2], 4),
        family_stability=round(broad[3], 4),
        families=families,
        clusters=clusters,
        network={
            "nodes": [{"skill": node, "ads": counts[node], "cluster": cluster_of[node], "family": family_of[node]}
                      for node in sorted(linked)],
            "links": [
                {"source": a, "target": b, "weight": round(data["weight"], 4), "ads": data["ads"],
                 "lift": round(data["lift"], 3)}
                for a, b, data in sorted(linked.edges(data=True), key=lambda e: (-e[2]["weight"], e[0], e[1]))[:MAX_LINKS]
            ],
        },
    )
    return result


def _split(graph: nx.Graph, resolution: float, seeds) -> tuple[list[list[str]], float, float]:
    """Louvain at one resolution: the split with the highest modularity over the seeds (largest group first),
    its modularity (standard, resolution 1) and the stability of the seeds (mean pairwise adjusted Rand)."""
    splits = [nx.community.louvain_communities(graph, weight="weight", seed=seed, resolution=resolution)
              for seed in seeds]
    scores = [nx.community.modularity(graph, split, weight="weight") for split in splits]
    best = max(range(len(splits)), key=lambda i: (round(scores[i], 12), -i))
    labels = [{node: k for k, group in enumerate(split) for node in group} for split in splits]
    pairs = list(combinations(range(len(labels)), 2))
    stability = sum(adjusted_rand(labels[i], labels[j]) for i, j in pairs) / len(pairs) if pairs else 1.0
    groups = sorted((sorted(group) for group in splits[best]), key=lambda g: (-len(g), g))
    return groups, scores[best], stability


def _central_first(sub: nx.Graph, counts: Counter) -> list[str]:
    """The skills of a group, the most strongly linked inside it first."""
    strength = dict(sub.degree(weight="weight"))
    return sorted(sub.nodes, key=lambda s: (-strength[s], -counts[s], s))


def _cluster_ads(ads: list[InsightAd], group: set[str]) -> dict:
    """The ads that ask for at least two skills of the cluster: how many, and their roles and sectors."""
    matching = [ad for ad in ads if ad.has_text and len(ad.skill_names() & group) >= 2]
    roles = Counter(ad.role for ad in matching)
    sectors = Counter(sector for ad in matching for sector in ad.sectors)
    return {
        "ads": len(matching),
        "roles": [{"role": role, "ads": n} for role, n in sorted(roles.items(), key=lambda p: (-p[1], p[0]))[:5]],
        "sectors": [{"sector": sector, "ads": n} for sector, n in sorted(sectors.items(), key=lambda p: (-p[1], p[0]))],
    }


def associations(ads: list[InsightAd], min_ads: int = MIN_PAIR_ADS, min_lift: float = 1.2, limit: int = 15) -> list[dict]:
    """Hidden expectations: a technical skill (or tool) and a skill of another kind asked for together more than
    chance. Confidence = share of the ads asking for the first skill that also ask for the second."""
    docs = [ad for ad in ads if ad.has_text and ad.skill_names()]
    total = len(docs)
    if not total:
        return []
    category: dict[str, str] = {}
    counts, together = Counter(), Counter()
    for ad in docs:
        names = ad.skill_names()
        for skill in ad.item.skills:
            category.setdefault(skill.name, skill.category)
        counts.update(names)
        together.update((a, b) for a in names for b in names if a != b)
    rows = []
    for (a, b), n in together.items():
        if n < min_ads or category.get(a) not in TECHNICAL or category.get(b) in TECHNICAL:
            continue
        confidence, base = n / counts[a], counts[b] / total
        lift = confidence / base
        if lift >= min_lift:
            rows.append({"skill": a, "also": b, "also_category": category.get(b), "ads": n,
                         "confidence": round(confidence, 4), "base_rate": round(base, 4), "lift": round(lift, 3)})
    rows.sort(key=lambda r: (-r["lift"], -r["ads"], r["skill"], r["also"]))
    return rows[:limit]


def adjusted_rand(first: dict, second: dict) -> float:
    """Adjusted Rand index of two splits of the same items ({item: group}); 1 = identical."""
    items = sorted(set(first) & set(second))
    if len(items) < 2:
        return 1.0
    pairs = lambda n: n * (n - 1) / 2  # noqa: E731
    table = Counter((first[i], second[i]) for i in items)
    a, b = Counter(first[i] for i in items), Counter(second[i] for i in items)
    index = sum(pairs(n) for n in table.values())
    sum_a, sum_b = sum(pairs(n) for n in a.values()), sum(pairs(n) for n in b.values())
    expected = sum_a * sum_b / pairs(len(items))
    maximum = (sum_a + sum_b) / 2
    return 1.0 if maximum == expected else (index - expected) / (maximum - expected)


def clusters_by_sector(ads: list[InsightAd], sectors) -> dict:
    return {sector: skill_clusters([ad for ad in ads if sector in ad.sectors]) for sector in sectors}


__all__ = ["adjusted_rand", "associations", "clusters_by_sector", "skill_clusters", "skill_network"]
