"""Constants for the HMS Baby Remote integration (SDD-013)."""

from __future__ import annotations

DOMAIN = "hms_baby_remote"

CONF_URL = "url"

# The Baby Tracker's web port. The add-on serves it on Home Assistant's
# internal network only; the standalone image serves it on the LAN.
DEFAULT_PORT = 8099

# The feature the Baby Tracker lists in GET /api/config "features" once it
# serves the push route this integration subscribes to. The integration asks
# for the feature, not for a version number.
REQUIRED_FEATURE = "ha_watch"

# The push route: a snapshot on connect, then one frame per change.
WATCH_PATH = "/api/ha/watch"

# A ping every 30 s, answered by a pong. A ping unanswered for 90 s drops the
# socket here, and the coordinator reconnects.
PING_INTERVAL_S = 30
PONG_TIMEOUT_S = 90

# How long to wait before reconnecting a dropped watch, doubling up to the cap.
RECONNECT_MIN_S = 2
RECONNECT_MAX_S = 60

# Home Assistant events fired for what the tracker logs and alerts, carrying
# what `baby/event` and `baby/alert` carry over MQTT.
EVENT_LOGGED = f"{DOMAIN}_event"
EVENT_ALERT = f"{DOMAIN}_alert"
