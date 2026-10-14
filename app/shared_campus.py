"""Desktop-only Supabase Data API; no privileged credentials or file storage.

The cloud is authoritative for academic access. Local demo roles do not confer
cloud privileges. Auth tokens live in memory and are discarded on disconnect.
"""
import json
import threading
import time
from uuid import UUID
from urllib.parse import urlsplit
import httpx

PROJECT_URL = "https://ixkrbocebdkdnbijjaxf.supabase.co"
PUBLISHABLE_KEY = "sb_publishable_Vm8G2KhJchhXAiAYBBm-7g_C0f6vUKL"
TABLES = {name: "ialp_" + name for name in ("profiles", "courses", "enrolments", "advising", "activities", "resources")}
FIELDS = {
    "profiles": {"id", "full_name", "role", "active", "can_advise"},
    "courses": {"code", "title", "description", "lecturer_id"},
    "enrolments": {"course_id", "student_id"},
    "advising": {"lecturer_id", "student_id"},
    "activities": {"course_id", "kind", "title", "description", "due_at", "published", "created_by"},
    "resources": {"course_id", "title", "resource_url", "description", "created_by"},
}


class CampusError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


class CampusClient:
    def __init__(self, origin=PROJECT_URL, key=PUBLISHABLE_KEY, *, http=None):
        parts = urlsplit(origin)
        if (parts.scheme != "https" or not parts.hostname or not parts.hostname.endswith(".supabase.co")
                or parts.username or parts.password or parts.path not in {"", "/"} or parts.query or parts.fragment
                or not key.startswith("sb_publishable_")):
            raise ValueError("Use a Supabase HTTPS project URL and publishable key only. Privileged keys are never allowed in the desktop client.")
        self.origin, self.key = origin.rstrip("/"), key
        self.http = http or httpx.Client(timeout=20, trust_env=False, follow_redirects=False)
        self.access_token = self.refresh_token = ""
        self.expires_at = 0
        self.user_id = None
        self._lock = threading.RLock()

    def _request(self, method, path, *, authenticated=True, **kwargs):
        if authenticated:
            self._refresh()
        headers = {"apikey": self.key, "Prefer": "return=representation"}
        if authenticated:
            headers["Authorization"] = "Bearer " + self.access_token
        try:
            response = self.http.request(method, self.origin + path, headers=headers, **kwargs)
            if response.status_code >= 400:
                status = response.status_code
                raise CampusError(status, "Supabase rejected this request. Check your sign-in and approved course permissions." if status in {400,401,403,409} else "Supabase is unavailable or rate-limited. Retry later.")
            return response.json() if response.content else None
        except (httpx.HTTPError, ValueError):
            raise CampusError(503, "Cannot reach the shared campus database. Check your internet connection and whether the free project is paused.") from None

    def _session(self, data):
        self.access_token, self.refresh_token = data["access_token"], data["refresh_token"]
        self.user_id = str(UUID(data["user"]["id"]))
        self.expires_at = time.monotonic() + int(data.get("expires_in", 3600))

    def login(self, email, password):
        data = self._request("POST", "/auth/v1/token", authenticated=False,
                             params={"grant_type":"password"}, json={"email":email,"password":password})
        self._session(data)
        return data["user"]

    def register(self, email, password, name):
        data = self._request("POST", "/auth/v1/signup", authenticated=False,
                             json={"email":email,"password":password,"data":{"full_name":name}})
        # Deliberately do not accept a requested role from user metadata.
        return {"notice":"Check your email to confirm your campus account, then connect. An administrator must approve academic access."}

    def _refresh(self):
        with self._lock:
            if not self.access_token:
                raise CampusError(401, "Connect your Supabase campus account first.")
            if time.monotonic() >= self.expires_at - 30:
                data = self._request("POST", "/auth/v1/token", authenticated=False,
                    params={"grant_type":"refresh_token"}, json={"refresh_token":self.refresh_token})
                self._session(data)

    def read(self, kind, *, page=0, filters=None):
        if kind not in TABLES or not 0 <= page <= 100:
            raise ValueError("Invalid table or pagination")
        order = {"enrolments":"course_id.asc,student_id.asc", "advising":"lecturer_id.asc,student_id.asc"}.get(kind, "id.asc")
        return self._request("GET", "/rest/v1/" + TABLES[kind], params={"select":"*","limit":100,"offset":page*100,"order":order, **(filters or {})})

    def write(self, kind, data, *, ident=None):
        if kind not in TABLES or set(data) - FIELDS[kind] or not data:
            raise ValueError("Only compact academic fields can be saved. Attachments, prompts and provider keys are not accepted.")
        if len(json.dumps(data, ensure_ascii=False).encode("utf-8")) > 12000:
            raise ValueError("Academic record is too large. Use concise text and resource links.")
        if kind == "resources":
            url = urlsplit(data.get("resource_url", ""))
            if url.scheme != "https" or not url.hostname or url.username or url.password:
                raise ValueError("Use an HTTPS resource link without embedded credentials.")
        if ident is None:
            result = self._request("POST", "/rest/v1/" + TABLES[kind], json=data)
        else:
            if kind in {"enrolments","advising"}:
                raise ValueError("Memberships must be added or removed, not reassigned.")
            ident = str(UUID(ident)) if kind == "profiles" else str(int(ident))
            result = self._request("PATCH", "/rest/v1/" + TABLES[kind], params={"id":"eq." + ident}, json=data)
        if not result:
            raise CampusError(403, "The record was not changed. It may not exist or your campus role may not allow this action.")
        return result

    def close(self):
        self.access_token = self.refresh_token = ""
        self.user_id = None
        self.http.close()


connections = {}
