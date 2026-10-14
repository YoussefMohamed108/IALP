"""User-authenticated shared academic records, separate from private local AI data."""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field, SecretStr
from ..dependencies import CurrentUser
from ..config import settings
from ..rate_limit import reject_if_limited
from ..shared_campus import CampusClient, CampusError, TABLES, connections

router = APIRouter(prefix="/api/campus", tags=["shared campus"])


class CampusLogin(BaseModel):
    email: EmailStr
    password: SecretStr = Field(max_length=128)
    full_name: str = Field(default="", max_length=160)


def desktop_only():
    if settings.public_mode:
        raise HTTPException(403, "Campus connections are available in the desktop app only.")


def connection(user):
    desktop_only()
    client = connections.get(user.id)
    if not client:
        raise HTTPException(401, "Connect your shared campus account first.")
    return client


def cloud_call(operation):
    try:
        return operation()
    except CampusError as error:
        raise HTTPException(error.status if error.status in {400,401,403,409,429} else 503, str(error)) from None
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, "Invalid campus record. Check field values, IDs and resource URLs.") from None


@router.get("/status")
def status(user: CurrentUser):
    desktop_only()
    client = connections.get(user.id)
    return {"connected":bool(client), "profile":cloud_call(lambda: client.read("profiles", filters={"id":"eq."+client.user_id})) if client else []}


@router.post("/connect")
def connect(payload: CampusLogin, user: CurrentUser):
    desktop_only()
    reject_if_limited(f"campus-login:{user.id}", limit=5, window_seconds=60)
    client = CampusClient()
    try:
        remote_user = cloud_call(lambda: client.login(str(payload.email), payload.password.get_secret_value()))
        own = cloud_call(lambda: client.read("profiles", filters={"id":"eq."+client.user_id}))
        if not own:
            name = payload.full_name.strip() or str(remote_user.get("user_metadata", {}).get("full_name", "Campus user"))[:160]
            cloud_call(lambda: client.write("profiles", {"id":client.user_id,"full_name":name,"role":"student","active":False,"can_advise":False}))
        previous = connections.pop(user.id, None)
        if previous: previous.close()
        connections[user.id] = client
        return {"connected":True,"notice":"Connected. Pending accounts have no course access until an administrator approves them."}
    except Exception:
        client.close()
        raise


@router.post("/register")
def register(payload: CampusLogin, user: CurrentUser):
    desktop_only()
    reject_if_limited(f"campus-registration:{user.id}", limit=3, window_seconds=3600)
    if len(payload.password.get_secret_value()) < 12 or len(payload.full_name.strip()) < 2:
        raise HTTPException(422, "Use a name and a campus password of at least 12 characters.")
    client = CampusClient()
    try:
        return cloud_call(lambda: client.register(str(payload.email), payload.password.get_secret_value(), payload.full_name.strip()))
    finally:
        client.close()


@router.post("/disconnect")
def disconnect(user: CurrentUser):
    client = connections.pop(user.id, None)
    if client: client.close()
    return {"connected":False}


@router.get("/records")
def records(user: CurrentUser, page: int = Query(default=0, ge=0, le=100)):
    client = connection(user)
    return cloud_call(lambda: {"records":{kind:client.read(kind, page=page) for kind in TABLES},
                              "page":page,"limit":100})


@router.post("/records/{kind}")
def create_record(kind: str, payload: dict, user: CurrentUser):
    client = connection(user)
    if kind in {"activities","resources"}: payload = {**payload,"created_by":client.user_id}
    return cloud_call(lambda: client.write(kind, payload))


@router.patch("/records/{kind}/{ident}")
def update_record(kind: str, ident: str, payload: dict, user: CurrentUser):
    client = connection(user)
    return cloud_call(lambda: client.write(kind, payload, ident=ident))
