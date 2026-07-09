from pathlib import Path
from typing import Optional
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def rag_color(status: str) -> str:
    return {"green": "#2ecc71", "amber": "#f1c40f", "red": "#e74c3c"}.get(status.lower(), "#95a5a6")


def chart_rag_pie(rag_counts: dict[str, int], filepath: str | Path, title: str = "Portfolio RAG Distribution") -> str:
    labels = []
    sizes = []
    colors = []
    for status in ["Green", "Amber", "Red"]:
        count = rag_counts.get(status, 0)
        if count > 0:
            labels.append(f"{status} ({count})")
            sizes.append(count)
            colors.append(rag_color(status))

    fig, ax = plt.subplots(figsize=(5, 4))
    wedges, texts = ax.pie(
        sizes, labels=labels, colors=colors, startangle=90,
        textprops={"fontsize": 12, "weight": "bold"},
    )
    ax.set_title(title, fontsize=14, weight="bold", pad=20)
    plt.tight_layout()
    fp = Path(filepath)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(fp, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return str(fp)


def chart_trajectory(
    weeks: list[str],
    project_statuses: dict[str, list[str]],
    filepath: str | Path,
    title: str = "4-Week RAG Trajectory",
) -> str:
    n_weeks = len(weeks)
    fig, ax = plt.subplots(figsize=(max(6, n_weeks * 1.2), max(4, len(project_statuses) * 0.7)))

    for i, (proj, statuses) in enumerate(project_statuses.items()):
        for j, status in enumerate(statuses):
            ax.scatter(j, i, c=rag_color(status), s=400, edgecolors="white", linewidths=2, zorder=5)
            ax.text(j, i, status[0].upper(), ha="center", va="center", fontsize=10, weight="bold", color="white")

    ax.set_yticks(range(len(project_statuses)))
    ax.set_yticklabels(list(project_statuses.keys()), fontsize=10)
    ax.set_xticks(range(n_weeks))
    ax.set_xticklabels(weeks, fontsize=10, rotation=20)
    ax.set_title(title, fontsize=14, weight="bold", pad=15)
    ax.set_xlim(-0.5, n_weeks - 0.5)
    ax.set_ylim(-0.5, len(project_statuses) - 0.5)
    ax.grid(axis="x", alpha=0.3)

    fp = Path(filepath)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(fp, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return str(fp)


def chart_budget_vs_schedule(
    projects: list[dict],
    filepath: str | Path,
    title: str = "Budget vs Schedule Health",
) -> str:
    fig, ax = plt.subplots(figsize=(7, 5))
    colors = [rag_color(p.get("overall_status", "amber")) for p in projects]
    names = [p.get("project_name", f"P{i}")[:12] for i, p in enumerate(projects)]

    ax.scatter(
        range(len(projects)),
        [1] * len(projects),
        s=[(float(p.get("budget_spent_pct", 50))) * 20 for p in projects],
        c=[rag_color(p.get("budget_status", "amber")) for p in projects],
        alpha=0.7, edgecolors="black", linewidths=1, zorder=5,
    )
    for i, name in enumerate(names):
        ax.text(i, 1.08, name, ha="center", va="bottom", fontsize=8, rotation=30)

    ax.set_yticks([])
    ax.set_title(title, fontsize=14, weight="bold", pad=15)
    ax.set_xlim(-0.5, len(projects) - 0.5)
    ax.set_ylim(0.5, 1.5)
    ax.axis("off")

    fp = Path(filepath)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(fp, dpi=200, bbox_inches="tight")
    plt.close(fig)
    return str(fp)
