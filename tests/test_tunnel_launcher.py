"""No real tunnels or deployments are started by these unit tests."""
import json

import pytest

from scripts import tunnel_launcher as launcher


def test_only_the_latest_valid_quick_tunnel_origin_is_read():
    text = "Old https://old-host.trycloudflare.com |\nNew https://new-host.trycloudflare.com |"
    assert launcher.tunnel_origin(text) == "https://new-host.trycloudflare.com"
    for invalid in ("https://host.trycloudflare.com.evil.test", "http://host.trycloudflare.com", "https://host.trycloudflare.com:443", "https://host.trycloudflare.com/path", "https://evil.test"):
        assert launcher.tunnel_origin(invalid) is None


def test_backend_identity_matches_only_the_actual_project_script(tmp_path):
    script = tmp_path / "scripts" / "web_backend.py"
    script.parent.mkdir()
    script.touch()
    info = {"Name": "python.exe", "CommandLine": f'"python.exe" "{script}"', "ProcessId": 42}
    assert launcher.is_backend_process(info, tmp_path)
    assert not launcher.is_backend_process({**info, "CommandLine": 'python.exe other-project/web_backend.py'}, tmp_path)
    assert not launcher.is_backend_process({**info, "Name": "notepad.exe"}, tmp_path)


def test_tunnel_identity_rejects_unrelated_or_non_loopback_process():
    info = {"Name": "cloudflared.exe", "CommandLine": 'cloudflared.exe tunnel --protocol http2 --url http://127.0.0.1:8876 --no-autoupdate'}
    assert launcher.is_tunnel_process(info)
    assert not launcher.is_tunnel_process({**info, "CommandLine": info["CommandLine"].replace('8876', '8765')})
    assert not launcher.is_tunnel_process({**info, "Name": "python.exe"})
    assert not launcher.is_tunnel_process({**info, "CommandLine": info["CommandLine"].replace('127.0.0.1', '0.0.0.0')})


def test_reconnect_only_when_origin_changed_or_public_api_unhealthy(tmp_path):
    config = tmp_path / "vercel.json"
    origin = "https://new-host.trycloudflare.com"
    config.write_text(json.dumps({"rewrites": [{"source": "/api/:path*", "destination": origin + '/api/:path*'}]}))
    assert not launcher.needs_deployment(config, origin, website_healthy=True)
    assert launcher.needs_deployment(config, origin, website_healthy=False)
    assert launcher.needs_deployment(config, "https://changed-host.trycloudflare.com", website_healthy=True)
    config.write_text("broken json")
    assert launcher.needs_deployment(config, origin, website_healthy=True)


def test_project_guide_mode_cannot_be_overwritten_by_legacy_tunnel(tmp_path, monkeypatch):
    (tmp_path / "deployment").mkdir()
    (tmp_path / "deployment/site-mode.json").write_text(json.dumps({"mode":"guide"}))
    monkeypatch.setattr(launcher, "ensure_backend", lambda *args: pytest.fail("Guide must not start a website backend"))
    with pytest.raises(launcher.LaunchError, match="project guide"):
        launcher.run_startup(tmp_path)
    with pytest.raises(launcher.LaunchError, match="project guide"):
        launcher.deployment_commands(tmp_path, "https://unused.trycloudflare.com")


def test_project_discovery_supports_spaces_and_never_uses_working_directory(tmp_path):
    root = tmp_path / "My Project"
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "web_backend.py").touch()
    (root / "deployment").mkdir()
    (root / "deployment" / "start-https-tunnel.ps1").touch()
    assert launcher.find_project_root(root / "dist-tools" / "IALP-Start-Website.exe") == root
    assert launcher.find_project_root(root / "IALP-Start-Website.exe") == root
    with pytest.raises(launcher.LaunchError):
        launcher.find_project_root(tmp_path / "unrelated" / "run.exe")


def test_demo_setting_is_preserved_in_deployment_command(tmp_path):
    root = tmp_path / "Project"
    (root / "deployment" / "private").mkdir(parents=True)
    link = root / 'deployment/web-site/.vercel/project.json'
    link.parent.mkdir(parents=True)
    link.write_text(json.dumps({'orgId': 'team_LinkedOwner', 'projectId': 'prj_LinkedProject'}))
    settings = root / "deployment" / "private" / "web-settings.json"
    settings.write_text(json.dumps({"demo_access": False}))
    commands = launcher.deployment_commands(root, "https://new-host.trycloudflare.com")
    assert '--demo-access' not in commands[0]
    assert str(root / 'deployment' / 'web-site') in commands[1]
    assert '--prod' in commands[1]
    settings.write_text(json.dumps({"demo_access": True}))
    assert '--demo-access' in launcher.deployment_commands(root, "https://new-host.trycloudflare.com")[0]


