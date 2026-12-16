from app.api.routers.domains import router as domains_router
from app.api.routers.skills import router as skills_router
from app.api.routers.roles import router as roles_router
from app.api.routers.normalization import router as normalization_router
from app.api.routers.candidates import router as candidates_router
from app.api.routers.candidate_analyses import router as candidate_analyses_router
from app.api.routers.relationships import router as relationships_router
from app.api.routers.candidate_relationships import router as candidate_relationships_router
from app.api.routers.skill_domains import router as skill_domains_router
from app.api.routers.aliases import router as aliases_router
from app.api.routers.sources import router as sources_router
from app.api.routers.embeddings import router as embeddings_router
from app.api.routers.system_settings import router as system_settings_router
from app.api.routers.relationship_analyses import router as relationship_analyses_router

__all__ = [
    "domains_router",
    "skills_router",
    "roles_router",
    "normalization_router",
    "candidates_router",
    "candidate_analyses_router",
    "relationships_router",
    "candidate_relationships_router",
    "relationship_analyses_router",
    "skill_domains_router",
    "aliases_router",
    "sources_router",
    "embeddings_router",
    "system_settings_router",
]
