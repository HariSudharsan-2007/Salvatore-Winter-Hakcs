import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "layers" / "shared" / "python"))

os.environ.update(
    AWS_DEFAULT_REGION="ap-south-1",
    AWS_ACCESS_KEY_ID="test",
    AWS_SECRET_ACCESS_KEY="test",
    ENV="dev",
    TABLE_NAME="bk-dev-main",
    CONFIG_PATH="/bk/dev/",
    POWERTOOLS_SERVICE_NAME="test",
    PHOTO_BUCKET="bk-dev-photos",
)
