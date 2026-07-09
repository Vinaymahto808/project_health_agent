import json
import sys
import io
from pathlib import Path
from datetime import date, datetime, timedelta

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import requests

from config.settings import OUTPUT_DIR

API_URL = "http://localhost:8000"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

st.set_page_config(page_title="Project Health Agent", layout="wide")

RAG = {"RED": "#e74c3c", "AMBER": "#f1c40f", "GREEN": "#2ecc71", "NOT_AVAILABLE": "#95a5a6"}
RAG_EMOJI = {"GREEN": "\U0001f7e2", "AMBER": "\U0001f7e1", "RED": "\U0001f534", "NOT_AVAILABLE": "\u26ab"}

RAG = {"RED": "#e74c3c", "AMBER": "#f1c40f", "GREEN": "#2ecc71", "NOT_AVAILABLE": "#95a5a6"}
RAG_EMOJI = {"GREEN": "🟢", "AMBER": "🟡", "RED": "🔴", "NOT_AVAILABLE": "⚪"}

st.markdown(f"""
<style>
    .block-container {{ padding-top: 1.5rem; padding-bottom: 1rem; }}
    .hero {{ background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%); padding: 2rem; border-radius: 16px; margin-bottom: 1.5rem; }}
    .hero h1 {{ color: white; margin: 0; font-size: 1.8rem; }}
    .hero p {{ color: #a0aec0; margin: 0.3rem 0 0 0; font-size: 0.95rem; }}
    .stat-card {{ background: white; border-radius: 12px; padding: 1rem; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
    .stat-card .num {{ font-size: 2.2rem; font-weight: 800; line-height: 1; }}
    .stat-card .label {{ font-size: 0.8rem; color: #718096; text-transform: uppercase; letter-spacing: 0.5px; }}
    .upload-zone {{ border: 2px dashed #e2e8f0; border-radius: 12px; padding: 1.2rem; text-align: center; background: #fafafa; }}
    .badge {{ display: inline-block; padding: 0.15rem 0.7rem; border-radius: 20px; font-size: 0.75rem; font-weight: 700; color: white; }}
    .score-bar {{ height: 6px; border-radius: 3px; background: #edf2f7; margin-top: 4px; }}
    .score-bar-fill {{ height: 6px; border-radius: 3px; }}
    .reasoning-card {{ background: white; border: 1px solid #e2f0; border-radius: 12px; padding: 1rem; margin-bottom: 0.8rem; }}
    .reasoning-card h4 {{ margin: 0 0 0.3rem 0; font-size: 1rem; }}
    .reasoning-card .meta {{ font-size: 0.8rem; color: #718096; }}
    .report-card {{ background: white; border: 1px solid #e2e8f0; border-radius: 10px; padding: 0.8rem 1rem; margin-bottom: 0.5rem; }}
    .report-card:hover {{ border-color: #a0aec0; }}
    .filter-section {{ background: #f8fafc; border-radius: 12px; padding: 1.2rem; border: 1px solid #e2e8f0; }}
</style>
""", unsafe_allow_html=True)

for k in ["weekly_results", "slides", "ppt_path", "file_bytes", "file_name", "report_ppt_bytes"]:
    if k not in st.session_state:
        st.session_state[k] = None

# ── API helpers ──
def api_health():
    try:
        r = requests.get(f"{API_URL}/health", timeout=3)
        return r.json() if r.ok else None
    except Exception:
        return None

def api_analyze(file_bytes, filename):
    r = requests.post(f"{API_URL}/analyze", files={"file": (filename, file_bytes)}, timeout=120)
    r.raise_for_status()
    return r.json()

def api_excel(file_bytes, filename):
    r = requests.post(f"{API_URL}/excel", files={"file": (filename, file_bytes)}, timeout=120)
    r.raise_for_status()
    return r.content

def api_monthly(file_bytes, filename):
    r = requests.post(f"{API_URL}/monthly", files={"file": (filename, file_bytes)}, timeout=120)
    r.raise_for_status()
    return r.content

