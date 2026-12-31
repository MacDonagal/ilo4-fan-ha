"""Faux iLO4 : Redfish en HTTP et fan hack en SSH, avec les algorithmes du vrai."""

import base64
import copy
import inspect

from aiohttp import web
import asyncssh

USER, PASSWORD = "test", "test-only"

THERMAL = {
    "Fans": [
        {"FanName": f"Fan Block {i}", "CurrentReading": 36, "Units": "Percent",
         "Status": {"Health": "OK", "State": "Enabled"}}
        for i in range(1, 9)
    ],
    "Temperatures": [
        {"Name": "01-Inlet Ambient", "ReadingCelsius": 24, "UpperThresholdCritical": 42},
        {"Name": "02-CPU 1", "ReadingCelsius": 45, "UpperThresholdCritical": 82},
        {"Name": "03-CPU 2", "ReadingCelsius": 0, "UpperThresholdCritical": 0},
        {"Name": "31-HD Controller", "CurrentReading": 58, "UpperThresholdCritical": 105},
    ],
}


class FakeIlo:
    def __init__(self):
        self.thermal = copy.deepcopy(THERMAL)
        self.commands = []
        self.http_status = 200

    def set_temp(self, name, value):
        for t in self.thermal["Temperatures"]:
            if name in t["Name"]:
                t["ReadingCelsius"] = value

    async def _thermal(self, request):
        expected = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
        if request.headers.get("Authorization") != expected:
            return web.Response(status=401)
        if self.http_status != 200:
            return web.Response(status=self.http_status)
        return web.json_response(self.thermal)

    async def start(self):
        app = web.Application()
        app.router.add_get("/redfish/v1/Chassis/1/Thermal/", self._thermal)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"

        outer = self

        class Server(asyncssh.SSHServer):
            def begin_auth(self, username):
                return True

            def password_auth_supported(self):
                return True

            def validate_password(self, username, password):
                return (username, password) == (USER, PASSWORD)

        def process(proc):
            outer.commands.append(proc.command)
            proc.stdout.write("\r\nstatus=0\r\n")
            proc.exit(0)

        # Les asyncssh récents n'offrent plus ssh-rsa par défaut côté serveur,
        # alors que l'iLO n'a que ça. Les anciens ne connaissent pas l'option.
        options = inspect.signature(asyncssh.SSHServerConnectionOptions.prepare).parameters
        rsa = {"server_host_key_algs": ["ssh-rsa"]} if "server_host_key_algs" in options else {}
        host_key = asyncssh.generate_private_key("ssh-rsa", key_size=2048)

        # Même offre que mpSSH_0.2.1 (relevée sur l'iLO)
        self._ssh = await asyncssh.create_server(
            Server, "127.0.0.1", 0,
            server_host_keys=[host_key], **rsa,
            process_factory=process,
            kex_algs=["diffie-hellman-group14-sha1", "diffie-hellman-group1-sha1"],
            encryption_algs=["aes256-ctr", "aes256-cbc", "aes128-cbc", "3des-cbc"],
            mac_algs=["hmac-sha1", "hmac-sha2-256", "hmac-md5"],
        )
        self.ssh_port = self._ssh.sockets[0].getsockname()[1]

    async def stop(self):
        self._ssh.close()
        await self._ssh.wait_closed()
        await self._runner.cleanup()
