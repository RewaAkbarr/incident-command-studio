import os
import re
from google import genai
from google.genai import types
from prompts import SYSTEM_INSTRUCTION, build_user_prompt

DTO_PARTNER_PLATFORMS = [
    ("cloudera", "Rekan Cloudera"),
    ("informatica", "Rekan Informatica"),
    ("tidb", "Rekan TiDB"),
    ("kafka", "Rekan Kafka"),
]


def _extract_teams_link(source_text: str) -> str:
    match = re.search(r"\[Metadata Link Teams Terpilih:\s*(https?://\S+)\]", source_text)
    if match:
        return match.group(1).rstrip("]").strip()
    url_match = re.search(r"(https?://bbri\.id/\S+)", source_text)
    return url_match.group(1).strip() if url_match else ""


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


def _normalize_team_and_support_labels(report_text: str, source_text: str) -> str:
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

    cleaned = re.sub(r"\b(?!Tim\s+)\b(DVO|DLO)\b", r"Tim \1", cleaned)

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
            if stripped.startswith("[") or re.match(r"^link\s+k[o]?ordinasi\s*:", stripped, re.IGNORECASE):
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


def _inject_coordination_link(report_text: str, teams_link: str) -> str:
    coord_line = f"link kordinasi : {teams_link}" if teams_link else ""
    lines = [ln for ln in report_text.splitlines() if not re.match(r"^\s*link\s+k[o]?ordinasi\s*:", ln, re.IGNORECASE)]

    if not coord_line:
        return "\n".join(lines)

    result = []
    in_attendence = False
    inserted = False

    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.lower().startswith("attendence:"):
            in_attendence = True
            result.append(line)
            continue

        if in_attendence and not inserted:
            next_stripped = lines[i + 1].strip() if i + 1 < len(lines) else ""
            is_team_line = bool(re.match(r"^[A-Za-z][A-Za-z0-9_-]{1,19}\s*(✅|⏳)?$", stripped)) or stripped == "-"
            if is_team_line:
                result.append(line)
                if not (re.match(r"^[A-Za-z][A-Za-z0-9_-]{1,19}\s*(✅|⏳)?$", next_stripped) or next_stripped == "-"):
                    result.extend(["", coord_line])
                    inserted = True
                    in_attendence = False
                continue

            if stripped == "":
                result.extend(["", coord_line, ""])
                inserted = True
                in_attendence = False
                continue

            result.extend(["", coord_line, "", line])
            inserted = True
            in_attendence = False
            continue

        result.append(line)

    if not inserted:
        result.extend(["", coord_line])

    return "\n".join(result)


def _inject_deployment_impact(report_text: str, impact_enabled: bool, ba_link: str) -> str:
    if not impact_enabled:
        return report_text

    clean_link = ba_link.strip()
    bullets = ["- Impact Deployment: Ya"]
    if clean_link:
        bullets.append(f"- Link BA Confluence: {clean_link}")

    lines = report_text.splitlines()
    result = []
    in_service_impacted = False
    inserted = False

    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.lower().startswith("service impacted:"):
            in_service_impacted = True
            result.append(line)
            continue

        if in_service_impacted and not inserted:
            next_stripped = lines[i + 1].strip() if i + 1 < len(lines) else ""
            is_end_of_section = (
                stripped == ""
                or stripped.lower().startswith("resolution")
                or stripped.lower().startswith("attendence:")
                or stripped.startswith("[")
            )
            if stripped.startswith("-"):
                result.append(line)
                if next_stripped == "" or next_stripped.lower().startswith("resolution") or next_stripped.startswith("["):
                    result.extend(bullets)
                    inserted = True
                    in_service_impacted = False
                continue
            elif is_end_of_section:
                result.extend(bullets)
                inserted = True
                in_service_impacted = False

        result.append(line)

    if not inserted:
        result.extend(bullets)

    return "\n".join(result)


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
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
        ),
    )

    result_text = (response.text or "").strip()
    result_text = _enforce_resolved_state(result_text, combined_source)
    result_text = _normalize_team_and_support_labels(result_text, combined_source)
    result_text = _filter_attendence_lines(result_text, combined_source)
    result_text = _inject_coordination_link(result_text, teams_link)
    result_text = _inject_deployment_impact(
        result_text,
        impact_enabled=impact_deployment,
        ba_link=ba_confluence_link,
    )
    return result_text

