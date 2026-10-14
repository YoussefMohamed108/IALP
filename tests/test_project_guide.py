import json
import pytest
from scripts import build_web_frontend


def test_guide_bundle_is_independent_of_backend_and_omits_demo_credentials(tmp_path):
    assert callable(getattr(build_web_frontend, "build_guide", None))
    build_web_frontend.build_guide(tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "hardwareForm" in html
    assert "Admin123!" not in html
    assert not (tmp_path / "static/app.js").exists()
    assert json.loads((tmp_path / "vercel.json").read_text()).get("rewrites", []) == []
    assert not list(tmp_path.rglob("*.db"))


def test_guide_refuses_dirty_deployment_directory_without_deleting_it(tmp_path):
    private = tmp_path / "unrelated-secret.txt"
    private.write_text("do-not-upload")
    with pytest.raises(ValueError, match="unexpected"):
        build_web_frontend.build_guide(tmp_path)
    assert private.read_text() == "do-not-upload"