def test_deployment_uses_the_linked_team_id_instead_of_a_hardcoded_slug(tmp_path):
    link = tmp_path / 'deployment/web-site/.vercel/project.json'
    link.parent.mkdir(parents=True)
    link.write_text(json.dumps({'orgId': 'team_CorrectOwner', 'projectId': 'prj_ExistingIALP'}))
    deploy = launcher.deployment_commands(tmp_path, 'https://host.trycloudflare.com')[1]
    assert deploy[deploy.index('--scope') + 1] == 'team_CorrectOwner'
    assert deploy[deploy.index('--cwd') + 1] == str(tmp_path / 'deployment/web-site')


@pytest.mark.parametrize('link_data', [None, {}, {'orgId': None, 'projectId': 'prj_ExistingIALP'},
                                    {'orgId': '--token', 'projectId': 'prj_ExistingIALP'},
                                    {'orgId': 'team_Owner', 'projectId': ''}])
def test_invalid_project_link_cannot_deploy_to_an_unintended_account(tmp_path, link_data):
    link = tmp_path / 'deployment/web-site/.vercel/project.json'
    if link_data is not None:
        link.parent.mkdir(parents=True)
        link.write_text(json.dumps(link_data))
    with pytest.raises(launcher.LaunchError, match='Vercel project link'):
        launcher.deployment_commands(tmp_path, 'https://host.trycloudflare.com')


def test_wait_is_bounded_and_errors_honestly(monkeypatch):
    tick = iter([0, 1, 2, 3, 4])
    monkeypatch.setattr(launcher.time, 'monotonic', lambda: next(tick))
    monkeypatch.setattr(launcher.time, 'sleep', lambda _: None)
    with pytest.raises(launcher.LaunchError, match='not ready'):
        launcher.wait_for(lambda: False, timeout=2, detail='not ready')


def test_malformed_rewrites_need_reconnection(tmp_path):
    config = tmp_path / 'vercel.json'
    config.write_text(json.dumps({'rewrites': None}))
    assert launcher.needs_deployment(config, 'https://host.trycloudflare.com', website_healthy=True)


def test_unrelated_port_owner_is_never_replaced(tmp_path, monkeypatch):
    actions = []
    monkeypatch.setattr(launcher, 'port_open', lambda: True)
    monkeypatch.setattr(launcher, 'backend_listener', lambda: [55])
    monkeypatch.setattr(launcher, 'process_info', lambda pid: {'Name': 'other.exe', 'CommandLine': 'other.exe'})
    monkeypatch.setattr(launcher, 'start_helper', lambda *args: actions.append(args))
    with pytest.raises(launcher.LaunchError, match='another application'):
        launcher.ensure_backend(tmp_path, lambda message: None)
    assert actions == []


def test_running_backend_is_reused_without_starting_another(tmp_path, monkeypatch):
    actions = []
    monkeypatch.setattr(launcher, 'port_open', lambda: True)
    monkeypatch.setattr(launcher, 'backend_listener', lambda: [55])
    monkeypatch.setattr(launcher, 'process_info', lambda pid: {
        'Name': 'python.exe', 'CommandLine': f'python.exe "{tmp_path / "scripts/web_backend.py"}"',
    })
    monkeypatch.setattr(launcher, 'health_ok', lambda origin: True)
    monkeypatch.setattr(launcher, 'start_helper', lambda *args: actions.append(args))
    launcher.ensure_backend(tmp_path, lambda message: None)
    assert actions == []


def test_dead_tunnel_log_is_not_treated_as_an_active_connection(tmp_path, monkeypatch):
    private = tmp_path / 'deployment/private'
    private.mkdir(parents=True)
    (private / 'tunnel.pid.json').write_text('55')
    (private / 'tunnel.err.log').write_text('https://stale-host.trycloudflare.com')
    monkeypatch.setattr(launcher, 'process_info', lambda pid: None)
    monkeypatch.setattr(launcher.shutil, 'which', lambda name: 'cloudflared.exe')
    actions = []

    def fail_start(*args):
        actions.append(args)
        raise launcher.LaunchError('start failed')

    monkeypatch.setattr(launcher, 'start_helper', fail_start)
    with pytest.raises(launcher.LaunchError, match='start failed'):
        launcher.ensure_tunnel(tmp_path, lambda message: None)
    assert len(actions) == 1


def test_recycled_tunnel_pid_does_not_block_restart_or_touch_its_new_owner(tmp_path, monkeypatch):
    private = tmp_path / 'deployment/private'
    private.mkdir(parents=True)
    (private / 'tunnel.pid.json').write_text('55')
    monkeypatch.setattr(launcher, 'process_info', lambda pid: {'Name': 'notepad.exe', 'CommandLine': 'notepad.exe'})
    monkeypatch.setattr(launcher.shutil, 'which', lambda name: 'cloudflared.exe')
    actions = []

    def fail_start(*args):
        actions.append(args)
        raise launcher.LaunchError('new temporary tunnel requested')

    monkeypatch.setattr(launcher, 'start_helper', fail_start)
    with pytest.raises(launcher.LaunchError, match='new temporary tunnel requested'):
        launcher.ensure_tunnel(tmp_path, lambda message: None)
    assert len(actions) == 1
