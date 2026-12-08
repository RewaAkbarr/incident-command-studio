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
    """Pastikan INCIDENT REPORT hanya muncul saat mark_resolved aktif; selain itu tetap INCIDENT NOTIFICATION."""
    if not report_text:
        return report_text

    target_header = "INCIDENT REPORT\n=================" if is_resolved else "INCIDENT NOTIFICATION\n======================="
    pattern = r"^\s*INCIDENT\s+(?:NOTIFICATION|REPORT)\s*\r?\n=+"
    if re.search(pattern, report_text, flags=re.IGNORECASE | re.MULTILINE):
        return re.sub(pattern, target_header, report_text, count=1, flags=re.IGNORECASE | re.MULTILINE)

    return f"{target_header}\n{report_text.lstrip()}"


def _clean_raw_points_for_analysis(raw_points: str, fallback_text: str = "") -> list[str]:
    """Ambil daftar poin temuan mentah bersih (tanpa tag metadata internal)."""
    points: list[str] = []
    source = raw_points.strip() if (raw_points or "").strip() else (fallback_text or "")
    for line in source.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("[Metadata ") and s.endswith("]"):
            continue
        s_clean = re.sub(r"\s*\[(?:Waktu catat|Waktu default):[^\]]+\]\s*$", "", s)
        s_clean = re.sub(r"^-+\s*", "", s_clean).strip()
        if s_clean:
            points.append(s_clean)
    return points


def _clean_service_token(svc: str) -> str:
    """Bersihkan akhiran '-nya' / 'nya' atau tanda baca berlebih dari nama service."""
    cleaned = (svc or "").strip(" ,;:-")
    if re.search(r"[a-z0-9]nya$", cleaned, flags=re.IGNORECASE):
        cleaned = re.sub(r"nya$", "", cleaned, flags=re.IGNORECASE).rstrip("-")
    return cleaned


def refine_incident_name(report_text: str, raw_points: str, issue_team: str, job_frequency: str) -> str:
    """Fokuskan Incident Name ke satu inti masalah utama dan service terdampak tanpa akhiran 'nya'."""
    if not report_text:
        return report_text

    m_name = re.search(r"^(\s*Incident\s+Name\s*:\s*)(.+)$", report_text, flags=re.MULTILINE | re.IGNORECASE)
    if not m_name:
        return report_text

    prefix_label = m_name.group(1)
    current_name = m_name.group(2).strip()
    pts = _clean_raw_points_for_analysis(raw_points, fallback_text=report_text)
    combined = " ".join(pts).lower()

    team_prefix = build_title_prefix(issue_team or "DLO", job_frequency or "Tidak Ditampilkan")
    m_existing_prefix = re.match(r"^(\[(?:DLO|DVO|DTO)\](?:\s*\[(?:DLY|MTH)\])?)\s*[-:]?\s*(.*)$", current_name, flags=re.IGNORECASE)
    effective_prefix = m_existing_prefix.group(1).upper() if m_existing_prefix else team_prefix
    if job_frequency == "Daily" and "[DLY]" not in effective_prefix:
        effective_prefix = f"{effective_prefix} [DLY]".strip()
    elif job_frequency == "Monthly" and "[MTH]" not in effective_prefix:
        effective_prefix = f"{effective_prefix} [MTH]".strip()

    service_match = re.search(
        r"\b([a-zA-Z0-9]+(?:-[a-zA-Z0-9]+){1,})\b",
        f"{' '.join(pts)} {current_name}",
    )
    impacted_service = ""
    if service_match:
        cand = _clean_service_token(service_match.group(1))
        if cand and not re.fullmatch(r"\d{1,3}(?:-\d{1,3}){3}", cand):
            impacted_service = cand

    if not impacted_service:
        m_svc_line = re.search(r"^\s*Service\s+Impacted\s*:\s*(.+)$", report_text, flags=re.MULTILINE | re.IGNORECASE)
        if m_svc_line:
            svc_val = m_svc_line.group(1).lstrip("-").strip()
            svc_val = re.sub(r"^Microservice\s+", "", svc_val, flags=re.IGNORECASE).strip()
            svc_val = _clean_service_token(svc_val.split(",")[0].strip())
            if svc_val and svc_val.lower() not in {"-", "tba", "n/a"}:
                impacted_service = svc_val

    err_code_match = re.search(r"\berror\s*(?:rate\s*)?(\d{3})\b", combined, flags=re.IGNORECASE)
    if err_code_match:
        code_num = err_code_match.group(1)
        if any(w in combined for w in ["kenaikan", "lonjakan", "naik", "error rate"]):
            core_issue = f"Kenaikan error rate {code_num}"
        else:
            core_issue = f"Error {code_num}"
    elif "lonjakan transaksi" in combined:
        core_issue = "Lonjakan transaksi"
    elif "lonjakan traffic" in combined or "high traffic" in combined:
        core_issue = "Lonjakan traffic"
    elif "anomali durasi" in combined:
        core_issue = "Anomali durasi proses"
    elif "slow query" in combined or "query berjalan lambat" in combined or "lambatnya query" in combined:
        core_issue = "Query berjalan lambat"
    elif "timeout" in combined:
        core_issue = "Timeout koneksi"
    else:
        raw_body = m_existing_prefix.group(2).strip() if m_existing_prefix else current_name
        raw_body = re.sub(r"\s+(?:akibat|karena|yang\s+menyebabkan|pada\s+layanan)\b.*$", "", raw_body, flags=re.IGNORECASE).strip()
        if impacted_service:
            raw_body = re.sub(rf"\b{re.escape(impacted_service)}(?:nya)?\b", "", raw_body, flags=re.IGNORECASE).strip(" -–—")
        raw_body = re.sub(r"(?:nya)\b", "", raw_body, flags=re.IGNORECASE).strip(" -–—")
        core_issue = raw_body or "Gangguan layanan"

    core_issue = re.sub(r"\s+nya\b", "", core_issue, flags=re.IGNORECASE).strip()

    if impacted_service and impacted_service.lower() not in core_issue.lower():
        focused_name = f"{effective_prefix} - {core_issue} {impacted_service}".strip()
    else:
        focused_name = f"{effective_prefix} - {core_issue}".strip()

    return report_text[:m_name.start()] + prefix_label + focused_name + report_text[m_name.end():]


def normalize_service_impacted(report_text: str) -> str:
    """Pastikan setiap item pada Service Impacted yang berkaitan dengan datahub diawali 'Microservice ' tanpa kata ganda 'service'."""
    if not report_text:
        return report_text

    lines = report_text.splitlines()
    in_svc = False
    out: list[str] = []

    for ln in lines:
        s = ln.strip()
        if re.match(r"^Service\s+Impacted\s*:\s*$", s, flags=re.IGNORECASE):
            in_svc = True
            out.append(ln)
            continue

        if in_svc:
            if not s:
                out.append(ln)
                continue
            if not s.startswith("-") and re.match(r"^[A-Za-z0-9_ /-]+\s*:\s*\S", s):
                in_svc = False
                out.append(ln)
                continue

            m_bullet = re.match(r"^(\s*-\s*)(.+)$", ln)
            lead = m_bullet.group(1) if m_bullet else "  - "
            raw_val = m_bullet.group(2).strip() if m_bullet else s
            val = _clean_service_token(raw_val)
            val = re.sub(r"^(?:Microservice\s+)?(?:service\s+)?", "", val, flags=re.IGNORECASE).strip()
            if "datahub" in val.lower():
                val = f"Microservice {val}"
            out.append(f"{lead}{val}")
            continue

        out.append(ln)

    return "\n".join(out)


