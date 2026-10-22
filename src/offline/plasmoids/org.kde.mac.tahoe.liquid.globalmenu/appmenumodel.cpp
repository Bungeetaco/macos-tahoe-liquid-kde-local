/*
    SPDX-FileCopyrightText: 2016 Kai Uwe Broulik <kde@privat.broulik.de>
    SPDX-FileCopyrightText: 2016 Chinmoy Ranjan Pradhan <chinmoyrp65@gmail.com>
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only OR LicenseRef-KDE-Accepted-GPL
*/

#include "appmenumodel.h"

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QRegularExpression>
#include <QDBusServiceWatcher>
#include <QGuiApplication>
#include <QMenu>

#include <KLocalizedString>
#include <QLineEdit>
#include <QListView>
#include <QWidgetAction>
#include <algorithm>

#include "dbusmenuimporter.h"
#include <abstracttasksmodel.h>

class KDBusMenuImporter : public DBusMenuImporter
{
public:
    KDBusMenuImporter(const QString& service, const QString& path)
        : DBusMenuImporter(service, path)
    { }

protected:
    QIcon iconForName(const QString& name) override { return QIcon::fromTheme(name); }
};

// Lifecycle

/// Wire up the TasksModel subscriptions + DBus service watcher. On
/// Wayland we additionally build a search QMenu with a QLineEdit so
/// the user can filter through deeply-nested menu actions.
AppMenuModel::AppMenuModel(QObject* parent)
    : QAbstractListModel(parent)
    , m_tasksModel(new TaskManager::TasksModel(this))
    , m_serviceWatcher(new QDBusServiceWatcher(this))
{
    m_tasksModel->setFilterByScreen(!m_allScreens);
    connect(m_tasksModel, &TaskManager::TasksModel::activeTaskChanged, this, &AppMenuModel::onActiveWindowChanged);
    connect(QDBusConnection::sessionBus().interface(), &QDBusConnectionInterface::serviceOwnerChanged, this, [this] {
        m_servicesByPidValid = false;
    });
    connect(m_tasksModel, &TaskManager::TasksModel::dataChanged,
        [this](const QModelIndex& topLeft, const QModelIndex& bottomRight, const QList<int>& roles = QList<int>()) {
            Q_UNUSED(topLeft)
            Q_UNUSED(bottomRight)
            if (roles.contains(TaskManager::AbstractTasksModel::ApplicationMenuObjectPath)
                || roles.contains(TaskManager::AbstractTasksModel::ApplicationMenuServiceName) || roles.isEmpty()) {
                onActiveWindowChanged();
            }
        });
    connect(m_tasksModel, &TaskManager::TasksModel::activityChanged, this, &AppMenuModel::onActiveWindowChanged);
    connect(m_tasksModel, &TaskManager::TasksModel::virtualDesktopChanged, this, &AppMenuModel::onActiveWindowChanged);
    connect(m_tasksModel, &TaskManager::TasksModel::countChanged, this, &AppMenuModel::onActiveWindowChanged);
    connect(m_tasksModel, &TaskManager::TasksModel::screenGeometryChanged, this, &AppMenuModel::screenGeometryChanged);
    // A focus change can arrive while the panel still accepts input. Replay
    // it when the panel releases focus, even if activeTask does not change again.
    connect(this, &AppMenuModel::containmentStatusChanged, this, &AppMenuModel::onActiveWindowChanged);

    connect(this, &AppMenuModel::modelNeedsUpdate, this, [this] {
        if (!m_updatePending) {
            m_updatePending = true;
            QMetaObject::invokeMethod(this, "update", Qt::QueuedConnection);
        }
    });

    onActiveWindowChanged();

    m_serviceWatcher->setConnection(QDBusConnection::sessionBus());
    connect(m_serviceWatcher, &QDBusServiceWatcher::serviceUnregistered, this, [this](const QString& serviceName) {
        if (serviceName == m_serviceName) {
            removeSearchActionsFromMenu();
            m_menu.clear();
            m_importer.reset();
            setMenuAvailable(false);
            Q_EMIT modelNeedsUpdate();
        }
    });
    connect(m_serviceWatcher, &QDBusServiceWatcher::serviceRegistered, this, [this](const QString& serviceName) {
        if (serviceName == m_serviceName) {
            updateApplicationMenu(m_serviceName, m_menuObjectPath);
        }
    });

    if (KWindowSystem::isPlatformWayland()) {
        m_searchAction = new QAction(this);
        m_searchAction->setText(i18n("Search"));
        m_searchAction->setObjectName(QStringLiteral("appmenu"));

        m_searchMenu.reset(new QMenu);
        auto searchAction = new QWidgetAction(this);
        auto searchBar = new QLineEdit;
        searchBar->setClearButtonEnabled(true);
        searchBar->setPlaceholderText(i18n("Search…"));
        searchBar->setMinimumWidth(200);
        searchBar->setContentsMargins(4, 4, 4, 4);
        connect(m_tasksModel, &TaskManager::TasksModel::activeTaskChanged, searchBar, [searchBar]() { searchBar->setText(QString()); });
        connect(searchBar, &QLineEdit::textChanged, this, [searchBar, this]() mutable { insertSearchActionsIntoMenu(searchBar->text()); });
        connect(searchBar, &QLineEdit::returnPressed, this, [this]() mutable {
            if (!m_currentSearchActions.empty()) {
                m_currentSearchActions.constFirst()->trigger();
            }
        });
        connect(this, &AppMenuModel::modelNeedsUpdate, searchBar, [this, searchBar]() mutable { insertSearchActionsIntoMenu(searchBar->text()); });
        searchAction->setDefaultWidget(searchBar);
        m_searchMenu->addAction(searchAction);
        m_searchMenu->addSeparator();
        m_searchAction->setMenu(m_searchMenu.get());
    }
}

