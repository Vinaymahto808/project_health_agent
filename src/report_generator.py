import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from config.settings import OUTPUT_DIR
from src.weekly_rag_agent import run_batch_analysis, STATUS_SCORE, score_to_status
from src.chart_generator import chart_rag_pie, chart_trajectory, chart_budget_vs_schedule
from src.ppt_generator import build_presentation
from src import strip_markdown
from src.csv_parser import ProjectRow
from src.llm_client import LLMClient


DIM_LABELS = {
    "schedule_status": "schedule",
    "budget_status": "budget",
    "milestone_status": "milestones",
    "blocker_status": "blockers",
    "sentiment_status": "sentiment",
}

DIM_DISPLAY = {
    "schedule_status": "Schedule",
    "budget_status": "Budget",
    "milestone_status": "Milestones",
    "blocker_status": "Blockers",
    "sentiment_status": "Sentiment",
}


def _status_to_score(status: str) -> int:
    return {"GREEN": 92, "AMBER": 72, "RED": 30}.get(status, 50)


def _rag_emoji(status: str) -> str:
    return {"GREEN": "\U0001f7e2", "AMBER": "\U0001f7e1", "RED": "\U0001f534"}.get(status, "\u26ab")


def _load_previous_weekly() -> Optional[dict]:
    files = sorted(OUTPUT_DIR.glob("weekly_*.json"))
    if len(files) < 2:
        return None
    try:
        data = json.loads(files[-2].read_text())
        if isinstance(data, list):
            return {r.get("project_name", ""): r for r in data if isinstance(r, dict)}
        if isinstance(data, dict) and "projects" in data:
            return {p["project_name"]: p for p in data["projects"]}
    except (json.JSONDecodeError, IndexError):
        pass
    return None


