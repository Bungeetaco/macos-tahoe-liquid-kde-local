"""Global menu fallback for apps whose menu never reaches their window.

Electron exports its menubar at /com/canonical/menu/<n> and registers it
against an X11 window id. Running as a native Wayland client that id names no
window, so KWin attaches nothing and the task model reports no menu, even
though the menu is live on the session bus. The applet then looks up the menu
exported by the window's own process.
"""

from __future__ import annotations

APPLET = "src/offline/plasmoids/org.kde.mac.tahoe.liquid.globalmenu"


def _function_body(source: str, signature: str) -> str:
    return source.split(signature, 1)[1].split("\n}\n", 1)[0]


def test_active_window_falls_back_to_the_process_exported_menu(repo):
    source = (repo / APPLET / "appmenumodel.cpp").read_text()
    body = _function_body(source, "void AppMenuModel::onActiveWindowChanged()")

    fallback = "if (serviceName.isEmpty() || objectPath.isEmpty()) {"
    assert fallback in body
    branch = body.split(fallback, 1)[1]
    assert "TaskManager::AbstractTasksModel::AppPid" in branch
    assert "exportedMenuForPid(pid)" in branch
    # The window's own appmenu still wins: the fallback runs before the update.
    assert body.index(fallback) < body.index("updateApplicationMenu(serviceName, objectPath, localFallback)")


def test_exported_menu_lookup_requires_a_numbered_menu_node(repo):
    source = (repo / APPLET / "appmenumodel.cpp").read_text()
    body = _function_body(
        source, "std::pair<QString, QString> AppMenuModel::exportedMenuForPid(uint pid)",
    )

    # Introspecting a missing path succeeds with an empty node on every
    # connection, so a successful call alone must not count as a menu.
    assert 'QStringLiteral("<node name=\\"(\\\\d+)\\"")' in body
    assert "if (lowest >= 0)" in body
    assert 'QStringLiteral("/com/canonical/menu/%1").arg(lowest)' in body
    assert "if (pid == 0)" in body


def test_pid_service_cache_is_invalidated_when_bus_names_change(repo):
    source = (repo / APPLET / "appmenumodel.cpp").read_text()
    assert "&QDBusConnectionInterface::serviceOwnerChanged" in source
    assert "m_servicesByPidValid = false;" in source
