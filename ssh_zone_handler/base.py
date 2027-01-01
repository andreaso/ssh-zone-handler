"""Base classes"""

import logging
import re
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from subprocess import CalledProcessError, CompletedProcess, run
from typing import Final

from .types import UserConf, ZoneHandlerConf


class InvokeError(Exception):
    """Used to propagate an error to the top level wrapper method"""


class SshZoneHandler:
    """Parse shared config, define constants, etc"""

    def __init__(self, config: ZoneHandlerConf) -> None:
        self.config: ZoneHandlerConf = config
        self.journal_user: Final[str] = config.system.journalctl_user
        self.login_user: Final[str] = config.system.login_user
        self.service_user: Final[str] = config.system.server_user
        service_unit: Final[str] = config.system.systemd_unit

        self.journal_cmd: Final[tuple[str, str, str, str]] = (
            "/usr/bin/journalctl",
            f"--unit={service_unit}",
            "--since=-5days",
            "--utc",
        )


class SshZoneAuthorizedKeys(SshZoneHandler):
    """Common class to output authorized_keys entries"""

    def output(self) -> None:
        """Outputs all the configured ssh keys"""

        wrapper = Path(sys.argv[0]).absolute().parent / "szh-wrapper"

        user: str
        conf: UserConf
        for user, conf in self.config.users.items():
            ssh_key: str
            for ssh_key in conf.ssh_keys:
                print(f'command="{wrapper} {user}",restrict {ssh_key}')


class SshZoneSudoers(SshZoneHandler):
    """Common class to pre-generate needed sudoers rules"""

    def __log_rule(self) -> list[str]:
        command = " ".join(self.journal_cmd)
        rule = f"{self.login_user}\tALL=({self.journal_user}) NOPASSWD: {command}"
        return [rule]

    def _server_command_rules(self) -> list[str]:
        rules: list[str] = []
        for cmd in ["retransfer", "zonestatus"]:
            rule = (
                f"{self.login_user}\tALL=({self.service_user}) NOPASSWD: "
                + f"/usr/sbin/rndc {cmd} *"
            )
            rules.append(rule)
        return rules

    def generate(self) -> None:
        """Outputs all the needed sudoers rules."""

        all_rules: list[str] = []
        all_rules += self.__log_rule()
        all_rules += self._server_command_rules()

        for rule in all_rules:
            print(rule)


class SshZoneCommand(SshZoneHandler):
    """Command class to runs the actual commands"""

    def __init__(self, config: ZoneHandlerConf) -> None:
        super().__init__(config)

        self.sudo_prefix: Final[tuple[str, str]] = (
            "/usr/bin/sudo",
            f"--user={self.service_user}",
        )
        self.rndc_prefix: Final[tuple[str, ...]] = self.sudo_prefix + (
            "/usr/sbin/rndc",
        )

    @staticmethod
    def __parse(
        ssh_command: str,
        user_zones: Sequence[str],
    ) -> tuple[str | None, list[str]]:
        args: list[str] = ssh_command.split()
        command: str | None = None
        zones: list[str] = []

        if args[0] in ["help", "list", "dump", "logs", "retransfer"]:
            command = args[0]
        args.pop(0)

        for arg in args:
            if arg in user_zones:
                zones.append(arg)

        return command, zones

    @staticmethod
    def _runner(command: Sequence[str], failure: str) -> CompletedProcess[str]:
        try:
            result = run(command, capture_output=True, check=True, text=True)
        except (FileNotFoundError, CalledProcessError) as err:
            logging.debug("%s: %s", type(err).__name__, str(err))
            if isinstance(err, CalledProcessError):
                logging.debug(err.stderr)
            raise InvokeError(failure) from err

        return result

    @staticmethod
    def __usage() -> None:
        print("usage: command [ZONE]")
        print()
        print("help\t\t\tDisplay this help message")
        print("list\t\t\tList available zones")
        print("dump ZONE\t\tOutput full content of ZONE")
        print("logs ZONE1 [ZONE2]\tOutput the last five days' log entries for ZONE(s)")
        print("retransfer ZONE\t\tTrigger a full (AXFR) retransfer of ZONE")

    @staticmethod
    def _filter_logs(log_lines: list[str], zones: list[str]) -> Iterator[str]:
        for line in log_lines:
            for zone in zones:
                if (
                    f"zone {zone}/IN" in line
                    or f"'retransfer {zone}'" in line
                    or f"'{zone}/AXFR/IN'" in line
                    or f"'{zone}/IN'" in line
                    or f"'{zone}'" in line
                ):
                    yield line

    def __logs(self, zones: list[str]) -> None:
        zones_str = ", ".join(zones)
        failure = f"Failed to output log lines for the following zone(s): {zones_str}"
        command = ("/usr/bin/sudo", f"--user={self.journal_user}") + self.journal_cmd

        result: CompletedProcess[str] = self._runner(command, failure)
        log_lines = result.stdout.split("\n")

        line: str
        for line in self._filter_logs(log_lines, zones):
            print(line)

    def __lookup(self, zone: str, failure: str) -> str | None:
        zone_file: str | None = None
        command = self.rndc_prefix + ("zonestatus", zone)

        result: CompletedProcess[str] = self._runner(command, failure)

        pattern = re.compile(r"^([^:]+): (.+)$")
        for line in result.stdout.split("\n"):
            matched = pattern.match(line)
            if matched and matched.group(1) == "files":
                zone_file = matched.group(2)
                break

        return zone_file

    def _dump(self, zone: str) -> None:
        lookup_failure = f'Failed to lookup zone file for zone "{zone}"'
        zone_file: str | None = self.__lookup(zone, lookup_failure)
        if not zone_file:
            raise InvokeError(lookup_failure)

        command = (
            "/usr/bin/named-compilezone",
            "-j",
            "-f",
            "raw",
            "-o",
            "-",
            zone,
            zone_file,
        )

        run_failure = f'Failed to dump content of zone "{zone}"'
        result: CompletedProcess[str] = self._runner(command, run_failure)
        zone_content = result.stdout.rstrip()

        print(zone_content)

    def _retransfer(self, zone: str) -> None:
        failure = f'Failed to trigger retransfer of zone "{zone}"'
        command = self.rndc_prefix + ("retransfer", zone)

        self._runner(command, failure)
        print(f'Triggering retransfer of zone "{zone}"')

    def invoke(self, ssh_command: str, username: str) -> None:
        """
        Pick what, if any, command to invoke.

        :param ssh_command: The full SSH_ORIGINAL_COMMAND
        :param username: Current user, executing the program
        """

        user_zones: Sequence[str] = tuple(self.config.users[username].zones)
        if not user_zones:
            raise InvokeError(f'No zones configured for user "{username}"')

        command: str | None
        zones: list[str]
        command, zones = self.__parse(ssh_command, user_zones)

        if not command:
            raise InvokeError('Invalid command, try "help"')

        if command == "help":
            logging.info("'%s' runs help command", username)
            self.__usage()
        elif command == "list":
            logging.info("'%s' lists available zones", username)
            for uzn in user_zones:
                print(uzn)
        elif not zones:
            raise InvokeError("No valid zone provided")
        elif command == "dump":
            logging.info(
                "'%s' requests dump of '%s' zone content",
                username,
                zones[0],
            )
            self._dump(zones[0])
        elif command == "logs":
            logging.info(
                "'%s' requests log output for the following zone(s): %s",
                username,
                ", ".join(zones),
            )
            self.__logs(zones)
        elif command == "retransfer":
            logging.info(
                "'%s' requests '%s' AXFR zone retransfer",
                username,
                zones[0],
            )
            self._retransfer(zones[0])