def _dedupe_team_tokens(text: str) -> str:
    """Hilangkan pengulangan dan tanda kurung ganda seperti 'Tim DTO (Tim DTO)', 'Tim CPO Tim CPO', dll."""
    res = text
    res = re.sub(
        r"\b(Tim\s+(?:DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER))\s*\(\s*(?:Tim\s+)?(?:DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER)\s*\)",
        r"\1",
        res,
        flags=re.IGNORECASE,
    )
    res = re.sub(
        r"\b(DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER)\s*\(\s*(?:Tim\s+)?\1\s*\)",
        r"Tim \1",
        res,
        flags=re.IGNORECASE,
    )
    res = re.sub(
        r"\b(Tim\s+(?:DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER))(?:\s+\1)+\b",
        r"\1",
        res,
        flags=re.IGNORECASE,
    )
    res = re.sub(
        r"\bTim\s+Tim\s+(DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER)\b",
        r"Tim \1",
        res,
        flags=re.IGNORECASE,
    )
    return res


def _polish_formal_engineer_text(text: str) -> str:
    """Rapikan frasa teknis agar lebih formal, jelas, dan natural tanpa pengulangan atau susunan kata rancu."""
    res = text

    res = re.sub(
        r"\b(?:Tim\s+)?(?:DTO|DBA)\s*\(\s*database\s*/\s*server\s*\)",
        "Tim DTO",
        res,
        flags=re.IGNORECASE,
    )
    res = re.sub(r"\(\s*database\s*/\s*server\s*\)", "", res, flags=re.IGNORECASE)
    res = re.sub(r"\bdatabase/server\b", "Tim DTO", res, flags=re.IGNORECASE)
    res = re.sub(r"\bTim\s+DBA\b", "Tim DTO", res, flags=re.IGNORECASE)
    res = re.sub(r"\bDBA\b", "Tim DTO", res, flags=re.IGNORECASE)

    res = _dedupe_team_tokens(res)

    res = re.sub(r"\brestart\s+(?:Tim\s+)?(DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER)\s+pada\s+server\b", "restart server", res, flags=re.IGNORECASE)
    res = re.sub(r"\brestart\s+(?:Tim\s+)?(DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER)\s+server\b", "restart server", res, flags=re.IGNORECASE)
    res = re.sub(r"\b(?:Tim\s+)?(DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER)\s+server\s+di-?restart\b", "server di-restart", res, flags=re.IGNORECASE)
    res = re.sub(r"\bpada\s+(?:Tim\s+)?(DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER)\s+server\b", "pada server", res, flags=re.IGNORECASE)
    res = re.sub(r"\bserver\s+(?:Tim\s+)?(DTO|CPO|CNO|DLO|DVO|CRO|RCO|RER)\b", "server", res, flags=re.IGNORECASE)

    for code in ["DTO", "CPO", "CNO"]:
        res = re.sub(rf"(?<!\bTim\s)\b{code}\b", f"Tim {code}", res)

    res = _dedupe_team_tokens(res)

    res = re.sub(
        r"\b(?:dipastikan\s+)?kondisi\s+server\s+aman\b",
        "kondisi server pada sisi resource dan status layanan terpantau aman",
        res,
        flags=re.IGNORECASE,
    )
    res = re.sub(
        r"\b(?:dan\s+)?jaringan\s+(?:dipastikan\s+)?aman\b",
        "dan jaringan pada sisi konektivitas serta jalur antar node terpantau aman",
        res,
        flags=re.IGNORECASE,
    )

    return res


def normalize_dto_and_attendance(report_text: str, raw_points: str, issue_team: str) -> str:
    """
    Pastikan:
    1. Blok Attendence/Attendance TIDAK PERNAH memakai kata 'Tim' (contoh: CPO ✅, CNO ✅, DVO ✅, DTO ✅).
    2. Di luar blok Attendence, penyebutan DTO, CPO, dan CNO memakai awalan 'Tim ' secara formal tanpa duplikasi.
    3. Label '(Database/Server)' dibersihkan dan 'DBA' diarahkan ke 'DTO' / 'Tim DTO'.
    """
    if not report_text:
        return report_text

    text = report_text
    raw_has_dba = bool(re.search(r"\bDBA\b", raw_points or "", flags=re.IGNORECASE))
    text_has_dba = bool(re.search(r"\bDBA\b", text, flags=re.IGNORECASE))

    lines = text.splitlines()
    in_attendance = False
    new_lines: list[str] = []
    seen_att_codes: set[str] = set()
    need_dto_in_att = raw_has_dba or text_has_dba or ((issue_team or "").upper() == "DTO")

    for ln in lines:
        stripped = ln.strip()
        if re.match(r"^Attenden[ce]e\s*:\s*$", stripped, flags=re.IGNORECASE):
            in_attendance = True
            seen_att_codes = set()
            new_lines.append(ln)
            continue

        if in_attendance:
            if not stripped or stripped.startswith("[") or re.match(r"^[A-Za-z][A-Za-z0-9 _/-]+\s*:\s*\S", stripped):
                if need_dto_in_att and "DTO" not in seen_att_codes:
                    insert_pos = len(new_lines)
                    while insert_pos > 0 and not new_lines[insert_pos - 1].strip():
                        insert_pos -= 1
                    new_lines.insert(insert_pos, "DTO ✅")
                    seen_att_codes.add("DTO")
                in_attendance = False
            else:
                cleaned_att = re.sub(r"^(?:\s*Tim\s+)+", "", stripped, flags=re.IGNORECASE)
                cleaned_att = re.sub(r"\([^)]*\)", "", cleaned_att).strip()

                m_att = re.match(r"^([A-Za-z0-9_-]+)(?:\s+(.*))?$", cleaned_att)
                if m_att:
                    code_clean = m_att.group(1).strip().upper()
                    if code_clean == "DBA":
                        code_clean = "DTO"
                    if code_clean in seen_att_codes:
                        continue
                    seen_att_codes.add(code_clean)
                    rest = (m_att.group(2) or "").strip()
                    rest = re.sub(r"^(?:Tim\s+)+", "", rest, flags=re.IGNORECASE).strip()
                    if "✅" in rest:
                        new_lines.append(f"{code_clean} {rest}")
                    elif rest:
                        new_lines.append(f"{code_clean} {rest} ✅")
                    else:
                        new_lines.append(f"{code_clean} ✅")
                    continue

                new_lines.append(cleaned_att)
                continue

        polished_ln = _polish_formal_engineer_text(ln)
        if polished_ln and polished_ln[0].islower() and not re.match(r"^(?:link\s+koordinasi)\b", polished_ln, flags=re.IGNORECASE):
            polished_ln = polished_ln[0].upper() + polished_ln[1:]
        new_lines.append(polished_ln)

    if in_attendance and need_dto_in_att and "DTO" not in seen_att_codes:
        new_lines.append("DTO ✅")

    return "\n".join(new_lines)


