# ruff: noqa: FLY002
"""Testing top level functionality"""

import os
import sys
from pathlib import Path

import pytest

from ssh_zone_handler.base import SshZoneCommand
from ssh_zone_handler.cli import (
    ConfigFileError,
    _read_config,
    ssh_keys,
    sudoers,
    wrapper,
)


def test_cli_read_config():
    example_config = _read_config(Path("./tests/data/example-config.yaml"))
    assert example_config.model_dump() == {
        "system": {
            "journalctl_user": "szh-logviewer",
            "login_user": "zones",
            "server_type": "bind",
            "server_user": "bind",
            "systemd_unit": "named.service",
        },
        "users": {
            "alice": {
                "ssh_keys": [
                    "sk-ssh-ed25519@openssh.com AAAAGnNrLXNzaC1lZDI1NTE5QG9wZW5zc2guY29tAAAAIGlLAm/yjw76GuHsUDlqEJMrIRiyHSMlXlx/XlpRn1dfAAAABHNzaDo=",
                    "sk-ecdsa-sha2-nistp384@openssh.com AAAAInNrLWVjZHNhLXNoYTItbmlzdHAzODRAb3BlbnNzaC5jb20AAAAIbmlzdHAzODQAAABhBP/6iyvcPyy2qP82CFHZErfbDInv2KI86qUGI4jBg8OFpOmyoaSeO0Y1+eI3bF0UdBkYsljamw905qr09eQc0Shze/A43CIM5XDGIGXIWEyzxpGk9DpNt5sozLKz0R5KMQAAAAtzc2g6dGVzdDEwNw==",
                    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIOy9uTo12niUl2JCWUebyzr/5pMa64BuFc/0nGjtQad",
                ],
                "zones": ["example.com", "example.net"],
            },
            "bob": {
                "ssh_keys": [
                    "sk-ecdsa-sha2-nistp256@openssh.com AAAAInNrLWVjZHNhLXNoYTItbmlzdHAyNTZAb3BlbnNzaC5jb20AAAAIbmlzdHAyNTYAAABBBPnGjVz9axrV3stm+5onXYSO/MIOdggKBw5Y5jYJReqwnkIuQ+OMME6oQUuvev+hCURpnKBlfC8zcHRKWUYFF1IAAAAEc3NoOg==",
                ],
                "zones": ["example.org"],
            },
        },
    }

    alternative_config = _read_config(Path("./tests/data/alternative-config.yaml"))
    assert alternative_config.model_dump() == {
        "system": {
            "journalctl_user": "odin",
            "login_user": "zones",
            "server_type": "bind",
            "server_user": "named",
            "systemd_unit": "bind9.service",
        },
        "users": {
            "bob": {
                "ssh_keys": [],
                "zones": [],
            },
        },
    }

    with pytest.raises(ConfigFileError):
        _read_config(Path("./tests/data/outdated-config.yaml"))


def test_cli_zone_ssh_keys(caplog, capsys):
    wrapper = Path(sys.argv[0]).absolute().parent / "szh-wrapper"

    ssh_keys(Path("./tests/data/example-config.yaml"))
    captured_expected = capsys.readouterr()

    assert captured_expected.out == "\n".join(
        [
            f'command="{wrapper} alice",restrict sk-ssh-ed25519@openssh.com AAAAGnNrLXNzaC1lZDI1NTE5QG9wZW5zc2guY29tAAAAIGlLAm/yjw76GuHsUDlqEJMrIRiyHSMlXlx/XlpRn1dfAAAABHNzaDo=',
            f'command="{wrapper} alice",restrict sk-ecdsa-sha2-nistp384@openssh.com AAAAInNrLWVjZHNhLXNoYTItbmlzdHAzODRAb3BlbnNzaC5jb20AAAAIbmlzdHAzODQAAABhBP/6iyvcPyy2qP82CFHZErfbDInv2KI86qUGI4jBg8OFpOmyoaSeO0Y1+eI3bF0UdBkYsljamw905qr09eQc0Shze/A43CIM5XDGIGXIWEyzxpGk9DpNt5sozLKz0R5KMQAAAAtzc2g6dGVzdDEwNw==',
            f'command="{wrapper} alice",restrict ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIOy9uTo12niUl2JCWUebyzr/5pMa64BuFc/0nGjtQad',
            f'command="{wrapper} bob",restrict sk-ecdsa-sha2-nistp256@openssh.com AAAAInNrLWVjZHNhLXNoYTItbmlzdHAyNTZAb3BlbnNzaC5jb20AAAAIbmlzdHAyNTYAAABBBPnGjVz9axrV3stm+5onXYSO/MIOdggKBw5Y5jYJReqwnkIuQ+OMME6oQUuvev+hCURpnKBlfC8zcHRKWUYFF1IAAAAEc3NoOg==\n',
        ]
    )

    caplog.clear()
    ssh_keys(Path("./tests/data/alternative-config.yaml"))
    captured_alternate_expected = capsys.readouterr()

    assert captured_alternate_expected.out == "\n".join([])

    caplog.clear()
    with pytest.raises(SystemExit):
        sudoers(Path("./tests/data/duplicate-ssh-keys-config.yaml"))


