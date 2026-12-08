import os
import random
import re
import time
from google import genai
from google.genai import types
from prompts import SYSTEM_INSTRUCTION, build_user_prompt

DTO_PARTNER_PLATFORMS = [
    ("cloudera", "Rekan Cloudera"),
    ("informatica", "Rekan Informatica"),
    ("tidb", "Rekan TiDB"),
    ("kafka", "Rekan Kafka"),
]

FALLBACK_GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]


def _is_transient_api_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    transient_markers = (
        "503",
        "UNAVAILABLE",
        "HIGH DEMAND",
        "429",
        "RESOURCE_EXHAUSTED",
        "500",
        "INTERNAL",
        "DEADLINE_EXCEEDED",
        "TIMEOUT",
        "CONNECTION",
    )
    return any(marker in msg for marker in transient_markers)


def _generate_with_retry_and_fallback(
    client: genai.Client,
    primary_model: str,
    prompt: str,
    config: types.GenerateContentConfig,
):
    candidate_models: list[str] = []
    for m in [primary_model, *FALLBACK_GEMINI_MODELS]:
        cleaned_m = (m or "").strip()
        if cleaned_m and cleaned_m not in candidate_models:
            candidate_models.append(cleaned_m)

    last_exc: Exception | None = None
    for model_idx, current_model in enumerate(candidate_models):
        max_attempts = 3 if model_idx == 0 else 2
        for attempt in range(max_attempts):
            try:
                return client.models.generate_content(
                    model=current_model,
                    contents=prompt,
                    config=config,
                )
            except Exception as exc:
                last_exc = exc
                if not _is_transient_api_error(exc):
                    raise
                if attempt < max_attempts - 1:
                    delay = (1.2 * (2 ** attempt)) + random.uniform(0.1, 0.5)
                    time.sleep(delay)

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("Gagal menghubungi model AI.")


def _extract_teams_link(source_text: str) -> str:
    match = re.search(r"\[Metadata Link Teams Terpilih:\s*(https?://\S+)\]", source_text)
    if match:
        return match.group(1).rstrip("]").strip()
    url_match = re.search(r"(https?://bbri\.id/\S+)", source_text)
    return url_match.group(1).strip() if url_match else ""


def _extract_primary_team(source_text: str) -> str:
    match = re.search(r"\[Metadata Tim Issue:\s*(DVO|DLO|DTO)\]", source_text, re.IGNORECASE)
    if match:
        return match.group(1).upper()
    detected = _detect_teams_from_context(source_text)
    for t in detected:
        if t in {"DVO", "DLO", "DTO"}:
            return t
    return "DVO"


def _clean_attendence_time(line: str) -> str:
    stripped = line.strip()
    match = re.match(r"^([A-Za-z][A-Za-z0-9_-]{1,19})\s*(✅|⏳)?(?:\s*[:：]\s*.*)?$", stripped)
    if match:
        code = match.group(1)
        badge = match.group(2) or "✅"
        return f"{code} {badge}".strip()
    return re.sub(r"\s*[:：]\s*\d{1,2}:\d{2}\s*$", "", stripped)


def _enforce_resolved_state(report_text: str, source_text: str) -> str:
    is_marked_resolved = "[Metadata Status: RESOLVED" in source_text
    if is_marked_resolved:
        return report_text

    lines = report_text.splitlines()
    out = []
    for line in lines:
        s = line.strip()
        if re.match(r"^Incident Status\s*:", s, re.IGNORECASE):
            out.append("Incident Status: IN PROGRESS")
        elif re.match(r"^Incident Resolved\s*:", s, re.IGNORECASE):
            out.append("Incident Resolved:")
        else:
            out.append(line)
    return "\n".join(out)


