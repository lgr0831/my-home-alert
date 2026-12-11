"""웹 푸시용 VAPID 키 한 쌍 만들기.

    pip install cryptography
    python scripts/gen_vapid.py

출력된 PRIVATE 값은 GitHub 시크릿 VAPID_PRIVATE_KEY 에,
PUBLIC 값은 docs/config.js 의 VAPID_PUBLIC_KEY 에 넣으세요.
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


key = ec.generate_private_key(ec.SECP256R1())
priv = key.private_numbers().private_value.to_bytes(32, "big")
pub = key.public_key().public_bytes(
    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
)
print("VAPID_PRIVATE_KEY (GitHub 시크릿):", b64url(priv))
print("VAPID_PUBLIC_KEY  (docs/config.js):", b64url(pub))
