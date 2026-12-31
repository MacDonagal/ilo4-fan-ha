"""Vrai Home Assistant + faux iLO : scénario complet.

python tests/run_ha.py <dossier de config vide> [--serve]
"""

import asyncio
import json
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from homeassistant import bootstrap, config_entries, runner  # noqa: E402
from homeassistant.exceptions import HomeAssistantError  # noqa: E402

PORT = 18123
CONFIG = """
homeassistant:
  name: Test iLO
  language: fr
  country: BE
  time_zone: Europe/Brussels
  auth_providers:
    - type: trusted_networks
      trusted_networks: [127.0.0.1]
      allow_bypass_login: true
http:
  server_host: 127.0.0.1
  server_port: 18123
frontend:
lovelace:
  dashboards:
    test-ilo:
      mode: yaml
      title: Test iLO
      filename: ui-lovelace.yaml
"""
DASHBOARD = """
title: Test
views:
  - title: Serveurs
    cards:
      - type: custom:ilo4-fans-card
"""


async def main(cfg: Path, serve: bool) -> None:
    shutil.copytree(ROOT / "custom_components", cfg / "custom_components", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    (cfg / "configuration.yaml").write_text(CONFIG, encoding="utf-8")
    (cfg / "ui-lovelace.yaml").write_text(DASHBOARD, encoding="utf-8")
    (cfg / ".storage").mkdir(exist_ok=True)
    (cfg / ".storage/onboarding").write_text(json.dumps({
        "version": 4, "minor_version": 1, "key": "onboarding",
        "data": {"done": ["user", "core_config", "analytics", "integration"]}}))

    hass = await bootstrap.async_setup_hass(runner.RuntimeConfig(config_dir=str(cfg)))
    assert hass and not hass.config.recovery_mode, "HA a démarré en mode de secours"
    await hass.async_start()
    if all(u.system_generated for u in await hass.auth.async_get_users()):
        await hass.auth.async_create_user("Test", group_ids=["system-admin"])

    # HA installe asyncssh (manifest) à la première ouverture du formulaire
    flows = hass.config_entries.flow
    form = await flows.async_init("ilo4_fans", context={"source": config_entries.SOURCE_USER})
    from fake_ilo import PASSWORD, USER, FakeIlo
    from custom_components.ilo4_fans import client as cl, coordinator as co

    fake = FakeIlo()
    await fake.start()
    init = cl.IloClient.__init__
    cl.IloClient.__init__ = lambda self, s, h, u, p: init(
        self, s, h, u, p, ssh_port=fake.ssh_port, base_url=fake.url)

    def ok(label, condition):
        print(("OK    " if condition else "ECHEC ") + label, flush=True)
        failures.extend([] if condition else [label])

    failures = []
    st = lambda e: hass.states.get(e)
    val = lambda e: st(e).state if st(e) else None

    # --- configuration ---
    bad = await flows.async_configure(form["flow_id"], {
        "host": "127.0.0.1", "username": USER, "password": "faux"})
    ok("mauvais mot de passe refusé", bad.get("errors") == {"base": "invalid_auth"})
    done = await flows.async_configure(form["flow_id"], {
        "host": "https://127.0.0.1/", "username": USER, "password": PASSWORD})
    ok("intégration créée", done["type"] == "create_entry")
    await hass.async_block_till_done()
    ok("aucune commande SSH à l'installation", fake.commands == [])
    entry = hass.config_entries.async_entries("ilo4_fans")[0]
    coord = entry.runtime_data

    # --- entités ---
    expected = {
        "sensor.ilo_fans_average": "36", "sensor.ilo_fans_max": "36",
        "sensor.ilo_inlet_temperature": "24", "sensor.ilo_hottest_cpu": "45",
        "sensor.ilo_raid_controller_temperature": "58", "sensor.ilo_thermal_margin": "37",
        "sensor.ilo_fan_8": "36", "binary_sensor.ilo_thermal_emergency": "off"}
    for entity, wanted in expected.items():
        ok(f"{entity} = {wanted}", val(entity) == wanted)
    ok("nom traduit", st("sensor.ilo_fan_1").attributes["friendly_name"] == "iLO Ventilateur 1")

    async def call(domain, service, **data):
        await hass.services.async_call(domain, service, data, blocking=True)
        await hass.async_block_till_done()

    # --- réglages ---
    await call("number", "set_value", entity_id="number.ilo_fans_floor", value=40)
    ok("plancher 40 %", len(fake.commands) == 24 and fake.commands[2] == "fan p 0 min 102")
    ok("plancher affiché", val("number.ilo_fans_floor") == "40")
    ok("curseur de 35 à 100 %", (st("number.ilo_fans_floor").attributes["min"],
                                 st("number.ilo_fans_floor").attributes["max"]) == (35, 100))
    fake.commands.clear()
    try:
        await call("number", "set_value", entity_id="number.ilo_fans_floor", value=34)
        ok("curseur sous 35 % refusé", False)
    except HomeAssistantError:
        ok("curseur sous 35 % refusé", fake.commands == [])
    await call("ilo4_fans", "set_speeds", speeds=[30])
    ok("l'action accepte 30 %, le curseur affiche 35 %",
       fake.commands[2] == "fan p 0 min 76" and val("number.ilo_fans_floor") == "35")
    fake.commands.clear()
    await call("ilo4_fans", "set_speeds", speeds=[20, 30, 40, 50, 60, 70, 80, 90])
    ok("une vitesse par ventilateur", fake.commands[-1] == "fan p 7 min 230")
    fake.commands.clear()
    try:
        await call("ilo4_fans", "set_speeds", speeds=[50, 50])
        ok("mauvais nombre de vitesses refusé", False)
    except HomeAssistantError:
        ok("mauvais nombre de vitesses refusé", fake.commands == [])
    await call("ilo4_fans", "unlock")
    ok("unlock", fake.commands == ["fan p global unlock"])

    # --- urgence ---
    fake.commands.clear()
    fake.set_temp("HD Controller", 95)
    await coord.async_refresh()
    ok("RAID à 95 °C : 8 blocages à 100 %",
       fake.commands == [f"fan p {i} lock 255" for i in range(8)])
    ok("urgence signalée", val("binary_sensor.ilo_thermal_emergency") == "on")
    await coord.async_refresh()
    ok("pas de répétition", len(fake.commands) == 8)
    try:
        await call("number", "set_value", entity_id="number.ilo_fans_floor", value=40)
        ok("plancher refusé pendant l'urgence", False)
    except HomeAssistantError:
        ok("plancher refusé pendant l'urgence", len(fake.commands) == 8)
    fake.set_temp("HD Controller", 58)
    await coord.async_refresh()
    ok("reste à 100 % après refroidissement", val("binary_sensor.ilo_thermal_emergency") == "on")
    await call("number", "set_value", entity_id="number.ilo_fans_floor", value=35)
    ok("un plancher lève l'urgence", val("binary_sensor.ilo_thermal_emergency") == "off")

    # --- échec SSH pendant l'urgence : nouvel essai ---
    fake.commands.clear()
    port, coord.client._ssh_port = coord.client._ssh_port, 1
    fake.set_temp("CPU 1", 78)
    await coord.async_refresh()
    alarm = st("binary_sensor.ilo_thermal_emergency")
    ok("SSH coupé : urgence signalée, sans prétendre être à 100 %",
       alarm.state == "on" and alarm.attributes["fans_forced"] is False)
    coord.client._ssh_port = port
    await coord.async_refresh()
    ok("SSH revenu : 100 % appliqué", len(fake.commands) == 8
       and st("binary_sensor.ilo_thermal_emergency").attributes["fans_forced"] is True)
    fake.set_temp("CPU 1", 45)
    await coord.async_refresh()
    await call("ilo4_fans", "unlock")

    # --- iLO muet, puis identifiants refusés ---
    for label, status in (("Redfish en panne", 503), ("identifiants refusés", 401)):
        fake.commands.clear()
        fake.http_status = status
        await coord.async_refresh()
        ok(f"{label} : capteurs indisponibles, pas encore d'urgence",
           val("sensor.ilo_thermal_margin") == "unavailable" and not fake.commands)
        ok(f"{label} : lecture toujours programmée", coord._unsub_refresh is not None)
        coord._last_ok = hass.loop.time() - co.LOST_AFTER - 1
        await coord.async_refresh()
        notes = hass.data["persistent_notification"]
        ok(f"{label} depuis 5 min : ventilateurs inchangés, pas d'urgence",
           not fake.commands and val("binary_sensor.ilo_thermal_emergency") == "off")
        ok(f"{label} depuis 5 min : notification", "ilo4_fans_lost" in notes)
        fake.http_status = 200
        await coord.async_refresh()
        ok(f"{label} : notification retirée au retour", "ilo4_fans_lost" not in notes)

    # --- surchauffe mesurée, SSH en échec, puis températures perdues ---
    fake.commands.clear()
    coord.client._ssh_port = 1
    fake.set_temp("CPU 1", 78)
    await coord.async_refresh()
    coord.client._ssh_port = port
    fake.http_status = 503
    await coord.async_refresh()
    ok("surchauffe mesurée puis iLO muet : 100 % réessayé", len(fake.commands) == 8)
    fake.http_status = 200
    fake.set_temp("CPU 1", 45)
    await coord.async_refresh()
    await call("ilo4_fans", "unlock")
    ok("nouvelle saisie demandée", any(
        f["context"]["source"] == "reauth" for f in flows.async_progress()))
    for f in flows.async_progress():
        flows.async_abort(f["flow_id"])

    # --- options et rechargement ---
    options = hass.config_entries.options
    form = await options.async_init(entry.entry_id)
    await options.async_configure(form["flow_id"], {
        "emergency_margin": 20, "emergency_cpu": 70, "scan_interval": 60})
    await hass.async_block_till_done()
    ok("options appliquées", entry.runtime_data.update_interval.total_seconds() == 60)
    ok("plancher conservé au rechargement", val("number.ilo_fans_floor") == "35")
    ok("déchargement", await hass.config_entries.async_unload(entry.entry_id))
    ok("rechargement", await hass.config_entries.async_setup(entry.entry_id))

    from homeassistant.helpers.service import async_get_all_descriptions
    described = (await async_get_all_descriptions(hass))["ilo4_fans"]
    ok("services.yaml valide", "speeds" in described["set_speeds"]["fields"])

    print(f"\n{len(failures)} échec(s)", failures, flush=True)
    if serve:
        print(f"PRET http://127.0.0.1:{PORT}/test-ilo/0", flush=True)
        # Leviers pour essayer la carte : écrire « raid 95 » dans <config>/levier.txt
        lever, end = cfg / "levier.txt", time.time() + 3600
        while time.time() < end and not (cfg / "stop").exists():
            if lever.exists():
                name, value = lever.read_text().split()
                lever.unlink()
                fake.set_temp({"raid": "HD Controller", "cpu": "CPU 1"}[name], float(value))
                await entry.runtime_data.async_refresh()
            await asyncio.to_thread((cfg / "commandes.txt").write_text, "\n".join(fake.commands))
            await asyncio.sleep(1)
    await hass.async_stop()
    await fake.stop()
    sys.exit(bool(failures))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    asyncio.run(main(folder, "--serve" in sys.argv))
