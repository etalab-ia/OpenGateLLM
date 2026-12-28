from dataclasses import dataclass


@dataclass
class KeyNameReservedError:
    name: str


@dataclass
class KeyExpirationInvalidError:
    max_expiration_days: int


@dataclass
class KeyNotFoundError:
    id: int


@dataclass
class UserCannotCreateKeyError:
    user_id: int


@dataclass
class UserCannotReadKeysError:
    user_id: int


@dataclass
class UserCannotReadKeyError:
    user_id: int


@dataclass
class UserCannotDeleteKeyError:
    user_id: int
