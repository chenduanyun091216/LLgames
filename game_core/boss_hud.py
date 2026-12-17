"""Geometry for the fixed Boss status and the battlefield beneath it."""

import pygame


TOP_MARGIN = 3
ROW_HEIGHT = 22
HEIGHT = TOP_MARGIN + ROW_HEIGHT + 2
WIDTH = 332


def battlefield(viewport, header_height):
    top = min(max(0, viewport.height - 1), header_height)
    return pygame.Rect(viewport.x, viewport.y + top, viewport.w, viewport.h - top)


def project_labels(labels, scale, offset):
    dx, dy = offset
    return [(text, font_size * scale, face, color,
             x * scale + dx, y * scale + dy, w * scale, h * scale, align)
            for text, font_size, face, color, x, y, w, h, align in labels]
