import base64
import hashlib
import hmac

from cryptography.fernet import Fernet
from django.conf import settings


def _cipher():
    """Create the encryptor from the private-detail key in Django settings."""
    return Fernet(settings.PRIVATE_DETAILS_ENCRYPTION_KEY.encode("ascii"))


def encrypt_answer(answer):
    return _cipher().encrypt(_normalise(answer).encode("utf-8")).decode("ascii")


def decrypt_answer(encrypted_answer):
    return _cipher().decrypt(encrypted_answer.encode("ascii")).decode("utf-8")


def answers_match(saved_answer, submitted_answer):
    saved = _normalise(saved_answer).encode("utf-8")
    submitted = _normalise(submitted_answer).encode("utf-8")
    return hmac.compare_digest(saved, submitted)


def _normalise(answer):
    return " ".join(answer.casefold().split())


def make_development_key(secret_key):
    digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii")
