"""Keeps API keys in the macOS Keychain. The settings file holds only a reference."""

import uuid

import Security

PREFIX = "keychain:"
_SERVICE = "DEUS"


def _item(account: str) -> dict:
    return {
        Security.kSecClass: Security.kSecClassGenericPassword,
        Security.kSecAttrService: _SERVICE,
        Security.kSecAttrAccount: account,
    }


def encrypt(text: str) -> str:
    if not text:
        return ""
    account = uuid.uuid5(uuid.NAMESPACE_OID, str(uuid.getnode()) + text).hex
    status, _ = Security.SecItemAdd({**_item(account), Security.kSecValueData: text.encode()}, None)
    if status not in (0, Security.errSecDuplicateItem):
        raise OSError(f"Keychain error {status}")
    return PREFIX + account


def decrypt(value: str) -> str:
    """Return the plain key, or an empty string if this user cannot read it."""
    if not value.startswith(PREFIX):
        return value
    status, data = Security.SecItemCopyMatching(
        {**_item(value.removeprefix(PREFIX)), Security.kSecReturnData: True}, None)
    return bytes(data).decode() if status == 0 and data else ""


def delete(text: str) -> None:
    """Take a key out of the Keychain, where it outlives the settings file."""
    if text:
        status = Security.SecItemDelete(_item(encrypt(text).removeprefix(PREFIX)))
        if status != 0:
            raise OSError(f"Keychain error {status}")
