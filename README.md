# HMS Baby Remote for Home Assistant

A Home Assistant integration for the [Baby Tracker](https://github.com/hms-homelab/hms-baby-tracker), the self-hosted newborn care tracker. It brings the tracker's sensors, log buttons, events and actions into Home Assistant, set up from the UI, with or without an MQTT broker.

Needs a Baby Tracker that serves the integration's push route (the release after 2026.5.4). Recommended:

- **The [Baby Tracker add-on](https://github.com/hms-homelab/hms-baby-tracker)**, on Home Assistant OS or Supervised. It is found automatically.

  [![Add the Baby Tracker add-on repository to Home Assistant.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fhms-homelab%2Fhms-baby-tracker)
- **The standalone image** `ghcr.io/hms-homelab/baby-tracker`, on any other Home Assistant. Its address is typed in.

## What it does

- **Sensors**: last feed, diaper and sleep (as times), feeds, diapers, sleep and contractions today, the Get Ready checklist, low supplies, sleeping; the daily summary and the contraction assessment when those are on.
- **Buttons**: one per log button (feeds, pumping, diapers, sleep, bath, medicine, tummy time, contractions), each logging its event as a press on the Baby Remote does.
- **Events** for automations: `hms_baby_remote_event` for each logged event and `hms_baby_remote_alert` for each alert (feed and pump reminders, repeating reminders, supplies, fever), carrying what `baby/event` and `baby/alert` carry over MQTT.
- **Actions** (services): log an event (also a past one, or a reading), add a note, write the daily summary, log or snooze a reminder, adjust or refill a supply, reset the Get Ready checklist.
- **Pushed, not polled**: the tracker sends everything once when the integration connects, then each change as it happens (`iot_class: local_push`).

## How it works with MQTT

While this integration is installed, the tracker's entities come to Home Assistant through it instead of MQTT discovery, under the same entity ids, so their history continues. The Baby Remote and every `baby/*` MQTT topic keep working as before. To use MQTT discovery again, remove this integration.

## Installation

[![Open this repository in the Marketplace of a Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=hms-homelab&repository=hms-baby-remote-homeassistant&category=integration)

1. Press the button above to open this repository in the Home Assistant Marketplace.
2. Download **HMS Baby Remote** and restart Home Assistant.
3. The Baby Tracker add-on shows up under **Settings > Devices & services** as discovered. Otherwise choose **Add integration > HMS Baby Remote** and type the tracker's address, for example `http://192.168.1.20:8099`.

## Related

- [hms-baby-tracker](https://github.com/hms-homelab/hms-baby-tracker): the tracker, as an add-on or a standalone image.

## Support

Open an [issue](https://github.com/hms-homelab/hms-baby-remote-homeassistant/issues), or write to support@shmaestro.com.

## License

MIT. Not a medical device; for information only.
