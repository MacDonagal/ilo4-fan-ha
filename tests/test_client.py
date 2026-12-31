"""Le client seul, contre un faux iLO (sans Home Assistant)."""

import importlib.util
from pathlib import Path
import sys

import aiohttp
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fake_ilo import PASSWORD, USER, FakeIlo  # noqa: E402

SRC = Path(__file__).parents[1] / "custom_components/ilo4_fans/client.py"
spec = importlib.util.spec_from_file_location("ilo_client", SRC)
ilo = importlib.util.module_from_spec(spec)
sys.modules["ilo_client"] = ilo
spec.loader.exec_module(ilo)

pytestmark = pytest.mark.asyncio


async def _with(callback, password=PASSWORD):
    fake = FakeIlo()
    await fake.start()
    try:
        async with aiohttp.ClientSession() as session:
            client = ilo.IloClient(session, "127.0.0.1", USER, password,
                                   ssh_port=fake.ssh_port, base_url=fake.url)
            await callback(fake, client)
    finally:
        await fake.stop()


async def test_fetch():
    async def check(fake, client):
        data = await client.fetch()
        assert len(data.fans) == 8 and data.average == data.maximum == 36
        assert (data.inlet, data.hottest_cpu, data.raid) == (24, 45, 58)
        # entrée d'air exclue, CPU absent (0 °C) ignoré : CPU 1 à 37 °C de marge
        assert data.worst.name == "02-CPU 1" and data.worst.margin == 37
    await _with(check)


async def test_min_commands_match_old_app():
    async def check(fake, client):
        await client.set_speeds([30] * 8, "min")
        assert fake.commands[:3] == ["fan p 0 unlock", "fan p 0 max 255", "fan p 0 min 76"]
        assert len(fake.commands) == 24
    await _with(check)


async def test_lock_and_unlock():
    async def check(fake, client):
        await client.set_speeds([100, 10], "lock")
        await client.unlock()
        assert fake.commands == ["fan p 0 lock 255", "fan p 1 lock 26", "fan p global unlock"]
    await _with(check)


async def test_bad_password():
    async def check(fake, client):
        with pytest.raises(ilo.IloAuthError):
            await client.fetch()
        with pytest.raises(ilo.IloAuthError):
            await client.test_ssh()
        assert fake.commands == []
    await _with(check, "faux")


async def test_bad_answers():
    async def check(fake, client):
        fake.http_status = 503
        with pytest.raises(ilo.IloError):
            await client.fetch()
        with pytest.raises(ilo.IloError):
            ilo.parse_thermal({"error": 1})
        for speeds, mode in (([9], "min"), ([101], "min"), ([], "min"), ([50], "turbo")):
            with pytest.raises(ValueError):
                await client.set_speeds(speeds, mode)
        assert fake.commands == []
    await _with(check)
