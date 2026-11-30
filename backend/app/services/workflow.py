"""Common errors and audit entries for transactional workflows."""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import AuditLogRow


class WorkflowError(Exception):
    def __init__(self, status: int, detail: str):
        self.status = status
        super().__init__(detail)


def audit(session: Session, actor: str, action: str, entity_key: str, after: dict,
          before: dict | None = None) -> None:
    session.add(AuditLogRow(ts=datetime.now(timezone.utc), actor=actor, action=action,
                            entity=action.partition(".")[0], entity_key=entity_key, before=before, after=after))
