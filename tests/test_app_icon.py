from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image

import desktop
from scripts.build_app_icon import SOURCE, SIZES, render_icon


def test_icon_has_windows_sizes_and_transparent_corners():
    with Image.open(SOURCE.with_suffix(".ico")) as icon:
        assert icon.ico.sizes() == {(size, size) for size in SIZES}
        for size in SIZES:
            frame = icon.ico.getimage((size, size))
            assert frame.mode == "RGBA"
            assert frame.getpixel((0, 0))[3] == 0
            assert frame.getpixel((size // 2, size // 2))[3] == 255


def test_vector_mark_renders_at_small_size():
    icon = render_icon(32)
    assert icon.size == (32, 32)
    assert icon.getpixel((0, 0))[3] == 0


def test_desktop_supplies_bundled_icon(monkeypatch):
    import sys

    monkeypatch.delenv("IALP_HEADLESS", raising=False)
    monkeypatch.setattr(desktop, "configure_local_models", lambda: None)
    monkeypatch.setattr(desktop, "BackgroundServices", MagicMock())
    monkeypatch.setattr(desktop, "serve", lambda: None)
    monkeypatch.setattr(desktop, "wait_until_ready", lambda: None)
    view = MagicMock()
    monkeypatch.setitem(sys.modules, "webview", view)
    desktop.main()
    icon = Path(view.start.call_args.kwargs["icon"])
    assert icon.is_file()
    assert icon == SOURCE.with_suffix(".ico")
