from typing import Final

from lavian.identity.types import EmployeeStatus, Permission, Principal, Role

_ADMIN_PERMISSIONS: Final = (Permission.MANAGE_EMPLOYEES, Permission.MANAGE_DOCUMENTS)


class PermissionPolicy:
    @staticmethod
    def allows(principal: Principal, permission: Permission) -> bool:
        if principal.employee_id is None or principal.status != EmployeeStatus.ACTIVE:
            return False
        return permission == Permission.CHAT or (
            permission in _ADMIN_PERMISSIONS and principal.role == Role.ADMIN
        )
