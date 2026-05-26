from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    GUEST = "guest"
    APPROVED = "approved"
    PREMIUM = "premium"
    BLOCKED = "blocked"


class Permission(StrEnum):
    CAN_WRITE_MESSAGES = "can_write_messages"
    CAN_VIEW_BASIC_CONTACTS = "can_view_basic_contacts"
    CAN_VIEW_FULL_CONTACTS = "can_view_full_contacts"
    CAN_VIEW_MUSIC = "can_view_music"
    CAN_VIEW_BASIC_INFO = "can_view_basic_info"
    CAN_VIEW_FULL_INFO = "can_view_full_info"
    CAN_VIEW_FILES = "can_view_files"
    CAN_SEND_MEDIA = "can_send_media"
    CAN_ACCESS_PRIVATE_SECTIONS = "can_access_private_sections"


ROLE_DEFAULT_PERMISSIONS: dict[Role, set[Permission]] = {
    Role.OWNER: {
        Permission.CAN_WRITE_MESSAGES,
        Permission.CAN_VIEW_BASIC_CONTACTS,
        Permission.CAN_VIEW_FULL_CONTACTS,
        Permission.CAN_VIEW_MUSIC,
        Permission.CAN_VIEW_BASIC_INFO,
        Permission.CAN_VIEW_FULL_INFO,
        Permission.CAN_VIEW_FILES,
        Permission.CAN_SEND_MEDIA,
        Permission.CAN_ACCESS_PRIVATE_SECTIONS,
    },
    Role.GUEST: {Permission.CAN_WRITE_MESSAGES},
    Role.APPROVED: {
        Permission.CAN_WRITE_MESSAGES,
        Permission.CAN_VIEW_BASIC_CONTACTS,
        Permission.CAN_VIEW_BASIC_INFO,
    },
    Role.PREMIUM: {
        Permission.CAN_WRITE_MESSAGES,
        Permission.CAN_VIEW_BASIC_CONTACTS,
        Permission.CAN_VIEW_FULL_CONTACTS,
        Permission.CAN_VIEW_MUSIC,
        Permission.CAN_VIEW_BASIC_INFO,
        Permission.CAN_VIEW_FULL_INFO,
        Permission.CAN_VIEW_FILES,
        Permission.CAN_SEND_MEDIA,
        Permission.CAN_ACCESS_PRIVATE_SECTIONS,
    },
    Role.BLOCKED: set(),
}
