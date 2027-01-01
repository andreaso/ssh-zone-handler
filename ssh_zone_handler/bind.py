"""BIND specific subclasses"""

from .base import SshZoneSudoers


class BindSudoers(SshZoneSudoers):
    """Pre-generate needed BIND sudoers rules"""

    def _server_command_rules(self) -> list[str]:
        rules: list[str] = []
        for cmd in ["retransfer", "zonestatus"]:
            rule = (
                f"{self.login_user}\tALL=({self.service_user}) NOPASSWD: "
                + f"/usr/sbin/rndc {cmd} *"
            )
            rules.append(rule)
        return rules
