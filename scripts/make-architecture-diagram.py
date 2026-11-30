#!/usr/bin/env python3
"""Regenerate docs/images/architecture.png.

Needs matplotlib and Pillow (the MCP server's venv has both):
    docker/apps/tinyolly-mcp/.venv/bin/python scripts/make-architecture-diagram.py
Edit the BOXES / ARROWS tables below when the architecture changes. The image is 16:9 (2666 x 1500), sized to fill a slide.
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.image as mpimg  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images" / "architecture.png"
OTEL_LOGO = mpimg.imread(ROOT / "scripts" / "assets" / "otel-logo.png")
TINY_LOGO = mpimg.imread(ROOT / "docs" / "images" / "logo.png")

NAVY, BLUE, AMBER, GREEN, TEXT, MUTED = "#0000a0", "#0066cc", "#b45309", "#10a37f", "#2b2b2b", "#6b7280"
AGW = "#7734be"  # agentgateway's purple, from the banner in its GitHub README
STYLE = {  # kind -> (face, edge)
    "app": ("#ffffff", BLUE),
    "otel": ("#f5f0e8", "#f5a800"),
    "tiny": ("#e8f3fc", NAVY),
    "store": ("#eefaf1", "#2e8b57"),
    "agent": ("#f1f5f9", "#475569"),
    "mcp": ("#e6f7f1", GREEN),
    "agw": ("#f3ecfb", AGW),
}

# Canvas is 160 x 90 (16:9, drops onto a slide full-bleed); one unit is 6 pt of the 13.33 x 7.5 in figure.
# key: (x0, y0, x1, y1, kind, title, [detail lines], logo, optional)
BOXES = {
    "apps": (3, 43, 23, 56, "app", "Your apps", ["OpenTelemetry", "SDKs / agents"], None, False),
    "k8s": (3, 28, 23, 39, "otel", "K8s state", ["restarts, readiness", "(with AI SRE)"], None, True),
    "collector": (31, 41, 58, 58, "otel", "OTel Collector", [":4317 gRPC · :4318 HTTP", "OpAMP supervisor"], "otel", False),
    "receiver": (66, 41, 90, 58, "tiny", "OTLP Receiver", [":4343 gRPC", "traces · logs · metrics"], "tiny", False),
    "sqlite": (98, 41, 121, 58, "store", "SQLite", ["embedded", "30 min TTL", "768 MB cap on kind"], None, False),
    "ui": (128, 31, 152.5, 74, "tiny", "Web UI + API", [":5005", "logs · metrics · traces", "dashboards · PromQL", "service map", "collector config"], "tiny", False),
    "opamp": (32, 28, 56, 37, "otel", "OpAMP Server", [":4320 WS · :4321 REST"], None, False),
    "clients": (32, 6, 56, 24, "agent", "AI assistants", ["Claude Code · Zed", "any MCP client"], None, False),
    "mcp": (66, 6, 90, 24, "mcp", "MCP Server", [":8765 · read-only", "tools · charts", "docs · skills"], "tiny", False),
    "sre": (105, 6, 137, 24, "mcp", "AI SRE Agent", ["detects · investigates", "proposes fixes", "console :7173"], "tiny", True),
    "llm": (142, 6, 158, 24, "agent", "LLM", ["Ollama (LAN);", "SRE can use", "Claude/OpenAI"], None, True),
}
BOXES.update({  # the optional agentgateway add-on
    "bots": (32, 64, 56, 76, "agw", "AI agents", ["shopping bots"], None, True),
    "gateway": (66, 64, 90, 76, "agw", "agentgateway", ["LLM · MCP · HTTP", "gateway"], None, True),
    "tool": (100, 64, 123, 76, "agw", "MCP tool server", ["website-fetcher", "no telemetry"], None, True),
    "shop": (3, 64, 23, 76, "app", "Demo shop", ["OpenTelemetry", "Demo"], None, True),
})
# (points of the polyline, color, label, label position, both_ends)
ALL = "traces\nmetrics\nlogs"
ARROWS = [
    ([(23, 49.5), (31, 49.5)], BLUE, ALL, (27, 52.8), False),
    ([(23, 33.5), (28, 33.5), (28, 45), (31, 45)], BLUE, "metrics", (28, 31.5), False),
    ([(58, 49.5), (66, 49.5)], BLUE, ALL, (62, 52.8), False),
    ([(90, 49.5), (98, 49.5)], BLUE, ALL, (94, 52.8), False),
    ([(121, 49.5), (128, 49.5)], BLUE, ALL, (124.5, 52.8), False),
    ([(13, 64), (13, 61), (35, 61), (35, 58)], BLUE, "traces · metrics · logs", (21, 59.4), False),
    ([(44, 64), (44, 58)], BLUE, "traces · logs", (45.2, 61), False),
    ([(78, 64), (78, 58)], BLUE, "traces · metrics", (79.5, 61), False),
    ([(56, 70), (66, 70)], AGW, "", None, False),
    ([(90, 70), (100, 70)], AGW, "", None, False),
    ([(72, 76), (72, 78.2), (13, 78.2), (13, 76)], AGW, "", None, False),
    ([(84, 76), (84, 78.2), (155.5, 78.2), (155.5, 24)], AGW, "LLM calls", (141, 76.4), False),
    ([(44, 37), (44, 41)], AMBER, "OpAMP", (45.5, 39), True),
    ([(128, 34), (56, 34)], AMBER, "REST: collector config", (103, 35.7), False),
    ([(56, 15), (66, 15)], GREEN, "MCP", (61, 16.7), True),
    ([(78, 24), (78, 28), (130, 28), (130, 31)], GREEN, "REST API", (92, 29.6), False),
    ([(105, 15), (90, 15)], GREEN, "MCP", (97.5, 16.7), False),
    ([(135, 24), (135, 31)], GREEN, "read + markers", (136.5, 27.5), True),
    ([(137, 15), (142, 15)], GREEN, "", None, False),
]


def draw_box(ax, key):
    x0, y0, x1, y1, kind, title, lines, logo, optional = BOXES[key]
    face, edge = STYLE[kind]
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle="round,pad=0,rounding_size=1.4", fc=face, ec=edge, lw=2.4,
                                ls=(0, (4, 2)) if optional else "-", zorder=2))
    cx = (x0 + x1) / 2
    mark = 3.6 if logo == "tiny" else (24 * 0.62 * OTEL_LOGO.shape[0] / OTEL_LOGO.shape[1] if logo else 0)
    height = (mark + 1.0 if logo else 0) + 2.8 + 2.5 * len(lines)
    y = (y0 + y1 + height) / 2          # centre logo, title and lines together
    if logo:
        w = 3.6 if logo == "tiny" else 24 * 0.62
        ax.imshow(TINY_LOGO if logo == "tiny" else OTEL_LOGO, extent=(cx - w / 2, cx + w / 2, y - mark, y), zorder=3, aspect="auto")
        y -= mark + 1.0
    ax.text(cx, y - 1.2, title, ha="center", va="center", fontsize=14, fontweight="bold", color=TEXT, zorder=4)
    for i, line in enumerate(lines):
        ax.text(cx, y - 4.1 - i * 2.5, line, ha="center", va="center", fontsize=11, color=MUTED, zorder=4)


def main():
    fig = plt.figure(figsize=(160 / 12, 90 / 12))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, 160)
    ax.set_ylim(0, 90)
    ax.axis("off")

    ax.imshow(TINY_LOGO, extent=(3, 9, 81, 87), zorder=3, aspect="auto")
    ax.text(11, 85.6, "TinyOlly Architecture", ha="left", va="center", fontsize=26, fontweight="bold", color=NAVY)
    ax.text(11.2, 81.4, "Desktop OpenTelemetry observability, with an MCP server, an optional AI SRE agent and agentgateway add-on", ha="left",
            va="center", fontsize=12.5, color=MUTED)

    for key in BOXES:
        draw_box(ax, key)

    for points, color, label, at, both in ARROWS:
        # plain segments, then the head(s) on the end segment(s), so bent routes stay square
        ax.plot(*zip(*points), color=color, lw=2.6, solid_capstyle="butt", zorder=4)
        ends = [(points[-2], points[-1])] + ([(points[1], points[0])] if both else [])
        for (sx, sy), (ex, ey) in ends:
            length = abs(ex - sx) + abs(ey - sy)
            tail = (ex - (ex - sx) / length * 2, ey - (ey - sy) / length * 2)
            ax.add_patch(FancyArrowPatch(tail, (ex, ey), arrowstyle="-|>", mutation_scale=18, lw=2.6, color=color,
                                         shrinkA=0, shrinkB=0, zorder=5))
        if label:
            ax.text(*at, label, ha="left" if label.startswith(("traces · logs", "read +", "OpAMP")) or at == (79.5, 61) else "center", va="center", fontsize=9.5 if "\n" in label else 11,
                    color=color, fontweight="bold", linespacing=1.15, zorder=6)

    for i, (color, text) in enumerate([(BLUE, "Telemetry (OTLP)"), (AMBER, "Collector config"), (GREEN, "Query / AI"), (AGW, "agentgateway add-on")]):
        y = 22 - i * 3.8
        ax.add_patch(FancyArrowPatch((3, y), (8, y), arrowstyle="-|>", mutation_scale=15, lw=2.6, color=color, shrinkA=0, shrinkB=0))
        ax.text(9.5, y, text, ha="left", va="center", fontsize=11.5, color=TEXT)
    ax.add_patch(FancyBboxPatch((3, 5.3), 5, 3, boxstyle="round,pad=0,rounding_size=0.6", fc="white", ec="#475569", lw=1.8, ls=(0, (3, 2))))
    ax.text(9.5, 6.8, "Optional", ha="left", va="center", fontsize=11.5, color=TEXT)

    ax.set_aspect("auto")
    fig.savefig(OUT, dpi=200, facecolor="white")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
