"""Market insights built on the collected ads (C01's TAF items beyond the skill demand profile).

- ``clusters``: skills that employers ask for together (a co-occurrence network split into communities).
- ``salary``: the salary stated in an ad as a monthly LKR range, and the salary value of skills.
- ``trends``: rising and declining ("dead") skills over time.
- ``company``: insights for companies: posting days, roles that look hard to fill, salary alignment.

``build`` puts them together (``build_insights``); the sync writes processed/insights.json and the API
(``api``, GET /jobs/insights/...) serves them from the database or from that file.
Every result is computed from the same ads Market Pulse uses; personal data never reaches this package.
"""
