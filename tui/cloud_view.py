"""Linked, orthographic 3D views for the TacPrint nodes, rendered with Qt."""

import math

import numpy as np
from PyQt5 import QtCore, QtGui
from PyQt5 import QtWidgets as Qt

Point = QtCore.QPointF
Color = QtGui.QColor
Pen = QtGui.QPen
RAMP = ("#4177a5", "#28b8d5", "#54e0ac", "#ffdf70", "#ff8752", "#ff4965")
# Oblique default exposes normal loads. Top view is (0, 90, 1).
DEFAULT_VIEW = (-30, 37, 1.0)  # azimuth, elevation (degrees), zoom


def projection(azimuth, elevation):
    """Map sensor XYZ to screen right, screen down and depth towards the viewer."""
    a, e = np.radians([azimuth, elevation])
    right = (math.cos(a), -math.sin(a), 0)
    up = (math.sin(a) * math.sin(e), math.cos(a) * math.sin(e), math.cos(e))
    return np.array([right, np.negative(up), np.cross(right, up)]).T


class CloudView(Qt.QWidget):
    camera_changed = QtCore.pyqtSignal(tuple)

    def __init__(self, title, unit):
        super().__init__()
        self.title, self.unit = title, unit
        self.camera = DEFAULT_VIEW
        self.setMinimumSize(340, 260)
        self.setCursor(QtCore.Qt.OpenHandCursor)
        self.setMouseTracking(True)
        self.drag = self.hover = self.points = None
        self.gradient = QtGui.QLinearGradient(0, 0, 1, 0)
        self.gradient.setCoordinateMode(QtGui.QGradient.ObjectBoundingMode)
        for i, color in enumerate(RAMP):
            self.gradient.setColorAt(i / (len(RAMP) - 1), Color(color))
        rgb = np.array([Color(c).getRgb()[:3] for c in RAMP])
        lut = np.array(
            [np.interp(np.linspace(0, len(RAMP) - 1, 256), np.arange(len(RAMP)), c) for c in rgb.T],
            dtype=int,
        ).T
        self.pens = [Pen(Color(*row)) for row in lut]
        for pen in self.pens:
            pen.setCapStyle(QtCore.Qt.RoundCap)

    def set_unloaded(self, surface):
        self.points = surface.reshape(-1, 3)
        self.vectors = None
        self.show_vectors = False
        self.colors = np.zeros(len(self.points), dtype=int)
        self.update()

    def set_field(self, surface, vectors, *, displacement, show_vectors):
        self.points = surface.reshape(-1, 3)
        self.vectors = vectors.reshape(-1, 3)
        self.displacement = displacement
        self.show_vectors = show_vectors
        self.values = np.linalg.norm(self.vectors, axis=1)
        # Avoid amplifying tiny unloaded fluctuations into a full-scale hotspot.
        self.limit = max(float(self.values.max()), 0.05 if displacement else 0.01)
        self.colors = np.rint(255 * self.values / self.limit).astype(int)
        self.update()

    def set_camera(self, camera):
        self.camera = camera
        self.update()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.drag = event.pos()
            self.hover = None
            self.setCursor(QtCore.Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is None:
            self.hover = (event.x(), event.y())
            self.update()
            return
        delta = event.pos() - self.drag
        self.drag = event.pos()
        a, e, zoom = self.camera
        self.camera_changed.emit(
            (a + delta.x() * 0.5, max(-90, min(90, e + delta.y() * 0.5)), zoom)
        )

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(QtCore.Qt.OpenHandCursor)

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def wheelEvent(self, event):
        a, e, zoom = self.camera
        zoom *= 1.12 ** (event.angleDelta().y() / 120)
        self.camera_changed.emit((a, e, max(0.5, min(zoom, 4))))

    def mouseDoubleClickEvent(self, event):
        self.camera_changed.emit(DEFAULT_VIEW)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(p.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Pen(Color("#cddbe8"), 1))
        p.setBrush(Color("#ffffff"))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 10, 10)
        p.setPen(Color("#142d44"))
        p.drawText(18, 27, self.title)
        if self.points is None:
            return
        if self.vectors is not None:
            limit_text = f"{self.limit:.3f} {self.unit}"
            left = w - p.fontMetrics().horizontalAdvance(limit_text) - 16
            p.fillRect(left - 106, 16, 98, 8, self.gradient)
            p.setPen(Color("#465b71"))
            p.drawText(left - 123, 26, "0")
            p.drawText(left, 26, limit_text)

        a, e, zoom = self.camera
        view = projection(a, e)
        scale = min((w - 32) / 30, (h - 58) / 24) * zoom
        xy = view[:, :2] * scale
        center = (w / 2, h / 2 + 12)
        screen = self.points @ xy + center
        p.save()
        p.setClipRect(6, 41, w - 12, h - 48)
        p.setPen(Pen(Color("#dce6ed"), 1))
        for k in range(-12, 13, 4):
            for line in (((k, -12, -4.5), (k, 12, -4.5)), ((-12, k, -4.5), (12, k, -4.5))):
                start, end = line @ xy + center
                p.drawLine(Point(*start), Point(*end))

        diameter = max(2.5, min(scale * 0.39, 10))
        for pen in self.pens:
            pen.setWidthF(diameter)
        for i in np.argsort(self.points @ view[:, 2]):
            p.setPen(self.pens[self.colors[i]])
            p.drawPoint(Point(*screen[i]))
        if self.show_vectors:
            # Draw after the points so the force arrowheads stay visible.
            delta = self.vectors @ xy
            starts, ends = (
                (screen - delta, screen)
                if self.displacement
                else (screen, screen + delta * (3 / self.limit))
            )
            p.setPen(Pen(Color(21, 49, 70, 185), 1.0))
            for i in np.flatnonzero(np.linalg.norm(ends - starts, axis=1) >= 0.6):
                x, y = starts[i]
                u, v = ends[i]
                p.drawLine(Point(x, y), Point(u, v))
                length = math.hypot(u - x, v - y)
                if length > 3:
                    a, b = (u - x) / length, (v - y) / length
                    size = min(3.0, length * 0.42)
                    for side in (-0.45, 0.45):
                        p.drawLine(
                            Point(u, v), Point(u - size * (a + side * b), v - size * (b - side * a))
                        )
        p.restore()
        origin = Point(49, h - 49)
        for axis, direction, color in zip(
            "XYZ", view[:, :2], ("#ff8979", "#53d9af", "#70b8ff"), strict=True
        ):
            p.setPen(Pen(Color(color), 2))
            p.drawLine(origin, origin + Point(*direction) * 24)
            p.drawText(origin + Point(*direction) * 34 + Point(-4, 5), axis)
        if self.hover is not None and self.vectors is not None:
            distances = np.linalg.norm(screen - self.hover, axis=1)
            i = distances.argmin()
            if distances[i] < max(7, diameter):
                p.setPen(Pen(Color("white"), 1.5))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawEllipse(Point(*screen[i]), diameter, diameter)
                x, y, z = self.vectors[i]
                text = f"[{i // 32}, {i % 32}]   ({x:+.3f}, {y:+.3f}, {z:+.3f}) {self.unit}"
                width = p.fontMetrics().horizontalAdvance(text)
                p.fillRect(w - width - 24, h - 38, width + 16, 30, Color("#23415d"))
                p.drawText(w - width - 16, h - 18, text)
