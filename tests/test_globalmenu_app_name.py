"""The global menu shows the focused app's name even without app menus.

Apps that export no menu, or an empty one, still get their bold name in the
top bar, matching macOS. The name opens the window menu, which is built from
the active task and needs nothing from the app.
"""

from __future__ import annotations

MAIN_QML = "src/offline/plasmoids/org.kde.mac.tahoe.liquid.globalmenu/qml/main.qml"
APPLET_CPP = "src/offline/plasmoids/org.kde.mac.tahoe.liquid.globalmenu/appmenuapplet.cpp"


def test_app_name_does_not_depend_on_an_exported_menu(repo):
    qml = (repo / MAIN_QML).read_text()
    button = qml.split("id: appNameButton", 1)[1].split("\n        }\n", 1)[0]

    visible = [line.strip() for line in button.splitlines() if line.strip().startswith("visible:")]
    assert visible == ['visible: appMenuModel.activeAppName !== ""']
    assert "onActivated: Plasmoid.triggerWindowMenu(this)" in button


def test_window_menu_is_built_from_the_active_task(repo):
    source = (repo / APPLET_CPP).read_text()
    body = source.split("void AppMenuApplet::triggerWindowMenu(QQuickItem* ctx)", 1)[1].split("\n}\n", 1)[0]
    assert "tasks->activeTask()" in body
