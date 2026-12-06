import os
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
TEMPERATURE = 0.2

TEMPLATE_ACUAN = """INCIDENT NOTIFICATION
=====================
Incident Name: [DLO] [MTH] - SLIK Fact Lanjutan mengalami Anomali Durasi
IRIS:INC26120570344 
Incident Status: IN PROGRESS
Incident Severity: P3 (MEDIUM)
Incident Start: [05/12/2026 01:20]
Incident Resolved: 

RCA : Terindikasi bahwa terdapat Bad data pada tabel T_DEBITUR_INDIVIDU.

Service Impacted:
- Rangkaian SLIK Monthly

Resolution : Setelah di diskusikan oleh tim RER, terkait Bad data tersebut memerlukan konfirmasi oleh Tim CRO. 

Attendence:
DLO ✅ : 01:43
RER ⏳ : --:--
CRO ⏳ : --:--
QC  ⏳ : --:--

[Description/Chronology]

[05/12/2026 01:20]
Tim DLO memonitor job SLIK SLIK_PROSES_LANJUTAN_TAHAP2 (003b PEMBENTUKAN RELASI TAHAP 2.dtsx) dan terapantau mengalami anomali durasi

[05/12/2026 01:20]
Hasil basic checking :
- Melakukan Pengecekan Kembali pada data menggunakan query pre-req berdasarkan SOP SLIK untuk menjalankan step SLIK_PROSES_LANJUTAN_TAHAP2 dan terpantau tidak ada duplikat
- Melakukan Pengecekan utilisasi pada server DB dan DNS SLIK bersama tim DTO, tidak terdapat blocking proses, utilisasi server terpantau aman dan tidak ada latency.

[05/12/2026 01:43]
Tim DLO melakukan eskalasi dan koordinasi dengan tim RER (link ruang koordinasi dicantumkan sesuai kejadian).

[05/12/2026 03:00]
Tim DLO melakukan pengecekan bersama Tim RER terdapat bad data pada Tabel T_DEBITUR_INDIVIDU. dan saat masih menunggu konfirmasi dan kehadiran Tim CRO"""