def test_cli_zone_sudoers(caplog, capsys):
    sudoers(Path("./tests/data/example-config.yaml"))
    captured_expected = capsys.readouterr()

    assert captured_expected.out == "\n".join(
        [
            "zones\tALL=(szh-logviewer) NOPASSWD: /usr/bin/journalctl --unit=named.service --since=-5days --utc",
            "zones\tALL=(bind) NOPASSWD: /usr/sbin/rndc retransfer *",
            "zones\tALL=(bind) NOPASSWD: /usr/sbin/rndc zonestatus *\n",
        ]
    )

    caplog.clear()
    with pytest.raises(SystemExit):
        sudoers(Path("./tests/data/outdated-config.yaml"))
    captured_outdated = caplog.text
    assert (
        "Invalid server side config file\n\n5 validation errors for ZoneHandlerConf"
        in captured_outdated
    )


def test_cli_zone_wrapper(caplog, capsys, mocker):
    mocker.patch("sys.argv", ["_", "alice"])

    os.environ["SSH_ORIGINAL_COMMAND"] = "list"
    wrapper(Path("./tests/data/example-config.yaml"))
    captured_passing = capsys.readouterr()
    assert captured_passing.out == "example.com\nexample.net\n"

    caplog.clear()
    os.environ["SSH_ORIGINAL_COMMAND"] = "sing"
    with pytest.raises(SystemExit):
        wrapper(Path("./tests/data/example-config.yaml"))
    captured_invalid = caplog.text
    assert captured_invalid == 'Invalid command, try "help"\n'

    caplog.clear()
    os.environ["SSH_ORIGINAL_COMMAND"] = "logs example.org"
    with pytest.raises(SystemExit):
        wrapper(Path("./tests/data/example-config.yaml"))
    captured_wrong_zone = caplog.text
    assert captured_wrong_zone == "No valid zone provided\n"

    caplog.clear()
    os.environ["SSH_ORIGINAL_COMMAND"] = "list"
    with pytest.raises(SystemExit):
        wrapper(Path("./tests/data/outdated-config.yaml"))
    captured_outdated = caplog.text
    assert captured_outdated == "Invalid server side config file\n"

    caplog.clear()
    mocker.patch("sys.argv", ["_", "bob"])
    os.environ["SSH_ORIGINAL_COMMAND"] = "help"
    with pytest.raises(SystemExit):
        wrapper(Path("./tests/data/alternative-config.yaml"))
    captured_nozones_user = caplog.text
    assert captured_nozones_user == 'No zones configured for user "bob"\n'

    caplog.clear()
    mocker.patch("sys.argv", ["_", "mallory"])
    os.environ["SSH_ORIGINAL_COMMAND"] = "help"
    with pytest.raises(KeyError):
        wrapper(Path("./tests/data/example-config.yaml"))


def test_bind_log_filtering():
    filtered_file_net = Path("./tests/data/filtered-example-net.txt")
    filtered_data_net = filtered_file_net.read_text(encoding="utf-8").rstrip()

    filtered_file_com_net = Path("./tests/data/filtered-example-com-net.txt")
    filtered_data_com_net = filtered_file_com_net.read_text(encoding="utf-8").rstrip()

    log_file = Path("./tests/data/journald.txt")
    log_data = log_file.read_text(encoding="utf-8")
    log_lines = log_data.split("\n")

    zones = ["example.net"]
    filtered = list(SshZoneCommand._filter_logs(log_lines, zones))
    assert filtered == filtered_data_net.split("\n")

    zones = ["example.com", "example.net"]
    filtered = []
    for line in SshZoneCommand._filter_logs(log_lines, zones):
        filtered.append(line)
    assert filtered == filtered_data_com_net.split("\n")
