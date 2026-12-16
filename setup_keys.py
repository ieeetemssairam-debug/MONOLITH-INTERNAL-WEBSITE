"""Ask for the PIN and passwords once, then save them to Railway and to .env.

    python setup_keys.py
"""
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent


def ask(prompt, valid, hint):
    while True:
        value = input(prompt).strip()
        if valid(value):
            return value
        print("  " + hint)


def railway(*args, stdin=None):
    program = shutil.which("railway")
    if not program:
        sys.exit("The Railway CLI was not found. Open a new terminal and try again.")
    if subprocess.run([program, *args], input=stdin, text=True, cwd=ROOT).returncode:
        sys.exit("Railway refused that step (see the message above). Nothing else was changed.")


def save_env(values):
    path = ROOT / ".env"
    source = path if path.exists() else ROOT / ".env.example"
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    for name, value in values.items():
        line = f"{name}={value}"
        for i, old in enumerate(lines):
            if old.startswith(name + "="):
                lines[i] = line
                break
        else:
            lines.append(line)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    pin = ask("Choose a staff PIN for volunteers (6 or more digits): ",
              lambda v: v.isdigit() and len(v) >= 6, "Use at least 6 digits.")
    key = ask("Choose an admin key (12+ characters), or press Enter to generate one: ",
              lambda v: not v or len(v) >= 12, "Use at least 12 characters, or leave it empty.")
    key = key or secrets.token_urlsafe(24)
    password = ask("Gmail app password for the sender (16 letters), or press Enter to add it later: ",
                   lambda v: not v or len(v.replace(" ", "")) == 16,
                   "An app password is 16 letters. It is not your normal Gmail password.")

    values = {"ADMIN_KEY": key}
    if password:
        values["SMTP_APP_PASSWORD"] = password.replace(" ", "")
    save_env(values)
    print("Saved to .env")

    for name, value in (("STAFF_PIN", pin), ("ADMIN_KEY", key)):
        railway("variable", "set", name, "--stdin", "--service", "web", "--skip-deploys", stdin=value)
    railway("redeploy", "--service", "web", "--yes")
    print("\nDone. The site restarts in about a minute.")
    print("Your admin key is on the ADMIN_KEY line of the .env file.")


if __name__ == "__main__":
    main()
