# iLO4 Fan Controller pour Home Assistant

Pilote les ventilateurs d'un serveur HP Gen8 (iLO4 avec le « fan hack ») directement
depuis Home Assistant. Remplace l'appli Docker du port 3033 et la partie `rest` du package YAML.

```
Avant : HA → rest_command → conteneur :3033 → iLO (SSH)
Après : HA → iLO (SSH pour les réglages, Redfish pour la lecture)
```

## Installation (HACS)

1. HACS → ⋮ → **Dépôts personnalisés** : ajoute `https://github.com/MacDonagal/ilo4-fan-ha`,
   type **Intégration**.
2. Ouvre **iLO4 Fan Controller** dans HACS, puis **Télécharger**.
3. Redémarre Home Assistant.
4. Paramètres → Appareils et services → **Ajouter une intégration** → iLO4 Fan Controller.

Il faut Home Assistant 2026.12 ou plus récent et un compte iLO avec accès SSH.
Si tu utilises déjà le package YAML, suis plutôt la section Migration.

## Ce que ça ajoute dans HA

| Entité | Rôle |
| --- | --- |
| `sensor.ilo_fans_average`, `sensor.ilo_fans_max` | Vitesse moyenne et maximale |
| `sensor.ilo_fan_1` à `_8` | Vitesse de chaque bloc |
| `sensor.ilo_inlet_temperature`, `_hottest_cpu`, `_raid_controller_temperature` | Températures |
| `sensor.ilo_thermal_margin`, `sensor.ilo_hottest_sensor` | Capteur le plus proche de sa limite |
| `number.ilo_fans_floor` | Plancher commun (mode `min`), de 35 à 100 % : plus bas, l'iLO reste vers 35 % |
| `button.ilo_fans_unlock`, `button.ilo_fans_full_speed` | Rendre la main à l'iLO, 100 % figé |
| `binary_sensor.ilo_thermal_emergency` | Ventilateurs forcés à 100 % par la sécurité |

Actions : `ilo4_fans.set_speeds` (`speeds: [30]` ou une valeur par ventilateur, `mode: min` ou
`lock`) et `ilo4_fans.unlock`. Carte : `type: custom:ilo4-fans-card`, chargée toute seule.

## Sécurité thermique

L'intégration fige les ventilateurs à 100 % si la marge passe sous 15 °C ou si un CPU dépasse
75 °C. Les seuils se règlent dans les options.

- Les ventilateurs restent à 100 % jusqu'à ce que tu appliques un plancher ou rendes la main à l'iLO.
- Tant que le danger dure, tout réglage sous 100 % est refusé.
- Si le SSH échoue pendant l'urgence, l'intégration réessaie à chaque lecture.

Si les températures manquent pendant 5 min, une notification s'affiche dans HA, mais la vitesse
des ventilateurs ne change pas.

Limites :

- Sans températures, l'intégration ne peut pas détecter une surchauffe. En mode `min`, l'iLO régule
  toujours. En mode `lock`, plus rien n'accélère les ventilateurs : préfère `min` au quotidien.
- Si l'iLO est injoignable au démarrage de HA, la sécurité ne s'active qu'une fois l'iLO joint.
- Après un redémarrage de HA, l'état « urgence » est oublié si la température est redescendue,
  alors que les ventilateurs restent figés à 100 %.
- Les réglages sont perdus au reset de l'iLO : le plancher affiché est le dernier demandé.
- La clé SSH et le certificat de l'iLO ne sont pas vérifiés, comme dans l'ancienne appli.

## Migration

Prévois 15 minutes devant le serveur. Le conteneur reste en place jusqu'à la dernière étape.

1. Sauvegarde HA (Paramètres → Système → Sauvegardes) et le package :

   ```bash
   cp /homeassistant/packages/ilo4_fans.yaml /homeassistant/ilo4_fans.yaml.bak
   ```

2. Télécharge l'intégration avec HACS (étapes 1 et 2 de l'installation), sans redémarrer.
3. Modifie `/homeassistant/packages/ilo4_fans.yaml`. Si tu l'as adapté (Alarmo, clim par paliers),
   reporte ces changements au lieu de le remplacer par `examples/ilo4_fans.yaml` :
   - supprime les sections `rest:` et `rest_command:` ;
   - remplace `rest_command.ilo4_fans_unlock` par `ilo4_fans.unlock` ;
   - remplace `rest_command.ilo4_fans_set` par `ilo4_fans.set_speeds`, avec
     `speeds: "{{ [states('input_number.ilo_fans_target') | int] }}"` ;
   - remplace l'automatisation `ilo_thermal_emergency` par celle de l'exemple.
4. Redémarre HA. **Jusqu'à la fin de l'étape 6, la sécurité thermique de HA est inactive**
   (l'iLO régule toujours, tant que rien n'est en `lock`).
5. Paramètres → Appareils et services → Entités : supprime les anciens `sensor.ilo_*` indisponibles
   du package. Sinon les nouveaux s'appelleront `_2` et tes dashboards ne suivront pas.
6. Ajoute l'intégration **iLO4 Fan Controller**. Il faut un compte iLO avec accès SSH :
   un compte en lecture seule ne suffit plus.
7. Essaie un plancher à 40 %, puis la carte. Compare avec `http://<srv-docker>:3033`.
8. Après quelques jours sans souci, sur `srv-docker` :

   ```bash
   cd /opt/ilo4-fan-controller && docker compose stop
   ```

Retour arrière : remets la sauvegarde du package, supprime l'intégration, redémarre HA.

Testé avec Home Assistant 2026.12.4.

## Tests

`tests/test_client.py` teste le client seul contre un faux iLO (pytest, pytest-asyncio, asyncssh,
aiohttp). `tests/run_ha.py <dossier vide>` lance un vrai Home Assistant et déroule tout le scénario.
