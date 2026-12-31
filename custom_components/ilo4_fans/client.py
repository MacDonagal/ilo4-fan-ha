"""Client iLO4 : lecture via Redfish, pilotage via le « fan hack » en SSH.

Ce module ne dépend pas de Home Assistant.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import logging

import aiohttp
import asyncssh

_LOGGER = logging.getLogger(__name__)

THERMAL_PATH = "/redfish/v1/Chassis/1/Thermal/"
MIN_SPEED = 10
MAX_SPEED = 100


class IloError(Exception):
    """L'iLO est injoignable ou a répondu n'importe quoi."""


class IloAuthError(IloError):
    """Identifiants refusés."""


@dataclass(frozen=True)
class Fan:
    name: str
    speed: int | None
    healthy: bool


@dataclass(frozen=True)
class Temperature:
    name: str
    value: float
    critical: float | None

    @property
    def margin(self) -> float | None:
        return None if self.critical is None else self.critical - self.value


@dataclass(frozen=True)
class Thermal:
    fans: tuple[Fan, ...]
    temperatures: tuple[Temperature, ...]

    @property
    def speeds(self) -> list[int]:
        return [f.speed for f in self.fans if f.speed is not None]

    @property
    def average(self) -> int | None:
        return round(sum(self.speeds) / len(self.speeds)) if self.speeds else None

    @property
    def maximum(self) -> int | None:
        return max(self.speeds, default=None)

    def _first(self, text: str) -> float | None:
        return next((t.value for t in self.temperatures if text in t.name), None)

    @property
    def inlet(self) -> float | None:
        return self._first("Inlet Ambient")

    @property
    def raid(self) -> float | None:
        return self._first("HD Controller")

    @property
    def hottest_cpu(self) -> float | None:
        return max((t.value for t in self.temperatures if "CPU" in t.name), default=None)

    @property
    def worst(self) -> Temperature | None:
        """Capteur le plus proche de sa limite (entrée d'air exclue)."""
        candidates = [
            t for t in self.temperatures if t.margin is not None and "Inlet" not in t.name
        ]
        return min(candidates, key=lambda t: t.margin, default=None)


def _number(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return None


def parse_thermal(payload: object) -> Thermal:
    """Convertit la réponse Redfish (anciens et nouveaux noms de champs)."""
    if not isinstance(payload, dict) or not isinstance(payload.get("Fans"), list):
        raise IloError("Réponse Redfish inattendue : pas de liste de ventilateurs")

    fans = []
    for index, raw in enumerate(payload["Fans"]):
        speed = _number(raw.get("Reading", raw.get("CurrentReading")))
        status = raw.get("Status") or {}
        fans.append(
            Fan(
                name=raw.get("FanName") or raw.get("Name") or f"Fan Block {index + 1}",
                speed=None if speed is None else round(speed),
                healthy=status.get("Health", "OK") == "OK",
            )
        )

    temperatures = []
    for raw in payload.get("Temperatures") or []:
        value = _number(raw.get("ReadingCelsius", raw.get("CurrentReading")))
        # 0 = capteur absent (ex. second CPU ou barrette non installés)
        if not value or value < 0:
            continue
        critical = _number(raw.get("UpperThresholdCritical"))
        temperatures.append(
            Temperature(raw.get("Name") or "?", value, critical if critical else None)
        )
    return Thermal(tuple(fans), tuple(temperatures))


def build_commands(speeds: list[int], mode: str) -> list[str]:
    """Commandes du fan hack pour une vitesse (en %) par ventilateur."""
    if mode not in ("min", "lock"):
        raise ValueError(f"Mode inconnu : {mode}")
    if not speeds:
        raise ValueError("Aucun ventilateur")
    commands = []
    for index, percent in enumerate(speeds):
        if not MIN_SPEED <= percent <= MAX_SPEED:
            raise ValueError(f"Vitesse hors limites : {percent}")
        raw = round(percent * 255 / 100)
        if mode == "lock":
            commands.append(f"fan p {index} lock {raw}")
        else:
            commands += [
                f"fan p {index} unlock",
                f"fan p {index} max 255",
                f"fan p {index} min {raw}",
            ]
    return commands


class IloClient:
    """Accès à un iLO4 flashé avec le fan hack."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str,
        *,
        ssh_port: int = 22,
        base_url: str | None = None,
    ) -> None:
        self._session = session
        token = base64.b64encode(f"{username}:{password}".encode()).decode()
        self._headers = {"Authorization": f"Basic {token}"}
        self._host = host
        self._username = username
        self._password = password
        self._ssh_port = ssh_port
        self._base_url = base_url or f"https://{host}"
        self._ssh_lock = asyncio.Lock()

    async def fetch(self) -> Thermal:
        try:
            async with self._session.get(
                self._base_url + THERMAL_PATH,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                if response.status in (401, 403):
                    raise IloAuthError("Identifiants refusés par l'API Redfish")
                if response.status != 200:
                    raise IloError(f"Redfish a répondu HTTP {response.status}")
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise IloError(f"Redfish injoignable : {err or type(err).__name__}") from err
        return parse_thermal(payload)

    async def test_ssh(self) -> None:
        """Vérifie la connexion SSH sans envoyer de commande."""
        await self._run([])

    async def set_speeds(self, speeds: list[int], mode: str) -> None:
        await self._run(build_commands(speeds, mode))

    async def unlock(self) -> None:
        await self._run(["fan p global unlock"])

    async def _run(self, commands: list[str]) -> None:
        # Un seul réglage à la fois : deux séries mélangées laisseraient
        # les ventilateurs dans un état incohérent.
        async with self._ssh_lock:
            try:
                async with asyncssh.connect(
                    self._host,
                    self._ssh_port,
                    username=self._username,
                    password=self._password,
                    known_hosts=None,
                    config=None,
                    client_keys=None,
                    agent_path=None,
                    preferred_auth="password,keyboard-interactive",
                    # Tout ce que propose le serveur mpSSH de l'iLO4
                    kex_algs=["diffie-hellman-group14-sha1", "diffie-hellman-group1-sha1"],
                    server_host_key_algs=["ssh-rsa"],
                    encryption_algs=["aes256-ctr", "aes256-cbc", "aes128-cbc"],
                    mac_algs=["hmac-sha2-256", "hmac-sha1"],
                    connect_timeout=15,
                    login_timeout=20,
                ) as conn:
                    for command in commands:
                        result = await conn.run(command, timeout=15)
                        _LOGGER.debug("%s -> %s", command, result.stdout)
            except asyncssh.PermissionDenied as err:
                raise IloAuthError("Identifiants refusés en SSH") from err
            except (OSError, asyncssh.Error, TimeoutError) as err:
                raise IloError(f"SSH vers l'iLO : {err or type(err).__name__}") from err
