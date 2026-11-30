"""Writes build_env/.env: the only settings that go inside the installed app.

Run by build_installer.bat. It copies a fixed list of public settings out of your .env, so
anything else you keep there is never shipped. It stops the build if the database address or
key is missing, or if the key is the secret service_role key.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import dotenv_values  # noqa: E402

from balanse.auth import AuthError, online_settings  # noqa: E402

# Everything listed here can be read by anyone who has the installer
PUBLIC = ("SUPABASE_URL", "SUPABASE_ANON_KEY", "BALANSE_EMAIL", "CURRENCY_SYMBOL")


def main() -> int:
    source = ROOT / ".env"
    if not source.is_file():
        print("No .env file found. Copy .env.example to .env and fill in the Supabase settings.")
        return 1
    values = dotenv_values(source, encoding="utf-8-sig")
    chosen = {key: values[key].strip() for key in PUBLIC if (values.get(key) or "").strip()}
    try:
        online_settings(chosen)      # only the listed names: this is exactly what the installed app will see
    except AuthError as problem:
        print(problem)
        return 1
    if any("'" in value or "\n" in value for value in chosen.values()):
        print("A setting in .env contains a quote mark or a line break. Remove it and build again.")
        return 1
    folder = ROOT / "build_env"
    folder.mkdir(exist_ok=True)
    (folder / ".env").write_text("".join(f"{key}='{value}'\n" for key, value in chosen.items()), encoding="utf-8")
    print("Settings going into the app: " + ", ".join(chosen))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
