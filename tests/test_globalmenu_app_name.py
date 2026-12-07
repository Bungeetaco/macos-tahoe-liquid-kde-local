"""The global menu shows the focused app's name even without app menus.

Apps that export no menu, or an empty one, still get their bold name in the
top bar, matching macOS. The name opens the window menu, which is built from
the active task and needs nothing from the app.

The name's delegate is rebuilt on every focus change, like the menu entries:
a delegate that lived across the evening light-to-dark switch kept the Light
panel theme's dark text colour on the now dark panel, while the entries,
rebuilt on the next focus change, turned white.
"""

from __future__ import annotations

MAIN_QML = "src/offline/plasmoids/org.kde.mac.tahoe.liquid.globalmenu/qml/main.qml"
APPLET_CPP = "src/offline/plasmoids/org.kde.mac.tahoe.liquid.globalmenu/appmenuapplet.cpp"


def _app_name_repeater(repo):
    qml = (repo / MAIN_QML).read_text()
    return qml.split("id: appNameRepeater", 1)[1].split("\n        }\n", 1)[0]


def test_app_name_does_not_depend_on_an_exported_menu(repo):
    block = _app_name_repeater(repo)

    models = [line.strip() for line in block.splitlines() if line.strip().startswith("model:")]
    assert models == ['model: appMenuModel.activeAppName !== "" ? [appMenuModel.activeAppName] : []']
    assert not any(line.strip().startswith("visible:") for line in block.splitlines())
    assert "onActivated: Plasmoid.triggerWindowMenu(this)" in block


def test_app_name_is_rebuilt_on_every_focus_change(repo):
    qml = (repo / MAIN_QML).read_text()
    block = _app_name_repeater(repo)
    # a fresh delegate per name, not one long-lived button bound to the name
    assert "id: appNameButton" not in qml
    assert "TopBarDelegate {" in block and "text: modelData" in block
    # keyboard activation (index -2) reaches the current delegate
    assert "appNameRepeater.itemAt(0)" in qml


def test_window_menu_is_built_from_the_active_task(repo):
    source = (repo / APPLET_CPP).read_text()
    body = source.split("void AppMenuApplet::triggerWindowMenu(QQuickItem* ctx)", 1)[1].split("\n}\n", 1)[0]
    assert "tasks->activeTask()" in body