def refine_analytical_rca(report_text: str, raw_points: str) -> str:
    """
    Analisis kausal formal berbasis poin temuan mentah:
    Menghubungkan pemicu teknis dengan target/service terdampak dan status penanganan terkini.
    """
    if not report_text:
        return report_text

    pts = _clean_raw_points_for_analysis(raw_points, fallback_text=report_text)
    combined = " ".join(pts).lower()

    m_rca = re.search(r"^(\s*RCA\s*:\s*)(.+)$", report_text, flags=re.MULTILINE | re.IGNORECASE)
    if not m_rca:
        return report_text

    prefix = m_rca.group(1)
    current_rca = m_rca.group(2).strip()

    is_shallow = (
        not current_rca
        or current_rca.upper().startswith("TBA")
        or bool(re.fullmatch(r"timeout\s+pada\s+node\s+\S+\s+yang\s+digunakan\s+oleh\s+.+\.?$", current_rca.strip(), flags=re.IGNORECASE))
    )
    if not is_shallow and len(current_rca) >= 75:
        return _dedupe_team_tokens(report_text)

    specific_nodes = re.findall(r"\b[a-zA-Z]{2,}[a-zA-Z0-9_-]*[0-9]+[a-zA-Z0-9_-]*\b", " ".join(pts))
    target_entities: list[str] = []
    for ent in specific_nodes:
        if ent.lower() not in {"p1", "p2", "p3", "wib"} and ent not in target_entities:
            target_entities.append(ent)

    triggers: list[str] = []
    if any(k in combined for k in ["lonjakan transaksi", "lonjakan traffic", "high traffic", "spike", "burst", "antrian", "queue", "overload"]):
        triggers.append("lonjakan beban transaksi/traffic")
    if any(k in combined for k in ["timeout", "error 408", "408", "gagal koneksi", "connection refused", "connection reset", "unreachable", "konektivitas"]):
        triggers.append("gangguan/timeout respons layanan atau jaringan")
    if any(k in combined for k in ["lepas", "disconnect", "agent", "service down", "stopped", "dead", "crash", "restart"]):
        triggers.append("terputusnya atau perlunya restart layanan/agent")
    if any(k in combined for k in ["lock", "deadlock", "slow query", "query", "tablespace", "disk", "memory", "cpu"]):
        triggers.append("penurunan performa query atau saturasi resource")
    if any(k in combined for k in ["retry", "anomali durasi", "durasi", "latency", "lambat", "delay"]):
        triggers.append("latensi atau anomali durasi eksekusi")

    resolved_signal = any(k in combined for k in ["normal", "berhasil", "aman", "selesai", "rerun berhasil", "resolved", "recovered", "mulai turun"])
    tba_signal = any(k in combined for k in ["tiket", "support", "investigasi", "pengecekan lanjutan", "belum diketahui", "tba"])

    entity_str = f" pada {', '.join(target_entities[:2])}" if target_entities else ""
    cause_chain = " serta ".join(triggers[:2]) if triggers else "gangguan operasional yang teridentifikasi berdasarkan kronologi kejadian"

    if resolved_signal and not tba_signal:
        analytical_rca = (
            f"Terjadi {cause_chain}{entity_str} yang memicu gangguan layanan "
            f"dan dalam pengecekan lebih lanjut."
        )
    elif tba_signal:
        analytical_rca = (
            f"Terindikasi {cause_chain}{entity_str} yang berdampak pada layanan "
            f"dalam pengecekan lebih lanjut."
        )
    else:
        analytical_rca = (
            f"Terjadi {cause_chain}{entity_str} yang berdampak pada performa layanan "
            f"dalam pengecekan lebih lanjut."
        )

    updated = report_text[:m_rca.start()] + prefix + analytical_rca + report_text[m_rca.end():]
    return _dedupe_team_tokens(updated)


def ensure_rca_follow_up_phrase(report_text: str) -> str:
    """Pastikan RCA yang masih dalam analisa/belum pasti memuat frasa 'dalam pengecekan lebih lanjut'."""
    if not report_text:
        return report_text

    def _repl(m: re.Match) -> str:
        prefix = m.group(1)
        val = m.group(2).strip().rstrip(".")
        if not val:
            return f"{prefix}TBA dalam pengecekan lebih lanjut."
        if "dalam pengecekan lebih lanjut" in val.lower():
            return f"{prefix}{val}."
        if re.search(r"\b(tba|belum\s+(?:diketahui|pasti|jelas|terkonfirmasi)|investigasi|menunggu|memicu|lambat|slow\s+query|lonjakan|blocking)\b", val, flags=re.IGNORECASE):
            return f"{prefix}{val} dalam pengecekan lebih lanjut."
        return f"{prefix}{val}."

    return re.sub(r"^(\s*RCA\s*:\s*)(.+)$", _repl, report_text, flags=re.MULTILINE | re.IGNORECASE)


def format_resolution_bullets(report_text: str) -> str:
    """Pastikan header 'Resolution :' baku dan setiap tindakan berada di baris bullet ('- ') terpisah."""
    if not report_text:
        return report_text

    lines = report_text.splitlines()
    out: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        if re.match(r"^\s*-?\s*Resolution\s*:?\s*(.*)$", line, flags=re.IGNORECASE):
            m = re.match(r"^\s*-?\s*Resolution\s*:?\s*(.*)$", line, flags=re.IGNORECASE)
            inline_val = (m.group(1) if m else "").strip()
            collected: list[str] = []
            if inline_val:
                collected.append(inline_val)

            i += 1
            while i < len(lines):
                nxt = lines[i].strip()
                if not nxt:
                    break
                if re.match(
                    r"^(?:Link\s+k[o]?ordinasi|Attendence|Attendance|Service\s+Impacted|RCA\s*:|\[Description/Chronology\])",
                    nxt,
                    flags=re.IGNORECASE,
                ):
                    break
                collected.append(nxt)
                i += 1

            raw_blob = " ".join(collected).strip()
            raw_segments = re.split(r"\s+-\s+|\n\s*-\s*", raw_blob)
            segments: list[str] = []
            for seg in raw_segments:
                s_clean = seg.lstrip("-").strip(" ,;.")
                if not s_clean:
                    continue
                sub_parts = re.split(
                    r"\)\s+(?=(?:Tim\s+(?:CPO|CNO|DTO|DVO|DLO)\b|melakukan\s+tuning\b))",
                    s_clean,
                    flags=re.IGNORECASE,
                )
                for idx_sp, sp in enumerate(sub_parts):
                    sp_norm = sp.strip(" ,;.")
                    if idx_sp == 0 and "(" in sp_norm and ")" not in sp_norm:
                        sp_norm = sp_norm + ")"
                    if sp_norm:
                        segments.append(sp_norm)

            bullets: list[str] = []
            for chunk in segments:
                if re.search(r"\bTim\s+CPO\b", chunk, flags=re.IGNORECASE) and re.search(r"\btuning\b", chunk, flags=re.IGNORECASE):
                    cpo_part = re.sub(
                        r"(?:\s+(?:serta|dan))?\s*(?:melakukan\s+)?tuning\s+query.*$",
                        "",
                        chunk,
                        flags=re.IGNORECASE,
                    ).strip(" ,;.")
                    if cpo_part:
                        bullets.append(_dedupe_team_tokens(cpo_part))
                    bullets.append("Tim DTO melakukan tuning query pada store procedure")
                    continue

                if re.search(r"\btuning\b", chunk, flags=re.IGNORECASE) and not re.search(
                    r"\bTim\s+(?:DTO|DLO|DVO|CNO)\b", chunk, flags=re.IGNORECASE
                ):
                    if re.search(r"store\s+procedure", chunk, flags=re.IGNORECASE):
                        bullets.append("Tim DTO melakukan tuning query pada store procedure")
                    else:
                        bullets.append("Tim DTO melakukan tuning query")
                    continue

                bullets.append(_dedupe_team_tokens(chunk))

            dedup_bullets: list[str] = []
            for b in bullets:
                if b and (not dedup_bullets or dedup_bullets[-1].lower() != b.lower()):
                    dedup_bullets.append(b)

            out.append("Resolution :")
            for b in dedup_bullets:
                out.append(f"- {b}")
            continue

        out.append(line)
        i += 1

    return "\n".join(out)


def refine_dto_sql_chronology(report_text: str, raw_points: str) -> str:
    """
    Rapikan narasi pengecekan Tim DTO pada SQL Server / store procedure agar menjelaskan
    komponen yang aman/tidak ditemukan serta hasil simulasi/tuning secara jelas dan detail.
    """
    if not report_text:
        return report_text

    pts_list = _clean_raw_points_for_analysis(raw_points, fallback_text=report_text)
    pts_text = " ".join(pts_list).lower()

    is_sql_dto_case = bool(
        re.search(r"\b(sql\s*server|store\s*procedure|sp_|dto|dba|blocking\s+session|semaphore|locking|latency)\b", pts_text)
    )
    if not is_sql_dto_case:
        return report_text

    dur_match = re.search(r"\b(\d+(?:[.,]\d+)?\s*(?:detik|menit|s|sec))\b", pts_text, flags=re.IGNORECASE)
    dur_str = dur_match.group(1) if dur_match else ""
    has_tuning = bool(re.search(r"\btuning\b", pts_text, flags=re.IGNORECASE))
    has_sp = bool(re.search(r"\b(store\s*procedure|sp_)\b", pts_text, flags=re.IGNORECASE))

    lines = report_text.splitlines()
    out: list[str] = []
    for ln in lines:
        s = ln.strip()
        if (
            not s.startswith("[")
            and re.search(r"\b(?:pengecekan|pengujian|test)\b.*\b(?:tim\s+dto|store\s+procedure|sql\s*server)\b", s, flags=re.IGNORECASE)
        ):
            if has_sp:
                dur_part = f" ternyata mencapai {dur_str}" if dur_str else " berjalan lambat"
                tune_part = " dan dilakukan tuning oleh Tim DTO" if has_tuning else ""
                s = (
                    "Dari pengecekan Tim DTO untuk CPU dan memory terpantau aman, "
                    "tidak ada juga disk latency serta tidak ada blocking session, resource semaphore, maupun DB locking. "
                    f"Setelah disimulasikan, store procedure{dur_part}{tune_part}."
                )
        out.append(s)

    return "\n".join(out)


