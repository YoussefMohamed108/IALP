import httpx
import pytest
from app import shared_campus


def test_campus_client_rejects_privileged_keys():
    assert hasattr(shared_campus, "CampusClient")
    with pytest.raises(ValueError):
        shared_campus.CampusClient("https://example.supabase.co", "sb_secret_dangerous")


def test_database_calls_use_user_jwt_and_are_bounded():
    assert hasattr(shared_campus, "CampusClient")
    calls = []
    def handle(request):
        calls.append(request)
        if request.url.path == "/auth/v1/token":
            return httpx.Response(200, json={"access_token":"user-jwt", "refresh_token":"refresh-test", "expires_in":3600, "user":{"id":"a7d55551-eaf8-4176-9469-753c9947fac4"}})
        return httpx.Response(200, json=[])
    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = shared_campus.CampusClient("https://example.supabase.co", "sb_publishable_test", http=http)
        client.login("test@example.com", "Testing-password-123")
        assert client.read("courses", page=2) == []
        assert calls[-1].headers["authorization"] == "Bearer user-jwt"
        assert calls[-1].url.params["limit"] == "100"
        assert calls[-1].url.params["offset"] == "200"
        with pytest.raises(ValueError): client.read("cloud_ai_settings")
        with pytest.raises(ValueError): client.read("courses", page=-1)


def test_shared_schema_has_no_attachment_or_prompt_columns():
    from pathlib import Path
    schema = Path("deployment/cloud/desktop_academic_schema.sql").read_text()
    assert schema.count("enable row level security") == 6
    assert "api_key_encrypted" not in schema
    assert "input_data" not in schema
    assert "create table public.ai_job_attachments" not in schema
    assert "not active and not can_advise" in schema


def test_campus_write_cannot_report_success_for_an_invisible_record():
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=[]))) as http:
        client = shared_campus.CampusClient("https://example.supabase.co", "sb_publishable_test", http=http)
        client.access_token = "test-jwt"
        client.expires_at = float("inf")
        with pytest.raises(shared_campus.CampusError, match="not changed"):
            client.write("courses", {"title": "No access"}, ident="123")


def test_campus_rejects_large_payloads_before_network_request():
    with httpx.Client(transport=httpx.MockTransport(lambda request: pytest.fail("Must reject before network"))) as http:
        client = shared_campus.CampusClient("https://example.supabase.co", "sb_publishable_test", http=http)
        with pytest.raises(ValueError, match="too large"):
            client.write("courses", {"description": "x" * 20000})
