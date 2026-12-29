# Changelog

## Unreleased
- **A report that cannot be sent is tried again.** If the Housekeeper service is restarting or unreachable, the App
  now tries the same report four more times over about four to five minutes instead of waiting for the next hour.
  A report the service refuses (for example a wrong site key) is not tried again. While it is trying, Watson's
  sensor is updated a few minutes later than usual.

## 0.1.18 (2026-11-22)
- **Watched entities keep their bad-since clock across a reload.** A template reload re-creates the entity
  (unavailable for a second, then its restored state), which resets HA's `last_changed`. A watched entity that was
  already failing used to drop back to a warning and then fail again a minute later as if new. The agent now
  remembers when each watched entity went bad (in `/data/memory.json`) and keeps that time while the entity is
  unknown/unavailable and comes back to the same bad state; a real good state starts a new clock.

## 0.1.17 (2026-11-21)
- **Self-heals back off and give up.** The reload-a-device, reload-a-stuck-integration and restart-an-App blueprints
  now wait longer before each new try (each gap at least as long as the thing had already been down: about 5 min,
  6 h, 12 h, 24 h, 48 h) and, once it has been down longer than the new **Give up after** (default 72 h), write one
  last line `<target>: gave up - down <n> h, needs a hand` and leave it alone until it comes back. A device that is
  simply gone no longer gets reloaded every 6 hours for days. Re-import the blueprints to get this.
- **Watson reads the give-up line.** The *Self-heals* check lists "gave up on" apart from "could not fix".
- **Offer fixes (new option `fix_offers`, off by default).** When on, the device, flapping, integration and 0 W checks
  list what one safe action could fix (`evidence.fixable`: entity or entry ids, never locks, heating, alarms, valves
  or Zigbee/Z-Wave/MQTT devices), and Watson's sensor gets the Housekeeper service's offers (attribute `fix_offers`)
  for the house's `watson_fix` automation to check a tapped button against. The App still never acts; off = nothing
  new leaves the house and the list stays empty.
- **Stopped firing learns from normal days, not an incident.** An automation's usual pace now needs triggers on at
  least 4 different days (or a full memory of a steady, frequent one). Backup heat that ran hourly through one fault
  night no longer reads "stopped" once the furnace is fine (HK-12).
- **The Maintenance reminder is for whoever looks after the house**, not the household's note: "8 things have been in
  maintenance for over 14 days" is no longer a household message, also when central cannot be reached.

## 0.1.16
- **Watson's sensor carries the detail.** New attribute `checks` on `sensor.housekeeper_status`: each concern with its
  devices, how long, and what is parked, so a dashboard can show more than the one-liner. It stays in your Home
  Assistant and is not sent anywhere new.
- **Parked on purpose.** Next to **Maintenance**, add a label named **Parked until 2027-05-01** (any date) to something
  seasonal: no reminder up to that date, one the day after. Without it the 14-day reminder works as before.

## 0.1.15
- **Log errors name the whole device.** A multi-word name ("Living Room 1") was cut to its first word.

## 0.1.14
- **Dropping off** no longer counts the blips every Home Assistant restart or reload causes (under 60 s). (Listed
  under 0.1.13 by mistake; it ships here.)
- **A Rarely used label for automations.** Put it on an automation that may sit quiet for weeks (a guest-room
  button, a seasonal one) and Watson never reports it as "stopped firing". Unlike Maintenance it doesn't expire.
- **Log errors say which device.** "tplink 122x" now reads "tplink 122x (from .117, .93)" or names the bulb, so you
  know what to look at. Only the device's name or the last part of its network address is sent, never the log text.
- **A parked alarm process ends its alarm.** When a process is switched to Maintenance (e.g. the sauna while its
  probe is out), the fault before it now ends there, instead of reading "still on" in the morning summary.
- **Self-heals leave Maintenance alone.** The reload-a-device and restart-an-App blueprints skip anything labelled
  Maintenance (update the blueprints from this repository).

## 0.1.13
- **Outlets left on with nothing drawing can be turned off for you.** Watson now lists them (on at 0 W for 6 h, not
  labelled Keep on or Maintenance) on its Home Assistant sensor; the new blueprint *turn off outlets left on with
  nothing drawing* turns them off, checks, and logs it, and Watson tells you in the morning. Label anything that must
  stay powered at 0 W **Keep on** first (a pump, a heater or freezer on its own thermostat, a charger).
- **Watson reports what your self-heals did.** New blueprints (in this repository, `blueprints/automation/housekeeper/`)
  let Home Assistant fix the safe, common problems itself: reload a device that dropped off, reload an integration
  stuck retrying, restart an App (e.g. Zigbee2MQTT) when it stops working. Each tries once per cooldown and writes one
  line in the logbook; the App reads those lines (new check *Self-heals*), so the morning summary says "Watson fixed
  it" instead of asking you - or "Watson already tried" when it did not help. The App itself still changes nothing.