def api_report_list(start_date="", end_date="", filter_type="all"):
    params = {"filter_type": filter_type}
    if start_date:
        params["start_date"] = start_date
    if end_date:
        params["end_date"] = end_date
    r = requests.get(f"{API_URL}/reports/list", params=params, timeout=10)
    r.raise_for_status()
    return r.json()

def api_download_report(start_date, end_date, filter_type, month_label=""):
    r = requests.post(f"{API_URL}/reports/download", json={
        "start_date": start_date,
        "end_date": end_date,
        "filter_type": filter_type,
        "month_label": month_label,
    }, timeout=60)
    r.raise_for_status()
    return r.content

# ── Chart helpers ──
def get_counts(results):
    rags = [r.get("overall_status", "AMBER") for r in results]
    return {k: rags.count(k) for k in ["GREEN", "AMBER", "RED"]}

def pie_chart(results):
    counts = get_counts(results)
    labels, sizes, colors = [], [], []
    for k in ["GREEN", "AMBER", "RED"]:
        v = counts.get(k, 0)
        if v:
            labels.append(f"{k.title()} ({v})")
            sizes.append(v)
            colors.append(RAG[k])
    fig, ax = plt.subplots(figsize=(3.5, 2.8))
    ax.pie(sizes, labels=labels, colors=colors, startangle=90,
           textprops={"fontsize": 10, "weight": "bold"})
    ax.set_title("Portfolio Health", fontsize=12, weight="bold", pad=12)
    return fig

