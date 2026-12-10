"""Print fresh secrets for .env. Run: python scripts/generate_keys.py"""

import base64
import os
import secrets


def b64key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


print(f"TPA_JWT_SECRET={secrets.token_urlsafe(48)}")
print(f"TPA_ENCRYPTION_KEYS=k1:{b64key()}")
print(f"TPA_BLIND_INDEX_KEY={b64key()}")
