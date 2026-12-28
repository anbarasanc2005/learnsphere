import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "learnsphere-secret-key")
    if os.environ.get("RENDER"):
        SQLALCHEMY_DATABASE_URI = "sqlite:////tmp/learnsphere_final.db"
    else:
        SQLALCHEMY_DATABASE_URI = "sqlite:///learnsphere_final.db"
    SQLALCHEMY_TRACK_MODIFICATIONS = False