AppMenuModel::~AppMenuModel() = default;

// Property accessors

QString AppMenuModel::activeAppName() const
{
    const QModelIndex idx = m_tasksModel->activeTask();
    if (!idx.isValid())
        return {};
    return m_tasksModel->data(idx, TaskManager::AbstractTasksModel::AppName).toString();
}

bool AppMenuModel::menuAvailable() const
{
    return m_menuAvailable;
}

void AppMenuModel::setMenuAvailable(bool set)
{
    if (m_menuAvailable != set) {
        m_menuAvailable = set;
        setVisible(true);
        Q_EMIT menuAvailableChanged();
        Q_EMIT modelNeedsUpdate();
    }
}

bool AppMenuModel::allScreens() const
{
    return m_allScreens;
}

void AppMenuModel::setallScreens(bool allScreens)
{
    if (m_allScreens == allScreens) {
        return;
    }
    m_allScreens = allScreens;
    m_tasksModel->setFilterByScreen(!m_allScreens);
    Q_EMIT allScreensChanged();
}

bool AppMenuModel::visible() const
{
    return m_visible;
}

void AppMenuModel::setVisible(bool visible)
{
    if (m_visible != visible) {
        m_visible = visible;
        Q_EMIT visibleChanged();
    }
}

QRect AppMenuModel::screenGeometry() const
{
    return m_tasksModel->screenGeometry();
}

void AppMenuModel::setScreenGeometry(QRect geometry)
{
    m_tasksModel->setScreenGeometry(geometry);
}

// QAbstractListModel overrides

int AppMenuModel::rowCount(const QModelIndex& parent) const
{
    Q_UNUSED(parent);
    if (!m_menuAvailable || !m_menu) {
        return 0;
    }
    return m_menu->actions().count() + (m_searchAction ? 1 : 0);
}

// Search-action helpers (Wayland-only path)

void AppMenuModel::removeSearchActionsFromMenu()
{
    for (auto action : std::as_const(m_currentSearchActions)) {
        m_searchAction->menu()->removeAction(action);
    }
    m_currentSearchActions = QList<QAction*>();
}

void AppMenuModel::insertSearchActionsIntoMenu(const QString& filter)
{
    removeSearchActionsFromMenu();
    if (filter.isEmpty()) {
        return;
    }
    const auto actions = flatActionList();
    for (const auto& action : actions) {
        if (action->text().contains(filter, Qt::CaseInsensitive)) {
            m_searchAction->menu()->addAction(action);
            m_currentSearchActions << action;
        }
    }
}

