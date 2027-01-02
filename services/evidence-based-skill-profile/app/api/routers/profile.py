import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from app.api.routers.extraction import MAX_UPLOAD_BYTES
from app.collection.github import GitHubError
from app.extraction.reader import DocumentError
from app.integrations.ssks import SsksResolver, default_ssks_resolver
from app.integrations.ssks_roles import (
    RoleOption, RolesUnavailable, SsksRoles, default_ssks_roles,
)
from app.profile.background import merge_education, merge_experience
from app.profile.builder import (
    LinkReader, SubmittedDocument, TypeDetector, build_profile, default_link_reader,
    default_type_detector,
)
from app.profile.ssks_link import link_profile
from app.profile.store import STORE_ERRORS, ProfileStore, default_profile_store
from app.schemas.background import BackgroundUpdate, ExperienceEntry
from app.schemas.profile import SkillProfile

MAX_DOCUMENTS = 10
MAX_LINKS = 3

router = APIRouter(tags=["profile"])
logger = logging.getLogger(__name__)


def _split(values: list[str]) -> list[str]:
    """Form lists may arrive as separate values or as one comma-separated value (Swagger UI)."""
    return [part.strip() for value in values for part in value.split(",") if part.strip()]


@router.post("/build", response_model=SkillProfile)
async def build_skill_profile(
    files: list[UploadFile] = File(
        default=[], description="PDF, DOCX, JPG or PNG documents: CV, certificates, experience "
                                "letters, project reports, transcripts. Each file's type is detected "
                                "from its content."),
    portfolio_links: list[str] = Form(
        default=[], description="GitHub user or repository links (comma-separated is fine)"),
    user_id: str | None = Form(
        default=None, description="The logged-in user's ID; the profile is saved for them. A "
                                  "UUID (as from the auth-service) also saves a new structured "
                                  "version for C03"),
    store: ProfileStore = Depends(default_profile_store),
    read_link: LinkReader = Depends(default_link_reader),
    detect: TypeDetector = Depends(default_type_detector),
    ssks: SsksResolver = Depends(default_ssks_resolver),
) -> SkillProfile:
    """Build one skill profile from documents and GitHub links, fusing each skill's evidence.

    With a user_id the profile is also saved: it replaces the user's latest profile, and a UUID
    user_id adds a new structured version that C03 reads. The education and experience the
    student confirmed before are kept; records found in the CVs are added as suggestions
    (confirmed false), which the student reviews and saves with PUT /users/{user_id}/background.
    """
    portfolio_links = _split(portfolio_links)
    files = [upload for upload in files if upload.filename]
    if not files and not portfolio_links:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Give at least one document or portfolio link")
    if len(portfolio_links) > MAX_LINKS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"At most {MAX_LINKS} portfolio links")
    if len(files) > MAX_DOCUMENTS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"At most {MAX_DOCUMENTS} documents")
    documents = []
    for upload in files:
        data = await upload.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE,
                                f"{upload.filename} is larger than 10 MB")
        documents.append(SubmittedDocument(upload.filename or "document", data))
    try:
        profile = await run_in_threadpool(build_profile, documents, links=portfolio_links,
                                          read_link=read_link, detect=detect)
    except (DocumentError, GitHubError) as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    # Shared skill list: phrases SSKS knows become skills, unknown ones are proposed to it.
    profile = await link_profile(profile, ssks)
    if user_id and user_id.strip():
        try:
            previous = await store.load(user_id.strip())
        except STORE_ERRORS:
            logger.exception("Could not load the saved profile of %s", user_id)
            previous = None
        if previous is not None:
            profile.education = merge_education(
                [e for e in previous.education if e.confirmed], profile.education)
            profile.experience = merge_experience(
                [e for e in previous.experience if e.confirmed], profile.experience)
        try:
            result = await store.save(user_id.strip(), profile)
            profile.saved_at, profile.profile_version = result.saved_at, result.profile_version
        except STORE_ERRORS:
            # The user still gets the profile; saved_at stays empty so the website can say so.
            logger.exception("Could not save the profile for %s", user_id)
    return profile


@router.get("/users/{user_id}", response_model=SkillProfile)
async def get_saved_profile(
    user_id: str, store: ProfileStore = Depends(default_profile_store),
) -> SkillProfile:
    """The user's last saved profile (shown again after a refresh or a new login)."""
    try:
        profile = await store.load(user_id)
    except STORE_ERRORS as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Saved profiles are unavailable right now") from error
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No saved profile yet")
    return profile


@router.get("/roles", response_model=list[RoleOption])
async def search_roles(
    q: str = Query(..., min_length=2, max_length=200, description="A job title or words of one"),
    roles: SsksRoles = Depends(default_ssks_roles),
) -> list[RoleOption]:
    """SSKS roles for a job title, best first (F-07): the role SSKS knows by that title, then
    close names, then roles whose name contains the words. The student chooses one; C02 never
    chooses for them. Only the words are sent to SSKS."""
    try:
        return await roles.search(q)
    except RolesUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Role search is unavailable right now") from error


async def _checked_roles(experience: list[ExperienceEntry],
                         roles: SsksRoles) -> list[ExperienceEntry]:
    """The jobs with their chosen SSKS role checked: a merged role becomes the role it was merged
    into, with SSKS's current name; a role SSKS does not have is refused. When SSKS cannot answer,
    the role is kept as chosen (it came from SSKS's own search)."""
    checked = []
    for entry in experience:
        if entry.role_id and roles.enabled:
            try:
                role = await roles.current(entry.role_id)
            except RolesUnavailable:
                role = False
            if role is None:
                raise HTTPException(422,
                                    f"{entry.role_id} is not an SSKS role. Choose the role again.")
            if role:
                entry = entry.model_copy(update={"role_id": role.role_id, "role_name": role.name})
        checked.append(entry)
    return checked


@router.put("/users/{user_id}/background", response_model=SkillProfile)
async def save_background(
    user_id: str, update: BackgroundUpdate,
    store: ProfileStore = Depends(default_profile_store),
    roles: SsksRoles = Depends(default_ssks_roles),
) -> SkillProfile:
    """Save the student's reviewed education and experience (TAF task 9).

    The records sent replace the ones saved before and are all treated as confirmed: suggestions
    the student did not keep are simply not sent. A job's chosen SSKS role (role_id) is checked
    with SSKS first (F-07). The skills stay as last built. A UUID user_id
    adds a new structured version for C03 (earlier versions are kept). Works before any document
    was uploaded too: the profile then has education and experience only.
    """
    experience = await _checked_roles(update.experience, roles)
    try:
        profile = await store.load(user_id) or SkillProfile(documents=[], skills=[])
        profile.education = [e.model_copy(update={"confirmed": True}) for e in update.education]
        profile.experience = [e.model_copy(update={"confirmed": True}) for e in experience]
        result = await store.save(user_id, profile)
    except STORE_ERRORS as error:
        logger.exception("Could not save the background of %s", user_id)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Saved profiles are unavailable right now") from error
    profile.saved_at, profile.profile_version = result.saved_at, result.profile_version
    return profile


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def clear_saved_profile(
    user_id: str, store: ProfileStore = Depends(default_profile_store),
) -> None:
    """Delete the user's saved profile and its structured versions, so they can start again
    (clearing twice is fine)."""
    try:
        await store.delete(user_id)
    except STORE_ERRORS as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Saved profiles are unavailable right now") from error