def _normalize_unknown_rca(report_text: str) -> str:
    """Pastikan baris RCA berisi 'TBA' saja jika akar masalah belum pasti / masih investigasi."""
    lines = report_text.splitlines()
    unknown_markers = re.compile(
        r"\b(belum\s+(diketahui|ditemukan|ketemu|jelas|pasti|teridentifikasi)|investigasi|menunggu\s+(analisa|hasil|pengecekan|konfirmasi)|open\s+(tiket|ticket|case)|tiket\s+support|tba)\b",
        re.IGNORECASE,
    )
    known_cause_markers = re.compile(
        r"\b(bad\s+data|timeout|oom|out\s+of\s+memory|deadlock|blocking|full\s+disk|corrupt|expired|permission\s+denied|syntax\s+error|connection\s+refused)\b",
        re.IGNORECASE,
    )

    updated = []
    for line in lines:
        match = re.match(r"^(\s*RCA\s*:\s*)(.*)$", line, re.IGNORECASE)
        if match:
            prefix, val = match.group(1), match.group(2).strip()
            if not val or val.upper() == "TBA":
                updated.append(f"{prefix}TBA")
                continue
            if unknown_markers.search(val) and not known_cause_markers.search(val):
                updated.append(f"{prefix}TBA")
                continue
        updated.append(line)

    return "\n".join(updated)