// Window / model refresh

void AppMenuModel::update()
{
    beginResetModel();
    endResetModel();
    m_updatePending = false;
}

void AppMenuModel::onActiveWindowChanged()
{
    const QModelIndex activeTaskIndex = m_tasksModel->activeTask();
    if (!activeTaskIndex.isValid() && m_containmentStatus == Plasma::Types::AcceptingInputStatus) {
        return;
    }

    QString objectPath = m_tasksModel->data(activeTaskIndex, TaskManager::AbstractTasksModel::ApplicationMenuObjectPath).toString();
    QString serviceName = m_tasksModel->data(activeTaskIndex, TaskManager::AbstractTasksModel::ApplicationMenuServiceName).toString();
    if (serviceName.isEmpty() || objectPath.isEmpty()) {
        const uint pid = m_tasksModel->data(activeTaskIndex, TaskManager::AbstractTasksModel::AppPid).toUInt();
        std::tie(serviceName, objectPath) = exportedMenuForPid(pid);
    }
    updateApplicationMenu(serviceName, objectPath);
    Q_EMIT activeAppNameChanged();
}

/// Electron exports its menubar as com.canonical.dbusmenu objects at
/// /com/canonical/menu/<n> (GlobalMenuBarX11) and registers them against an
/// X11 window id. As a native Wayland client that id names no window, so KWin
/// never attaches the menu to the surface and the task model reports none,
/// even though the menu is live on the bus. Find it through the process that
/// owns the window instead. With several windows the process exports one menu
/// per window and nothing maps them to surfaces, so the lowest-numbered menu
/// is used.
std::pair<QString, QString> AppMenuModel::exportedMenuForPid(uint pid)
{
    if (pid == 0) {
        return {};
    }

    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!m_servicesByPidValid) {
        m_servicesByPid.clear();
        const QStringList names = bus.interface()->registeredServiceNames().value();
        for (const QString& name : names) {
            if (!name.startsWith(QLatin1Char(':'))) {
                continue;
            }
            if (const uint owner = bus.interface()->servicePid(name).value()) {
                m_servicesByPid[owner].append(name);
            }
        }
        m_servicesByPidValid = true;
    }

    // Introspecting a path that does not exist still succeeds with an empty
    // node, so only numbered child nodes count as an exported menu.
    static const QRegularExpression menuNode(QStringLiteral("<node name=\"(\\d+)\""));
    for (const QString& service : m_servicesByPid.value(pid)) {
        const QDBusMessage call = QDBusMessage::createMethodCall(service,
                                                                 QStringLiteral("/com/canonical/menu"),
                                                                 QStringLiteral("org.freedesktop.DBus.Introspectable"),
                                                                 QStringLiteral("Introspect"));
        const QDBusMessage reply = bus.call(call, QDBus::Block, 250);
        if (reply.type() != QDBusMessage::ReplyMessage || reply.arguments().isEmpty()) {
            continue;
        }
        int lowest = -1;
        for (auto it = menuNode.globalMatch(reply.arguments().constFirst().toString()); it.hasNext();) {
            const int n = it.next().captured(1).toInt();
            if (lowest < 0 || n < lowest) {
                lowest = n;
            }
        }
        if (lowest >= 0) {
            return {service, QStringLiteral("/com/canonical/menu/%1").arg(lowest)};
        }
    }
    return {};
}

QHash<int, QByteArray> AppMenuModel::roleNames() const
{
    QHash<int, QByteArray> roleNames;
    roleNames[MenuRole] = QByteArrayLiteral("activeMenu");
    roleNames[ActionRole] = QByteArrayLiteral("activeActions");
    return roleNames;
}

QList<QAction*> AppMenuModel::flatActionList()
{
    QList<QAction*> ret;
    if (!m_menuAvailable || !m_menu) {
        return ret;
    }
    const auto actions = m_menu->findChildren<QAction*>();
    for (auto& action : actions) {
        if (action->menu() == nullptr) {
            ret << action;
        }
    }
    return ret;
}