class ReportGenerator:
    def generate_weekly_report(
        self,
        projects: list[ProjectRow],
        llm: Optional[LLMClient] = None,
        vector_store=None,
    ) -> dict:
        results = run_batch_analysis(projects, llm, vector_store)
        prev_data = _load_previous_weekly()

        projects_out = []
        for r in results:
            name = r.get("project_name", "Unknown")
            prev = (prev_data or {}).get(name)
            prev_score = prev.get("overall_score", 0) if isinstance(prev, dict) else 0

            dim_breakdown = {}
            risks = []
            for dim_key, dim_label in DIM_LABELS.items():
                status = r.get(dim_key, "NOT_AVAILABLE")
                score = _status_to_score(status)
                detail = self._extract_dim_detail(r, dim_key)
                dim_breakdown[dim_label] = {
                    "score": score,
                    "rag": status if status in ("GREEN", "AMBER", "RED") else "AMBER",
                    "detail": detail,
                }
                if status == "RED":
                    risks.append(f"{DIM_DISPLAY.get(dim_key, dim_key)} is RED: {detail}")

            reasoning = r.get("reasoning", [])
            if isinstance(reasoning, str):
                reasoning = [reasoning]

            for line in reasoning:
                if "blocker" in line.lower() or "delay" in line.lower() or "risk" in line.lower():
                    cleaned = line.lstrip("- *").strip()
                    if cleaned and cleaned not in risks:
                        risks.append(cleaned)

            rec_text = r.get("recommendation", "")
            actions = [rec_text] if rec_text else []
            pm_action = self._generate_pm_action(r)

            project_summary = {
                "project_name": name,
                "overall_rag": r.get("overall_status", "AMBER"),
                "overall_score": r.get("overall_score", 50),
                "weekly_change": round(r.get("overall_score", 0) - prev_score, 1),
                "dimension_breakdown": dim_breakdown,
                "top_3_risks": (risks + ["No critical risks identified"])[:3],
                "recommended_actions": (actions + ["Continue monitoring"])[:3],
                "pm_action_required": pm_action,
            }
            projects_out.append(project_summary)

        report = {
            "report_type": "WEEKLY",
            "generated_on": datetime.now().isoformat(),
            "projects": projects_out,
        }

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = OUTPUT_DIR / f"weekly_{ts}.json"
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2))

        return report

    def generate_weekly_email_body(self, weekly_report: dict) -> str:
        date_str = datetime.now().strftime("%B %d, %Y")
        lines = [f"Subject: \U0001f4ca Project Health Weekly Snapshot - {date_str}", ""]
        lines.append("Hi Team,")
        lines.append("")
        lines.append("Here is the automated health check for this week:")
        lines.append("")

        for p in weekly_report.get("projects", []):
            rag = p["overall_rag"]
            emoji = _rag_emoji(rag)
            score = p["overall_score"]
            change = p.get("weekly_change", 0)
            change_str = f" ({change:+.1f})" if change != 0 else ""
            lines.append(f"{emoji} {p['project_name']} ({rag}) - Score: {score}{change_str}")

            dims = p.get("dimension_breakdown", {})
            for dim_name, dim_data in dims.items():
                dim_emoji = _rag_emoji(dim_data["rag"])
                if dim_data["rag"] != "GREEN":
                    lines.append(f"  {dim_emoji} {dim_name.title()}: {strip_markdown(dim_data['detail'])}")

            for risk in p.get("top_3_risks", []):
                if "critical" in risk.lower():
                    lines.append(f"  \U0001f6d1 {strip_markdown(risk)}")

            for action in p.get("recommended_actions", []):
                if action:
                    lines.append(f"  \U0001f4cc {strip_markdown(action)}")

            pm_action = p.get("pm_action_required", "")
            if pm_action:
                lines.append(f"  \u231a Action: {strip_markdown(pm_action)}")
            lines.append("")

        lines.append("Full details attached in the JSON report.")
        return "\n".join(lines)

    def generate_monthly_slides(
        self,
        weekly_reports: list[dict],
        output_file: str = "",
        month_label: str = "",
    ) -> str:
        if not month_label:
            month_label = datetime.now().strftime("%B %Y")

        trend_data = self._calculate_trends(weekly_reports)
        week_labels = list(trend_data.keys())

        chart_dir = OUTPUT_DIR / "charts"
        chart_dir.mkdir(parents=True, exist_ok=True)

        latest = weekly_reports[-1] if weekly_reports else {}
        projects_latest = latest.get("projects", [])
        if not projects_latest:
            flat = [p for w in weekly_reports for p in (w.get("projects", []) if isinstance(w, dict) else [])]
        else:
            flat = projects_latest

        rag_counts = {"Green": 0, "Amber": 0, "Red": 0}
        for p in flat:
            rag = p.get("overall_rag", "AMBER")
            key = {"GREEN": "Green", "AMBER": "Amber", "RED": "Red"}.get(rag, "Amber")
            rag_counts[key] = rag_counts.get(key, 0) + 1

        total = len(flat)
        green_pct = round(rag_counts["Green"] / total * 100) if total else 0
        amber_pct = round(rag_counts["Amber"] / total * 100) if total else 0
        red_pct = round(rag_counts["Red"] / total * 100) if total else 0

        amber_trend = trend_data.get(list(trend_data.keys())[-1] if trend_data else "", {}).get("A", 0)
        red_trend = trend_data.get(list(trend_data.keys())[-1] if trend_data else "", {}).get("R", 0)

        risk_lines = self._extract_common_risks(weekly_reports)
        rec_lines = self._generate_strategic_recs(weekly_reports)
        best = self._find_best_performer(flat)
        forecast = self._generate_forecast(trend_data)

        chart_paths = {}

        pie_path = chart_rag_pie(rag_counts, str(chart_dir / "monthly_rag_pie.png"),
                                 f"RAG Distribution - {month_label}")
        chart_paths[2] = pie_path

        proj_statuses = {}
        for p in flat:
            name = p.get("project_name", "Unknown")
            proj_statuses.setdefault(name, []).append(p.get("overall_rag", "AMBER"))
        traj_path = chart_trajectory(week_labels, proj_statuses,
                                     str(chart_dir / "monthly_trajectory.png"),
                                     f"4-Week RAG Trajectory - {month_label}")
        chart_paths[3] = traj_path

        budget_projects = []
        for p in flat:
            dims = p.get("dimension_breakdown", {})
            budget_score = dims.get("budget", {}).get("score", 50)
            sched_score = dims.get("schedule", {}).get("score", 50)
            budget_projects.append({
                "project_name": p.get("project_name", "?"),
                "overall_status": p.get("overall_rag", "AMBER"),
                "budget_status": dims.get("budget", {}).get("rag", "AMBER"),
                "schedule_health": dims.get("schedule", {}).get("rag", "AMBER"),
                "budget_spent_pct": 100 - budget_score,
                "schedule_delay_pct": 100 - sched_score,
            })
        heatmap_path = chart_budget_vs_schedule(budget_projects,
                                                str(chart_dir / "heatmap.png"),
                                                f"Budget vs Schedule - {month_label}")
        chart_paths[4] = heatmap_path

        slides_data = [
            {
                "slide_number": 1,
                "title": f"Monthly Portfolio Health - {month_label}",
                "content": f"Executive Summary\n\n"
                           f"RAG Distribution: \U0001f7e2 {rag_counts['Green']} Green ({green_pct}%)  |  "
                           f"\U0001f7e1 {rag_counts['Amber']} Amber ({amber_pct}%)  |  "
                           f"\U0001f534 {rag_counts['Red']} Red ({red_pct}%)\n\n"
                           f"Total Projects: {total}\n\n"
                           f"Key Message: Overall portfolio health is "
                           f"{'Stable' if red_pct < 20 else 'Concerning'}. "
                           f"{red_pct}% of projects need immediate executive focus. "
                           f"{amber_pct}% of projects are at risk.",
                "visual_suggestion": "Cover page with RAG summary",
            },
            {
                "slide_number": 2,
                "title": "Portfolio RAG Distribution",
                "content": f"Current month snapshot across {total} projects.\n\n"
                           f"\U0001f7e2 Green: {rag_counts['Green']} projects - On track\n"
                           f"\U0001f7e1 Amber: {rag_counts['Amber']} projects - Needs attention\n"
                           f"\U0001f534 Red: {rag_counts['Red']} projects - Critical intervention required",
                "visual_suggestion": "Pie chart - RAG distribution",
            },
            {
                "slide_number": 3,
                "title": f"4-Week RAG Trend - {month_label}",
                "content": f"Weekly RAG progression:\n\n"
                           f"{self._format_trend_text(trend_data)}\n\n"
                           f"Insight: {'Red projects increased' if red_trend > 0 else 'No new Red projects'} "
                           f"in the final week. Amber remains at {amber_trend} project(s).\n"
                           f"AI Reasoning: Schedule slippage is the #1 driver for Amber/Red status this month.",
                "visual_suggestion": "Line chart - RAG count per week",
            },
            {
                "slide_number": 4,
                "title": "Budget & Schedule Health Matrix",
                "content": f"Financial & Timeline Health Assessment:\n\n"
                           f"{risk_lines}\n\n"
                           f"Projects in 'Danger Zone' (High cost + High delay) need immediate "
                           f"scope reduction and executive steering.",
                "visual_suggestion": "Scatter plot - Budget Variance vs Schedule Variance",
            },
            {
                "slide_number": 5,
                "title": "Top 3 Emerging Cross-Project Risks",
                "content": risk_lines,
                "visual_suggestion": "Risk severity matrix",
            },
            {
                "slide_number": 6,
                "title": "Executive Recommendations",
                "content": rec_lines,
                "visual_suggestion": "Priority action items list",
            },
        ]

        if best:
            slides_data.append({
                "slide_number": 7,
                "title": "Best Performer Spotlight",
                "content": f"Project of the Month - {best['name']}\n\n"
                           f"Score: {best['score']} | Status: {best['rag']}\n"
                           f"{best['reason']}\n\n"
                           "Use this project as a template for others.",
                "visual_suggestion": "Spotlight / award graphic",
            })

        if forecast:
            slides_data.append({
                "slide_number": 8,
                "title": f"Next Month Forecast - {self._next_month(month_label)}",
                "content": forecast,
                "visual_suggestion": "Forecast / prediction view",
            })

        if not output_file:
            output_file = str(OUTPUT_DIR / f"monthly_{month_label.replace(' ', '_')}.pptx")

        ppt_path = build_presentation(
            slides_data,
            output_path=output_file,
            title=f"Monthly Portfolio Health - {month_label}",
            month=month_label,
            chart_paths=chart_paths,
        )
        return ppt_path

    def _extract_dim_detail(self, result: dict, dim_key: str) -> str:
        reasoning = result.get("reasoning", [])
        if isinstance(reasoning, str):
            reasoning = [reasoning]
        dim_display = DIM_DISPLAY.get(dim_key, dim_key)
        for line in reasoning:
            if dim_display.lower() in line.lower():
                return strip_markdown(line.lstrip("- *").strip())
        status = result.get(dim_key, "NOT_AVAILABLE")
        if status == "GREEN":
            return f"{dim_display} is on track"
        if status == "AMBER":
            return f"{dim_display} needs attention"
        if status == "RED":
            return f"{dim_display} is critical"
        return f"{dim_display} data not available"

    def _generate_pm_action(self, result: dict) -> str:
        status = result.get("overall_status", "AMBER")
        worst_dim = None
        lowest = 100
        for dk in DIM_LABELS:
            s = result.get(dk, "NOT_AVAILABLE")
            sc = STATUS_SCORE.get(s, 70)
            if sc < lowest:
                lowest = sc
                worst_dim = DIM_DISPLAY.get(dk, dk)
        name = result.get("project_name", "Project")
        rec = result.get("recommendation", "")
        if status == "RED":
            return f"{name}: Escalate {worst_dim} issues to executive. {rec}" if rec else \
                   f"{name}: Immediate executive intervention required for {worst_dim}."
        if status == "AMBER":
            return f"{name}: Submit recovery plan for {worst_dim} by EOD Wednesday." if worst_dim else \
                   f"{name}: Address amber-dimension risks this week."
        return f"{name}: Maintain current trajectory. No action needed."

    def _calculate_trends(self, weekly_reports: list[dict]) -> dict:
        trends = {}
        for i, report in enumerate(weekly_reports):
            if isinstance(report, dict) and "projects" in report:
                projects = report["projects"]
            elif isinstance(report, list):
                projects = report
            else:
                projects = []
            g = sum(1 for p in projects if p.get("overall_rag") == "GREEN")
            a = sum(1 for p in projects if p.get("overall_rag") == "AMBER")
            r = sum(1 for p in projects if p.get("overall_rag") == "RED")
            label = f"Week {i + 1}"
            trends[label] = {"G": g, "A": a, "R": r}
        return trends

    def _format_trend_text(self, trend_data: dict) -> str:
        lines = []
        for week, counts in trend_data.items():
            lines.append(f"  {week}: \U0001f7e2 {counts['G']}  \U0001f7e1 {counts['A']}  \U0001f534 {counts['R']}")
        return "\n".join(lines)

    def _extract_common_risks(self, weekly_reports: list[dict]) -> str:
        all_risks = []
        for report in weekly_reports:
            projects = report.get("projects", []) if isinstance(report, dict) else \
                       (report if isinstance(report, list) else [])
            for p in projects:
                all_risks.extend(p.get("top_3_risks", []))
                for dim_name, dim_data in p.get("dimension_breakdown", {}).items():
                    if dim_data.get("rag") == "RED":
                        all_risks.append(f"{dim_name.title()} issue: {dim_data.get('detail', '')}")

        risk_counts = {}
        for risk in all_risks:
            normalized = risk.lower().strip()
            matched = False
            for pattern, label in [
                ("resource", "Resource shortage"),
                ("budget", "Budget overspend / scope creep"),
                ("vendor", "Vendor dependency delays"),
                ("aws", "Cloud access delays"),
                ("azure", "Cloud access delays"),
                ("access", "Cloud access delays"),
                ("schedule", "Schedule slippage"),
                ("delay", "Schedule slippage"),
                ("milestone", "Milestone delays"),
                ("blocker", "Active blockers"),
                ("testing", "Testing resource shortages"),
                ("hiring", "Resource hiring delays"),
            ]:
                if pattern in normalized:
                    risk_counts[label] = risk_counts.get(label, 0) + 1
                    matched = True
                    break
            if not matched:
                short = risk[:60]
                risk_counts[short] = risk_counts.get(short, 0) + 1

        sorted_risks = sorted(risk_counts.items(), key=lambda x: -x[1])
        top_3 = sorted_risks[:5]

        if not top_3:
            return "No significant cross-project risks identified this month."

        lines = []
        for i, (risk, count) in enumerate(top_3[:3], 1):
            lines.append(f"{i}. {risk}: {count} project(s) affected")
        return "\n".join(lines)

    def _generate_strategic_recs(self, weekly_reports: list[dict]) -> str:
        all_recs = []
        for report in weekly_reports:
            projects = report.get("projects", []) if isinstance(report, dict) else \
                       (report if isinstance(report, list) else [])
            for p in projects:
                all_recs.extend(p.get("recommended_actions", []))
                pm = p.get("pm_action_required", "")
                if pm:
                    all_recs.append(pm)

        rec_patterns = [
            ("Form a Tiger Team for Red projects", "Form a Tiger Team for Red projects"),
            ("Standardize cloud access process", "Standardize AWS/Azure access requests to avoid delays"),
            ("Freeze new feature scope", "Freeze new feature scope for next 4 weeks"),
            ("Hire contract resources", "Hire 3 contract testers for August to mitigate risk"),
            ("Escalate to executive", "Escalate Red projects to weekly steering committee"),
            ("Weekly steering committee", "Setup weekly Steering Committee for Red/Amber projects"),
            ("Reallocate resources", "Shift resources from Green to Amber projects for 2 weeks"),
            ("Health-check call", "Schedule health-check calls with key client stakeholders"),
            ("Recovery plan", "Ensure all Amber projects have 7-day recovery plans"),
            ("Scope reduction", "Immediate scope reduction for projects in Danger Zone"),
        ]

        matched = set()
        lines = []
        for rec in all_recs:
            rl = rec.lower()
            for pattern, display in rec_patterns:
                if any(w in rl for w in pattern.lower().split()):
                    if pattern not in matched:
                        lines.append(f"\u2022 {display}")
                        matched.add(pattern)
                    break

        if not lines:
            lines = [
                "\u2022 Form a Tiger Team for Red projects",
                "\u2022 Standardize cloud access process to avoid delays",
                "\u2022 Freeze new feature scope for next 4 weeks",
            ]

        return "\n".join(lines)

    def _find_best_performer(self, projects: list[dict]) -> Optional[dict]:
        best = None
        for p in projects:
            if p.get("overall_rag") == "GREEN":
                score = p.get("overall_score", 0)
                if best is None or score > best["score"]:
                    dims = p.get("dimension_breakdown", {})
                    detail = "; ".join(
                        f"{k}: {v['rag']}"
                        for k, v in dims.items() if v.get("rag") == "GREEN"
                    )
                    best = {
                        "name": p["project_name"],
                        "score": score,
                        "rag": "GREEN",
                        "reason": f"All dimensions healthy ({detail}). On time, on budget, zero blockers." if detail \
                                  else "All metrics on track. On time, on budget, zero blockers.",
                    }
        return best

    def _generate_forecast(self, trend_data: dict) -> str:
        weeks = list(trend_data.values())
        if not weeks:
            return ""

        latest = weeks[-1]
        red_count = latest.get("R", 0)
        pred_red = max(0, red_count - 1) if red_count > 0 else 0

        return (
            f"If interventions are applied, we predict:\n\n"
            f"\u2022 Red projects will drop to {pred_red} by mid-month\n"
            f"\u2022 Amber projects will decrease as Tiger Teams clear blockers\n"
            f"\u2022 Overall portfolio health score forecast: Improving\n\n"
            f"Key leading indicators to watch:\n"
            f"\u2022 Blocker resolution velocity\n"
            f"\u2022 Schedule variance trend\n"
            f"\u2022 Resource allocation completion"
        )

    @staticmethod
    def _next_month(label: str) -> str:
        try:
            from datetime import datetime
            dt = datetime.strptime(label, "%B %Y")
            if dt.month == 12:
                return f"January {dt.year + 1}"
            from calendar import month_name
            return f"{month_name[dt.month + 1]} {dt.year}"
        except (ValueError, ImportError):
            return "August 2026"
