from datetime import datetime
import json
from pathlib import Path
import random
import re
from zoneinfo import ZoneInfo
import streamlit as st
from generator import generate_incident_notification

WIB_TZ = ZoneInfo("Asia/Jakarta")


def now_wib() -> datetime:
    """Ambil waktu saat ini dalam zona waktu WIB (Asia/Jakarta)."""
    return datetime.now(WIB_TZ)


def now_wib_str(fmt: str = "%d/%m/%Y %H:%M") -> str:
    """Format waktu WIB saat ini."""
    return now_wib().strftime(fmt)


def today_wib_zero_str() -> str:
    """Tanggal hari ini (WIB) dengan jam 00:00."""
    return now_wib().strftime("%d/%m/%Y 00:00")


def format_report_header(report_text: str, is_resolved: bool) -> str:
    """Ubah header INCIDENT NOTIFICATION menjadi INCIDENT REPORT jika status RESOLVED ditandai."""
    if not report_text or not is_resolved:
        return report_text
    return re.sub(
        r"INCIDENT NOTIFICATION\s*\r?\n=+",
        "INCIDENT REPORT\n=================",
        report_text,
        count=1,
        flags=re.IGNORECASE,
    )


HISTORY_FILE = Path("incident_history.json")

TEAMS_ROOM_POOL = {
    "DVO": [
        "https://bbri.id/IncidentDVO1",
        "https://bbri.id/IncidentDVO2",
        "https://bbri.id/IncidentDVO3",
    ],
    "DLO": [
        "https://bbri.id/DataPipelineCoordinationRoom3",
        "https://bbri.id/DataPipelineCoordinationRoom2",
        "https://bbri.id/DataPipelineCoordinationRoom1",
    ],
    "DTO": [
        "https://bbri.id/DataPlatformIncidentRoom01",
        "https://bbri.id/DataPlatformIncidentRoom02",
        "https://bbri.id/DataPlatformIncidentRoom03",
    ],
}

