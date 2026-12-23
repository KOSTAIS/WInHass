"""Constants for the Entopizo Pro integration."""

from datetime import timedelta

DOMAIN = "entopizo_pro"

DEFAULT_URL = "https://pro.entopizo.com"
API_PATH = "/api/public/v1"

# Entopizo asks clients not to refresh positions more often than every 30 s.
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 3600

# A key may make 60 requests a minute and 10 000 a day. At the fastest setting
# these intervals add up to at most ~8 800 requests a day.
SENSORS_INTERVAL = timedelta(minutes=1)  # per page of 100 vehicles
EVENTS_INTERVAL = timedelta(minutes=1)
DETAILS_INTERVAL = timedelta(minutes=5)  # one request per vehicle
VEHICLES_INTERVAL = timedelta(minutes=15)
MAINTENANCE_INTERVAL = timedelta(hours=1)
MISSING_SCOPE_INTERVAL = timedelta(hours=1)

# Trackers without coverage deliver late, so look back further than one poll.
EVENTS_LOOKBACK = timedelta(hours=1)
EVENTS_MAX_LOOKBACK = timedelta(hours=24)

# "running" is not in the API documentation, but the API does return it.
VEHICLE_STATUSES = ["moving", "running", "idle", "stopped", "offline"]
MAINTENANCE_STATUSES = ["overdue", "due_soon", "ok", "unknown"]

EVENT_TYPES = [
    "geofence_enter",
    "geofence_exit",
    "overspeed",
    "ignition_on",
    "ignition_off",
    "alarm",
    "dvir_critical_defect",
    "dvir_missing",
    "maintenance_due",
    "document_expiring",
    "custom",
    "backup_active",
    "tacho_overdue",
    "road_overspeed",
    "shift_start",
    "shift_end",
    "sensor",
    "towing",
    "device_movement",
    "device_offline",
    "device_online",
    "movement_start",
    "shallow_water",
    "fuel_refuel",
    "fuel_drain",
    "long_stop",
    "battery_low",
    "power_loss",
]
