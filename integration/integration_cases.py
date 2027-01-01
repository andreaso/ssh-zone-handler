from dataclasses import dataclass


@dataclass
class TestCase:
    name: str
    command: str
    zones: list[str]
    stdout: str = ""
    stderr: str = ""
    rc: int = 0


cases: list[TestCase] = [
    TestCase(
        name="the help command",
        command="help",
        zones=[],
        stdout="usage: command [ZONE]\n\nhelp\t\t\tDisplay this help message\nlist\t\t\tList available zones\ndump ZONE\t\tOutput full content of ZONE\nlogs ZONE1 [ZONE2]\tOutput the last five days' log entries for ZONE(s)\nretransfer ZONE\t\tTrigger a full (AXFR) retransfer of ZONE\n",
    ),
    TestCase(
        name="the list command",
        command="list",
        zones=[],
        stdout="example.com\nexample.net\n",
    ),
    TestCase(
        name="the dump command",
        command="dump",
        zones=["example.com"],
        stdout="example.com.\t\t\t\t      3600 IN SOA\tprimary.example.com. hostmaster.example.net. 26281038 14400 3600 1209600 1800\nexample.com.\t\t\t\t      3600 IN NS\tprimary.example.com.\nexample.com.\t\t\t\t      3600 IN NS\tsecondary.example.com.\nprimary.example.com.\t\t\t      3600 IN A\t\t127.0.0.7\nsecondary.example.com.\t\t\t      3600 IN A\t\t127.0.0.1\n",
    ),
    TestCase(
        name="the retransfer command",
        command="retransfer",
        zones=["example.com"],
        stdout='Triggering retransfer of zone "example.com"\n',
    ),
    TestCase(
        name="picking the wrong zone",
        command="retransfer",
        zones=["example.org"],
        stderr="No valid zone provided\n",
        rc=1,
    ),
    TestCase(
        name="picking a non-existent command",
        command="bazinga",
        zones=["example.com"],
        stderr='Invalid command, try "help"\n',
        rc=1,
    ),
]