st.set_page_config(
    page_title="Incident Command Studio · Enterprise",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600;700&display=swap');

        :root {
            --bg-obsidian: #070b14;
            --bg-elevated: #0d1322;
            --bg-surface: rgba(15, 23, 42, 0.72);
            --border-subtle: rgba(148, 163, 184, 0.13);
            --border-bright: rgba(129, 140, 248, 0.34);
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --accent-indigo: #6366f1;
            --accent-cyan: #22d3ee;
            --accent-emerald: #10b981;
        }

        html, body, .stApp {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            background-color: var(--bg-obsidian);
            color: var(--text-primary);
        }

        .stApp {
            background:
                radial-gradient(circle at 12% 0%, rgba(99, 102, 241, 0.15), transparent 38%),
                radial-gradient(circle at 88% 8%, rgba(217, 70, 239, 0.08), transparent 35%),
                radial-gradient(circle at 75% 22%, rgba(34, 211, 238, 0.08), transparent 36%),
                linear-gradient(180deg, #070b14 0%, #090e1a 100%);
        }

        .block-container {
            padding-top: 3.25rem !important;
            padding-bottom: 2.5rem !important;
            max-width: 1480px !important;
        }

        /* High-Ticket Enterprise Command Bar */
        .cmd-topbar {
            position: relative;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 16px;
            background: linear-gradient(135deg, rgba(15, 23, 42, 0.94) 0%, rgba(10, 15, 29, 0.98) 100%);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-top: 2px solid #6366f1;
            border-radius: 16px;
            padding: 18px 24px;
            margin-top: 8px;
            margin-bottom: 18px;
            box-shadow:
                0 20px 45px rgba(0, 0, 0, 0.5),
                inset 0 1px 0 rgba(255, 255, 255, 0.05);
        }

        .cmd-brand {
            display: flex;
            align-items: center;
            gap: 15px;
        }

        .cmd-crest {
            width: 44px;
            height: 44px;
            border-radius: 12px;
            background: linear-gradient(135deg, rgba(99, 102, 241, 0.25), rgba(217, 70, 239, 0.18));
            border: 1px solid rgba(129, 140, 248, 0.45);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.2rem;
            box-shadow: 0 0 24px rgba(99, 102, 241, 0.24);
        }

        .cmd-eyebrow {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            font-weight: 600;
            letter-spacing: 0.1em;
            text-transform: uppercase;
            color: #818cf8;
            margin-bottom: 2px;
        }

        .cmd-title {
            font-size: 1.3rem;
            font-weight: 800;
            letter-spacing: -0.025em;
            color: #ffffff;
            margin: 0;
            line-height: 1.2;
        }

        .cmd-subtitle {
            font-size: 0.8rem;
            color: #94a3b8;
            margin: 3px 0 0 0;
        }

        .cmd-telemetry {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }

        .cmd-chip {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 6px 12px;
            border-radius: 8px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.72rem;
            font-weight: 600;
            background: rgba(15, 23, 42, 0.9);
            border: 1px solid rgba(148, 163, 184, 0.16);
            color: #cbd5e1;
        }

        .cmd-chip-active {
            background: rgba(16, 185, 129, 0.1);
            border-color: rgba(16, 185, 129, 0.35);
            color: #34d399;
        }

        .cmd-chip-tier {
            background: linear-gradient(90deg, rgba(99, 102, 241, 0.16), rgba(34, 211, 238, 0.12));
            border-color: rgba(129, 140, 248, 0.38);
            color: #c7d2fe;
        }

        /* Section Bar Header */
        .pane-banner {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: linear-gradient(90deg, rgba(17, 25, 46, 0.95) 0%, rgba(13, 20, 38, 0.85) 100%);
            border: 1px solid rgba(148, 163, 184, 0.15);
            border-left: 3px solid #6366f1;
            border-radius: 12px;
            padding: 13px 18px;
            margin-bottom: 14px;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
        }

        .pane-banner-right {
            border-left-color: #22d3ee;
        }

        .pane-banner-purple {
            border-left-color: #d946ef;
        }

        .pane-heading {
            font-size: 0.96rem;
            font-weight: 700;
            letter-spacing: -0.015em;
            color: #f8fafc;
            margin: 0;
        }

        .pane-tag {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: #a5b4fc;
            background: rgba(99, 102, 241, 0.14);
            border: 1px solid rgba(129, 140, 248, 0.3);
            padding: 4px 10px;
            border-radius: 6px;
            white-space: nowrap;
        }

        .pane-tag-cyan {
            color: #67e8f9;
            background: rgba(34, 211, 238, 0.1);
            border-color: rgba(34, 211, 238, 0.28);
        }

        .pane-tag-purple {
            color: #f0abfc;
            background: rgba(217, 70, 239, 0.12);
            border-color: rgba(217, 70, 239, 0.3);
        }

        /* Dashboard KPI & Analytics Cards */
        .kpi-card {
            background: linear-gradient(145deg, rgba(22, 24, 48, 0.95) 0%, rgba(10, 15, 29, 0.96) 100%);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 14px;
            padding: 16px 18px;
            box-shadow: 0 12px 28px rgba(0, 0, 0, 0.35);
        }

        .kpi-card-glow {
            background: linear-gradient(145deg, rgba(67, 24, 96, 0.55) 0%, rgba(15, 23, 42, 0.96) 65%, rgba(10, 15, 29, 0.98) 100%);
            border: 1px solid rgba(217, 70, 239, 0.34);
        }

        .kpi-label {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            font-weight: 600;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: #94a3b8;
            margin-bottom: 6px;
        }

        .kpi-value {
            font-size: 1.55rem;
            font-weight: 800;
            color: #ffffff;
            line-height: 1.15;
        }

        .kpi-sub {
            font-size: 0.75rem;
            color: #cbd5e1;
            margin-top: 6px;
            font-family: 'JetBrains Mono', monospace;
        }

        .stat-panel {
            background: linear-gradient(180deg, rgba(15, 23, 42, 0.92) 0%, rgba(9, 14, 28, 0.96) 100%);
            border: 1px solid rgba(148, 163, 184, 0.15);
            border-radius: 14px;
            padding: 16px 18px;
            margin-bottom: 14px;
            box-shadow: 0 12px 28px rgba(0, 0, 0, 0.32);
        }

        .stat-panel-title {
            font-size: 0.88rem;
            font-weight: 700;
            color: #f8fafc;
            margin-bottom: 14px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .dot-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            margin-bottom: 13px;
        }

        .dot-label-group {
            min-width: 195px;
        }

        .dot-title {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.76rem;
            font-weight: 700;
            color: #f8fafc;
        }

        .dot-sub {
            font-size: 0.7rem;
            color: #94a3b8;
        }

        .dot-track {
            display: flex;
            align-items: center;
            gap: 6px;
            flex-wrap: nowrap;
        }

        .dot-pill {
            width: 11px;
            height: 11px;
            border-radius: 999px;
            background: rgba(51, 65, 85, 0.55);
            border: 1px solid rgba(148, 163, 184, 0.15);
            display: inline-block;
        }

        .dot-pill-purple {
            background: linear-gradient(135deg, #a855f7 0%, #ec4899 100%);
            border-color: rgba(240, 171, 252, 0.65);
            box-shadow: 0 0 8px rgba(217, 70, 239, 0.55);
        }

        .dot-pill-cyan {
            background: linear-gradient(135deg, #38bdf8 0%, #22d3ee 100%);
            border-color: rgba(165, 243, 252, 0.65);
            box-shadow: 0 0 8px rgba(34, 211, 238, 0.5);
        }

        .dot-count {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.74rem;
            font-weight: 600;
            color: #cbd5e1;
            min-width: 74px;
            text-align: right;
            white-space: nowrap;
        }

        .field-label {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.71rem;
            font-weight: 600;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            color: #94a3b8;
            margin-top: 12px;
            margin-bottom: 6px;
        }

        .routing-card {
            background: linear-gradient(180deg, rgba(13, 20, 38, 0.95) 0%, rgba(9, 14, 28, 0.95) 100%);
            border: 1px solid rgba(129, 140, 248, 0.24);
            border-radius: 11px;
            padding: 12px 15px;
            margin-top: 6px;
            margin-bottom: 12px;
            font-size: 0.82rem;
            line-height: 1.65;
            color: #cbd5e1;
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
        }

        .routing-card code {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.77rem;
            color: #67e8f9;
            background: rgba(34, 211, 238, 0.09);
            border: 1px solid rgba(34, 211, 238, 0.2);
            padding: 2px 7px;
            border-radius: 5px;
        }

        .recap-box {
            background: rgba(9, 14, 28, 0.94);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 11px;
            padding: 13px 16px;
            margin-top: 8px;
            margin-bottom: 14px;
            font-size: 0.8rem;
            color: #cbd5e1;
        }

        .recap-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding-bottom: 8px;
            margin-bottom: 8px;
            border-bottom: 1px solid rgba(148, 163, 184, 0.12);
            font-family: 'JetBrains Mono', monospace;
            color: #f8fafc;
            font-weight: 600;
            font-size: 0.74rem;
        }

        .recap-item {
            margin: 5px 0;
            line-height: 1.45;
            color: #94a3b8;
        }

        .recap-time {
            color: #38bdf8;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.74rem;
            font-weight: 600;
        }

        .archive-row {
            padding: 11px 14px;
            margin-top: 8px;
            margin-bottom: 6px;
            background: rgba(9, 14, 28, 0.88);
            border: 1px solid rgba(148, 163, 184, 0.14);
            border-radius: 10px;
            font-size: 0.82rem;
            line-height: 1.5;
        }

        .badge-pill {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 999px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            font-weight: 700;
            margin-right: 5px;
        }

        .badge-resolved {
            background: rgba(16, 185, 129, 0.14);
            color: #34d399;
            border: 1px solid rgba(16, 185, 129, 0.35);
        }

        .badge-progress {
            background: rgba(251, 191, 36, 0.14);
            color: #fbbf24;
            border: 1px solid rgba(251, 191, 36, 0.35);
        }

        .badge-tba {
            background: rgba(217, 70, 239, 0.14);
            color: #f0abfc;
            border: 1px solid rgba(217, 70, 239, 0.35);
        }

        /* Form Controls */
        .stTextArea textarea, .stTextInput input {
            background-color: #080d19 !important;
            color: #f1f5f9 !important;
            border: 1px solid rgba(148, 163, 184, 0.2) !important;
            border-radius: 10px !important;
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.83rem !important;
        }

        .stTextArea textarea:focus, .stTextInput input:focus {
            border-color: #6366f1 !important;
            box-shadow: 0 0 0 2px rgba(99, 102, 241, 0.22) !important;
        }

        /* Output Terminal */
        [data-testid="stCodeBlock"] pre {
            background-color: #060912 !important;
            border: 1px solid rgba(129, 140, 248, 0.24) !important;
            border-radius: 12px !important;
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.8rem !important;
            line-height: 1.6 !important;
            color: #e2e8f0 !important;
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
        }

        /* Action Buttons */
        div.stButton > button {
            border-radius: 9px !important;
            font-weight: 600 !important;
            font-size: 0.81rem !important;
            border: 1px solid rgba(148, 163, 184, 0.18) !important;
            background: rgba(15, 23, 42, 0.88) !important;
            color: #e2e8f0 !important;
            transition: all 0.16s ease !important;
        }

        div.stButton > button:hover {
            border-color: rgba(129, 140, 248, 0.5) !important;
            background: rgba(30, 41, 59, 0.95) !important;
            transform: translateY(-1px);
        }

        div.stButton > button[kind="primary"] {
            background: linear-gradient(135deg, #4f46e5 0%, #0284c7 100%) !important;
            color: #ffffff !important;
            font-weight: 700 !important;
            font-size: 0.88rem !important;
            letter-spacing: 0.01em;
            border: 1px solid rgba(165, 180, 252, 0.4) !important;
            padding: 0.7rem 1.3rem !important;
            box-shadow: 0 10px 26px rgba(79, 70, 229, 0.35) !important;
        }

        div.stButton > button[kind="primary"]:hover {
            filter: brightness(1.08);
            box-shadow: 0 12px 30px rgba(2, 132, 199, 0.42) !important;
        }

        [data-testid="stDownloadButton"] > button {
            border-radius: 9px !important;
            font-weight: 600 !important;
            font-size: 0.81rem !important;
            background: rgba(15, 23, 42, 0.88) !important;
            border: 1px solid rgba(148, 163, 184, 0.18) !important;
            color: #e2e8f0 !important;
        }

        [data-testid="stExpander"] {
            background: rgba(13, 20, 38, 0.85) !important;
            border: 1px solid rgba(148, 163, 184, 0.15) !important;
            border-radius: 12px !important;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


def load_history() -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_history_list(history: list[dict]):
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")


def save_history_entry(entry: dict) -> list[dict]:
    history = load_history()
    history.insert(0, entry)
    save_history_list(history)
    return history


def delete_history_entry(index: int) -> list[dict]:
    history = load_history()
    if 0 <= index < len(history):
        history.pop(index)
        save_history_list(history)
    return history


def clear_all_history() -> list[dict]:
    save_history_list([])
    return []


def get_used_rooms_today(team: str, today_str: str) -> set[str]:
    used = set()
    for item in load_history():
        if item.get("date") == today_str and item.get("team") == team:
            room = (item.get("teams_room") or "").strip()
            if room:
                used.add(room)
    return used


def pick_random_unused_room(team: str, today_str: str) -> str:
    pool = TEAMS_ROOM_POOL.get(team, [])
    if not pool:
        return ""
    used = get_used_rooms_today(team, today_str)
    unused = [r for r in pool if r not in used]
    candidates = unused if unused else pool
    return random.choice(candidates)


def _extract_report_status(report_text: str) -> str:
    m = re.search(r"^\s*Incident Status\s*:\s*(.+)$", report_text or "", re.MULTILINE | re.IGNORECASE)
    if not m:
        return "IN PROGRESS"
    val = m.group(1).strip().upper()
    return "RESOLVED" if "RESOLVED" in val else "IN PROGRESS"


def _is_report_rca_tba(report_text: str) -> bool:
    m = re.search(r"^\s*RCA\s*:\s*(.+)$", report_text or "", re.MULTILINE | re.IGNORECASE)
    if not m:
        return False
    val = m.group(1).strip().upper()
    return val.startswith("TBA")


def _build_dot_bar_html(count: int, max_val: int, total_reports: int, active_class: str, total_dots: int = 10) -> str:
    if total_reports <= 0 or count <= 0:
        lit_dots = 0
    else:
        lit_dots = max(1, min(total_dots, round((count / max(max_val, 1)) * total_dots)))
    dots = []
    for i in range(total_dots):
        cls = f"dot-pill {active_class}" if i < lit_dots else "dot-pill"
        dots.append(f'<span class="{cls}"></span>')
    return "".join(dots)


def compute_history_analytics(history_items: list[dict], today_str: str) -> dict:
    total = len(history_items)
    today_count = sum(1 for it in history_items if it.get("date") == today_str)
    resolved_count = 0
    tba_count = 0
    team_counts = {"DLO": 0, "DVO": 0, "DTO": 0}
    domain_counts = {"DTO": 0, "DVO": 0, "DLO": 0}

    for it in history_items:
        rep = it.get("report", "")
        if _extract_report_status(rep) == "RESOLVED":
            resolved_count += 1
        if _is_report_rca_tba(rep):
            tba_count += 1

        tm = (it.get("team") or "").strip().upper()
        if tm in team_counts:
            team_counts[tm] += 1

        fq = (it.get("job_frequency") or "").strip().lower()
        combined_text = f"{it.get('title', '')} {rep} {fq}".lower()

        is_dto = (tm == "DTO") or bool(re.search(r"\b(informatica|cloudera|kafka|dto)\b", combined_text))
        is_dvo = (tm == "DVO") or bool(re.search(r"\b(tableau|brisim|datahub|microservice|dvo)\b", combined_text))
        is_dlo = (tm == "DLO") or (fq in {"daily", "monthly"}) or bool(re.search(r"\b(daily|monthly|dly|mth|job|dlo)\b", combined_text))

        if is_dto:
            domain_counts["DTO"] += 1
        if is_dvo:
            domain_counts["DVO"] += 1
        if is_dlo:
            domain_counts["DLO"] += 1

    in_progress_count = max(total - resolved_count, 0)
    return {
        "total": total,
        "today_count": today_count,
        "resolved_count": resolved_count,
        "in_progress_count": in_progress_count,
        "tba_count": tba_count,
        "team_counts": team_counts,
        "domain_counts": domain_counts,
    }


if "active_workspace" not in st.session_state:
    st.session_state.active_workspace = "Incident Studio"
if "raw_points_input" not in st.session_state:
    st.session_state.raw_points_input = ""
if "point_timestamps" not in st.session_state:
    st.session_state.point_timestamps = {}
if "generated_output" not in st.session_state:
    st.session_state.generated_output = ""
if "use_detected_time" not in st.session_state:
    st.session_state.use_detected_time = True
if "selected_severity" not in st.session_state:
    st.session_state.selected_severity = "Otomatis"
if "mark_resolved" not in st.session_state:
    st.session_state.mark_resolved = False
if "issue_team" not in st.session_state:
    st.session_state.issue_team = "DLO"
if "job_frequency" not in st.session_state:
    st.session_state.job_frequency = "Tidak Ditampilkan"
if "assigned_teams_room" not in st.session_state:
    st.session_state.assigned_teams_room = ""
if "last_room_team" not in st.session_state:
    st.session_state.last_room_team = ""
if "confirm_delete_idx" not in st.session_state:
    st.session_state.confirm_delete_idx = None
if "confirm_clear_all" not in st.session_state:
    st.session_state.confirm_clear_all = False


def _point_key(index: int, line: str) -> str:
    clean = line.lstrip("-").strip()
    prefix = clean[:28] if clean else f"poin_{index}"
    return f"p{index}:{prefix}"


def sync_point_timestamps(text: str | None = None):
    current_text = st.session_state.get("raw_points_input", "") if text is None else text
    now_str = now_wib_str("%d/%m/%Y %H:%M")
    lines = current_text.splitlines()
    updated_map = {}

    point_idx = 0
    for line in lines:
        if line.lstrip().startswith("-"):
            point_idx += 1
            key = _point_key(point_idx, line)
            if line in st.session_state.point_timestamps:
                updated_map[key] = st.session_state.point_timestamps[line]
            elif key in st.session_state.point_timestamps:
                updated_map[key] = st.session_state.point_timestamps[key]
            else:
                updated_map[key] = now_str

    st.session_state.point_timestamps = updated_map


def get_point_recap(text: str, use_detected_time: bool) -> list[tuple[int, str, str]]:
    now_str = now_wib_str("%d/%m/%Y %H:%M")
    today_zero_str = today_wib_zero_str()
    recap = []
    point_idx = 0

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("-"):
            point_idx += 1
            key = _point_key(point_idx, line)
            if use_detected_time:
                ts = st.session_state.point_timestamps.get(key, now_str)
            else:
                ts = today_zero_str
            content = stripped.lstrip("-").strip()
            short_content = content if len(content) <= 90 else content[:87] + "..."
            recap.append((point_idx, ts, short_content))

    return recap


def build_title_prefix(team: str, job_freq: str) -> str:
    freq_map = {"Daily": "[DLY]", "Monthly": "[MTH]"}
    freq_tag = freq_map.get(job_freq, "")
    return f"[{team}] {freq_tag}".strip()


def build_points_payload(
    raw_points: str,
    use_detected_time: bool,
    selected_severity: str,
    mark_resolved: bool,
    issue_team: str,
    job_frequency: str,
    teams_room: str,
    attendence_teams: list[str],
    impact_deployment: bool,
    ba_confluence_link: str,
) -> str:
    now_str = now_wib_str("%d/%m/%Y %H:%M")
    today_zero_str = today_wib_zero_str()
    result_lines = []
    point_idx = 0

    for line in raw_points.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("-"):
            point_idx += 1
            key = _point_key(point_idx, line)
            if use_detected_time:
                ts = st.session_state.point_timestamps.get(key, now_str)
                result_lines.append(f"{stripped} [Waktu catat: {ts}]")
            else:
                result_lines.append(f"{stripped} [Waktu default: {today_zero_str}]")
        else:
            result_lines.append(stripped)

    result_lines.append(f"[Metadata Tim Issue: {issue_team}]")
    result_lines.append(f"[Metadata Awalan Judul: {build_title_prefix(issue_team, job_frequency)}]")

    if job_frequency == "Daily":
        result_lines.append("[Metadata Frekuensi Job: DLY]")
    elif job_frequency == "Monthly":
        result_lines.append("[Metadata Frekuensi Job: MTH]")

    if teams_room:
        result_lines.append(f"[Metadata Link Teams Terpilih: {teams_room}]")

    if attendence_teams:
        result_lines.append(f"[Metadata Attendence Checklist: {', '.join(attendence_teams)}]")

    if selected_severity != "Otomatis":
        result_lines.append(f"[Metadata Severity Pilihan: {selected_severity}]")

    if mark_resolved:
        resolved_ts = now_str if use_detected_time else today_zero_str
        result_lines.append(f"[Metadata Status: RESOLVED | Waktu Resolved: {resolved_ts}]")

    if impact_deployment:
        result_lines.append("[Metadata Impact Deployment: Ya]")
        if ba_confluence_link.strip():
            result_lines.append(f"[Metadata Link BA Confluence: {ba_confluence_link.strip()}]")

    return "\n".join(result_lines)


today_str = now_wib_str("%d/%m/%Y")
history_items = load_history()
history_count = len(history_items)

st.markdown(
    f"""
    <div class="cmd-topbar">
        <div class="cmd-brand">
            <div class="cmd-crest">⚡</div>
            <div>
                <div class="cmd-eyebrow">Enterprise Operations Suite</div>
                <h1 class="cmd-title">Incident Command Studio</h1>
                <p class="cmd-subtitle">Automated Technical Incident Reporting &amp; Operational Chronology Engine</p>
            </div>
        </div>
        <div class="cmd-telemetry">
            <span class="cmd-chip cmd-chip-tier">◆ ENTERPRISE EDITION</span>
            <span class="cmd-chip cmd-chip-active">● LIVE</span>
            <span class="cmd-chip">{today_str}</span>
            <span class="cmd-chip">{history_count} ARCHIVED</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

nav_cols = st.columns([1.15, 1.15, 2.7])
with nav_cols[0]:
    if st.button("⚡ Incident Studio", use_container_width=True):
        st.session_state.active_workspace = "Incident Studio"
        st.rerun()
with nav_cols[1]:
    if st.button(f"📊 Analytics & Archive ({history_count})", use_container_width=True):
        st.session_state.active_workspace = "Analytics & Archive"
        st.rerun()
with nav_cols[2]:
    st.caption(f"Workspace aktif: **{st.session_state.active_workspace}** · Zona waktu: **WIB (Asia/Jakarta)**")

if st.session_state.active_workspace == "Incident Studio":
    col_left, col_right = st.columns([1.08, 1.02], gap="large")

    with col_left:
        st.markdown(
            """
            <div class="pane-banner">
                <h2 class="pane-heading">Incident Parameters &amp; Raw Notes</h2>
                <span class="pane-tag">Input Console</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        mode = st.radio("Mode Laporan", ["CREATE", "UPDATE"], horizontal=True)

        st.markdown('<div class="field-label">Tim Utama Issue (Divisi DLO / DVO / DTO)</div>', unsafe_allow_html=True)
        issue_team = st.radio(
            "Tim Utama Issue",
            ["DLO", "DVO", "DTO"],
            key="issue_team",
            horizontal=True,
            label_visibility="collapsed",
        )

        if st.session_state.last_room_team != issue_team or not st.session_state.assigned_teams_room:
            st.session_state.assigned_teams_room = pick_random_unused_room(issue_team, today_str)
            st.session_state.last_room_team = issue_team

        room_cols = st.columns([4.2, 1.2])
        with room_cols[0]:
            st.markdown(
                f'<div class="routing-card"><b>Title Prefix ({issue_team}):</b> <code>{build_title_prefix(issue_team, st.session_state.job_frequency)}</code><br/>'
                f'<b>Teams Room:</b> <code>{st.session_state.assigned_teams_room}</code></div>',
                unsafe_allow_html=True,
            )
        with room_cols[1]:
            if st.button("🎲 Acak Ulang", use_container_width=True):
                st.session_state.assigned_teams_room = pick_random_unused_room(issue_team, today_str)
                st.rerun()

        st.markdown('<div class="field-label">Jenis Job (Opsional)</div>', unsafe_allow_html=True)
        job_frequency = st.radio(
            "Jenis Job",
            ["Tidak Ditampilkan", "Daily", "Monthly"],
            key="job_frequency",
            horizontal=True,
            label_visibility="collapsed",
        )

        st.markdown('<div class="field-label">Attendence Team</div>', unsafe_allow_html=True)
        att_cols = st.columns(3)
        attendence_teams = []
        with att_cols[0]:
            if st.checkbox("DVO", value=(issue_team == "DVO"), key="att_dvo"):
                attendence_teams.append("DVO")
        with att_cols[1]:
            if st.checkbox("DTO", value=(issue_team == "DTO"), key="att_dto"):
                attendence_teams.append("DTO")
        with att_cols[2]:
            if st.checkbox("DLO", value=(issue_team == "DLO"), key="att_dlo"):
                attendence_teams.append("DLO")

        impact_deployment = st.checkbox("Impact Deployment", key="impact_deployment")
        ba_confluence_link = ""
        if impact_deployment:
            ba_confluence_link = st.text_input(
                "Link BA Deployment (Confluence)",
                key="ba_confluence_link",
                placeholder="https://confluence.../BA-Deployment-...",
            )

        opt_cols = st.columns([1.25, 0.75])
        with opt_cols[0]:
            use_detected_time = st.toggle(
                "Detected Time Kronologi saat Mengetik",
                key="use_detected_time",
                help="Aktifkan untuk memakai waktu saat tiap poin '-' diketik; matikan agar memakai tanggal hari ini dengan jam 00:00.",
            )
        with opt_cols[1]:
            mark_resolved = st.toggle(
                "Tandai RESOLVED",
                key="mark_resolved",
                help="Aktifkan jika incident sudah selesai ditangani.",
            )

        st.markdown('<div class="field-label">Incident Severity</div>', unsafe_allow_html=True)
        selected_severity = st.radio(
            "Severity",
            ["Otomatis", "P1 (Critical)", "P2 (High)", "P3 (Medium)"],
            key="selected_severity",
            horizontal=True,
            label_visibility="collapsed",
        )

        if mode == "CREATE":
            st.info("Mode **CREATE**: Susun laporan incident baru dari poin temuan mentah.", icon="🆕")
        else:
            st.warning("Mode **UPDATE**: Gabungkan dan perbarui incident yang sedang berjalan.", icon="🔄")

        sample_cols = st.columns(3)
        with sample_cols[0]:
            if st.button("📌 Isi Contoh Poin", use_container_width=True):
                st.session_state.raw_points_input = (
                    "- Cloudera nemuin scm-agent lepas di 9 node\n"
                    "- diinfoin ke CPO dan RCO buat dicek bareng lewat teams\n"
                    "- CPO dan RCO cek infrastruktur dan konfirmasi aman semua\n"
                    "- restart cloudera-scm-agent dan kumpulin log buat tiket Cloudera Support"
                )
                sync_point_timestamps()
        with sample_cols[1]:
            if st.button("🔄 Cek Rekap Waktu", use_container_width=True):
                sync_point_timestamps()
        with sample_cols[2]:
            if st.button("🧹 Bersihkan Input", use_container_width=True):
                st.session_state.raw_points_input = ""
                st.session_state.point_timestamps = {}

        existing_incident = ""
        if mode == "UPDATE":
            existing_incident = st.text_area(
                "Incident Sebelumnya",
                height=160,
                placeholder="Tempelkan teks INCIDENT NOTIFICATION sebelumnya di sini...",
            )

        raw_points = st.text_area(
            "Poin Temuan / Data Incident",
            key="raw_points_input",
            on_change=sync_point_timestamps,
            height=220,
            placeholder=(
                "Ketik tiap poin diawali tanda '-' (contoh: - koordinasi sama CPO dan RCO...)\n"
                "Tim divisi (DVO/DTO/DLO) mengikuti checklist, dan kode tim 3 huruf kapital (seperti CPO, RCO, RER, CRO) otomatis masuk ke Attendence."
            ),
        )

        sync_point_timestamps(raw_points)
        recap_items = get_point_recap(raw_points, use_detected_time=use_detected_time)

        if recap_items:
            mode_badge = "Detected Time (ON)" if use_detected_time else "Default 00:00 (OFF)"
            recap_html = [
                f'<div class="recap-box"><div class="recap-header"><span>CHRONOLOGY TIMESTAMP RECAP ({len(recap_items)} PTS)</span><span>{mode_badge}</span></div>'
            ]
            for num, ts, short_txt in recap_items:
                recap_html.append(
                    f'<div class="recap-item">#{num} <span class="recap-time">[{ts}]</span> — {short_txt}</div>'
                )
            recap_html.append("</div>")
            st.markdown("".join(recap_html), unsafe_allow_html=True)
        else:
            st.caption("Tip: Ketik baris berawalan `- ` lalu tekan `Cmd/Ctrl + Enter` atau klik di luar kotak untuk melihat rekap waktu per poin.")

        generate_clicked = st.button("✨ Generate Incident Notification", type="primary", use_container_width=True)

    with col_right:
        st.markdown(
            """
            <div class="pane-banner pane-banner-right">
                <h2 class="pane-heading">Generated Incident Report</h2>
                <span class="pane-tag pane-tag-cyan">Output Preview</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if generate_clicked:
            sync_point_timestamps(raw_points)
            if not raw_points.strip() and not existing_incident.strip():
                st.warning("Silakan isi minimal satu poin temuan terlebih dahulu.", icon="⚠️")
            else:
                prepared_points = build_points_payload(
                    raw_points=raw_points,
                    use_detected_time=use_detected_time,
                    selected_severity=selected_severity,
                    mark_resolved=mark_resolved,
                    issue_team=issue_team,
                    job_frequency=job_frequency,
                    teams_room=st.session_state.assigned_teams_room,
                    attendence_teams=attendence_teams,
                    impact_deployment=impact_deployment,
                    ba_confluence_link=ba_confluence_link,
                )
                with st.spinner("Menyusun laporan INCIDENT NOTIFICATION..."):
                    try:
                        raw_report = generate_incident_notification(
                            raw_points=prepared_points,
                            existing_incident=existing_incident,
                            impact_deployment=impact_deployment,
                            ba_confluence_link=ba_confluence_link,
                        )
                        st.session_state.generated_output = format_report_header(raw_report, mark_resolved)
                        st.success("Laporan berhasil dibuat! Klik **Simpan ke History File** jika ingin menyimpannya.", icon="✅")
                    except Exception as e:
                        st.error(f"Gagal membuat laporan: {e}", icon="❌")

        if st.session_state.generated_output:
            displayed_output = format_report_header(st.session_state.generated_output, mark_resolved)
            st.caption("Salin langsung dari pojok kanan atas blok laporan atau unduh file teks:")
            st.code(displayed_output, language="text")

            act_cols = st.columns(2)
            with act_cols[0]:
                if st.button("💾 Simpan ke History File", use_container_width=True):
                    first_line = next(
                        (ln.strip() for ln in displayed_output.splitlines() if ln.strip().startswith("Incident Name:")),
                        f"[{issue_team}] Incident {now_wib_str('%H:%M')}",
                    )
                    save_history_entry(
                        {
                            "saved_at": now_wib_str("%d/%m/%Y %H:%M:%S"),
                            "date": today_str,
                            "team": issue_team,
                            "job_frequency": job_frequency,
                            "teams_room": st.session_state.assigned_teams_room,
                            "title": first_line.replace("Incident Name:", "").strip(),
                            "report": displayed_output,
                        }
                    )
                    st.success("Tersimpan ke incident_history.json!", icon="💾")
                    st.rerun()
            with act_cols[1]:
                download_filename = "incident_report.txt" if mark_resolved else "incident_notification.txt"
                st.download_button(
                    label="⬇️ Unduh (.txt)",
                    data=displayed_output,
                    file_name=download_filename,
                    mime="text/plain",
                    use_container_width=True,
                )
        else:
            st.info("Hasil laporan akan tampil di sini setelah kamu klik **Generate Incident Notification**.", icon="💡")

        history_items = load_history()
        with st.expander(f"📚 Incident Archive ({len(history_items)} tersimpan)", expanded=bool(history_items)):
            if not history_items:
                st.caption("Belum ada incident yang disimpan ke file history.")
            else:
                if st.session_state.confirm_clear_all:
                    st.warning("Yakin ingin menghapus seluruh riwayat incident yang tersimpan?", icon="⚠️")
                    clr_cols = st.columns(2)
                    with clr_cols[0]:
                        if st.button("Ya, Hapus Semua", key="confirm_clear_yes", use_container_width=True):
                            clear_all_history()
                            st.session_state.confirm_clear_all = False
                            st.session_state.confirm_delete_idx = None
                            st.rerun()
                    with clr_cols[1]:
                        if st.button("Batal", key="confirm_clear_no", use_container_width=True):
                            st.session_state.confirm_clear_all = False
                            st.rerun()
                else:
                    if st.button("🗑️ Hapus Semua Riwayat", key="btn_clear_all_history"):
                        st.session_state.confirm_clear_all = True
                        st.rerun()

                for idx, item in enumerate(history_items[:10]):
                    st.markdown(
                        f'<div class="archive-row"><b>#{idx + 1}. {item.get("title", "Incident")}</b><br/>'
                        f'<span style="color:#94a3b8;">Tanggal: <code>{item.get("date", "-")}</code> · Tim: <code>{item.get("team", "-")}</code> · Room: <code>{item.get("teams_room", "-")}</code></span></div>',
                        unsafe_allow_html=True,
                    )
                    row_btns = st.columns([2, 1])
                    with row_btns[0]:
                        if st.button(f"Muat Laporan #{idx + 1}", key=f"load_hist_{idx}", use_container_width=True):
                            st.session_state.generated_output = item.get("report", "")
                            st.rerun()
                    with row_btns[1]:
                        if st.button("🗑️ Hapus", key=f"del_hist_{idx}", use_container_width=True):
                            st.session_state.confirm_delete_idx = idx
                            st.rerun()

                    if st.session_state.confirm_delete_idx == idx:
                        st.caption(f"Konfirmasi hapus Incident #{idx + 1}?")
                        del_confirm_cols = st.columns(2)
                        with del_confirm_cols[0]:
                            if st.button("Konfirmasi Hapus", key=f"yes_del_{idx}", use_container_width=True):
                                delete_history_entry(idx)
                                st.session_state.confirm_delete_idx = None
                                st.rerun()
                        with del_confirm_cols[1]:
                            if st.button("Batal", key=f"no_del_{idx}", use_container_width=True):
                                st.session_state.confirm_delete_idx = None
                                st.rerun()

else:
    st.markdown(
        """
        <div class="pane-banner pane-banner-purple">
            <h2 class="pane-heading">Incident Analytics &amp; Searchable Archive</h2>
            <span class="pane-tag pane-tag-purple">Operational Insights</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    analytics = compute_history_analytics(history_items, today_str)
    kpi_cols = st.columns(4)
    with kpi_cols[0]:
        st.markdown(
            f"""
            <div class="kpi-card kpi-card-glow">
                <div class="kpi-label">Total Incident</div>
                <div class="kpi-value">{analytics["total"]}</div>
                <div class="kpi-sub">Hari ini (WIB): {analytics["today_count"]} laporan</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi_cols[1]:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Resolved vs In Progress</div>
                <div class="kpi-value">{analytics["resolved_count"]} / {analytics["in_progress_count"]}</div>
                <div class="kpi-sub">Selesai / Masih berjalan</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi_cols[2]:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">RCA Status TBA</div>
                <div class="kpi-value">{analytics["tba_count"]}</div>
                <div class="kpi-sub">Menunggu hasil investigasi</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi_cols[3]:
        top_team = max(analytics["team_counts"], key=analytics["team_counts"].get) if analytics["total"] else "-"
        top_team_val = analytics["team_counts"][top_team] if analytics["total"] else 0
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">Dominasi Tim Utama</div>
                <div class="kpi-value">{top_team}</div>
                <div class="kpi-sub">{top_team_val} dari {analytics["total"]} incident</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<br/>", unsafe_allow_html=True)

    chart_cols = st.columns(2, gap="large")
    max_team = max(max(analytics["team_counts"].values(), default=1), 1)

    with chart_cols[0]:
        team_parts = [
            '<div class="stat-panel">',
            '<div class="stat-panel-title"><span>Distribusi per Tim Utama</span><span>DLO · DVO · DTO</span></div>',
        ]
        team_desc = {
            "DLO": "Pipeline & Job Operation",
            "DVO": "Data Service & BI Operation",
            "DTO": "Platform, DB & Partner Support",
        }
        for tm in ["DLO", "DVO", "DTO"]:
            cnt = analytics["team_counts"][tm]
            dots_html = _build_dot_bar_html(cnt, max_team, analytics["total"], "dot-pill-purple")
            team_parts.append(
                f'<div class="dot-row">'
                f'<div class="dot-label-group"><div class="dot-title">{tm}</div><div class="dot-sub">{team_desc[tm]}</div></div>'
                f'<div class="dot-track">{dots_html}</div>'
                f'<div class="dot-count">{cnt} incident</div>'
                f'</div>'
            )
        team_parts.append("</div>")
        st.markdown("".join(team_parts), unsafe_allow_html=True)

    max_domain = max(max(analytics["domain_counts"].values(), default=1), 1)

    with chart_cols[1]:
        domain_parts = [
            '<div class="stat-panel">',
            '<div class="stat-panel-title"><span>Peta Domain &amp; Layanan</span><span>DTO · DVO · DLO</span></div>',
        ]
        domain_meta = [
            ("DTO", "DTO · Informatica · Cloudera · Kafka", "Platform, DB & Partner Stack"),
            ("DVO", "DVO · Tableau · BRISIM · Datahub", "Microservice & Reporting"),
            ("DLO", "DLO · Job Daily · Monthly", "Scheduled & Batch Pipelines"),
        ]
        for key_code, d_title, d_sub in domain_meta:
            cnt = analytics["domain_counts"][key_code]
            dots_html = _build_dot_bar_html(cnt, max_domain, analytics["total"], "dot-pill-cyan")
            domain_parts.append(
                f'<div class="dot-row">'
                f'<div class="dot-label-group"><div class="dot-title">{d_title}</div><div class="dot-sub">{d_sub}</div></div>'
                f'<div class="dot-track">{dots_html}</div>'
                f'<div class="dot-count">{cnt} incident</div>'
                f'</div>'
            )
        domain_parts.append("</div>")
        st.markdown("".join(domain_parts), unsafe_allow_html=True)

    st.markdown(
        """
        <div class="pane-banner">
            <h2 class="pane-heading">Search &amp; Filter Incident Archive</h2>
            <span class="pane-tag">Quick Lookup</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    filter_cols = st.columns([2.2, 1.0, 1.0, 1.0])
    with filter_cols[0]:
        search_query = st.text_input(
            "Cari Incident",
            placeholder="Cari judul, nama job, server/node, tiket IRIS, atau isi laporan...",
            label_visibility="collapsed",
        )
    with filter_cols[1]:
        filter_team = st.selectbox("Filter Tim", ["Semua Tim", "DLO", "DVO", "DTO"], label_visibility="collapsed")
    with filter_cols[2]:
        filter_status = st.selectbox("Filter Status", ["Semua Status", "RESOLVED", "IN PROGRESS"], label_visibility="collapsed")
    with filter_cols[3]:
        filter_rca = st.selectbox("Filter RCA", ["Semua RCA", "RCA TBA"], label_visibility="collapsed")

    q_lower = (search_query or "").strip().lower()
    filtered_entries: list[tuple[int, dict]] = []
    for orig_idx, item in enumerate(history_items):
        rep_text = item.get("report", "")
        st_val = _extract_report_status(rep_text)
        is_tba = _is_report_rca_tba(rep_text)
        tm_val = (item.get("team") or "").strip().upper()

        if filter_team != "Semua Tim" and tm_val != filter_team:
            continue
        if filter_status != "Semua Status" and st_val != filter_status:
            continue
        if filter_rca == "RCA TBA" and not is_tba:
            continue

        haystack = " ".join(
            [
                str(item.get("title", "")),
                str(item.get("date", "")),
                str(item.get("saved_at", "")),
                str(item.get("team", "")),
                str(item.get("job_frequency", "")),
                str(item.get("teams_room", "")),
                rep_text,
            ]
        ).lower()
        if q_lower and q_lower not in haystack:
            continue

        filtered_entries.append((orig_idx, item))

    if history_items and not filtered_entries:
        st.warning("Tidak ada incident yang cocok dengan kata kunci atau filter yang dipilih.", icon="🔍")
    elif filtered_entries:
        st.caption(f"Menampilkan **{len(filtered_entries)}** dari **{len(history_items)}** laporan tersimpan.")
        for orig_idx, item in filtered_entries:
            rep_text = item.get("report", "")
            st_val = _extract_report_status(rep_text)
            is_tba = _is_report_rca_tba(rep_text)
            status_badge = (
                '<span class="badge-pill badge-resolved">RESOLVED</span>'
                if st_val == "RESOLVED"
                else '<span class="badge-pill badge-progress">IN PROGRESS</span>'
            )
            tba_badge = '<span class="badge-pill badge-tba">RCA: TBA</span>' if is_tba else ""

            st.markdown(
                f"""
                <div class="archive-row">
                    <div>{status_badge}{tba_badge} <b>{item.get("title", "Incident")}</b></div>
                    <div style="color:#94a3b8; margin-top:4px;">
                        Tanggal: <code>{item.get("date", "-")}</code> ·
                        Disimpan: <code>{item.get("saved_at", "-")}</code> ·
                        Tim: <code>{item.get("team", "-")}</code> ·
                        Job: <code>{item.get("job_frequency", "Tidak Ditampilkan")}</code>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            with st.expander(f"Lihat Isi Laporan · {item.get('title', 'Incident')}", expanded=False):
                st.code(rep_text, language="text")
                act_row = st.columns([1.4, 1.4, 1.0])
                with act_row[0]:
                    if st.button("📥 Muat ke Studio", key=f"dash_load_{orig_idx}", use_container_width=True):
                        st.session_state.generated_output = rep_text
                        st.session_state.active_workspace = "Incident Studio"
                        st.rerun()
                with act_row[1]:
                    st.download_button(
                        label="⬇️ Unduh (.txt)",
                        data=rep_text,
                        file_name=f"incident_{orig_idx + 1}.txt",
                        mime="text/plain",
                        key=f"dash_dl_{orig_idx}",
                        use_container_width=True,
                    )
                with act_row[2]:
                    if st.button("🗑️ Hapus", key=f"dash_del_{orig_idx}", use_container_width=True):
                        delete_history_entry(orig_idx)
                        st.rerun()
