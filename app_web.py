from datetime import datetime
import json
import math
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


def normalize_resolved_timestamp(raw_val: str, mode: str, captured_ts: str) -> str:
    """Normalisasi timestamp Incident Resolved berdasarkan mode Auto atau Manual."""
    if mode == "Auto (Waktu Saat Ini)":
        return now_wib_str("%d/%m/%Y %H:%M")

    val = (raw_val or "").strip()
    if not val:
        return captured_ts or now_wib_str("%d/%m/%Y %H:%M")

    if re.fullmatch(r"\d{1,2}:\d{2}", val):
        parts = val.split(":")
        hh = int(parts[0])
        mm = int(parts[1])
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{now_wib_str('%d/%m/%Y')} {hh:02d}:{mm:02d}"

    try:
        parsed = datetime.strptime(val, "%d/%m/%Y %H:%M")
        return parsed.strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return val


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
    page_title="NexusOps · Unified Incident & Ops Intelligence",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

        :root {
            --bg-obsidian: #050814;
            --bg-elevated: #0b1124;
            --bg-surface: rgba(13, 20, 42, 0.78);
            --border-subtle: rgba(139, 92, 246, 0.22);
            --border-cyan: rgba(34, 211, 238, 0.34);
            --text-primary: #f8fafc;
            --text-secondary: #94a3b8;
            --accent-purple: #8b5cf6;
            --accent-indigo: #6366f1;
            --accent-cyan: #22d3ee;
            --accent-pink: #ec4899;
            --accent-emerald: #10b981;
        }

        html, body, .stApp {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            background-color: var(--bg-obsidian);
            color: var(--text-primary);
        }

        .stApp {
            background:
                radial-gradient(circle at 14% 4%, rgba(139, 92, 246, 0.22), transparent 38%),
                radial-gradient(circle at 86% 6%, rgba(34, 211, 238, 0.16), transparent 36%),
                radial-gradient(circle at 52% 92%, rgba(236, 72, 153, 0.12), transparent 42%),
                linear-gradient(180deg, #050814 0%, #070d1f 50%, #050814 100%);
        }


        /* Sembunyikan toolbar/dekorasi tanpa membuat kotak hitam di atas atau menyembunyikan tombol sidebar */
        header[data-testid="stHeader"] {
            background: transparent !important;
            background-color: transparent !important;
        }
        [data-testid="stToolbar"],
        [data-testid="stDecoration"],
        [data-testid="stStatusWidget"] {
            display: none !important;
            visibility: hidden !important;
        }

        .block-container {
            zoom: 0.80;
            padding-top: 0.9rem !important;
            padding-bottom: 1.4rem !important;
            max-width: 100% !important;
        }
        [data-testid="stSidebar"] > div:first-child {
            zoom: 0.85;
        }
        /* Match expander header style to sidebar navigation buttons */
        [data-testid="stSidebar"] [data-testid="stExpander"],
        [data-testid="stSidebar"] [data-testid="stExpander"] > details {
            background: transparent !important;
            background-color: transparent !important;
            border: none !important;
            box-shadow: none !important;
            padding: 0 !important;
            margin: 0 !important;
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] summary {
            position: relative !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            width: 100% !important;
            min-height: 41px !important;
            height: 41px !important;
            padding: 0 0.92rem !important;
            border-radius: 11px !important;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.77rem !important;
            line-height: 1.2 !important;
            background: rgba(15, 23, 42, 0.78) !important;
            border: 1px solid rgba(148, 163, 184, 0.18) !important;
            color: #cbd5e1 !important;
            margin-bottom: 5px !important;
            box-sizing: border-box !important;
            box-shadow: none !important;
            outline: none !important;
            transition: all 0.2s ease !important;
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] summary > span:first-child {
            position: absolute !important;
            left: 12px !important;
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] summary:hover {
            background: linear-gradient(90deg, rgba(124, 58, 237, 0.28) 0%, rgba(6, 182, 212, 0.18) 100%) !important;
            border-color: rgba(139, 92, 246, 0.55) !important;
            color: #ffffff !important;
            transform: translateX(2px);
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] summary p {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.77rem !important;
            text-align: center !important;
            width: 100% !important;
            margin: 0 !important;
        }


        /* Sidebar Cyber-Glass Navigation: selalu terbuka */
        [data-testid="stSidebar"],
        [data-testid="stSidebar"][aria-expanded="false"] {
            display: flex !important;
            visibility: visible !important;
            opacity: 1 !important;
            transform: none !important;
            min-width: 280px !important;
            width: 280px !important;
        }
        [data-testid="stSidebarCollapsedControl"],
        [data-testid="collapsedControl"] {
            display: none !important;
        }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, rgba(10, 15, 34, 0.97) 0%, rgba(6, 10, 24, 0.99) 100%) !important;
            border-right: 1px solid rgba(139, 92, 246, 0.28) !important;
            box-shadow: 8px 0 36px rgba(0, 0, 0, 0.55);
        }

        [data-testid="stSidebar"] > div:first-child {
            padding-top: 1.3rem;
        }

        .sb-brand-card {
            background: linear-gradient(135deg, rgba(139, 92, 246, 0.24) 0%, rgba(34, 211, 238, 0.14) 100%);
            border: 1px solid rgba(139, 92, 246, 0.45);
            border-radius: 16px;
            padding: 15px 15px;
            margin-bottom: 14px;
            box-shadow: 0 10px 28px rgba(99, 102, 241, 0.22), inset 0 1px 0 rgba(255, 255, 255, 0.08);
        }

        .sb-brand-top {
            display: flex;
            align-items: center;
            gap: 11px;
        }

        .sb-logo {
            width: 40px;
            height: 40px;
            border-radius: 12px;
            background: linear-gradient(135deg, #7c3aed 0%, #3b82f6 52%, #06b6d4 100%);
            border: 1px solid rgba(255, 255, 255, 0.25);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.2rem;
            color: #ffffff;
            flex-shrink: 0;
            box-shadow: 0 0 22px rgba(124, 58, 237, 0.55);
        }

        .sb-brand-name {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 1.12rem;
            font-weight: 600;
            letter-spacing: -0.02em;
            color: #ffffff;
            line-height: 1.15;
        }

        .sb-brand-sub {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.62rem;
            color: #67e8f9;
            letter-spacing: 0.04em;
            margin-top: 3px;
            line-height: 1.3;
        }

        .sb-section-label {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.65rem;
            font-weight: 600;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            color: #818cf8;
            margin: 14px 0 8px 2px;
        }

        .sb-status-box {
            background: rgba(13, 20, 42, 0.88);
            border: 1px solid rgba(34, 211, 238, 0.24);
            border-radius: 14px;
            padding: 13px 14px;
            margin-top: 12px;
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.05);
        }

        .sb-box-header {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.64rem;
            font-weight: 600;
            letter-spacing: 0.1em;
            text-transform: uppercase;
            color: #a5b4fc;
            margin-bottom: 9px;
            padding-bottom: 6px;
            border-bottom: 1px solid rgba(148, 163, 184, 0.14);
        }

        .sb-status-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 0.75rem;
            color: #cbd5e1;
            margin-bottom: 7px;
        }

        .sb-status-row:last-child {
            margin-bottom: 0;
        }

        .sb-pill-live {
            display: inline-flex;
            align-items: center;
            gap: 5px;
            padding: 2px 9px;
            border-radius: 999px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.65rem;
            font-weight: 600;
            background: rgba(16, 185, 129, 0.16);
            border: 1px solid rgba(16, 185, 129, 0.42);
            color: #34d399;
        }

        .sb-pill-mode {
            display: inline-flex;
            align-items: center;
            padding: 2px 8px;
            border-radius: 6px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.67rem;
            font-weight: 600;
            background: rgba(139, 92, 246, 0.22);
            border: 1px solid rgba(139, 92, 246, 0.45);
            color: #ddd6fe;
        }

        .sb-pill-resolved {
            background: rgba(16, 185, 129, 0.18);
            border: 1px solid rgba(16, 185, 129, 0.42);
            color: #34d399;
        }

        .sb-pill-progress {
            background: rgba(251, 191, 36, 0.16);
            border: 1px solid rgba(251, 191, 36, 0.4);
            color: #fbbf24;
        }

        /* Sidebar Navigation & Quick Action Buttons */
        [data-testid="stSidebar"] div.stButton > button {
            width: 100%;
            min-height: 41px !important;
            height: 41px !important;
            justify-content: center !important;
            text-align: center !important;
            padding: 0 0.92rem !important;
            line-height: 1.2 !important;
            box-sizing: border-box !important;
            border-radius: 11px !important;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.77rem !important;
            background: rgba(15, 23, 42, 0.78) !important;
            border: 1px solid rgba(148, 163, 184, 0.18) !important;
            color: #cbd5e1 !important;
            margin-bottom: 5px !important;
            transition: all 0.2s ease !important;
        }

        [data-testid="stSidebar"] div.stButton > button:hover {
            background: linear-gradient(90deg, rgba(124, 58, 237, 0.28) 0%, rgba(6, 182, 212, 0.18) 100%) !important;
            border-color: rgba(139, 92, 246, 0.55) !important;
            color: #ffffff !important;
            transform: translateX(2px);
        }

        [data-testid="stSidebar"] div.stButton > button[kind="primary"] {
            background: linear-gradient(90deg, #7c3aed 0%, #4f46e5 55%, #06b6d4 100%) !important;
            border: 1px solid rgba(196, 181, 253, 0.55) !important;
            color: #ffffff !important;
            font-weight: 700 !important;
            box-shadow: 0 8px 24px rgba(124, 58, 237, 0.42) !important;
        }

        /* Top Command Header */
        .cmd-topbar {
            position: relative;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 16px;
            background: linear-gradient(135deg, rgba(16, 23, 48, 0.92) 0%, rgba(10, 15, 32, 0.96) 60%, rgba(28, 18, 56, 0.92) 100%);
            border: 1px solid rgba(139, 92, 246, 0.3);
            border-radius: 18px;
            padding: 13px 18px;
            margin-bottom: 20px;
            box-shadow:
                0 20px 45px rgba(0, 0, 0, 0.5),
                0 0 32px rgba(99, 102, 241, 0.14),
                inset 0 1px 0 rgba(255, 255, 255, 0.08);
        }

        .cmd-brand {
            display: flex;
            align-items: center;
            gap: 15px;
        }

        .cmd-crest {
            width: 48px;
            height: 48px;
            border-radius: 14px;
            background: linear-gradient(135deg, #7c3aed 0%, #2563eb 52%, #06b6d4 100%);
            border: 1px solid rgba(255, 255, 255, 0.25);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.35rem;
            box-shadow: 0 0 26px rgba(124, 58, 237, 0.45);
        }

        .cmd-eyebrow {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            font-weight: 600;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            background: linear-gradient(90deg, #a78bfa, #38bdf8);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 2px;
        }

        .cmd-title {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 1.05rem;
            font-weight: 600;
            letter-spacing: -0.025em;
            color: #ffffff;
            margin: 0;
            line-height: 1.18;
        }

        .cmd-subtitle {
            font-size: 0.82rem;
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
            border-radius: 10px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.72rem;
            font-weight: 600;
            background: rgba(13, 20, 42, 0.88);
            border: 1px solid rgba(148, 163, 184, 0.18);
            color: #cbd5e1;
        }

        .cmd-chip-active {
            background: rgba(16, 185, 129, 0.12);
            border-color: rgba(16, 185, 129, 0.38);
            color: #34d399;
        }

        .cmd-chip-tier {
            background: linear-gradient(90deg, rgba(124, 58, 237, 0.24), rgba(6, 182, 212, 0.18));
            border-color: rgba(139, 92, 246, 0.45);
            color: #ddd6fe;
        }

        /* Section Banner */
        .pane-banner {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: linear-gradient(90deg, rgba(22, 29, 58, 0.94) 0%, rgba(12, 18, 38, 0.9) 100%);
            border: 1px solid rgba(139, 92, 246, 0.28);
            border-left: 4px solid #8b5cf6;
            border-radius: 14px;
            padding: 10px 14px;
            margin-bottom: 14px;
            box-shadow: 0 10px 26px rgba(0, 0, 0, 0.32);
        }

        .pane-banner-right {
            border-color: rgba(34, 211, 238, 0.28);
            border-left: 4px solid #22d3ee;
        }

        .pane-banner-purple {
            border-color: rgba(236, 72, 153, 0.3);
            border-left: 4px solid #ec4899;
        }

        .pane-heading {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 0.84rem;
            font-weight: 600;
            letter-spacing: -0.015em;
            color: #f8fafc;
            margin: 0;
        }

        .pane-tag {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            font-weight: 600;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: #c4b5fd;
            background: linear-gradient(90deg, rgba(124, 58, 237, 0.24), rgba(79, 70, 229, 0.18));
            border: 1px solid rgba(139, 92, 246, 0.4);
            padding: 4px 11px;
            border-radius: 8px;
            white-space: nowrap;
        }

        .pane-tag-cyan {
            color: #67e8f9;
            background: linear-gradient(90deg, rgba(6, 182, 212, 0.2), rgba(59, 130, 246, 0.16));
            border-color: rgba(34, 211, 238, 0.38);
        }

        .pane-tag-purple {
            color: #f9a8d4;
            background: linear-gradient(90deg, rgba(236, 72, 153, 0.22), rgba(139, 92, 246, 0.18));
            border-color: rgba(236, 72, 153, 0.4);
        }

        /* Modern Gradient Parameter Cards & Interactive Radio/Checkbox Pills */
        .param-group-card {
            background: linear-gradient(145deg, rgba(16, 24, 48, 0.88) 0%, rgba(10, 15, 32, 0.94) 100%);
            border: 1px solid rgba(139, 92, 246, 0.22);
            border-radius: 14px;
            padding: 12px 15px 10px 15px;
            margin-bottom: 12px;
            box-shadow: 0 8px 22px rgba(0, 0, 0, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.04);
        }

        .field-label {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 0.76rem;
            font-weight: 600;
            letter-spacing: 0.05em;
            text-transform: uppercase;
            color: #a5b4fc;
            margin-top: 2px;
            margin-bottom: 8px;
            display: flex;
            align-items: center;
            gap: 6px;
        }

        /* Gradient Pill Styling for Streamlit Radio Options */
        div[role="radiogroup"] {
            display: flex !important;
            flex-wrap: wrap !important;
            gap: 8px !important;
        }

        div[role="radiogroup"] > label {
            background: linear-gradient(135deg, rgba(18, 27, 54, 0.95) 0%, rgba(12, 18, 38, 0.95) 100%) !important;
            border: 1px solid rgba(148, 163, 184, 0.22) !important;
            border-radius: 11px !important;
            padding: 5px 11px !important;
            margin-right: 0 !important;
            cursor: pointer !important;
            transition: all 0.18s ease !important;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.22);
        }

        div[role="radiogroup"] > label:hover {
            border-color: rgba(34, 211, 238, 0.55) !important;
            background: linear-gradient(135deg, rgba(124, 58, 237, 0.24) 0%, rgba(6, 182, 212, 0.18) 100%) !important;
            transform: translateY(-1px);
        }

        div[role="radiogroup"] > label:has(input:checked) {
            background: linear-gradient(135deg, rgba(124, 58, 237, 0.36) 0%, rgba(37, 99, 235, 0.32) 55%, rgba(6, 182, 212, 0.28) 100%) !important;
            border: 1px solid rgba(34, 211, 238, 0.72) !important;
            box-shadow: 0 0 18px rgba(99, 102, 241, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.14) !important;
        }

        div[role="radiogroup"] > label p {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.76rem !important;
            color: #f1f5f9 !important;
        }

        /* Gradient Pill Styling for Checkboxes */
        [data-testid="stCheckbox"] > label {
            background: linear-gradient(135deg, rgba(18, 27, 54, 0.92) 0%, rgba(12, 18, 38, 0.92) 100%) !important;
            border: 1px solid rgba(148, 163, 184, 0.2) !important;
            border-radius: 11px !important;
            padding: 5px 10px !important;
            transition: all 0.18s ease !important;
        }

        [data-testid="stCheckbox"] > label:hover {
            border-color: rgba(139, 92, 246, 0.55) !important;
            background: linear-gradient(135deg, rgba(124, 58, 237, 0.22) 0%, rgba(6, 182, 212, 0.14) 100%) !important;
        }

        [data-testid="stCheckbox"] > label:has(input:checked) {
            background: linear-gradient(135deg, rgba(124, 58, 237, 0.32) 0%, rgba(6, 182, 212, 0.24) 100%) !important;
            border-color: rgba(167, 139, 250, 0.68) !important;
            box-shadow: 0 0 15px rgba(124, 58, 237, 0.28) !important;
        }

        .routing-card {
            background: linear-gradient(135deg, rgba(22, 28, 60, 0.95) 0%, rgba(11, 18, 40, 0.96) 100%);
            border: 1px solid rgba(34, 211, 238, 0.32);
            border-radius: 13px;
            padding: 12px 15px;
            margin-top: 4px;
            margin-bottom: 10px;
            font-size: 0.82rem;
            line-height: 1.7;
            color: #e2e8f0;
            box-shadow: 0 8px 20px rgba(0, 0, 0, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.06);
        }

        .routing-card code {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.77rem;
            color: #67e8f9;
            background: linear-gradient(90deg, rgba(6, 182, 212, 0.16), rgba(124, 58, 237, 0.16));
            border: 1px solid rgba(34, 211, 238, 0.32);
            padding: 2px 8px;
            border-radius: 6px;
        }

        /* Dashboard KPI & Pie Chart Cards */
        .kpi-card {
            background: linear-gradient(145deg, rgba(19, 27, 56, 0.95) 0%, rgba(10, 15, 32, 0.97) 100%);
            border: 1px solid rgba(139, 92, 246, 0.26);
            border-radius: 16px;
            padding: 13px 16px;
            box-shadow: 0 14px 30px rgba(0, 0, 0, 0.38), inset 0 1px 0 rgba(255, 255, 255, 0.06);
        }

        .kpi-card-glow {
            background: linear-gradient(145deg, rgba(88, 28, 135, 0.52) 0%, rgba(30, 27, 75, 0.94) 55%, rgba(10, 15, 32, 0.98) 100%);
            border: 1px solid rgba(236, 72, 153, 0.45);
            box-shadow: 0 14px 32px rgba(124, 58, 237, 0.25);
        }

        .kpi-label {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            font-weight: 600;
            letter-spacing: 0.09em;
            text-transform: uppercase;
            color: #a5b4fc;
            margin-bottom: 6px;
        }

        .kpi-value {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 1.38rem;
            font-weight: 600;
            color: #ffffff;
            line-height: 1.15;
        }

        .kpi-sub {
            font-size: 0.76rem;
            color: #cbd5e1;
            margin-top: 6px;
            font-family: 'JetBrains Mono', monospace;
        }

        .stat-panel {
            background: linear-gradient(160deg, rgba(17, 24, 50, 0.95) 0%, rgba(9, 14, 30, 0.98) 100%);
            border: 1px solid rgba(139, 92, 246, 0.25);
            border-radius: 16px;
            padding: 13px 16px;
            margin-bottom: 16px;
            box-shadow: 0 14px 32px rgba(0, 0, 0, 0.36), inset 0 1px 0 rgba(255, 255, 255, 0.05);
        }

        .stat-panel-title {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 0.95rem;
            font-weight: 600;
            color: #f8fafc;
            margin-bottom: 14px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .stat-panel-badge {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            color: #67e8f9;
            background: rgba(34, 211, 238, 0.12);
            border: 1px solid rgba(34, 211, 238, 0.28);
            padding: 3px 9px;
            border-radius: 999px;
        }

        .pie-layout {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 20px;
            flex-wrap: wrap;
        }

        .pie-svg-wrap {
            flex: 0 0 185px;
            display: flex;
            align-items: center;
            justify-content: center;
        }

        .pie-legend {
            flex: 1 1 220px;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }

        .legend-card {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            background: rgba(11, 17, 36, 0.9);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 11px;
            padding: 9px 12px;
        }

        .legend-left {
            display: flex;
            align-items: center;
            gap: 10px;
        }

        .legend-swatch {
            width: 12px;
            height: 12px;
            border-radius: 4px;
            flex-shrink: 0;
        }

        .legend-title {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 0.82rem;
            font-weight: 600;
            color: #f8fafc;
            line-height: 1.2;
        }

        .legend-sub {
            font-size: 0.7rem;
            color: #94a3b8;
        }

        .legend-metrics {
            text-align: right;
            font-family: 'JetBrains Mono', monospace;
            white-space: nowrap;
        }

        .legend-pct {
            font-size: 0.82rem;
            font-weight: 600;
            color: #ffffff;
        }

        .legend-val {
            font-size: 0.71rem;
            color: #67e8f9;
        }

        .recap-box {
            background: linear-gradient(180deg, rgba(12, 18, 38, 0.95) 0%, rgba(8, 13, 28, 0.98) 100%);
            border: 1px solid rgba(34, 211, 238, 0.24);
            border-radius: 13px;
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
            border-bottom: 1px solid rgba(148, 163, 184, 0.14);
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
            padding: 12px 15px;
            margin-top: 8px;
            margin-bottom: 6px;
            background: linear-gradient(135deg, rgba(15, 22, 46, 0.92) 0%, rgba(10, 15, 32, 0.96) 100%);
            border: 1px solid rgba(139, 92, 246, 0.2);
            border-radius: 12px;
            font-size: 0.83rem;
            line-height: 1.55;
        }

        .badge-pill {
            display: inline-block;
            padding: 2px 9px;
            border-radius: 999px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.68rem;
            font-weight: 600;
            margin-right: 5px;
        }

        .badge-resolved {
            background: rgba(16, 185, 129, 0.16);
            color: #34d399;
            border: 1px solid rgba(16, 185, 129, 0.4);
        }

        .badge-progress {
            background: rgba(251, 191, 36, 0.16);
            color: #fbbf24;
            border: 1px solid rgba(251, 191, 36, 0.4);
        }

        .badge-tba {
            background: rgba(236, 72, 153, 0.16);
            color: #f472b6;
            border: 1px solid rgba(236, 72, 153, 0.4);
        }

        /* Form Inputs */
        .stTextArea textarea, .stTextInput input {
            background: linear-gradient(180deg, #090f22 0%, #070c1b 100%) !important;
            color: #f1f5f9 !important;
            border: 1px solid rgba(139, 92, 246, 0.3) !important;
            border-radius: 12px !important;
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.77rem !important;
            box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.35);
        }

        .stTextArea textarea:focus, .stTextInput input:focus {
            border-color: #22d3ee !important;
            box-shadow: 0 0 0 2px rgba(34, 211, 238, 0.25), 0 0 18px rgba(124, 58, 237, 0.2) !important;
        }

        /* Output Terminal */
        [data-testid="stCodeBlock"] pre {
            background: linear-gradient(180deg, #070b18 0%, #050812 100%) !important;
            border: 1px solid rgba(34, 211, 238, 0.3) !important;
            border-radius: 14px !important;
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.75rem !important;
            line-height: 1.62 !important;
            color: #e2e8f0 !important;
            box-shadow: 0 10px 28px rgba(0, 0, 0, 0.4), inset 0 1px 0 rgba(255, 255, 255, 0.05);
        }

        /* Modern IT Gradient Action Buttons */
        div.stButton > button {
            border-radius: 11px !important;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.82rem !important;
            border: 1px solid rgba(139, 92, 246, 0.35) !important;
            background: linear-gradient(135deg, rgba(24, 33, 68, 0.94) 0%, rgba(14, 21, 46, 0.96) 100%) !important;
            color: #e2e8f0 !important;
            box-shadow: 0 6px 16px rgba(0, 0, 0, 0.3), inset 0 1px 0 rgba(255, 255, 255, 0.07) !important;
            transition: all 0.18s ease !important;
        }

        div.stButton > button:hover {
            border-color: #22d3ee !important;
            background: linear-gradient(135deg, rgba(124, 58, 237, 0.35) 0%, rgba(6, 182, 212, 0.28) 100%) !important;
            color: #ffffff !important;
            box-shadow: 0 8px 22px rgba(34, 211, 238, 0.25) !important;
            transform: translateY(-1px);
        }

        div.stButton > button[kind="primary"] {
            background: linear-gradient(90deg, #7c3aed 0%, #4f46e5 48%, #06b6d4 100%) !important;
            color: #ffffff !important;
            font-family: 'Space Grotesk', sans-serif !important;
            font-weight: 700 !important;
            font-size: 0.77rem !important;
            letter-spacing: 0.02em;
            border: 1px solid rgba(165, 243, 252, 0.55) !important;
            padding: 0.56rem 1.1rem !important;
            box-shadow: 0 12px 30px rgba(124, 58, 237, 0.42), 0 0 20px rgba(6, 182, 212, 0.28) !important;
        }

        div.stButton > button[kind="primary"]:hover {
            filter: brightness(1.1);
            box-shadow: 0 14px 34px rgba(6, 182, 212, 0.45) !important;
        }

        [data-testid="stDownloadButton"] > button {
            border-radius: 11px !important;
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.82rem !important;
            background: linear-gradient(135deg, rgba(24, 33, 68, 0.94) 0%, rgba(14, 21, 46, 0.96) 100%) !important;
            border: 1px solid rgba(34, 211, 238, 0.35) !important;
            color: #e2e8f0 !important;
        }

        [data-testid="stDownloadButton"] > button:hover {
            border-color: #22d3ee !important;
            background: linear-gradient(135deg, rgba(6, 182, 212, 0.28) 0%, rgba(124, 58, 237, 0.28) 100%) !important;
            color: #ffffff !important;
        }

        [data-testid="stExpander"] {
            background: linear-gradient(180deg, rgba(15, 22, 46, 0.9) 0%, rgba(10, 15, 32, 0.94) 100%) !important;
            border: 1px solid rgba(139, 92, 246, 0.24) !important;
            border-radius: 14px !important;
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] {
            background: transparent !important;
            border: none !important;
            border-radius: 0 !important;
        }

        /* Refined Neon Accent Hierarchy */
        .cmd-topbar {
            background: linear-gradient(125deg, rgba(16, 37, 96, 0.92) 0%, rgba(28, 22, 82, 0.92) 55%, rgba(62, 22, 86, 0.90) 100%) !important;
            border: 1px solid rgba(96, 165, 250, 0.42) !important;
            box-shadow: 0 14px 34px rgba(5, 10, 30, 0.6), 0 0 24px rgba(124, 58, 237, 0.22) !important;
        }
        .pane-banner {
            background: linear-gradient(90deg, rgba(18, 34, 82, 0.88) 0%, rgba(11, 17, 36, 0.92) 72%) !important;
            border: 1px solid rgba(96, 165, 250, 0.28) !important;
            border-left: 4px solid #38bdf8 !important;
        }
        .pane-banner-right {
            border-left: 4px solid #a855f7 !important;
        }
        .pane-banner-purple {
            border-left: 4px solid #ec4899 !important;
        }
        .param-group-card {
            background: rgba(10, 16, 34, 0.72) !important;
            border: 1px solid rgba(148, 163, 184, 0.16) !important;
            box-shadow: 0 6px 18px rgba(0, 0, 0, 0.24) !important;
        }
        div[role="radiogroup"] > label:has(input:checked),
        [data-testid="stCheckbox"] > label:has(input:checked) {
            background: linear-gradient(135deg, rgba(37, 99, 235, 0.45) 0%, rgba(124, 58, 237, 0.42) 60%, rgba(219, 39, 119, 0.35) 100%) !important;
            border: 1px solid rgba(125, 211, 252, 0.72) !important;
            box-shadow: 0 0 14px rgba(99, 102, 241, 0.32) !important;
        }
        div.stButton > button[kind="primary"] {
            background: linear-gradient(90deg, #2563eb 0%, #7c3aed 55%, #db2777 100%) !important;
            border: 1px solid rgba(147, 197, 253, 0.65) !important;
            color: #ffffff !important;
            box-shadow: 0 10px 26px rgba(79, 70, 229, 0.38), 0 0 18px rgba(219, 39, 119, 0.24) !important;
        }
        .kpi-card-glow {
            background: linear-gradient(145deg, rgba(37, 99, 235, 0.42) 0%, rgba(109, 40, 217, 0.45) 55%, rgba(190, 24, 93, 0.35) 100%) !important;
            border: 1px solid rgba(244, 114, 182, 0.52) !important;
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


def _build_donut_pie_svg(
    slices: list[tuple[str, int, str, str]],
    center_label: str,
) -> str:
    """Bangun SVG Donut/Pie Chart dengan persentase & total jumlah di tengah."""
    total_val = sum(max(item[1], 0) for item in slices)
    radius = 64
    circumference = 2 * math.pi * radius
    cx, cy = 90, 90

    if total_val <= 0:
        return f"""
        <svg width="180" height="180" viewBox="0 0 180 180">
            <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="rgba(148,163,184,0.18)" stroke-width="22" />
            <text x="{cx}" y="{cy - 4}" text-anchor="middle" fill="#ffffff" font-family="Space Grotesk, sans-serif" font-size="22" font-weight="700">0</text>
            <text x="{cx}" y="{cy + 15}" text-anchor="middle" fill="#94a3b8" font-family="JetBrains Mono, monospace" font-size="9" letter-spacing="1">{center_label}</text>
        </svg>
        """

    segments_svg = [
        f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="rgba(30,41,59,0.55)" stroke-width="22" />'
    ]
    cumulative = 0.0
    for label, val, color_hex, _sub in slices:
        if val <= 0:
            continue
        frac = val / total_val
        dash_len = frac * circumference
        gap_len = circumference - dash_len
        rotation = -90.0 + (cumulative * 360.0)
        segments_svg.append(
            f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" '
            f'stroke="{color_hex}" stroke-width="22" '
            f'stroke-dasharray="{dash_len:.2f} {gap_len:.2f}" '
            f'transform="rotate({rotation:.2f} {cx} {cy})" />'
        )
        cumulative += frac

    segments_svg.append(
        f'<text x="{cx}" y="{cy - 4}" text-anchor="middle" fill="#ffffff" font-family="Space Grotesk, sans-serif" font-size="23" font-weight="700">{total_val}</text>'
    )
    segments_svg.append(
        f'<text x="{cx}" y="{cy + 15}" text-anchor="middle" fill="#67e8f9" font-family="JetBrains Mono, monospace" font-size="9" font-weight="700" letter-spacing="1">{center_label}</text>'
    )

    return f'<svg width="180" height="180" viewBox="0 0 180 180">{"".join(segments_svg)}</svg>'


def _build_pie_panel_html(
    title: str,
    badge_text: str,
    center_label: str,
    slices: list[tuple[str, int, str, str]],
) -> str:
    total_val = sum(max(item[1], 0) for item in slices)
    svg_html = _build_donut_pie_svg(slices, center_label=center_label)
    legend_rows = []
    for label, val, color_hex, sub_desc in slices:
        pct = (val / total_val * 100.0) if total_val > 0 else 0.0
        legend_rows.append(
            f'<div class="legend-card">'
            f'<div class="legend-left">'
            f'<span class="legend-swatch" style="background:{color_hex}; box-shadow: 0 0 10px {color_hex};"></span>'
            f'<div><div class="legend-title">{label}</div><div class="legend-sub">{sub_desc}</div></div>'
            f'</div>'
            f'<div class="legend-metrics">'
            f'<div class="legend-pct">{pct:.1f}%</div>'
            f'<div class="legend-val">{val} incident</div>'
            f'</div>'
            f'</div>'
        )

    return (
        f'<div class="stat-panel">'
        f'<div class="stat-panel-title"><span>{title}</span><span class="stat-panel-badge">{badge_text}</span></div>'
        f'<div class="pie-layout">'
        f'<div class="pie-svg-wrap">{svg_html}</div>'
        f'<div class="pie-legend">{"".join(legend_rows)}</div>'
        f'</div>'
        f'</div>'
    )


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
if "mode_radio" not in st.session_state:
    st.session_state.mode_radio = "CREATE"
if "raw_points_input" not in st.session_state:
    st.session_state.raw_points_input = ""
if "existing_incident_input" not in st.session_state:
    st.session_state.existing_incident_input = ""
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
if "resolved_time_mode" not in st.session_state:
    st.session_state.resolved_time_mode = "Auto (Waktu Saat Ini)"
if "resolved_auto_ts" not in st.session_state:
    st.session_state.resolved_auto_ts = ""
if "resolved_manual_input" not in st.session_state:
    st.session_state.resolved_manual_input = ""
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

if "att_dlo" not in st.session_state:
    st.session_state.att_dlo = (st.session_state.issue_team == "DLO")
if "att_dvo" not in st.session_state:
    st.session_state.att_dvo = (st.session_state.issue_team == "DVO")
if "att_dto" not in st.session_state:
    st.session_state.att_dto = (st.session_state.issue_team == "DTO")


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


def apply_team_preset(team: str, today_str: str):
    """Set tim utama beserta default attendence & Teams room secara instan."""
    st.session_state.issue_team = team
    st.session_state.att_dlo = (team == "DLO")
    st.session_state.att_dvo = (team == "DVO")
    st.session_state.att_dto = (team == "DTO")
    st.session_state.assigned_teams_room = pick_random_unused_room(team, today_str)
    st.session_state.last_room_team = team
    st.session_state.active_workspace = "Incident Studio"


def build_points_payload(
    raw_points: str,
    use_detected_time: bool,
    selected_severity: str,
    mark_resolved: bool,
    resolved_ts: str,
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
        result_lines.append(f"[Metadata Status: RESOLVED | Waktu Resolved: {resolved_ts}]")

    if impact_deployment:
        result_lines.append("[Metadata Impact Deployment: Ya]")
        if ba_confluence_link.strip():
            result_lines.append(f"[Metadata Link BA Confluence: {ba_confluence_link.strip()}]")

    return "\n".join(result_lines)


today_str = now_wib_str("%d/%m/%Y")
history_items = load_history()
history_count = len(history_items)
analytics_summary = compute_history_analytics(history_items, today_str)

# Left Sidebar Navigation & Command Bar
with st.sidebar:
    st.markdown(
        """
        <div class="sb-brand-card">
            <div class="sb-brand-top">
                <div class="sb-logo">🛡️</div>
                <div>
                    <div class="sb-brand-name">NexusOps</div>
                    <div class="sb-brand-sub">Unified Incident &amp; Ops Intelligence</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="sb-section-label">Workspace Navigation</div>', unsafe_allow_html=True)

    is_studio_active = st.session_state.active_workspace == "Incident Studio"
    is_analytics_active = st.session_state.active_workspace == "Analytics & Archive"

    if st.button(
        "Incident Studio",
        key="sb_nav_studio",
        type="primary" if is_studio_active else "secondary",
        use_container_width=True,
    ):
        st.session_state.active_workspace = "Incident Studio"
        st.rerun()

    if st.button(
        f"Analytics & Archive ({history_count})",
        key="sb_nav_analytics",
        type="primary" if is_analytics_active else "secondary",
        use_container_width=True,
    ):
        st.session_state.active_workspace = "Analytics & Archive"
        st.rerun()

    with st.expander("Quick Actions", expanded=False):
        st.markdown('<div class="sb-section-label" style="margin-top:2px;">Quick Team Presets</div>', unsafe_allow_html=True)
        preset_cols = st.columns(3)
        with preset_cols[0]:
            if st.button(
                "DLO",
                key="sb_preset_dlo",
                type="primary" if st.session_state.issue_team == "DLO" else "secondary",
                use_container_width=True,
            ):
                apply_team_preset("DLO", today_str)
                st.rerun()
        with preset_cols[1]:
            if st.button(
                "DVO",
                key="sb_preset_dvo",
                type="primary" if st.session_state.issue_team == "DVO" else "secondary",
                use_container_width=True,
            ):
                apply_team_preset("DVO", today_str)
                st.rerun()
        with preset_cols[2]:
            if st.button(
                "DTO",
                key="sb_preset_dto",
                type="primary" if st.session_state.issue_team == "DTO" else "secondary",
                use_container_width=True,
            ):
                apply_team_preset("DTO", today_str)
                st.rerun()

        st.markdown('<div class="sb-section-label">Quick Actions</div>', unsafe_allow_html=True)
        if st.button(
            "📥  Muat Laporan Terakhir (Update)",
            key="sb_load_latest",
            disabled=(history_count == 0),
            use_container_width=True,
        ):
            latest_item = history_items[0]
            latest_rep = latest_item.get("report", "")
            st.session_state.generated_output = latest_rep
            st.session_state.existing_incident_input = latest_rep
            st.session_state.mode_radio = "UPDATE"
            if latest_item.get("team") in {"DLO", "DVO", "DTO"}:
                st.session_state.issue_team = latest_item.get("team")
            st.session_state.active_workspace = "Incident Studio"
            st.rerun()

        if st.button(
            "🧹  Reset Draft Poin",
            key="sb_reset_draft",
            use_container_width=True,
        ):
            st.session_state.raw_points_input = ""
            st.session_state.point_timestamps = {}
            st.session_state.existing_incident_input = ""
            st.session_state.active_workspace = "Incident Studio"
            st.rerun()

    active_mode_lbl = st.session_state.get("mode_radio", "CREATE")
    active_team_lbl = st.session_state.get("issue_team", "DLO")
    active_status_lbl = "RESOLVED" if st.session_state.get("mark_resolved", False) else "IN PROGRESS"
    status_pill_cls = "sb-pill-resolved" if active_status_lbl == "RESOLVED" else "sb-pill-progress"

    st.markdown(
        f"""
        <div class="sb-status-box">
            <div class="sb-box-header">Live Session Context</div>
            <div class="sb-status-row">
                <span>Mode Aktif</span>
                <span class="sb-pill-mode">{active_mode_lbl}</span>
            </div>
            <div class="sb-status-row">
                <span>Tim Utama</span>
                <span style="font-family:'JetBrains Mono',monospace; font-weight:700; color:#67e8f9;">{active_team_lbl}</span>
            </div>
            <div class="sb-status-row">
                <span>Status Laporan</span>
                <span class="sb-pill-mode {status_pill_cls}">{active_status_lbl}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="sb-status-box">
            <div class="sb-box-header">System Telemetry &amp; Pulse</div>
            <div class="sb-status-row">
                <span>Engine Status</span>
                <span class="sb-pill-live">● OPERATIONAL</span>
            </div>
            <div class="sb-status-row">
                <span>Zona Waktu</span>
                <span style="font-family:'JetBrains Mono',monospace; color:#f8fafc;">WIB (UTC+7)</span>
            </div>
            <div class="sb-status-row">
                <span>Tanggal Aktif</span>
                <span style="font-family:'JetBrains Mono',monospace; color:#67e8f9;">{today_str}</span>
            </div>
            <div class="sb-status-row">
                <span>Laporan Hari Ini</span>
                <span style="font-family:'JetBrains Mono',monospace; color:#f472b6;">{analytics_summary["today_count"]} laporan</span>
            </div>
            <div class="sb-status-row">
                <span>Total Arsip</span>
                <span style="font-family:'JetBrains Mono',monospace; color:#c4b5fd;">{history_count} tersimpan</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.markdown(
    f"""
    <div class="cmd-topbar">
        <div class="cmd-brand">
            <div class="cmd-crest">🛡️</div>
            <div>
                <h1 class="cmd-title">Unified Incident &amp; Ops Intelligence</h1>
                <p class="cmd-subtitle">Automated Incident Reporting &amp; Operational Chronology</p>
            </div>
        </div>
        <div class="cmd-telemetry">
            <span class="cmd-chip cmd-chip-tier">◆ COMMAND OS</span>
            <span class="cmd-chip cmd-chip-active">● LIVE WIB</span>
            <span class="cmd-chip">{today_str}</span>
            <span class="cmd-chip">{history_count} ARCHIVED</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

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

        st.markdown('<div class="param-group-card"><div class="field-label">Mode Laporan</div>', unsafe_allow_html=True)
        mode = st.radio("Mode Laporan", ["CREATE", "UPDATE"], key="mode_radio", horizontal=True, label_visibility="collapsed")
        st.markdown("</div>", unsafe_allow_html=True)

        def _on_issue_team_change():
            tm = st.session_state.get("issue_team", "DLO")
            st.session_state.att_dlo = (tm == "DLO")
            st.session_state.att_dvo = (tm == "DVO")
            st.session_state.att_dto = (tm == "DTO")

        st.markdown('<div class="param-group-card"><div class="field-label">Tim Utama Issue (Divisi DLO / DVO / DTO)</div>', unsafe_allow_html=True)
        issue_team = st.radio(
            "Tim Utama Issue",
            ["DLO", "DVO", "DTO"],
            key="issue_team",
            on_change=_on_issue_team_change,
            horizontal=True,
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)

        if st.session_state.last_room_team != issue_team or not st.session_state.assigned_teams_room:
            st.session_state.assigned_teams_room = pick_random_unused_room(issue_team, today_str)
            st.session_state.last_room_team = issue_team

        room_cols = st.columns([4.1, 1.3])
        with room_cols[0]:
            st.markdown(
                f'<div class="routing-card"><b>Title Prefix ({issue_team}):</b> <code>{build_title_prefix(issue_team, st.session_state.job_frequency)}</code><br/>'
                f'<b>Teams Room:</b> <code>{st.session_state.assigned_teams_room}</code></div>',
                unsafe_allow_html=True,
            )
        with room_cols[1]:
            if st.button("🎲 Acak Ulang", key="btn_reroll_room", use_container_width=True):
                st.session_state.assigned_teams_room = pick_random_unused_room(issue_team, today_str)
                st.rerun()

        st.markdown('<div class="param-group-card"><div class="field-label">Jenis Job (Opsional)</div>', unsafe_allow_html=True)
        job_frequency = st.radio(
            "Jenis Job",
            ["Tidak Ditampilkan", "Daily", "Monthly"],
            key="job_frequency",
            horizontal=True,
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)

        st.markdown('<div class="param-group-card"><div class="field-label">Attendence Team &amp; Deployment</div>', unsafe_allow_html=True)
        att_cols = st.columns(3)
        attendence_teams = []
        with att_cols[0]:
            if st.checkbox("DVO", key="att_dvo"):
                attendence_teams.append("DVO")
        with att_cols[1]:
            if st.checkbox("DTO", key="att_dto"):
                attendence_teams.append("DTO")
        with att_cols[2]:
            if st.checkbox("DLO", key="att_dlo"):
                attendence_teams.append("DLO")

        impact_deployment = st.checkbox("Impact Deployment", key="impact_deployment")
        ba_confluence_link = ""
        if impact_deployment:
            ba_confluence_link = st.text_input(
                "Link BA Deployment (Confluence)",
                key="ba_confluence_link",
                placeholder="https://confluence.../BA-Deployment-...",
            )
        st.markdown("</div>", unsafe_allow_html=True)

        st.markdown('<div class="param-group-card"><div class="field-label">Kontrol Waktu &amp; Status Penyelesaian</div>', unsafe_allow_html=True)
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

        if mark_resolved:
            if not st.session_state.resolved_auto_ts:
                st.session_state.resolved_auto_ts = now_wib_str("%d/%m/%Y %H:%M")

            st.markdown('<div class="field-label" style="margin-top:10px;">Waktu Incident Resolved (WIB)</div>', unsafe_allow_html=True)
            res_mode_cols = st.columns([2.7, 1.3])
            with res_mode_cols[0]:
                resolved_time_mode = st.radio(
                    "Mode Waktu Resolved",
                    ["Auto (Waktu Saat Ini)", "Manual (Jam / Tanggal Sendiri)"],
                    key="resolved_time_mode",
                    horizontal=True,
                    label_visibility="collapsed",
                )
            with res_mode_cols[1]:
                if st.button("🕒 Set Jam Sekarang", key="btn_set_resolved_now", use_container_width=True):
                    st.session_state.resolved_auto_ts = now_wib_str("%d/%m/%Y %H:%M")
                    st.session_state.resolved_manual_input = now_wib_str("%H:%M")
                    st.rerun()

            if resolved_time_mode == "Auto (Waktu Saat Ini)":
                st.caption(f"Waktu resolved otomatis akan disesuaikan ke jam WIB saat tombol ditekan (terakhir terekam: `{st.session_state.resolved_auto_ts}`).")
            else:
                st.text_input(
                    "Masukkan Jam atau Tanggal+Jam Resolved",
                    key="resolved_manual_input",
                    placeholder="Contoh: 19:55 atau 07/12/2026 19:55",
                )
        st.markdown("</div>", unsafe_allow_html=True)

        st.markdown('<div class="param-group-card"><div class="field-label">Incident Severity</div>', unsafe_allow_html=True)
        selected_severity = st.radio(
            "Severity",
            ["Otomatis", "P1 (Critical)", "P2 (High)", "P3 (Medium)"],
            key="selected_severity",
            horizontal=True,
            label_visibility="collapsed",
        )
        st.markdown("</div>", unsafe_allow_html=True)

        if mode == "CREATE":
            st.info("Mode **CREATE**: Susun laporan incident baru dari poin temuan mentah.", icon="🆕")
        else:
            st.warning("Mode **UPDATE**: Gabungkan dan perbarui incident yang sedang berjalan.", icon="🔄")

        sample_cols = st.columns(3)
        with sample_cols[0]:
            if st.button("📌 Isi Contoh Poin", key="btn_fill_sample", use_container_width=True):
                st.session_state.raw_points_input = (
                    "- Cloudera nemuin scm-agent lepas di 9 node\n"
                    "- diinfoin ke CPO dan RCO buat dicek bareng lewat teams\n"
                    "- CPO dan RCO cek infrastruktur dan konfirmasi aman semua\n"
                    "- restart cloudera-scm-agent dan kumpulin log buat tiket Cloudera Support"
                )
                sync_point_timestamps()
        with sample_cols[1]:
            if st.button("🔄 Cek Rekap Waktu", key="btn_check_recap", use_container_width=True):
                sync_point_timestamps()
        with sample_cols[2]:
            if st.button("🧹 Bersihkan Input", key="btn_clear_input", use_container_width=True):
                st.session_state.raw_points_input = ""
                st.session_state.point_timestamps = {}

        existing_incident = ""
        if mode == "UPDATE":
            existing_incident = st.text_area(
                "Incident Sebelumnya",
                key="existing_incident_input",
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

        generate_clicked = st.button("✨ Generate Incident Notification", key="btn_generate_report", type="primary", use_container_width=True)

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
                resolved_ts_final = ""
                if mark_resolved:
                    resolved_ts_final = normalize_resolved_timestamp(
                        raw_val=st.session_state.get("resolved_manual_input", ""),
                        mode=st.session_state.get("resolved_time_mode", "Auto (Waktu Saat Ini)"),
                        captured_ts=st.session_state.get("resolved_auto_ts", ""),
                    )
                    st.session_state.resolved_auto_ts = resolved_ts_final

                prepared_points = build_points_payload(
                    raw_points=raw_points,
                    use_detected_time=use_detected_time,
                    selected_severity=selected_severity,
                    mark_resolved=mark_resolved,
                    resolved_ts=resolved_ts_final,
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
                if st.button("💾 Simpan ke History File", key="btn_save_history", use_container_width=True):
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
                    key="btn_download_report",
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

    with chart_cols[0]:
        team_slices = [
            ("DLO", analytics["team_counts"]["DLO"], "#a855f7", "Pipeline & Job Operation"),
            ("DVO", analytics["team_counts"]["DVO"], "#22d3ee", "Data Service & BI Operation"),
            ("DTO", analytics["team_counts"]["DTO"], "#ec4899", "Platform, DB & Partner Support"),
        ]
        st.markdown(
            _build_pie_panel_html(
                title="Distribusi per Tim Utama",
                badge_text="PIE SHARE · DLO / DVO / DTO",
                center_label="TOTAL TIM",
                slices=team_slices,
            ),
            unsafe_allow_html=True,
        )

    with chart_cols[1]:
        domain_slices = [
            ("DTO · Informatica, Cloudera, Kafka", analytics["domain_counts"]["DTO"], "#38bdf8", "Platform, DB & Partner Stack"),
            ("DVO · Tableau, BRISIM, Datahub", analytics["domain_counts"]["DVO"], "#8b5cf6", "Microservice & Reporting"),
            ("DLO · Job Daily & Monthly", analytics["domain_counts"]["DLO"], "#10b981", "Scheduled & Batch Pipelines"),
        ]
        st.markdown(
            _build_pie_panel_html(
                title="Peta Domain & Layanan",
                badge_text="PIE SHARE · DOMAIN STACK",
                center_label="TOTAL DOMAIN",
                slices=domain_slices,
            ),
            unsafe_allow_html=True,
        )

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
