import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

# DATABASE_URL = os.getenv(
#     "DATABASE_URL",
#     "postgresql+psycopg://storeuser:storeuser@localhost:5432/medical_store",
# )

# CORS_ORIGINS = [
#     origin.strip()
#     for origin in os.getenv(
#         "CORS_ORIGINS",
#         "http://localhost:5173,http://127.0.0.1:5173,https://localhost,capacitor://localhost",
#     ).split(",")
#     if origin.strip()
# ]
DATABASE_URL: str = os.getenv("DATABASE_URL")
CORS_ORIGINS: list[str] = __import__("json").loads(os.getenv("CORS_ORIGINS") or '["http://localhost:5173"]')
SECRET_KEY = os.getenv("SECRET_KEY", "medistore-dev-secret-change-in-production")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))
