"""Interview recordings in the Skillaro Google account's Drive (folder "Skillaro Interview Recordings").
The files stay private to that account: companies watch them through the interview service, never by a
Drive link. Scope drive.file: the app sees only files it created."""
import os
from typing import AsyncIterator, Optional

import httpx

from app.integrations.google_auth import GoogleError, access_token, enabled  # noqa: F401 (enabled re-exported)

FOLDER = "Skillaro Interview Recordings"
_FILES = "https://www.googleapis.com/drive/v3/files"
_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
_CHUNK = 16 * 1024 * 1024  # a multiple of 256 KiB
_folder_id: dict = {"id": None}


async def _folder(client: httpx.AsyncClient, token: str) -> str:
    if _folder_id["id"]:
        return _folder_id["id"]
    q = f"name='{FOLDER}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    res = await client.get(_FILES, params={"q": q, "fields": "files(id)", "spaces": "drive"},
                           headers={"Authorization": f"Bearer {token}"})
    found = res.json().get("files", []) if res.status_code == 200 else []
    if found:
        _folder_id["id"] = found[0]["id"]
    else:
        res = await client.post(_FILES, params={"fields": "id"}, headers={"Authorization": f"Bearer {token}"},
                                json={"name": FOLDER, "mimeType": "application/vnd.google-apps.folder"})
        if res.status_code not in (200, 201):
            raise GoogleError(f"Couldn't create the Drive folder ({res.status_code}): {res.text[:200]}")
        _folder_id["id"] = res.json()["id"]
    return _folder_id["id"]


async def upload(path: str, name: str, mime: str, description: str) -> str:
    """Uploads a local file in 16 MB pieces (resumable upload); returns the Drive file id."""
    size = os.path.getsize(path)
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=15)) as client:
        token = await access_token(client)
        start = await client.post(
            _UPLOAD, params={"uploadType": "resumable", "fields": "id"},
            headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": mime,
                     "X-Upload-Content-Length": str(size)},
            json={"name": name, "description": description, "mimeType": mime, "parents": [await _folder(client, token)]})
        session = start.headers.get("Location")
        if start.status_code != 200 or not session:
            raise GoogleError(f"Drive refused the upload ({start.status_code}): {start.text[:200]}")
        with open(path, "rb") as f:
            offset = 0
            while True:
                f.seek(offset)
                chunk = f.read(_CHUNK)
                end = offset + len(chunk)
                res = await client.put(session, content=chunk, headers={
                    "Authorization": f"Bearer {await access_token(client)}",
                    "Content-Range": f"bytes {offset}-{end - 1}/{size}"})
                if res.status_code in (200, 201):
                    return res.json()["id"]
                if res.status_code != 308:
                    raise GoogleError(f"Drive upload failed ({res.status_code}): {res.text[:200]}")
                rng = res.headers.get("Range")
                offset = int(rng.split("-")[1]) + 1 if rng else end


async def delete(file_id: Optional[str]) -> None:
    if not file_id:
        return
    async with httpx.AsyncClient(timeout=30) as client:
        token = await access_token(client)
        await client.delete(f"{_FILES}/{file_id}", headers={"Authorization": f"Bearer {token}"})


async def open_stream(file_id: str, range_header: Optional[str]):
    """Opens the file's bytes (honouring a Range header). Returns (status, headers, async byte iterator, close)."""
    client = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=15))
    token = await access_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    if range_header:
        headers["Range"] = range_header
    req = client.build_request("GET", f"{_FILES}/{file_id}", params={"alt": "media"}, headers=headers)
    res = await client.send(req, stream=True)
    if res.status_code not in (200, 206):
        await res.aclose()
        await client.aclose()
        raise GoogleError(f"Drive couldn't send the recording ({res.status_code})")

    async def body() -> AsyncIterator[bytes]:
        try:
            async for chunk in res.aiter_bytes(256 * 1024):
                yield chunk
        finally:
            await res.aclose()
            await client.aclose()

    keep = {k: v for k, v in res.headers.items() if k.lower() in ("content-length", "content-range", "content-type")}
    return res.status_code, keep, body()
