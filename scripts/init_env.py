"""Create fresh local credentials once. Existing configuration belongs to the operator."""
import secrets
from pathlib import Path

target = Path(__file__).resolve().parent.parent / ".env"
try:
    with target.open("x", encoding="utf-8") as output:
        output.write(f"DJANGO_SECRET_KEY={secrets.token_urlsafe(64)}\n")
        output.write(f"POSTGRES_PASSWORD={secrets.token_urlsafe(40)}\n")
except FileExistsError:
    print("Existing .env preserved. Check that DJANGO_SECRET_KEY and POSTGRES_PASSWORD are set.")
else:
    print("Created .env with private local credentials.")