TaskManager::TasksModel* AppMenuModel::tasksModel() const
{
    return m_tasksModel;
}

QVariant AppMenuModel::data(const QModelIndex& index, int role) const
{
    if (!m_menuAvailable || !m_menu) {
        return {};
    }

    if (!index.isValid()) {
        if (role == MenuRole) {
            return QString();
        } else if (role == ActionRole) {
            return QVariant::fromValue(m_menu->menuAction());
        }
    }

    const auto actions = m_menu->actions();
    const int row = index.row();
    if (row == actions.count() && m_searchAction) {
        if (role == MenuRole) {
            return m_searchAction->text();
        } else if (role == ActionRole) {
            return QVariant::fromValue(m_searchAction.data());
        }
    }
    if (row >= actions.count()) {
        return {};
    }

    if (role == MenuRole) {
        return actions.at(row)->text();
    } else if (role == ActionRole) {
        return QVariant::fromValue(actions.at(row));
    }

    return {};
}

// DBus importer attachment

/// Swap the watched dbus service / object. The old importer is
/// destroyed when ``m_importer`` is reassigned (unique_ptr); the new
/// one starts publishing via ``modelNeedsUpdate``.
void AppMenuModel::updateApplicationMenu(const QString& serviceName, const QString& menuObjectPath)
{
    if (m_serviceName == serviceName && m_menuObjectPath == menuObjectPath && m_importer) {
        QMetaObject::invokeMethod(m_importer.get(), "updateMenu", Qt::QueuedConnection);
        return;
    }

    // Do not expose the previous application's actions while the new menu is
    // loading. The importer deletes its QMenu asynchronously.
    removeSearchActionsFromMenu();
    m_menu.clear();
    setMenuAvailable(false);
    Q_EMIT modelNeedsUpdate();

    if (serviceName.isEmpty() || menuObjectPath.isEmpty()) {
        setMenuAvailable(false);
        setVisible(false);
        m_serviceName = QString();
        m_menuObjectPath = QString();
        m_serviceWatcher->setWatchedServices({});
        m_importer.reset();
    } else {
        m_serviceName = serviceName;
        m_menuObjectPath = menuObjectPath;
        m_serviceWatcher->setWatchedServices(QStringList({m_serviceName}));

        m_importer = std::make_unique<KDBusMenuImporter>(serviceName, menuObjectPath);
        QMetaObject::invokeMethod(m_importer.get(), "updateMenu", Qt::QueuedConnection);

        connect(m_importer.get(), &DBusMenuImporter::menuUpdated, this, [=, this](QMenu* menu) {
            m_menu = m_importer->menu();
            if (m_menu.isNull() || menu != m_menu) {
                return;
            }

            if (m_menu->isEmpty()) {
                setMenuAvailable(false);
                return;
            } else {
                setMenuAvailable(true);
            }

            const auto actions = m_menu->actions();
            for (QAction* a : actions) {
                connect(a, &QAction::changed, this, [this, a] {
                    if (m_menuAvailable && m_menu) {
                        const int actionIdx = m_menu->actions().indexOf(a);
                        if (actionIdx > -1) {
                            const QModelIndex modelIdx = index(actionIdx, 0);
                            Q_EMIT dataChanged(modelIdx, modelIdx);
                        }
                    }
                });
                connect(a, &QAction::destroyed, this, &AppMenuModel::modelNeedsUpdate);

                if (a->menu()) {
                    m_importer->updateMenu(a->menu());
                }
            }

            setMenuAvailable(true);
            Q_EMIT modelNeedsUpdate();
        });

        connect(m_importer.get(), &DBusMenuImporter::actionActivationRequested, this, [this](QAction* action) {
            if (!m_menuAvailable || !m_menu) {
                return;
            }
            const auto actions = m_menu->actions();
            auto it = std::find(actions.begin(), actions.end(), action);
            if (it != actions.end()) {
                Q_EMIT requestActivateIndex(it - actions.begin());
            }
        });

        setVisible(true);
        Q_EMIT modelNeedsUpdate();
    }
}

#include "moc_appmenumodel.cpp"
