from lavian.identity.types import EmployeeStatus, Permission, Principal, Role


class PermissionPolicy:
    @staticmethod
    def allows(principal: Principal, permission: Permission) -> bool:
        if principal.employee_id is None or principal.status != EmployeeStatus.ACTIVE:
            return False
        return permission == Permission.CHAT or (
            permission == Permission.MANAGE_EMPLOYEES and principal.role == Role.ADMIN
        )
