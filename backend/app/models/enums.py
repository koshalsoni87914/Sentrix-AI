import enum


class UserRole(str, enum.Enum):
    """RBAC user roles defined in PRD section 2."""

    ADMIN = "admin"
    SECURITY_OPERATOR = "security_operator"
    VIEWER = "viewer"


class Severity(str, enum.Enum):
    """Restricted zone and intrusion alert severity levels."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class EventStatus(str, enum.Enum):
    """Intrusion alert lifecycle states defined in PRD section 3 (F5)."""

    NEW = "new"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    FALSE_POSITIVE = "false_positive"


class NotificationChannel(str, enum.Enum):
    """Supported outbound notification channels."""

    TELEGRAM = "telegram"
    EMAIL = "email"