def post_process_incident_report(
    report_text: str,
    raw_points: str,
    issue_team: str,
    mark_resolved: bool,
    job_frequency: str = "Tidak Ditampilkan",
) -> str:
    """Pipeline post-processing untuk header, judul terfokus, service impacted, tim DTO/CPO/CNO, dan RCA."""
    formatted = format_report_header(report_text, mark_resolved)
    focused_name = refine_incident_name(
        formatted,
        raw_points=raw_points,
        issue_team=issue_team,
        job_frequency=job_frequency,
    )
    svc_normalized = normalize_service_impacted(focused_name)
    cleaned_teams = normalize_dto_and_attendance(svc_normalized, raw_points=raw_points, issue_team=issue_team)
    analyzed = refine_analytical_rca(cleaned_teams, raw_points=raw_points)
    analyzed = ensure_rca_follow_up_phrase(analyzed)
    analyzed = format_resolution_bullets(analyzed)
    analyzed = refine_dto_sql_chronology(analyzed, raw_points=raw_points)
    return format_report_header(analyzed, mark_resolved)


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
        @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,600;0,700;1,500&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

        :root {
            --bg-abyss: #0c1f2d;
            --bg-deep-teal: #15364a;
            --bg-card-dark: rgba(15, 39, 54, 0.84);
            --bg-card-elevated: rgba(23, 55, 74, 0.9);
            --bg-sand-pill: #f6efe4;
            --text-cream: #fcf8f2;
            --text-sand: #dce7ef;
            --text-muted: #93afc2;
            --accent-terracotta: #d9483b;
            --accent-amber: #e28d46;
            --accent-gold: #f0c987;
            --accent-cyan: #58b4c4;
            --accent-teal: #246f85;
            --border-gold: rgba(240, 201, 135, 0.3);
            --border-teal: rgba(88, 180, 196, 0.34);
        }

        html, body, .stApp {
            font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
            background-color: var(--bg-abyss);
            color: var(--text-cream);
        }

        .stApp {
            background:
                radial-gradient(ellipse 72% 45% at 14% 4%, rgba(217, 72, 59, 0.25), transparent 60%),
                radial-gradient(ellipse 68% 48% at 78% 6%, rgba(88, 180, 196, 0.34), transparent 62%),
                radial-gradient(ellipse 64% 40% at 18% 96%, rgba(36, 111, 133, 0.44), transparent 62%),
                radial-gradient(ellipse 74% 42% at 88% 95%, rgba(217, 72, 59, 0.22), transparent 64%),
                linear-gradient(180deg, #16384c 0%, #102a3b 48%, #0b1d29 100%) !important;
        }

        .stApp::before {
            content: "";
            position: fixed;
            inset: 0;
            pointer-events: none;
            z-index: 0;
            opacity: 0.48;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1440 900' preserveAspectRatio='none'%3E%3Cdefs%3E%3ClinearGradient id='mistTop' x1='0%25' y1='0%25' x2='100%25' y2='100%25'%3E%3Cstop offset='0%25' stop-color='%2374bfd0' stop-opacity='0.34'/%3E%3Cstop offset='55%25' stop-color='%232e768d' stop-opacity='0.28'/%3E%3Cstop offset='100%25' stop-color='%23d9483b' stop-opacity='0.22'/%3E%3C/linearGradient%3E%3ClinearGradient id='waveBot' x1='0%25' y1='0%25' x2='100%25' y2='0%25'%3E%3Cstop offset='0%25' stop-color='%231d5b70' stop-opacity='0.52'/%3E%3Cstop offset='50%25' stop-color='%23489cb0' stop-opacity='0.34'/%3E%3Cstop offset='100%25' stop-color='%23d9483b' stop-opacity='0.28'/%3E%3C/linearGradient%3E%3C/defs%3E%3Cpath d='M-50,150 C210,35 470,220 760,95 C1030,-20 1240,170 1490,70 L1490,0 L-50,0 Z' fill='url(%23mistTop)'/%3E%3Cpath d='M-50,190 C250,90 520,255 820,130 C1080,25 1270,195 1490,115' fill='none' stroke='%23fcf8f2' stroke-opacity='0.18' stroke-width='2'/%3E%3Ccircle cx='175' cy='155' r='92' fill='%23d9483b' fill-opacity='0.14'/%3E%3Cpath d='M-50,790 C210,695 450,845 740,745 C1020,645 1230,805 1490,715 L1490,900 L-50,900 Z' fill='url(%23waveBot)'/%3E%3Cpath d='M-50,760 C230,670 490,820 790,720 C1050,630 1260,780 1490,695' fill='none' stroke='%23fcf8f2' stroke-opacity='0.22' stroke-width='2.2'/%3E%3C/svg%3E");
            background-size: cover;
        }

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
            padding-top: 0.95rem !important;
            padding-bottom: 1.5rem !important;
            max-width: 100% !important;
            position: relative;
            z-index: 1;
        }
        [data-testid="stSidebar"] > div:first-child {
            zoom: 0.85;
        }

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
            background: linear-gradient(180deg, rgba(16, 44, 60, 0.95) 0%, rgba(11, 29, 41, 0.98) 100%) !important;
            border-right: 1px solid rgba(240, 201, 135, 0.25) !important;
            box-shadow: 10px 0 36px rgba(0, 0, 0, 0.45);
        }

        [data-testid="stSidebar"] > div:first-child {
            padding-top: 1.3rem;
        }

        .sb-brand-card {
            background: linear-gradient(145deg, rgba(28, 69, 92, 0.88) 0%, rgba(14, 37, 51, 0.95) 100%);
            border: 1px solid rgba(240, 201, 135, 0.36);
            border-radius: 16px;
            padding: 15px 15px;
            margin-bottom: 14px;
            box-shadow: 0 10px 26px rgba(0, 0, 0, 0.32), inset 0 1px 0 rgba(252, 248, 242, 0.16);
        }

        .sb-brand-top {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .sb-logo {
            width: 42px;
            height: 42px;
            border-radius: 12px;
            background: linear-gradient(135deg, #fcf8f2 0%, #d9483b 62%, #246f85 100%);
            border: 1px solid rgba(252, 248, 242, 0.65);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.25rem;
            color: #fcf8f2;
            flex-shrink: 0;
            box-shadow: 0 6px 18px rgba(217, 72, 59, 0.38);
        }

        .sb-brand-name {
            font-family: 'Playfair Display', Georgia, serif;
            font-size: 1.24rem;
            font-weight: 700;
            letter-spacing: -0.01em;
            color: #fcf8f2;
            line-height: 1.15;
        }

        .sb-brand-sub {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.62rem;
            color: #f0c987;
            letter-spacing: 0.05em;
            margin-top: 3px;
            line-height: 1.3;
        }

        .sb-section-label {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.64rem;
            font-weight: 600;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            color: #f0c987;
            margin: 14px 0 8px 2px;
        }

        .sb-status-box {
            background: rgba(15, 39, 54, 0.84);
            border: 1px solid rgba(240, 201, 135, 0.24);
            border-radius: 14px;
            padding: 13px 14px;
            margin-top: 12px;
            box-shadow: inset 0 1px 0 rgba(252, 248, 242, 0.08);
        }

        .sb-box-header {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.64rem;
            font-weight: 600;
            letter-spacing: 0.1em;
            text-transform: uppercase;
            color: #f0c987;
            margin-bottom: 9px;
            padding-bottom: 6px;
            border-bottom: 1px solid rgba(240, 201, 135, 0.18);
        }

        .sb-status-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 0.75rem;
            color: #dce7ef;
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
            background: rgba(88, 180, 196, 0.2);
            border: 1px solid rgba(88, 180, 196, 0.5);
            color: #8ee5f2;
        }

        .sb-pill-mode {
            display: inline-flex;
            align-items: center;
            padding: 2px 8px;
            border-radius: 6px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.67rem;
            font-weight: 600;
            background: rgba(240, 201, 135, 0.18);
            border: 1px solid rgba(240, 201, 135, 0.42);
            color: #fcf8f2;
        }

        .sb-pill-resolved {
            background: rgba(88, 180, 196, 0.22);
            border: 1px solid rgba(88, 180, 196, 0.5);
            color: #8ee5f2;
        }

        .sb-pill-progress {
            background: rgba(217, 72, 59, 0.24);
            border: 1px solid rgba(217, 72, 59, 0.55);
            color: #ff9c92;
        }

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
            border-radius: 12px !important;
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.78rem !important;
            line-height: 1.2 !important;
            background: rgba(18, 46, 63, 0.85) !important;
            border: 1px solid rgba(240, 201, 135, 0.24) !important;
            color: #dce7ef !important;
            margin-bottom: 6px !important;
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
            background: rgba(36, 111, 133, 0.36) !important;
            border-color: rgba(240, 201, 135, 0.55) !important;
            color: #fcf8f2 !important;
            transform: translateX(2px);
        }
        [data-testid="stSidebar"] [data-testid="stExpander"] summary p {
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.78rem !important;
            text-align: center !important;
            width: 100% !important;
            margin: 0 !important;
        }

        [data-testid="stSidebar"] div.stButton > button {
            width: 100%;
            min-height: 41px !important;
            height: 41px !important;
            justify-content: center !important;
            text-align: center !important;
            padding: 0 0.92rem !important;
            line-height: 1.2 !important;
            box-sizing: border-box !important;
            border-radius: 12px !important;
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.78rem !important;
            background: rgba(18, 46, 63, 0.85) !important;
            border: 1px solid rgba(240, 201, 135, 0.22) !important;
            color: #dce7ef !important;
            margin-bottom: 6px !important;
            transition: all 0.2s ease !important;
        }

        [data-testid="stSidebar"] div.stButton > button:hover {
            background: rgba(36, 111, 133, 0.38) !important;
            border-color: rgba(240, 201, 135, 0.55) !important;
            color: #fcf8f2 !important;
            transform: translateX(2px);
        }

        [data-testid="stSidebar"] div.stButton > button[kind="primary"] {
            background: linear-gradient(95deg, #fcf8f2 0%, #f0e3cf 100%) !important;
            border: 1px solid #fcf8f2 !important;
            color: #0e2533 !important;
            font-weight: 700 !important;
            box-shadow: 0 8px 22px rgba(0, 0, 0, 0.32) !important;
        }

        .cmd-topbar {
            position: relative;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 16px;
            background: linear-gradient(120deg, rgba(22, 54, 73, 0.88) 0%, rgba(33, 76, 98, 0.82) 55%, rgba(68, 36, 42, 0.84) 100%) !important;
            backdrop-filter: blur(12px);
            border: 1px solid rgba(252, 248, 242, 0.28) !important;
            border-radius: 22px;
            padding: 20px 26px;
            margin-bottom: 20px;
            box-shadow:
                0 18px 42px rgba(0, 0, 0, 0.38),
                inset 0 1px 0 rgba(252, 248, 242, 0.22) !important;
            overflow: hidden;
        }

        .cmd-topbar::after {
            content: "";
            position: absolute;
            right: -24px;
            top: -18px;
            width: 360px;
            height: 160px;
            pointer-events: none;
            opacity: 0.42;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 360 160'%3E%3Cpath d='M15,150 C95,48 185,125 275,38 C305,10 335,25 360,12 L360,160 Z' fill='%23d9483b' fill-opacity='0.65'/%3E%3Cpath d='M45,160 C135,72 215,138 320,52' fill='none' stroke='%23fcf8f2' stroke-width='2.4'/%3E%3Ccircle cx='285' cy='46' r='26' fill='%23fcf8f2' fill-opacity='0.14'/%3E%3C/svg%3E");
            background-size: cover;
        }

        .cmd-brand {
            display: flex;
            align-items: center;
            gap: 16px;
            position: relative;
            z-index: 1;
        }

        .cmd-crest {
            width: 54px;
            height: 54px;
            border-radius: 16px;
            background: linear-gradient(135deg, #fcf8f2 0%, #d9483b 65%, #246f85 100%);
            border: 1px solid rgba(252, 248, 242, 0.75);
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.48rem;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.32);
        }

        .cmd-title {
            font-family: 'Playfair Display', Georgia, serif !important;
            font-size: 1.62rem !important;
            font-weight: 700 !important;
            letter-spacing: -0.015em;
            color: #fcf8f2 !important;
            margin: 0;
            line-height: 1.15;
        }

        .cmd-subtitle {
            font-family: 'Plus Jakarta Sans', sans-serif;
            font-size: 0.85rem;
            font-weight: 500;
            letter-spacing: 0.03em;
            color: #f0e3cf;
            margin: 4px 0 0 0;
        }

        .cmd-telemetry {
            display: flex;
            align-items: center;
            gap: 9px;
            flex-wrap: wrap;
            position: relative;
            z-index: 1;
        }

        .cmd-chip {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 7px 13px;
            border-radius: 999px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.72rem;
            font-weight: 600;
            background: rgba(14, 37, 51, 0.76);
            border: 1px solid rgba(252, 248, 242, 0.26);
            color: #fcf8f2;
        }

        .cmd-chip-active {
            background: rgba(88, 180, 196, 0.24);
            border-color: rgba(142, 229, 242, 0.55);
            color: #a8f0fa;
        }

        .cmd-chip-tier {
            background: #fcf8f2;
            border-color: #fcf8f2;
            color: #0e2533;
            font-weight: 700;
        }

        .pane-banner {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: linear-gradient(95deg, rgba(22, 54, 73, 0.88) 0%, rgba(15, 39, 54, 0.86) 100%) !important;
            backdrop-filter: blur(10px);
            border: 1px solid rgba(252, 248, 242, 0.22) !important;
            border-left: 4px solid #f0c987 !important;
            border-radius: 15px;
            padding: 9px 15px;
            margin-bottom: 10px;
            box-shadow: 0 8px 22px rgba(0, 0, 0, 0.26), inset 0 1px 0 rgba(252, 248, 242, 0.12);
        }

        .pane-banner-right {
            border-left: 4px solid #58b4c4 !important;
        }

        .pane-banner-purple {
            border-left: 4px solid #d9483b !important;
        }

        .pane-heading {
            font-family: 'Playfair Display', Georgia, serif !important;
            font-size: 0.98rem !important;
            font-weight: 700 !important;
            letter-spacing: -0.01em;
            color: #fcf8f2 !important;
            margin: 0;
        }

        .pane-tag {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.65rem;
            font-weight: 600;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: #f0c987;
            background: rgba(240, 201, 135, 0.14);
            border: 1px solid rgba(240, 201, 135, 0.36);
            padding: 3px 10px;
            border-radius: 999px;
            white-space: nowrap;
        }

        .pane-tag-cyan {
            color: #9cebf7;
            background: rgba(88, 180, 196, 0.18);
            border-color: rgba(88, 180, 196, 0.42);
        }

        .pane-tag-purple {
            color: #ff9c92;
            background: rgba(217, 72, 59, 0.22);
            border-color: rgba(217, 72, 59, 0.48);
        }

        /* Ukuran header grup parameter dikecilkan dan dibuat ringkas */
        .param-group-card {
            background: linear-gradient(150deg, rgba(21, 51, 69, 0.84) 0%, rgba(13, 34, 47, 0.9) 100%) !important;
            backdrop-filter: blur(8px);
            border: 1px solid rgba(252, 248, 242, 0.18) !important;
            border-radius: 11px;
            padding: 6px 12px;
            margin-top: 8px;
            margin-bottom: 5px;
            box-shadow: 0 4px 12px rgba(0, 0, 0, 0.18), inset 0 1px 0 rgba(252, 248, 242, 0.08) !important;
        }

        .field-label {
            font-family: 'Plus Jakarta Sans', sans-serif;
            font-size: 0.68rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            color: #f0c987;
            margin: 0;
            line-height: 1.25;
            display: flex;
            align-items: center;
            gap: 5px;
        }

        div[role="radiogroup"] {
            display: flex !important;
            flex-wrap: wrap !important;
            gap: 6px !important;
            margin-bottom: 4px !important;
        }

        div[role="radiogroup"] > label {
            background: rgba(13, 35, 49, 0.86) !important;
            border: 1px solid rgba(252, 248, 242, 0.18) !important;
            border-radius: 9px !important;
            padding: 3px 10px !important;
            margin-right: 0 !important;
            cursor: pointer !important;
            transition: all 0.18s ease !important;
            box-shadow: 0 3px 8px rgba(0, 0, 0, 0.16);
        }

        div[role="radiogroup"] > label:hover {
            border-color: rgba(88, 180, 196, 0.65) !important;
            background: rgba(36, 111, 133, 0.34) !important;
            transform: translateY(-1px);
        }

        div[role="radiogroup"] > label:has(input:checked) {
            background: linear-gradient(135deg, #246f85 0%, #195163 58%, #d9483b 135%) !important;
            border: 1px solid #fcf8f2 !important;
            box-shadow: 0 4px 12px rgba(36, 111, 133, 0.38) !important;
        }

        div[role="radiogroup"] > label p {
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.74rem !important;
            color: #fcf8f2 !important;
        }

        [data-testid="stCheckbox"] > label {
            background: rgba(13, 35, 49, 0.86) !important;
            border: 1px solid rgba(252, 248, 242, 0.18) !important;
            border-radius: 9px !important;
            padding: 3px 9px !important;
            transition: all 0.18s ease !important;
        }

        [data-testid="stCheckbox"] > label:hover {
            border-color: rgba(240, 201, 135, 0.55) !important;
            background: rgba(36, 111, 133, 0.28) !important;
        }

        [data-testid="stCheckbox"] > label:has(input:checked) {
            background: linear-gradient(135deg, #246f85 0%, #195163 62%, #d9483b 135%) !important;
            border-color: #fcf8f2 !important;
            box-shadow: 0 4px 12px rgba(36, 111, 133, 0.32) !important;
        }

        .routing-card {
            background: linear-gradient(135deg, rgba(22, 55, 74, 0.88) 0%, rgba(14, 36, 49, 0.92) 100%);
            backdrop-filter: blur(8px);
            border: 1px solid rgba(88, 180, 196, 0.36);
            border-radius: 12px;
            padding: 8px 12px;
            margin-top: 2px;
            margin-bottom: 6px;
            font-size: 0.76rem;
            line-height: 1.5;
            color: #fcf8f2;
            box-shadow: 0 6px 16px rgba(0, 0, 0, 0.22), inset 0 1px 0 rgba(252, 248, 242, 0.1);
        }

        .routing-card code {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.72rem;
            color: #fcf8f2;
            background: rgba(36, 111, 133, 0.38);
            border: 1px solid rgba(240, 201, 135, 0.35);
            padding: 1px 6px;
            border-radius: 5px;
        }

        .kpi-card {
            position: relative;
            overflow: hidden;
            background: linear-gradient(160deg, rgba(24, 58, 78, 0.88) 0%, rgba(13, 34, 47, 0.94) 100%);
            backdrop-filter: blur(10px);
            border: 1px solid rgba(252, 248, 242, 0.24);
            border-radius: 18px;
            padding: 16px 18px 22px 18px;
            box-shadow: 0 14px 30px rgba(0, 0, 0, 0.32), inset 0 1px 0 rgba(252, 248, 242, 0.16);
        }

        .kpi-card::after {
            content: "";
            position: absolute;
            left: 0;
            right: 0;
            bottom: 0;
            height: 38px;
            pointer-events: none;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 320 44' preserveAspectRatio='none'%3E%3Cpath d='M0,26 C85,6 165,38 320,14 L320,44 L0,44 Z' fill='%23246f85' fill-opacity='0.52'/%3E%3Cpath d='M0,33 C110,18 210,42 320,24 L320,44 L0,44 Z' fill='%2358b4c4' fill-opacity='0.32'/%3E%3C/svg%3E");
            background-size: 100% 100%;
        }

        .kpi-card-glow {
            background: linear-gradient(155deg, rgba(68, 37, 43, 0.86) 0%, rgba(21, 51, 69, 0.92) 62%, rgba(13, 34, 47, 0.95) 100%) !important;
            border: 1px solid rgba(217, 72, 59, 0.52) !important;
        }

        .kpi-card-glow::after {
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 320 44' preserveAspectRatio='none'%3E%3Cpath d='M0,26 C85,6 165,38 320,14 L320,44 L0,44 Z' fill='%23d9483b' fill-opacity='0.55'/%3E%3Cpath d='M0,33 C110,18 210,42 320,24 L320,44 L0,44 Z' fill='%23f0c987' fill-opacity='0.32'/%3E%3C/svg%3E") !important;
        }

        .kpi-label {
            font-family: 'Plus Jakarta Sans', sans-serif;
            font-size: 0.75rem;
            font-weight: 600;
            letter-spacing: 0.03em;
            color: #dce7ef;
            margin-bottom: 6px;
        }

        .kpi-value {
            font-family: 'Playfair Display', Georgia, serif;
            font-size: 1.76rem;
            font-weight: 700;
            color: #fcf8f2;
            line-height: 1.15;
        }

        .kpi-sub {
            font-size: 0.74rem;
            color: #9cebf7;
            margin-top: 6px;
            font-family: 'JetBrains Mono', monospace;
            position: relative;
            z-index: 1;
        }

        .stat-panel {
            background: linear-gradient(160deg, rgba(22, 54, 73, 0.88) 0%, rgba(13, 34, 47, 0.94) 100%);
            backdrop-filter: blur(10px);
            border: 1px solid rgba(252, 248, 242, 0.22);
            border-radius: 18px;
            padding: 16px 18px;
            margin-bottom: 16px;
            box-shadow: 0 14px 32px rgba(0, 0, 0, 0.3), inset 0 1px 0 rgba(252, 248, 242, 0.14);
        }

        .stat-panel-title {
            font-family: 'Playfair Display', Georgia, serif;
            font-size: 1.05rem;
            font-weight: 700;
            color: #fcf8f2;
            margin-bottom: 14px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .stat-panel-badge {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.67rem;
            color: #f0c987;
            background: rgba(240, 201, 135, 0.14);
            border: 1px solid rgba(240, 201, 135, 0.34);
            padding: 3px 10px;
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
            background: rgba(11, 30, 42, 0.82);
            border: 1px solid rgba(252, 248, 242, 0.15);
            border-radius: 12px;
            padding: 9px 13px;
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
            font-family: 'Plus Jakarta Sans', sans-serif;
            font-size: 0.82rem;
            font-weight: 600;
            color: #fcf8f2;
            line-height: 1.2;
        }

        .legend-sub {
            font-size: 0.7rem;
            color: #9db7c9;
        }

        .legend-metrics {
            text-align: right;
            font-family: 'JetBrains Mono', monospace;
            white-space: nowrap;
        }

        .legend-pct {
            font-size: 0.82rem;
            font-weight: 600;
            color: #fcf8f2;
        }

        .legend-val {
            font-size: 0.71rem;
            color: #f0c987;
        }

        .recap-box {
            background: linear-gradient(180deg, rgba(16, 42, 58, 0.9) 0%, rgba(11, 29, 41, 0.95) 100%);
            backdrop-filter: blur(8px);
            border: 1px solid rgba(88, 180, 196, 0.32);
            border-radius: 15px;
            padding: 13px 16px;
            margin-top: 8px;
            margin-bottom: 14px;
            font-size: 0.8rem;
            color: #dce7ef;
        }

        .recap-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding-bottom: 8px;
            margin-bottom: 8px;
            border-bottom: 1px solid rgba(240, 201, 135, 0.18);
            font-family: 'JetBrains Mono', monospace;
            color: #f0c987;
            font-weight: 600;
            font-size: 0.74rem;
        }

        .recap-item {
            margin: 5px 0;
            line-height: 1.45;
            color: #dce7ef;
        }

        .recap-time {
            color: #8ee5f2;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.74rem;
            font-weight: 600;
        }

        .archive-row {
            padding: 12px 15px;
            margin-top: 8px;
            margin-bottom: 6px;
            background: linear-gradient(135deg, rgba(21, 51, 69, 0.88) 0%, rgba(13, 34, 47, 0.94) 100%);
            border: 1px solid rgba(252, 248, 242, 0.18);
            border-radius: 14px;
            font-size: 0.83rem;
            line-height: 1.55;
            color: #fcf8f2;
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
            background: rgba(88, 180, 196, 0.22);
            color: #9cebf7;
            border: 1px solid rgba(88, 180, 196, 0.48);
        }

        .badge-progress {
            background: rgba(240, 201, 135, 0.2);
            color: #f7dba6;
            border: 1px solid rgba(240, 201, 135, 0.45);
        }

        .badge-tba {
            background: rgba(217, 72, 59, 0.24);
            color: #ff9c92;
            border: 1px solid rgba(217, 72, 59, 0.5);
        }

        .stTextArea textarea, .stTextInput input {
            background: linear-gradient(180deg, rgba(10, 27, 38, 0.92) 0%, rgba(8, 21, 30, 0.96) 100%) !important;
            color: #fcf8f2 !important;
            border: 1px solid rgba(252, 248, 242, 0.24) !important;
            border-radius: 14px !important;
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.77rem !important;
            box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.3);
        }

        .stTextArea textarea:focus, .stTextInput input:focus {
            border-color: #58b4c4 !important;
            box-shadow: 0 0 0 2px rgba(88, 180, 196, 0.28), 0 0 16px rgba(217, 72, 59, 0.16) !important;
        }

        [data-testid="stCode"],
        [data-testid="stCodeBlock"],
        [data-testid="stCode"] > div,
        [data-testid="stCodeBlock"] > div {
            background: transparent !important;
            border-radius: 16px !important;
        }

        [data-testid="stCode"] pre,
        [data-testid="stCodeBlock"] pre,
        .stCode pre {
            background: linear-gradient(155deg, rgba(20, 50, 68, 0.92) 0%, rgba(12, 31, 43, 0.96) 62%, rgba(44, 28, 34, 0.92) 100%) !important;
            background-color: #112b3b !important;
            border: 1px solid rgba(252, 248, 242, 0.28) !important;
            border-top: 2px solid rgba(217, 72, 59, 0.65) !important;
            border-radius: 16px !important;
            padding: 16px 18px !important;
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.76rem !important;
            line-height: 1.65 !important;
            color: #fcf8f2 !important;
            box-shadow: 0 14px 34px rgba(0, 0, 0, 0.38), inset 0 1px 0 rgba(252, 248, 242, 0.14) !important;
        }

        [data-testid="stCode"] pre code,
        [data-testid="stCodeBlock"] pre code,
        .stCode pre code {
            background: transparent !important;
            color: #fcf8f2 !important;
            font-family: 'JetBrains Mono', monospace !important;
        }

        [data-testid="stCode"] button,
        [data-testid="stCodeBlock"] button,
        [data-testid="stCodeCopyButton"] {
            background: rgba(24, 58, 78, 0.9) !important;
            border: 1px solid rgba(252, 248, 242, 0.32) !important;
            color: #fcf8f2 !important;
            border-radius: 9px !important;
        }

        [data-testid="stCode"] button:hover,
        [data-testid="stCodeBlock"] button:hover,
        [data-testid="stCodeCopyButton"]:hover {
            background: rgba(217, 72, 59, 0.45) !important;
            border-color: #fcf8f2 !important;
            color: #ffffff !important;
        }

        div.stButton > button {
            border-radius: 12px !important;
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.82rem !important;
            border: 1px solid rgba(252, 248, 242, 0.24) !important;
            background: linear-gradient(145deg, rgba(24, 58, 78, 0.9) 0%, rgba(13, 34, 47, 0.95) 100%) !important;
            color: #fcf8f2 !important;
            box-shadow: 0 6px 16px rgba(0, 0, 0, 0.24), inset 0 1px 0 rgba(252, 248, 242, 0.12) !important;
            transition: all 0.18s ease !important;
        }

        div.stButton > button:hover {
            border-color: #f0c987 !important;
            background: linear-gradient(135deg, rgba(36, 111, 133, 0.48) 0%, rgba(217, 72, 59, 0.34) 100%) !important;
            color: #ffffff !important;
            box-shadow: 0 8px 22px rgba(0, 0, 0, 0.32) !important;
            transform: translateY(-1px);
        }

        div.stButton > button[kind="primary"] {
            background: linear-gradient(95deg, #246f85 0%, #318ba3 45%, #d9483b 100%) !important;
            color: #fcf8f2 !important;
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 700 !important;
            font-size: 0.82rem !important;
            letter-spacing: 0.02em;
            border: 1px solid rgba(252, 248, 242, 0.65) !important;
            padding: 0.58rem 1.15rem !important;
            box-shadow: 0 12px 28px rgba(0, 0, 0, 0.36), 0 0 18px rgba(217, 72, 59, 0.3) !important;
        }

        div.stButton > button[kind="primary"]:hover {
            filter: brightness(1.08);
            box-shadow: 0 14px 32px rgba(217, 72, 59, 0.42) !important;
        }

        [data-testid="stDownloadButton"] > button {
            border-radius: 12px !important;
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.82rem !important;
            background: linear-gradient(145deg, rgba(24, 58, 78, 0.9) 0%, rgba(13, 34, 47, 0.95) 100%) !important;
            border: 1px solid rgba(88, 180, 196, 0.38) !important;
            color: #fcf8f2 !important;
        }

        [data-testid="stDownloadButton"] > button:hover {
            border-color: #f0c987 !important;
            background: linear-gradient(135deg, rgba(36, 111, 133, 0.44) 0%, rgba(217, 72, 59, 0.3) 100%) !important;
            color: #ffffff !important;
        }

        .main [data-testid="stExpander"],
        section.main [data-testid="stExpander"],
        [data-testid="stAppViewContainer"] section.main [data-testid="stExpander"],
        [data-testid="stExpander"] {
            background: linear-gradient(135deg, rgba(21, 51, 69, 0.9) 0%, rgba(12, 31, 43, 0.95) 100%) !important;
            border: 1px solid rgba(252, 248, 242, 0.24) !important;
            border-radius: 15px !important;
            box-shadow: 0 10px 26px rgba(0, 0, 0, 0.3), inset 0 1px 0 rgba(252, 248, 242, 0.12) !important;
            overflow: hidden !important;
        }

        [data-testid="stExpander"] > details,
        [data-testid="stExpander"] details {
            background: transparent !important;
            background-color: transparent !important;
            border: none !important;
        }

        [data-testid="stExpander"] > details > summary,
        [data-testid="stExpander"] details > summary {
            background: linear-gradient(95deg, rgba(24, 58, 78, 0.92) 0%, rgba(15, 39, 54, 0.94) 70%, rgba(62, 34, 40, 0.88) 100%) !important;
            background-color: #143548 !important;
            color: #fcf8f2 !important;
            border-bottom: 1px solid rgba(252, 248, 242, 0.14) !important;
            padding: 0.72rem 1rem !important;
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 600 !important;
            transition: all 0.2s ease !important;
        }

        [data-testid="stExpander"] > details > summary:hover,
        [data-testid="stExpander"] details > summary:hover {
            background: linear-gradient(95deg, rgba(34, 82, 108, 0.94) 0%, rgba(20, 50, 68, 0.96) 70%, rgba(88, 41, 45, 0.9) 100%) !important;
            color: #fcf8f2 !important;
        }

        [data-testid="stExpander"] > details > summary p,
        [data-testid="stExpander"] details > summary p,
        [data-testid="stExpander"] > details > summary span,
        [data-testid="stExpander"] details > summary span {
            color: #fcf8f2 !important;
            font-weight: 600 !important;
        }

        [data-testid="stExpander"] > details > summary svg,
        [data-testid="stExpander"] details > summary svg {
            fill: #f0c987 !important;
            color: #f0c987 !important;
        }

        [data-testid="stExpander"] [data-testid="stExpanderDetails"] {
            background: rgba(11, 29, 41, 0.92) !important;
            padding: 0.9rem 1rem !important;
        }

        [data-testid="stSidebar"] [data-testid="stExpander"],
        [data-testid="stSidebar"] [data-testid="stExpander"] > details {
            background: transparent !important;
            border: none !important;
            border-radius: 0 !important;
            box-shadow: none !important;
        }

        [data-testid="stSidebar"] [data-testid="stExpander"] > details > summary,
        [data-testid="stSidebar"] [data-testid="stExpander"] details > summary {
            background: rgba(18, 46, 63, 0.85) !important;
            border: 1px solid rgba(240, 201, 135, 0.24) !important;
            border-radius: 12px !important;
            padding: 0 0.92rem !important;
        }

        [data-testid="stSidebar"] [data-testid="stExpander"] > details > summary:hover,
        [data-testid="stSidebar"] [data-testid="stExpander"] details > summary:hover {
            background: rgba(36, 111, 133, 0.36) !important;
            border-color: rgba(240, 201, 135, 0.55) !important;
        }

        [data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stExpanderDetails"] {
            background: transparent !important;
            padding: 0.35rem 0 0.2rem 0 !important;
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
            <text x="{cx}" y="{cy - 4}" text-anchor="middle" fill="#fcf8f2" font-family="Playfair Display, Georgia, serif" font-size="22" font-weight="700">0</text>
            <text x="{cx}" y="{cy + 15}" text-anchor="middle" fill="#9db7c9" font-family="JetBrains Mono, monospace" font-size="9" letter-spacing="1">{center_label}</text>
        </svg>
        """

    segments_svg = [
        f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="rgba(22,48,64,0.65)" stroke-width="22" />'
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
        f'<text x="{cx}" y="{cy - 4}" text-anchor="middle" fill="#fcf8f2" font-family="Playfair Display, Georgia, serif" font-size="23" font-weight="700">{total_val}</text>'
    )
    segments_svg.append(
        f'<text x="{cx}" y="{cy + 15}" text-anchor="middle" fill="#f0c987" font-family="JetBrains Mono, monospace" font-size="9" font-weight="700" letter-spacing="1">{center_label}</text>'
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
                <span style="font-family:'JetBrains Mono',monospace; font-weight:700; color:#8ee5f2;">{active_team_lbl}</span>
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
                <span style="font-family:'JetBrains Mono',monospace; color:#fcf8f2;">WIB (UTC+7)</span>
            </div>
            <div class="sb-status-row">
                <span>Tanggal Aktif</span>
                <span style="font-family:'JetBrains Mono',monospace; color:#8ee5f2;">{today_str}</span>
            </div>
            <div class="sb-status-row">
                <span>Laporan Hari Ini</span>
                <span style="font-family:'JetBrains Mono',monospace; color:#ff9c92;">{analytics_summary["today_count"]} laporan</span>
            </div>
            <div class="sb-status-row">
                <span>Total Arsip</span>
                <span style="font-family:'JetBrains Mono',monospace; color:#f0c987;">{history_count} tersimpan</span>
            </div>
        </div>
        <div style="margin-top:14px; padding:12px 14px; border-radius:14px; background:rgba(13,34,47,0.88); border:1px solid rgba(252,248,242,0.18); text-align:center;">
            <div style="font-family:'Playfair Display',Georgia,serif; font-style:italic; font-size:0.86rem; color:#fcf8f2;">Track swiftly. Resolve clearly.</div>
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

        st.markdown('<div class="param-group-card"><div class="field-label">Mode Laporan</div></div>', unsafe_allow_html=True)
        mode = st.radio("Mode Laporan", ["CREATE", "UPDATE"], key="mode_radio", horizontal=True, label_visibility="collapsed")

        def _on_issue_team_change():
            tm = st.session_state.get("issue_team", "DLO")
            st.session_state.att_dlo = (tm == "DLO")
            st.session_state.att_dvo = (tm == "DVO")
            st.session_state.att_dto = (tm == "DTO")

        st.markdown('<div class="param-group-card"><div class="field-label">Tim (DLO / DVO / DTO)</div></div>', unsafe_allow_html=True)
        issue_team = st.radio(
            "Tim (DLO / DVO / DTO)",
            ["DLO", "DVO", "DTO"],
            key="issue_team",
            on_change=_on_issue_team_change,
            horizontal=True,
            label_visibility="collapsed",
        )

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

        st.markdown('<div class="param-group-card"><div class="field-label">Jenis Job (Opsional)</div></div>', unsafe_allow_html=True)
        job_frequency = st.radio(
            "Jenis Job",
            ["Tidak Ditampilkan", "Daily", "Monthly"],
            key="job_frequency",
            horizontal=True,
            label_visibility="collapsed",
        )

        st.markdown('<div class="param-group-card"><div class="field-label">Attendence Team &amp; Deployment</div></div>', unsafe_allow_html=True)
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

        st.markdown('<div class="param-group-card"><div class="field-label">Kontrol Waktu &amp; Status Penyelesaian</div></div>', unsafe_allow_html=True)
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

            st.markdown('<div class="param-group-card"><div class="field-label">Waktu Incident Resolved (WIB)</div></div>', unsafe_allow_html=True)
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

        st.markdown('<div class="param-group-card"><div class="field-label">Incident Severity</div></div>', unsafe_allow_html=True)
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
                "Tim divisi (DVO/DTO/DLO; kata DBA diarahkan ke DTO) mengikuti checklist, dan kode tim 3 huruf kapital (seperti CPO, RCO, RER, CRO) otomatis masuk ke Attendence."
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
                        st.session_state.generated_output = post_process_incident_report(
                            raw_report,
                            raw_points=raw_points,
                            issue_team=issue_team,
                            mark_resolved=mark_resolved,
                            job_frequency=job_frequency,
                        )
                        st.success("Laporan berhasil dibuat! Klik **Simpan ke History File** jika ingin menyimpannya.", icon="✅")
                    except Exception as e:
                        st.error(f"Gagal membuat laporan: {e}", icon="❌")

        if st.session_state.generated_output:
            displayed_output = post_process_incident_report(
                st.session_state.generated_output,
                raw_points=raw_points,
                issue_team=issue_team,
                mark_resolved=mark_resolved,
                job_frequency=job_frequency,
            )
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
                        f'<span style="color:#9db7c9;">Tanggal: <code>{item.get("date", "-")}</code> · Tim: <code>{item.get("team", "-")}</code> · Room: <code>{item.get("teams_room", "-")}</code></span></div>',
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
            ("DLO", analytics["team_counts"]["DLO"], "#58b4c4", "Pipeline & Job Operation"),
            ("DVO", analytics["team_counts"]["DVO"], "#f0c987", "Data Service & BI Operation"),
            ("DTO", analytics["team_counts"]["DTO"], "#d9483b", "Platform, DB & Partner Support"),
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
            ("DTO · Informatica, Cloudera, Kafka", analytics["domain_counts"]["DTO"], "#d9483b", "Platform, DB & Partner Stack"),
            ("DVO · Tableau, BRISIM, Datahub", analytics["domain_counts"]["DVO"], "#f0c987", "Microservice & Reporting"),
            ("DLO · Job Daily & Monthly", analytics["domain_counts"]["DLO"], "#58b4c4", "Scheduled & Batch Pipelines"),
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
                    <div style="color:#9db7c9; margin-top:4px;">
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
