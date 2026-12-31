"""Constantes de l'intégration iLO4 Fan Controller."""

DOMAIN = "ilo4_fans"
PLATFORMS = ["binary_sensor", "button", "number", "sensor"]

CONF_MARGIN = "emergency_margin"
CONF_CPU = "emergency_cpu"
CONF_INTERVAL = "scan_interval"

DEFAULT_MARGIN = 15  # °C restants avant le seuil critique d'un capteur
DEFAULT_CPU = 75  # °C
DEFAULT_INTERVAL = 30  # s
LOST_AFTER = 300  # s sans températures avant de prévenir (les ventilateurs ne changent pas)

MODE_MIN = "min"  # plancher : l'iLO peut accélérer
MODE_LOCK = "lock"  # vitesse figée : régulation iLO désactivée
MIN_SPEED = 10
SLIDER_MIN = 35  # sous cette vitesse, l'iLO garde ses propres planchers (~35 %)
MAX_SPEED = 100

SERVICE_SET_SPEEDS = "set_speeds"
SERVICE_UNLOCK = "unlock"
