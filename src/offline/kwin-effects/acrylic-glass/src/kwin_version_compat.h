/*
    SPDX-FileCopyrightText: 2026 Lester Cordero Murillo <lestercorderomurillo@gmail.com>

    SPDX-License-Identifier: GPL-2.0-or-later
*/

#pragma once

/**
 * KWin version gating for the Acrylic Glass effect.
 *
 * KWin's private effect ABI is not stable across feature releases, so
 * the parts of this effect that touch it have to be compiled against the
 * exact KWin the user is building on. Plasma 6.7 made two source-breaking
 * changes:
 *
 *   1. KDE retired its proprietary blur protocol (`org_kde_kwin_blur`)
 *      in favour of the freedesktop standard `ext_background_effect_v1`.
 *      The old per-surface blur / contrast Wayland headers
 *      (`wayland/blur.h`, `wayland/contrast.h`) and their
 *      `*ManagerInterface` classes are gone. 6.7 announces blur via
 *      `waylandServer()->backgroundEffectManager()->addBlurCapability()`
 *      and exposes the region as `SurfaceInterface::blurRegion()`
 *      (a floating-point RegionF). The contrast/saturation protocol was
 *      dropped entirely. (Apps that still speak only the old protocol —
 *      some terminals/editors as of mid-2026 — lose blur until they
 *      adopt the standard one; that is an app-side gap, not ours.)
 *
 *   2. The trailing `std::chrono::milliseconds presentTime` parameter
 *      was dropped from `prePaintScreen` / `prePaintWindow`. Keeping it
 *      makes the `override` mismatch the base class — the "marked
 *      override, but does not override" error.
 *
 * GLASS_KWIN_67 is defined by CMake (see CMakeLists.txt) when
 * find_package(KWin) reports >= 6.7 — the same flag and threshold the
 * upstream kwin-effects-glass fork uses, kept identical on purpose so
 * the two trees stay easy to cross-reference. When the macro is absent
 * we are on 6.6 (the supported floor): the old org_kde_kwin_blur
 * protocol with the presentTime paint parameter.
 */

#ifdef GLASS_KWIN_67
#define ACRYLIC_GLASS_KWIN_6_7 1
#else
#define ACRYLIC_GLASS_KWIN_6_7 0
#endif

#if ACRYLIC_GLASS_KWIN_6_7
/// Paint methods take no trailing presentTime on 6.7+ — expands to nothing.
#define ACRYLIC_GLASS_PRESENT_TIME_PARAM
/// Forwarding call to effects-> drops the presentTime argument on 6.7+.
#define ACRYLIC_GLASS_PRESENT_TIME_ARG
#else
/// 6.6 and earlier: the methods carry an explicit presentTime parameter.
#define ACRYLIC_GLASS_PRESENT_TIME_PARAM , std::chrono::milliseconds presentTime
#define ACRYLIC_GLASS_PRESENT_TIME_ARG , presentTime
#endif

/*
 * KWin 6.8 dropped snapToPixelGrid()/snapToPixelGridF() from
 * core/pixelgrid.h, leaving only snapToPixels(), which snaps a logical value
 * and returns it in logical units. The blur pass snaps rects that are already
 * in device pixels, so it keeps the old rounding. GLASS_KWIN_68 is defined by
 * CMake for KWin >= 6.7.80; the bodies are verbatim from KWin 6.7.5.
 */
/*
 * KWin 6.8 (from 6.7.80) made Effect::drawWindow() and
 * EffectsHandler::drawWindow() return a [[nodiscard]] bool, the paint result
 * that has to travel back up the effect chain. The effect's override returns
 * it on 6.8 and stays void before.
 */
#ifdef GLASS_KWIN_68
#define ACRYLIC_GLASS_DRAW_RESULT bool
#define ACRYLIC_GLASS_RETURN_DRAW return
#else
#define ACRYLIC_GLASS_DRAW_RESULT void
#define ACRYLIC_GLASS_RETURN_DRAW
#endif

#ifdef GLASS_KWIN_68
#include <QPointF>
#include <QRect>
#include <QRectF>
#include <cmath>

namespace KWin
{

inline QPoint snapToPixelGrid(const QPointF &point)
{
    return QPoint(std::round(point.x()), std::round(point.y()));
}

inline QPointF snapToPixelGridF(const QPointF &point)
{
    return QPointF(std::round(point.x()), std::round(point.y()));
}

inline QRect snapToPixelGrid(const QRectF &rect)
{
    const QPoint topLeft = snapToPixelGrid(rect.topLeft());
    const QPoint bottomRight = snapToPixelGrid(rect.bottomRight());
    return QRect(topLeft.x(), topLeft.y(), bottomRight.x() - topLeft.x(), bottomRight.y() - topLeft.y());
}

inline QRectF snapToPixelGridF(const QRectF &rect)
{
    return QRectF(snapToPixelGridF(rect.topLeft()), snapToPixelGridF(rect.bottomRight()));
}

} // namespace KWin
#endif

