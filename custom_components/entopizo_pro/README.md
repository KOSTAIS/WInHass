# Entopizo Pro for Home Assistant

Shows the vehicles of an Entopizo **Pro** account in Home Assistant, through
the [Entopizo Pro API](https://el.entopizo.com/api-documentation/). The API
only reads: Home Assistant cannot send commands to trackers. Entopizo **Go**
has a different API and is not supported.

This is an unofficial integration.

## Installation

Needs Home Assistant 2025.12 or newer.

**With HACS:** open HACS → ⋮ → **Custom repositories**, add
`https://github.com/KOSTAIS/WInHass` with type **Integration**, download
**Entopizo Pro** and restart Home Assistant.

**By hand:** copy `custom_components/entopizo_pro` to the `custom_components`
folder in your Home Assistant configuration folder and restart.

## Set-up

1. In Entopizo Pro, an administrator creates a free key under
   **Settings → Integrations / API**. It is shown only once.
2. In Home Assistant, go to **Settings → Devices & services → Add
   integration**, choose **Entopizo Pro** and enter the key.

| Scope | Used for |
| --- | --- |
| `vehicles:read` | required |
| `positions:read` | required |
| `sensors:read` | named sensors: temperatures, doors, fuel… |
| `events:read` | events |
| `maintenance:read` | services and renewals |
| `drivers:read` | the current driver |

A key that is limited to certain vehicles cannot read maintenance.

## Entities

Each vehicle becomes a device. Entities appear only for what its tracker
reports.

| Entity | Updated |
| --- | --- |
| Location, status, speed, ignition, moving, last seen | every 30 s (adjustable) |
| Named sensors | every minute, or slower with over 100 vehicles |
| Events | every minute |
| Odometer, engine hours, driver, voltages | every 5 minutes, or slower with over about 10 vehicles |
| Maintenance (one per schedule) | every hour |

Heading, satellites and GSM signal exist too, but are disabled at first. New
vehicles appear within 15 minutes.

The position interval is under **Configure** on the integration. A key may make
60 requests a minute and 10 000 a day; the integration stays below that, but
give other software its own key.

## Events

`event.<vehicle>_event` holds the latest event, such as `geofence_enter`,
`overspeed`, `towing`, `power_loss` or `alarm`. For example:

```yaml
triggers:
  - trigger: state
    entity_id: event.my_van_event
    not_from: unavailable
    not_to: unavailable
conditions:
  - condition: state
    entity_id: event.my_van_event
    attribute: event_type
    state: towing
actions:
  - action: notify.notify
    data:
      message: The van is being towed!
```

Events can arrive a minute or more late, so do not rely on them as the only
alarm. Events from before Home Assistant started, and those that a tracker
delivers more than an hour late, are not passed on.
