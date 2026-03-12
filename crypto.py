"""AES-256-GCM 对称加密/解密，用于保护存储在 SQLite 中的 GitHub token。"""
import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from config import SECRET_KEY


def encrypt(plaintext: str) -> str:
    """加密字符串，返回 base64(nonce + ciphertext)。"""
    nonce = os.urandom(12)
    aesgcm = AESGCM(SECRET_KEY)
    ct = aesgcm.encrypt(nonce, plaintext.encode(), None)
    return base64.b64encode(nonce + ct).decode()


def decrypt(token: str) -> str:
    """解密 encrypt() 生成的字符串。"""
    data = base64.b64decode(token.encode())
    nonce, ct = data[:12], data[12:]
    aesgcm = AESGCM(SECRET_KEY)
    return aesgcm.decrypt(nonce, ct, None).decode()