## 0.1.12
- **A Maintenance label for things you're working on.** In Home Assistant, create a label called **Maintenance** and
  put it on any number of devices or entities (a device's label covers all its entities). While it is on, Watson
  leaves them out of the device and automation checks (silent, battery, dropping off, drawing nothing, stopped
  automations) and lists them instead: "3 in maintenance (not checked)". After 14 days (setting *Days in maintenance
  before a reminder*) it reminds you to fix them or take the label off, so nothing stays parked forever.
- **A Keep on label for outlets that may sit at 0 W** (a charger, a low-draw sensor): never reported as "switched on
  but drawing nothing".
- **A low battery on a device that stopped reporting is no longer "0 %".** Its last number is old news: Watson now
  says "not heard for 1 d, last read 0 %" as a warning, never a red. The usual fix is a re-pair, not a battery.

## 0.1.11
- **Alarms between checks are no longer missed.** Watson checks once an hour, so an alarm that went off and
  cleared in between never showed. If your home has alarm processes (entities labelled `alarm_process`), the App now
  reads the last 24 h of their history and the alarm lines in the logbook, and sends each alarm: which process, how
  serious, when it started and ended, and the alarm's own message. The morning summary and the household note use
  it. Read-only (history + logbook); homes without alarm processes send nothing new.
- **New setting *Send alarm messages*** (on by default): turn it off to keep the alarm text at home; which process
  alarmed, how badly, when and for how long is still sent.

## 0.1.10
- **Weekly note can say what's unusual for this home.** New optional setting *House facts sensor*: if your home
  computes its own heating and comfort numbers (heating minutes per degree of cold, how much cooler downstairs runs),
  the App sends **just those numbers**, and the weekly note compares them with your home's own normal ("the furnace
  worked harder than usual for this weather"). Off unless you set it.

## 0.1.9
- **Watson's status comes back straight after a Home Assistant restart.** Home Assistant forgets it on every restart,
  so dashboards showed no Watson for up to an hour; now the App looks every few minutes and puts the last status back
  (no extra check is run and nothing extra is sent).
- **Switched on but drawing nothing** now sees every outlet of a TP-Link HS300 power strip, whose outlet meters
  Home Assistant files under a separate device for each outlet (e.g. a balancing fan plugged into the strip).

## 0.1.8
- **Switched on but drawing nothing** is more accurate on multi-outlet power strips: each outlet is measured by its
  own meter, and the strip's main switch is no longer listed alongside the outlet that keeps it on.
- **Integrations**: on the first check that sees one failing, the summary now says how many are loaded instead of
  "all loaded" (it is still only reported after two checks in a row).

## 0.1.7
- New check: **integrations that aren't working** — anything Home Assistant failed to set up or keeps retrying
  (e.g. a smart plug that has been off the network for weeks), once it has been failing for two hourly checks.
- New check: **errors in Home Assistant's log** — an integration that logged 10 or more errors in the last day.
  Only the integration's name and the number of errors leave your home, never the log text.

## 0.1.6
- New check: **disk space** on your Home Assistant — a warning well before it runs out (Home Assistant's own warning
  only appears at about 2 GB left). The Housekeeper service also forecasts when it would be full.
- New check: **switched on but drawing nothing** — a smart plug or switch with its own power meter that has been on
  at 0 W for hours (e.g. the appliance was unplugged). Kasa plugs are slow to show watts, so it waits 6 hours by
  default (*Hours on at 0 W before reporting*); exclude plugs that are normally idle with the new setting.

## 0.1.5
- For **safer updates**: the update check now sends the installed and offered version of each waiting update, and
  the list of integrations your Home Assistant has loaded (their short names only, e.g. `mqtt`, `zha`). The
  Housekeeper service matches these against each Home Assistant release's breaking changes, so you hear *before*
  updating which changes touch your home. Read with one more read-only call (`get_config`).
- New check: **automations that stopped firing.** Watson learns, in your home, how often each automation usually
  runs; one that has gone quiet for 4x its usual gap (at least 2 days) is reported, as is one Home Assistant could
  not load. Rarely-running automations such as leak alarms are never flagged. Trigger times stay in your home —
  only the automation's name and "silent N days, usually every X" leave. Needs a few runs of each automation to learn;
  ignore any with the new *Automations to ignore* setting.

## 0.1.4
- New check: **devices that keep dropping off** — a plug, light or switch that went unavailable 3 or more
  times in 24 hours (e.g. weak WiFi). To see the short drop-offs it reads the last 24 h of on/off history of
  one such entity per device, on your Home Assistant; only the device name and the number of drop-offs leave.
- Watson's status now carries a weekly **note** from the Housekeeper service: what got sorted out this week and
  any battery that will run out soon. A ready-made dashboard card is in the documentation.
- Battery check: reports the level of every battery (not only the low ones), so the service can forecast
  when a battery will run out.
- Built on Python 3.14.

## 0.1.3
- Home Assistant now downloads a prebuilt image for this App instead of building it on your machine:
  faster updates, less wear on the disk, no build failures. Your settings are kept.
- The App now runs under its own AppArmor profile (Python, its own code and `/data`, outbound network
  only). The security rating shown in Home Assistant rises from 7 to 8
  (from 5 to 6 on Home Assistant systems older than September 2026).
- Stops cleanly when the App is stopped, restarted or updated (it used to be force-killed after 10 seconds,
  leaving the App shown in an error state).

## 0.1.2
- Silent devices: the "Zigbee devices without a last-seen sensor" list now shows only Zigbee2MQTT devices,
  not the Zigbee2MQTT bridge or other MQTT devices (e.g. BirdNET-Go).
- Silent devices: devices that are unavailable but not yet past the silent threshold are now named, with
  since when, in the report details.

## 0.1.1
- Silent devices: no longer fooled by Home Assistant restarts. The agent now remembers when a device went
  quiet, and uses Zigbee2MQTT's own "last seen" time where that sensor is enabled.
- Settings form: plain-English names and help text for every setting.
- New "Things to watch" fields (entity, bad states, minutes) instead of typing JSON. The old format still works.

## 0.1.0
- First release: backups, repairs, notifications, updates, silent devices, batteries, Supervisor health,
  watched entities. Reports hourly; shows status as your house assistant (default "Watson").