def _normalize_team_and_support_labels(report_text: str, source_text: str) -> str:
    primary_team = _extract_primary_team(source_text)

    urls: list[str] = []

    def _save_url(m: re.Match) -> str:
        urls.append(m.group(0))
        return f"__URL_PLACEHOLDER_{len(urls) - 1}__"

    text_no_url = re.sub(r"https?://\S+", _save_url, report_text, flags=re.IGNORECASE)

    cleaned = re.sub(
        r"\bTim\s+DTO\s*/\s*Database\s+Administrator\b",
        "Tim DTO",
        text_no_url,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bbasic\s+checking\s+DBA/server/DB\b",
        "basic checking Tim DTO",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bDBA/server/DB\b",
        "Tim DTO",
        cleaned,
        flags=re.IGNORECASE,
    )

    for raw_name, rekan_label in DTO_PARTNER_PLATFORMS:
        platform_proper = rekan_label.split(" ", 1)[1]
        cleaned = re.sub(
            rf"\bTim\s+{re.escape(raw_name)}\b",
            rekan_label,
            cleaned,
            flags=re.IGNORECASE,
        )
        protected_token = f"__PROTECTED_{raw_name.upper()}__"
        cleaned = re.sub(
            rf"\b((?:principal\s+support|support)\s+){re.escape(raw_name)}\b",
            rf"\1{protected_token}",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            rf"(?<!rekan\s)(?<!Rekan\s)\b{re.escape(raw_name)}\b(?!\s+Support)(?!\s+Manager)(?!\s+Agent)(?!-scm-agent)",
            rekan_label,
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            rf"\b{re.escape(protected_token)}\b",
            platform_proper,
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            rf"\b(?:Rekan\s+){{2,}}{re.escape(platform_proper)}\b",
            rekan_label,
            cleaned,
            flags=re.IGNORECASE,
        )

    cleaned = re.sub(
        r"\bTim\s+(?=(?:melakukan|mengecek|cek|memonitor|monitoring|memastikan|menangani|koordinasi|berkoordinasi|melakukan\s+mitigasi|melakukan\s+pengecekan)\b)",
        f"Tim {primary_team} ",
        cleaned,
        flags=re.IGNORECASE,
    )

    cleaned = re.sub(r"(?<!Tim\s)(?<!tim\s)\b(DVO|DLO)\b", r"Tim \1", cleaned)
    cleaned = re.sub(r"\b(?:Tim\s+){2,}(DVO|DLO|DTO)\b", r"Tim \1", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\[\s*Tim\s+(DVO|DLO|DTO)\s*\]", r"[\1]", cleaned, flags=re.IGNORECASE)

    upper_src = source_text.upper()
    if "CLOUDERA" in upper_src:
        support_label = "Cloudera Support"
    elif "INFORMATICA" in upper_src:
        support_label = "Informatica Support"
    elif "TIDB" in upper_src:
        support_label = "TiDB Support"
    elif "KAFKA" in upper_src:
        support_label = "Kafka Support"
    else:
        support_label = "principal support platform"

    cleaned = re.sub(r"\bsupport\s+vendor\b", support_label, cleaned, flags=re.IGNORECASE)

    for idx, original_url in enumerate(urls):
        cleaned = cleaned.replace(f"__URL_PLACEHOLDER_{idx}__", original_url)

    return cleaned


def _detect_teams_from_context(source_text: str) -> list[str]:
    raw_lines = []
    checklist_teams = []

    for line in source_text.splitlines():
        s = line.strip()
        if s.startswith("[Metadata Attendence Checklist:"):
            inner = s.removeprefix("[Metadata Attendence Checklist:").removesuffix("]").strip()
            for part in inner.split(","):
                code = part.strip().upper()
                if code:
                    checklist_teams.append(code)
            continue
        if s.startswith("[Metadata "):
            continue
        raw_lines.append(line)

    clean_source = "\n".join(raw_lines)
    sanitized = re.sub(r"https?://\S+", " ", clean_source, flags=re.IGNORECASE)
    sanitized = re.sub(r"\b[\w.-]+\.(?:co\.id|com|id|net|org)\b", " ", sanitized, flags=re.IGNORECASE)

    non_team_3_letter = {
        "RCA", "TBA", "CPU", "RAM", "SQL", "API", "URL", "LOG", "CIF",
        "MTH", "DLY", "WIB", "SOP", "WEB", "JOB", "POD", "ENV", "APP",
        "THE", "AND", "FOR", "NOT", "ARE", "ALL", "GET", "PUT", "RUN",
    }

    found = []
    seen = set()

    def _add(code: str):
        u = code.strip().upper()
        if u and u not in seen:
            seen.add(u)
            found.append(u)

    for t in checklist_teams:
        _add(t)

    for m in re.finditer(r"\b([A-Z]{3})\b", sanitized):
        token = m.group(1)
        if token in non_team_3_letter:
            continue
        start, end = m.span(1)
        prev_char = sanitized[start - 1] if start > 0 else ""
        next_char = sanitized[end] if end < len(sanitized) else ""
        if prev_char.isalpha() or next_char.isalpha():
            continue
        _add(token)

    for raw_name, _ in DTO_PARTNER_PLATFORMS:
        if re.search(rf"\b{re.escape(raw_name)}\b", sanitized, flags=re.IGNORECASE):
            _add(raw_name.upper())

    return found


def _filter_attendence_lines(report_text: str, source_text: str) -> str:
    detected_teams = _detect_teams_from_context(source_text)
    allowed_set = {t.upper() for t in detected_teams}

    lines = report_text.splitlines()
    in_attendence = False
    cleaned_lines = []
    seen_in_section = set()

    def _flush_missing_teams():
        for team in detected_teams:
            if team.upper() not in seen_in_section:
                cleaned_lines.append(f"{team} ✅")
                seen_in_section.add(team.upper())

    for line in lines:
        stripped = line.strip()
        if stripped.lower().startswith("attendence:"):
            in_attendence = True
            cleaned_lines.append(line)
            continue

        if in_attendence:
            if stripped.startswith("[") or re.match(r"^(?:link\s+k[o]?ordinasi|impact\s+deployment)\s*:", stripped, re.IGNORECASE):
                _flush_missing_teams()
                in_attendence = False
                cleaned_lines.append(line)
                continue

            if stripped == "":
                continue

            if stripped == "-":
                if not detected_teams:
                    cleaned_lines.append(line)
                continue

            match = re.match(r"^([A-Za-z][A-Za-z0-9_-]{1,19})\b", stripped)
            if match:
                code = match.group(1)
                upper_code = code.upper()
                if upper_code in allowed_set and upper_code not in seen_in_section:
                    display_code = next((t for t in detected_teams if t.upper() == upper_code), code)
                    cleaned_lines.append(f"{display_code} ✅")
                    seen_in_section.add(upper_code)
                continue

        cleaned_lines.append(line)

    if in_attendence:
        _flush_missing_teams()

    return "\n".join(cleaned_lines)


def _reorder_sections_and_fields(
    report_text: str,
    teams_link: str,
    impact_enabled: bool,
    ba_link: str,
) -> str:
    """Susun urutan bagian secara konsisten dan hilangkan duplikasi link kordinasi / impact deployment."""
    lines = report_text.splitlines()
    header_lines: list[str] = []
    rca_line = "RCA : TBA"
    service_lines: list[str] = []
    resolution_line = "Resolution :"
    attendence_lines: list[str] = []
    chronology_lines: list[str] = []
    extra_lines: list[str] = []

    section = "header"
    seen_header_top = False

    for raw_line in lines:
        s = raw_line.strip()

        if re.match(r"^\s*(?:link\s+k[o]?ordinasi|link\s+teams)\s*:", s, re.IGNORECASE):
            if not teams_link:
                m_url = re.search(r"https?://\S+", s)
                if m_url:
                    teams_link = m_url.group(0).strip()
            continue

        if re.match(r"^\s*-?\s*(?:impact\s+deployment|link\s+ba\s+confluence)\s*:", s, re.IGNORECASE):
            continue

        if re.match(r"^\s*RCA\s*:", s, re.IGNORECASE):
            rca_line = raw_line.strip()
            section = "rca"
            continue

        if re.match(r"^\s*service\s+impacted\s*:", s, re.IGNORECASE):
            section = "service"
            service_lines = [raw_line.strip()]
            continue

        if re.match(r"^\s*resolution\s*:", s, re.IGNORECASE):
            resolution_line = raw_line.strip()
            section = "resolution"
            continue

        if re.match(r"^\s*attendence\s*:", s, re.IGNORECASE):
            section = "attendence"
            attendence_lines = [raw_line.strip()]
            continue

        if re.match(r"^\s*\[description/chronology\]\s*$", s, re.IGNORECASE):
            section = "chronology"
            chronology_lines = ["[Description/Chronology]"]
            continue

        if section == "header":
            if s:
                seen_header_top = True
            if seen_header_top:
                header_lines.append(raw_line)
        elif section == "service":
            if s:
                service_lines.append(raw_line.strip())
        elif section == "resolution":
            if s:
                resolution_line = f"{resolution_line} {s}".strip()
        elif section == "attendence":
            if s:
                attendence_lines.append(_clean_attendence_time(s))
        elif section == "chronology":
            chronology_lines.append(raw_line)
        else:
            if s:
                extra_lines.append(raw_line)

    if len(service_lines) == 1:
        service_lines.append("- -")

    if len(attendence_lines) == 1:
        attendence_lines.append("-")

    if not chronology_lines:
        chronology_lines = ["[Description/Chronology]"]

    coord_line = f"link kordinasi : {teams_link}" if teams_link else ""
    clean_ba = ba_link.strip()
    impact_line = f"impact deployment : {clean_ba if clean_ba else 'Ya'}" if impact_enabled else ""

    out: list[str] = []
    out.extend([ln for ln in header_lines if ln.strip()])
    out.append("")
    out.append(rca_line)
    out.append("")
    out.extend(service_lines)
    out.append("")
    out.append(resolution_line)

    if coord_line:
        out.append("")
        out.append(coord_line)

    if impact_line:
        if not coord_line:
            out.append("")
        out.append(impact_line)

    out.append("")
    out.extend(attendence_lines)
    out.append("")

    cleaned_chrono: list[str] = []
    for cl in chronology_lines:
        stripped_cl = cl.strip()
        if re.match(r"^-\s+", stripped_cl) and cleaned_chrono:
            prev = cleaned_chrono[-1].strip()
            if re.match(r"^\[\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}\]$", prev):
                cleaned_chrono.append(re.sub(r"^-\s+", "", stripped_cl))
                continue
        cleaned_chrono.append(cl)

    out.extend(cleaned_chrono)

    if extra_lines:
        out.append("")
        out.extend(extra_lines)

    return "\n".join(out).strip()


def generate_incident_notification(
    raw_points: str,
    existing_incident: str = "",
    impact_deployment: bool = False,
    ba_confluence_link: str = "",
) -> str:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    client = genai.Client(api_key=api_key) if api_key else genai.Client()

    combined_source = f"{existing_incident}\n{raw_points}"
    teams_link = _extract_teams_link(combined_source)

    prompt = build_user_prompt(raw_points=raw_points, existing_incident=existing_incident)
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        temperature=0.2,
    )
    response = _generate_with_retry_and_fallback(
        client=client,
        primary_model=model_name,
        prompt=prompt,
        config=config,
    )

    result_text = (response.text or "").strip()
    result_text = _enforce_resolved_state(result_text, combined_source)
    result_text = _normalize_unknown_rca(result_text)
    result_text = _normalize_team_and_support_labels(result_text, combined_source)
    result_text = _filter_attendence_lines(result_text, combined_source)
    result_text = _reorder_sections_and_fields(
        result_text,
        teams_link=teams_link,
        impact_enabled=impact_deployment,
        ba_link=ba_confluence_link,
    )
    return result_text
