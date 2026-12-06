import sys
from generator import generate_incident_notification

try:
    import pyperclip
except ImportError:
    pyperclip = None


def read_multiline_input(prompt_title: str) -> str:
    print(f"\n{prompt_title}")
    print("(Ketik lalu tekan Enter. Jika sudah selesai, ketik END di baris baru lalu Enter)")
    print("-" * 60)
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().upper() == "END":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def main():
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "create"
    if mode not in ("create", "update"):
        print("Penggunaan: python app_cli.py [create|update]")
        sys.exit(1)

    existing_incident = ""
    if mode == "update":
        existing_incident = read_multiline_input(
            "Tempelkan teks INCIDENT NOTIFICATION sebelumnya:"
        )

    raw_points = read_multiline_input(
        "Masukkan poin pengecekan, analisa/RCA, workaround/resolusi, kronologi, dan kehadiran tim:"
    )

    try:
        result = generate_incident_notification(
            raw_points=raw_points, existing_incident=existing_incident
        )
        print("\n" + "=" * 60)
        print("HASIL INCIDENT NOTIFICATION")
        print("=" * 60 + "\n")
        print(result)

        if pyperclip is not None:
            try:
                pyperclip.copy(result)
                print("\n[Info] Hasil sudah otomatis disalin ke clipboard.")
            except Exception:
                pass
    except Exception as e:
        print(f"\n[Error] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