def heatmap(results):
    dims = ["schedule", "budget", "milestone", "blocker", "sentiment"]
    dim_labels = ["Schedule", "Budget", "Milestones", "Blockers", "Sentiment"]
    sv = {"GREEN": 3, "AMBER": 2, "RED": 1, "NOT_AVAILABLE": 0}
    names, data = [], []
    for r in results:
        names.append(r.get("project_name", "?")[:14])
        data.append([sv.get(r.get(f"{d}_status", ""), 0) for d in dims])
    arr = np.array(data)
    hex_na = "#bdc3c7"
    hex_red = "#e74c3c"
    hex_amber = "#f39c12"
    hex_green = "#27ae60"
    cmap = matplotlib.colors.ListedColormap([hex_na, hex_red, hex_amber, hex_green])
    norm = matplotlib.colors.BoundaryNorm([-0.5, 0.5, 1.5, 2.5, 3.5], cmap.N)
    n_projects = len(names)
    fig, ax = plt.subplots(figsize=(6.5, n_projects * 0.6 + 2.0))
    ax.imshow(arr, cmap=cmap, norm=norm, aspect="auto")
    ax.set_xticks(range(len(dims)))
    ax.set_xticklabels(dim_labels, fontsize=10, weight="bold")
    ax.set_yticks(range(n_projects))
    ax.set_yticklabels(names, fontsize=9, color="#2c3e50")
    ax.set_xticks(np.arange(-0.5, len(dims), 1), minor=True)
    ax.set_yticks(np.arange(-0.5, n_projects, 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.5)
    ax.tick_params(which="minor", bottom=False, left=False)
    status_label_map = {3: "GREEN", 2: "AMBER", 1: "RED", 0: ""}
    for i in range(n_projects):
        for j in range(len(dims)):
            v = arr[i, j]
            label = status_label_map.get(v, "")
            if not label:
                continue
            is_dark = v >= 2
            ax.text(j, i, label, ha="center", va="center", fontsize=8,
                    weight="bold", color="white" if is_dark else "#2c3e50")
    ax.set_title("Project Dimension Health \u2014 Heatmap", fontsize=13, weight="bold", pad=14, color="#2c3e50")
    ax.set_xlabel("Health Dimensions", fontsize=10, labelpad=10, color="#7f8c8d")
    ax.set_ylabel("Projects", fontsize=10, labelpad=10, color="#7f8c8d")
    from matplotlib.patches import Patch
    legend_elements = [
        Patch(facecolor=hex_green, label="GREEN"),
        Patch(facecolor=hex_amber, label="AMBER"),
        Patch(facecolor=hex_red, label="RED"),
        Patch(facecolor=hex_na, label="N/A"),
    ]
    ax.legend(handles=legend_elements, loc="lower center", bbox_to_anchor=(0.5, -0.28),
              ncol=4, fontsize=9, frameon=True, facecolor="#f8f9fa", edgecolor="#dee2e6")
    fig.subplots_adjust(bottom=0.22, left=0.18, right=0.95)
    return fig

def status_badge(s):
    return f'<span class="badge" style="background:{RAG.get(s, "#95a5a6")}">{s}</span>'

def score_bar(score):
    if score is None or score == "":
        return '<div class="score-bar"></div>'
    s = float(score)
    c = "#2ecc71" if s >= 85 else "#f1c40f" if s >= 60 else "#e74c3c"
    return f'<div class="score-bar"><div class="score-bar-fill" style="width:{s}%;background:{c}"></div></div>'

# ══════════════════════════
#  HERO
# ══════════════════════════
health = api_health()
status_mark = "\U0001f7e2" if health else "\U0001f534"
st.markdown(f"""
<div class="hero">
    <h1>Zycus Project Health Agent</h1>
    <p>Upload project plan \u2192 RAG analysis \u2192 Excel report + PPT summary &nbsp;|&nbsp; Backend: {status_mark}</p>
</div>
""", unsafe_allow_html=True)

if not health:
    st.warning(f"Backend not reachable at {API_URL}. Start with: `python main.py backend`")

main_tab1, main_tab2 = st.tabs(["\U0001f4ca Analysis", "\U0001f4c4 Report Download"])

# ════════════════════════════════════════════
#  TAB 1: ANALYSIS (existing functionality)
# ════════════════════════════════════════════
with main_tab1:
    def combine_files(uploaded_files):
        dfs = []
        for f in uploaded_files:
            suffix = Path(f.name).suffix.lower()
            try:
                if suffix in (".csv",):
                    dfs.append(pd.read_csv(f))
                elif suffix in (".xlsx", ".xls"):
                    dfs.append(pd.read_excel(f))
            except Exception:
                st.warning(f"Skipping {f.name}: unable to parse")
        if not dfs:
            return None
        buf = io.BytesIO()
        pd.concat(dfs, ignore_index=True).to_csv(buf, index=False)
        buf.seek(0)
        return buf

    up_col, btn_col = st.columns([2, 1])
    with up_col:
        uploaded_files = st.file_uploader("Upload Project Plans", type=["csv", "xlsx", "xls"],
                                          accept_multiple_files=True, label_visibility="collapsed")
    with btn_col:
        has_files = uploaded_files and len(uploaded_files) > 0
        run_btn = st.button("Run Analysis", type="primary", disabled=not has_files or not health, width="stretch")

    if has_files:
        combined = combine_files(uploaded_files)
        if combined:
            st.session_state.file_bytes = combined.read()
            st.session_state.file_name = f"{len(uploaded_files)}_files_combined.csv"

    if run_btn and st.session_state.file_bytes:
        with st.spinner("Sending to backend for analysis..."):
            try:
                data = api_analyze(st.session_state.file_bytes, st.session_state.file_name)
                st.session_state.weekly_results = data["results"]
                st.session_state.slides = None
                st.session_state.ppt_path = None
                st.success(f"Analyzed {data['count']} projects")
                st.rerun()
            except Exception as e:
                st.error(f"API error: {e}")

    results = st.session_state.weekly_results

    if results:
        counts = get_counts(results)
        total = len(results)
        g, a, r_ = counts.get("GREEN", 0), counts.get("AMBER", 0), counts.get("RED", 0)

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.markdown(f'<div class="stat-card"><div class="num" style="color:#2ecc71">{g}</div><div class="label">Healthy</div></div>', unsafe_allow_html=True)
        with c2:
            st.markdown(f'<div class="stat-card"><div class="num" style="color:#f1c40f">{a}</div><div class="label">At Risk</div></div>', unsafe_allow_html=True)
        with c3:
            st.markdown(f'<div class="stat-card"><div class="num" style="color:#e74c3c">{r_}</div><div class="label">Critical</div></div>', unsafe_allow_html=True)
        with c4:
            avg = round(sum(float(x.get("overall_score", 0) or 0) for x in results) / total, 1)
            st.markdown(f'<div class="stat-card"><div class="num" style="color:#1a1a2e">{avg}</div><div class="label">Avg Score</div></div>', unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)

        tab1, tab2, tab3 = st.tabs(["Dashboard", "Project Details", "Reasoning"])

        with tab1:
            chart_col, table_col = st.columns([1, 1.6])
            with chart_col:
                st.pyplot(pie_chart(results))
            with table_col:
                rows = []
                for res in results:
                    rows.append({
                        "Project": res.get("project_name", ""),
                        "Status": res.get("overall_status", ""),
                        "Score": res.get("overall_score", ""),
                        "Sch": res.get("schedule_status", ""),
                        "Bud": res.get("budget_status", ""),
                        "Mil": res.get("milestone_status", ""),
                        "Blk": res.get("blocker_status", ""),
                        "Sen": res.get("sentiment_status", ""),
                    })
                df = pd.DataFrame(rows)
                html = df.to_html(index=False, escape=False)
                for status in ["GREEN", "AMBER", "RED", "NOT_AVAILABLE"]:
                    c = RAG.get(status, "#95a5a6")
                    html = html.replace(f">{status}<", f'><span class="badge" style="background:{c}">{status[:4]}</span><')
                st.markdown(html, unsafe_allow_html=True)
            st.markdown("<br>", unsafe_allow_html=True)
            st.pyplot(heatmap(results))

        with tab2:
            rows = []
            for res in results:
                rows.append({
                    "Project": res.get("project_name", ""),
                    "Overall": res.get("overall_status", ""),
                    "Score": res.get("overall_score", ""),
                    "Schedule": res.get("schedule_status", ""),
                    "Budget": res.get("budget_status", ""),
                    "Milestones": res.get("milestone_status", ""),
                    "Blockers": res.get("blocker_status", ""),
                    "Sentiment": res.get("sentiment_status", ""),
                    "Recommendation": res.get("recommendation", ""),
                })
            df = pd.DataFrame(rows)

            def color_cell(v):
                bg = RAG.get(v, "#fff")
                fg = "#000" if v == "AMBER" else "#fff"
                return f"background-color: {bg}; color: {fg}; font-weight: bold; text-align: center"

            styled = df.style.map(color_cell, subset=["Overall", "Schedule", "Budget", "Milestones", "Blockers", "Sentiment"])
            st.dataframe(styled, width="stretch", hide_index=True)

        with tab3:
            for res in results:
                name = res.get("project_name", "?")
                status = res.get("overall_status", "?")
                score = res.get("overall_score", "?")
                emoji = RAG_EMOJI.get(status, "\u26ab")
                st.markdown(
                    f'<div class="reasoning-card">'
                    f'<h4>{emoji} {name} <span style="float:right;font-size:0.85rem;color:#718096">Score: {score} \u00b7 {status_badge(status)}</span></h4>'
                    f'<div class="meta">{" | ".join(res.get("reasoning", []))}</div>'
                    f'{score_bar(score)}'
                    f'<p style="font-size:0.85rem;color:#4a5568;margin-top:6px"><strong>Recommendation:</strong> {res.get("recommendation", "")}</p>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

        st.markdown("<hr style='margin:1.5rem 0 0.5rem 0'>", unsafe_allow_html=True)

        if st.button("Generate Monthly PPT", width="stretch"):
            with st.spinner("Generating via backend..."):
                try:
                    ppt_bytes = api_monthly(st.session_state.file_bytes, st.session_state.file_name)
                    st.session_state.ppt_path = "/tmp/_monthly.pptx"
                    Path("/tmp/_monthly.pptx").write_bytes(ppt_bytes)
                    st.session_state.slides = True
                    st.success("PPT ready")
                    st.rerun()
                except Exception as e:
                    st.error(f"PPT error: {e}")

        dl_col1, dl_col2 = st.columns(2)
        with dl_col1:
            if st.button("Download Excel", width="stretch"):
                try:
                    xl_bytes = api_excel(st.session_state.file_bytes, st.session_state.file_name)
                    st.download_button("Click to Save Excel", data=xl_bytes,
                                       file_name="Project_Health_RAG.xlsx",
                                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                       width="stretch")
                except Exception as e:
                    st.error(f"Excel error: {e}")
        with dl_col2:
            ppt_path = st.session_state.get("ppt_path")
            if ppt_path and Path(ppt_path).exists():
                st.download_button("Download PPT", data=Path(ppt_path).read_bytes(),
                                   file_name="executive_summary.pptx",
                                   mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                                   width="stretch")
    else:
        st.info("Upload a project plan above and click **Run Analysis** to get started.")

# ════════════════════════════════════════════
#  TAB 2: REPORT DOWNLOAD (date-filtered PPT)
# ════════════════════════════════════════════
with main_tab2:
    if not health:
        st.warning("Backend is offline. Start with: `python main.py backend`")
    else:
        st.markdown('<div class="filter-section">', unsafe_allow_html=True)
        st.markdown("**Filter Reports**")

        filter_type = st.radio(
            "Period",
            options=["all", "weekly", "weekly_weekday", "monthly"],
            format_func=lambda x: {
                "all": "\U0001f504 All Reports",
                "weekly": "\U0001f4c5 Weekly (Mon-Sun)",
                "weekly_weekday": "\U0001f4bb Weekly (Mon-Fri Only)",
                "monthly": "\U0001f4c6 Monthly",
            }.get(x, x),
            horizontal=True,
            key="report_filter_type",
        )

        today = date.today()
        default_start = today - timedelta(days=60)
        col_d1, col_d2 = st.columns(2)
        with col_d1:
            start_date = st.date_input("Start Date", value=default_start, key="report_start")
        with col_d2:
            end_date = st.date_input("End Date", value=today, key="report_end")

        search_btn = st.button("\U0001f50d Search Reports", type="primary", use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)

        if search_btn:
            with st.spinner("Loading reports..."):
                try:
                    resp = api_report_list(
                        start_date=start_date.isoformat(),
                        end_date=end_date.isoformat(),
                        filter_type=filter_type,
                    )
                    st.session_state.report_list = resp
                except Exception as e:
                    st.error(f"Failed to load reports: {e}")
                    st.session_state.report_list = None

        report_list = st.session_state.get("report_list")

        if report_list:
            reports = report_list.get("reports", [])
            st.markdown(f"**{report_list['count']} report(s) found** in selected range.")
            st.markdown("<br>", unsafe_allow_html=True)

            if reports:
                preview_df = pd.DataFrame([
                    {
                        "Date": r["date"],
                        "Day": r["day_name"],
                        "Projects": r["projects"],
                        "\U0001f7e2 Green": r["green"],
                        "\U0001f7e1 Amber": r["amber"],
                        "\U0001f534 Red": r["red"],
                        "File": r["filename"][:25] + "...",
                    }
                    for r in reports
                ])
                st.dataframe(preview_df, hide_index=True, use_container_width=True)

                st.markdown("<br>", unsafe_allow_html=True)
                download_btn = st.button(
                    f"\U0001f4e5 Download PPT ({report_list['count']} reports)",
                    type="primary",
                    use_container_width=True,
                )

                if download_btn:
                    month_label = f"{start_date.strftime('%b %d')} - {end_date.strftime('%b %d, %Y')}"
                    with st.spinner("Generating PPT from filtered reports..."):
                        try:
                            ppt_bytes = api_download_report(
                                start_date=start_date.isoformat(),
                                end_date=end_date.isoformat(),
                                filter_type=filter_type,
                                month_label=month_label,
                            )
                            st.session_state.report_ppt_bytes = ppt_bytes
                            st.success("PPT ready! Click below to download.")
                        except Exception as e:
                            st.error(f"PPT generation failed: {e}")

                if st.session_state.report_ppt_bytes:
                    st.download_button(
                        "\u2b07 Download PPT File",
                        data=st.session_state.report_ppt_bytes,
                        file_name=f"Health_Report_{start_date.isoformat()}_to_{end_date.isoformat()}.pptx",
                        mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                        use_container_width=True,
                    )
            else:
                st.info("No reports found in this date range. Run a weekly analysis first.")
