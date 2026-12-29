from hashlib import pbkdf2_hmac
import secrets
from pathlib import Path
from getpass import getpass

def digest(password, salt):
    return pbkdf2_hmac('sha256', password.encode(), salt, 600000).hex()

def verifier(password):
    salt = secrets.token_bytes(16)
    return salt.hex() + ':' + digest(password, salt)

def matches(password, record):
    salt, expected = record.strip().split(':')
    return secrets.compare_digest(digest(password, bytes.fromhex(salt)), expected)

if __name__ == '__main__':
    password = getpass('New website password: ')
    if len(password)<10 or not password.isascii() or password.strip()!=password or password!=getpass('Confirm password: '):
        raise SystemExit('Use 10+ ASCII characters without outer spaces and enter the same password twice.')
    Path(__file__).with_name('website.auth').write_text(verifier(password),encoding='ascii')
