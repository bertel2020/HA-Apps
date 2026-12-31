# User guide

*[Deutsche Version](../user-guide.md)*

This document is the detailed guide for users of the app — step by step,
task-oriented, every page in detail. For a short overview (what the app is,
core features at a glance) see the [app README](../../README.md); technical
internals for developers are in the other documents of this folder (see
[README.md](README.md)).

## Contents

**Setup**
- [First steps](#first-steps)

**Quick start**
- [Typical tasks](#typical-tasks) — "I want to do X" → straight to the solution

**The pages at a glance**
- [The overview page](#the-overview-page)
- [Searching and sorting overviews](#searching-and-sorting-overviews)
- [Explanations for a field](#explanations-for-a-field)
- [On the phone](#on-the-phone)
- [Dashboards](#dashboards)
- [Energy dashboard](#energy-dashboard)
  - [Setup](#setup)
  - [Required and useful entities](#required-and-useful-entities)
  - [Costs, standing charge and missing prices](#costs-standing-charge-and-missing-prices)
  - [Setting retention correctly](#setting-retention-correctly)
  - [Energy flow and consumer groups](#energy-flow-and-consumer-groups)
  - [Devices behind a sub-meter](#devices-behind-a-sub-meter)
  - [Key figures, rings and badges](#key-figures-rings-and-badges)
  - [Status, data quality and anomalies](#status-data-quality-and-anomalies)
  - [Daily load profile](#daily-load-profile)
  - [Energy report](#energy-report)
  - [Link to a period](#link-to-a-period)
- [Meter readings](#meter-readings)
- [Weather dashboard](#weather-dashboard)
  - [Roles](#roles)
  - [Tiles and comparison table](#tiles-and-comparison-table)
  - [Sun, light and weather summary](#sun-light-and-weather-summary)
  - [Precipitation tab](#precipitation-tab)
  - [Monthly comparison](#monthly-comparison)
  - [Long-term tab (weather)](#long-term-tab-weather)
  - [Heating tab](#heating-tab)
- [Entities and histories](#entities-and-histories)
  - [Deleting several entities](#deleting-several-entities)
  - [Categories](#categories)
  - [Period navigation](#period-navigation)
  - [Presentation](#presentation)
  - [How averages are calculated](#how-averages-are-calculated)
  - [Zooming into a section](#zooming-into-a-section)
  - [Seeing marked values](#seeing-marked-values)
  - [Comparison](#comparison)
  - [Key figures and legend](#key-figures-and-legend)
  - [Saving the view](#saving-the-view)
  - [Saved options](#saved-options)
- [Charts](#charts)
  - [Entities and presentation](#entities-and-presentation)
  - [Donut instead of time series](#donut-instead-of-time-series)
  - [Period and comparison](#period-and-comparison)
  - [Differences from the history view of a single entity](#differences-from-the-history-view-of-a-single-entity)
  - [Several panels](#several-panels)
  - [Order, names and visibility](#order-names-and-visibility)
  - [CSV and image export](#csv-and-image-export)
  - [What is saved — and what is not](#what-is-saved--and-what-is-not)
- [Tables](#tables)
  - [Rows](#rows)
  - [Columns](#columns)
  - [Aggregation and formatting](#aggregation-and-formatting)
  - [Formulas](#formulas)
  - [Presentation](#presentation-1)
- [Statistics](#statistics)

**Configuring &amp; maintaining entities**
- [Configuring an entity](#configuring-an-entity)
  - [Where do I start?](#where-do-i-start)
  - [App display name](#app-display-name)
  - [Resolution](#resolution)
  - [Retention](#retention)
  - [Decimal places](#decimal-places)
  - [Value change filter](#value-change-filter)
  - [Gap detection](#gap-detection)
  - [Outlier detection](#outlier-detection)
  - [Display mode](#display-mode)
  - [Custom link](#custom-link)
  - [What applies retroactively — and what does not](#what-applies-retroactively--and-what-does-not)
  - [Data management](#data-management)
- [Cleanup](#cleanup)
- [Data handling](#data-handling)
  - [The journey of a value](#the-journey-of-a-value)
  - [Retention enforcement](#retention-enforcement)
  - [Deleting values: three levels](#deleting-values-three-levels)
  - [Changing and adding values](#changing-and-adding-values)
  - [Gaps, duplicates, repeats and counter decreases in detail](#gaps-duplicates-repeats-and-counter-decreases-in-detail)
- [Data quality](#data-quality)
  - [To check](#to-check)
  - [All findings](#all-findings)
- [Housekeeping](#housekeeping)

**Import, export &amp; backup**
- [Import and export](#import-and-export)
  - [Symcon](#symcon)
  - [CSV](#csv)
  - [Home Assistant](#home-assistant)
  - [VictoriaMetrics](#victoriametrics)
  - [InfluxDB](#influxdb)
  - [Reports](#reports)
  - [Duplicate protection](#duplicate-protection)
  - [CSV export](#csv-export)
  - [Monthly report by email](#monthly-report-by-email)
  - [Meter report by email](#meter-report-by-email)
- [Backup / Restore](#backup--restore)
- [Demo mode](#demo-mode)

**Reference**
- [Log](#log)
- [Settings in detail](#settings-in-detail)

**Help**
- [Frequently asked questions](#frequently-asked-questions)

## First steps

1. **Install the app** — via the add-on store (add the repository
   `https://github.com/bertel2020/HA-Apps`) or manually. Details:
   [App README → Installation](../../README.md#installation).
2. **Copy the API token** — open Zeitarchiv from the Home Assistant sidebar,
   **Settings → Connection**, copy the token. The token is generated
   automatically on first start and is valid only for this Zeitarchiv
   installation.
3. **Install the integration** — [github.com/bertel2020/HA-Zeitarchiv](https://github.com/bertel2020/HA-Zeitarchiv),
   via HACS or manually. In Home Assistant, under **Settings → Devices &
   services → Add integration → Zeitarchiv**, enter host (`localhost`),
   port (`8127`) and token.
4. **Prepare a label** — Zeitarchiv preferably selects entities via Home
   Assistant labels. If a suitable label already exists (e.g. a thematic one
   such as "Energy" or one created specifically for Zeitarchiv), skip this
   step and select that label directly in step 5. Otherwise create one first:
   in Home Assistant under **Settings → Areas, labels & zones → Labels → Add
   label** — a name is enough, color and icon are optional. Then assign the
   new label to the desired entities, devices or areas: either individually
   via their settings page (gear icon → "Labels" field), or in bulk via
   **Settings → Devices & services → Entities** — select several entities
   there by checkbox and choose "Add label" in the toolbar at the bottom. This
   order — first create the label, then label the entities, only then
   configure Zeitarchiv — saves the detour via an empty selection in step 5.
5. **Define archive filters** — on the integration tile, **Configure → Edit
   archive filters**: select the prepared label — all entities linked to it
   end up in the filter automatically, including newly added ones, without
   ever having to add anything here afterwards. Under "Additional selection
   methods", individual entities, areas, devices or entity patterns can be
   added in addition or instead — useful for individual cases that do not
   justify a label of their own. Without a filter no data arrives; the app
   then waits idly without showing any error.
6. After the first received value, the entity appears automatically under
   **Entities** — with the global defaults from **Settings → Archiving**.
   These defaults can be overridden individually per entity at any time (see
   [Configuring an entity](#configuring-an-entity)).
7. Filters, token or defaults can be changed afterwards at any time —
   already archived values are unaffected, only future values follow the new
   settings. New entities with the same label appear automatically without the
   filter having to be edited again.

**How can I tell that data is arriving?** Under **Settings → Connection**,
"Last received value" shows the time of the most recently processed write. If
this value stays empty or old, the cause is either missing or wrongly assigned
archive filters (step 4/5) or a wrong token/host in the integration (step 3).

## Typical tasks

**"A sensor sends implausible outliers."**
→ Open the entity → gear icon → set outlier detection to a suitable multiple
and read off the rate below it to see what this does (switches do not have
this setting, see [Outlier detection](#outlier-detection)) → back to the
history view → **Clean up** → review and delete detected outliers
(soft delete, reversible) → **Housekeeping → Storage**, if the space is
actually to be freed.

**"I want to compare indoor and outdoor temperature over the last 12
months."**
→ **Tables** → new table → 12 columns (period type "Month", offset 0 to −11)
→ two rows (one entity each) → optionally a formula row for the difference.

**"A dashboard on a wall tablet should not be changed by accident."**
→ Open the dashboard → editor → enable "Locked".

**"I want to take over old Symcon data without duplicating live HA data."**
→ **Import → Symcon** → upload ZIP → check the mapping → start the import.
Timestamps that already exist are skipped automatically, regardless of the
source.

**"I don't use Symcon but still want to take over my existing HA history."**
→ **Import → Home Assistant** → select entities, optionally "Check
availability" → preview (dry run) → start the import.

**"An entity no longer sends, but I want to keep it."**
→ Simply leave the entity unchanged — already archived values are retained,
and charts and tables continue to show the existing history. Only if needed,
use **Delete all values** or **Remove entity** via the gear icon.

**"I want to play it safe before a larger intervention (import, cleanup,
update)."**
→ **System → Backup / Restore** → create a backup → download it or leave it in
the configured schedule.

**"I want to demo or try out the app without risking real data."**
→ Add-on configuration → enable option `demo_mode` → restart the add-on →
see [Demo mode](#demo-mode). The real data remains untouched in a completely
separate directory.

## The overview page

The overview (reachable via the house icon in the menu, `/uebersicht`) shows
a key figure summary at the top (number of entities, records, storage
requirements) and below it the **default dashboard** — the same tile view as
under **Dashboards**, just permanently assigned to the overview and not
renamable or deletable. Like any other dashboard it can be populated with
tiles, rearranged and locked (see below).

Two things apply to the overview only and are in the editor of the default
dashboard (**Dashboards → Edit**) under **Overview page**, no longer in the
settings: the **overview tiles** are the shortcuts at the top of the page
(energy and weather dashboard, own dashboards, charts, tables, entities,
statistics, housekeeping, import, export). Up to 10 are active at the same time;
the arrows change the order. **Statistics tiles on the overview** (Only when
something needs attention, Always or Off) controls whether the key figures
also appear as tiles or only a slim strip when something is open in
Housekeeping. Both options save immediately, not only with "Save".

What appears when opening Zeitarchiv via the HA sidebar (the overview, the
energy dashboard or the weather dashboard) is determined by **Settings → Appearance → Start
page**. The "Overview" entry in the header always leads to the overview
itself, independently of that.

The bell in the header (visible on every page) shows what is currently working
in the background (see [What is running right now](#what-is-running-right-now))
and current system notices — e.g. a recommended index optimization, a failed
backup or retention run, or an available update. Non-critical notices
(info/warning) can be muted individually for 1 hour, 1 day, 7 days, 30 days or
permanently; errors never. Notices that have already been muted remain visible
under **Settings → Notices** and can be re-enabled early there.

## Searching and sorting overviews

The three overviews **Dashboards**, **Charts** and **Tables** work the same
way: one tile per entry, with a row above for searching and sorting.

- **Search** filters by name, ignoring case. Umlauts can also be typed in
  transliterated form: "ubersicht" or "uebersicht" finds "Übersicht" as well.
- **Sorting**: newest first (default), oldest first, name A–Z or name Z–A.
- **Favorites first** is a separate switch next to the sorting, not a sort
  mode of its own. When switched on, favorite entries appear at the top;
  within the favorites and below them the chosen sorting continues to apply
  unchanged — so the two can be freely combined. The switch is active by
  default.
- Search terms only apply for the moment; the chosen sorting and the favorites
  switch are remembered per overview in the browser and apply again on the
  next visit.

Clicking a tile opens the entry. Everything else — edit, duplicate, delete — is
in the tile menu (⋮) at the top right; the star next to it toggles the
favorite.

**Names** of dashboards, charts and tables are unique within their kind and at
most 50 characters long. In the comparison, case and leading/trailing spaces
do not matter: next to a chart "Wind", no second "wind" can be created. A name
that is already taken is rejected on saving with a notice. Duplicates count up
themselves — "Wind (copy)", then "Wind (copy 2)" and so on.

## Explanations for a field

Where a field or section has an explanation, a small "i" appears next to its
label. One click unfolds the text, another folds it again — so the
explanation is available during setup without permanently taking up space
afterwards. This applies equally at all screen widths.

Not everything folds away: **warnings** ("permanently removes marked
records") and **status lines** ("List is loaded on opening …", "12 duplicate
timestamps in the last 30 days") are shown without being asked. Where a
warning announces irreversible loss, it additionally carries a colored edge on
the left margin.

## On the phone

Zeitarchiv is the same application whether in the browser at the desk or on
the phone — only lists show less at once there. Two things therefore look
different on narrow screens.

**Lists become cards.** Instead of a table that has to be pushed sideways,
each row gets a card of its own in which each value carries its column heading
with it. The card is initially **collapsed** and shows the name and a lead
value — in the entity list the last value, on the Housekeeping page likewise.
The arrow at the top right unfolds the rest and folds it again; the star next
to it toggles the favorite. Collapsed, about seven entries fit on a screen
instead of three.

**All settings of a list are in the "View" menu.** Filters, column selection
and sorting come together there, next to the search field. The search remains
visible because it is the most frequent action. If at least one filter is set,
the number appears in the button: "View (2)". This applies to the entity list,
the CSV export and the overviews for dashboards, charts and tables.

**Nothing changes at the desk.** Both points apply below a window width of 640
pixels. If you drag a browser window narrow, you see the same view as on the
phone; when you widen it again, the familiar table with its toolbar returns.

Two small things on the side: Long entity IDs end in an ellipsis on cards
instead of wrapping onto a second line — the full name is above, the whole ID
on the entity's detail page. And a narrow gradient at the edge of a table
indicates that more is coming sideways; it appears only if there actually is
something to scroll.

## Dashboards

- The **Dashboards** menu item (main navigation) unfolds a list of all
  existing dashboards. From there: create a new dashboard, open an existing
  one, rename, favorite, duplicate, set as **default dashboard** (it then
  appears on the overview page and always comes first in the dashboard
  overview, regardless of sorting or "Favorites first") or delete. There is no
  upper limit on the number of dashboards. The default dashboard carries a
  colored header stripe for easier recognition (the same idea as with the
  energy dashboard tile at the top of the list); if **Settings → Appearance →
  Start page** is set to Energy dashboard or Weather dashboard, its tile
  additionally shows a small house icon.
- Clicking the tile opens the dashboard; "Edit", "Duplicate", "Set as default"
  and "Delete" are in the tile menu (⋮). Search field, sorting and the
  "Favorites first" switch above the tiles work as with charts and tables (see
  [Searching and sorting overviews](#searching-and-sorting-overviews)).
- Each dashboard shows up to 30 tiles — charts, tables and **value tiles**
  mixed — in freely selectable size (1×1 to 3×3, up to 6×6 in Precise mode).
  Arrange them by drag and drop; via the tile menu (⋮) resize, duplicate
  (charts/tables) or remove. Removing a tile only deletes the placement, not
  the underlying chart or table.
- **4 tiles per row:** If **Wide layout (experimental)** is switched on under
  **Settings → Appearance**, the dashboard editor offers the switch "4 tiles per
  row". It applies per dashboard and takes effect from 1500 px window width
  (eight columns in Precise mode); below that it stays at three. Stored sizes
  are not lost when switching: a tile 4 wide shows across the whole row with
  three columns, and the size menu says so.
- **Sections** organize many tiles into named blocks: via the "+" tile, "Section"
  tab, assign a name. A section header can be collapsed/expanded via a chevron
  (remembered only locally in the browser) and removed via its own menu (⋮) —
  the contained tiles are kept and slide into the previous section (or become
  "no section" if it was the first). Sections do not count toward the 30-tile
  limit.
- **Value tile:** pins the current value of a single entity directly to the
  dashboard without creating a chart. The same entity can also be pinned
  several times, each tile with its own independent settings — e.g. one with
  main value "Current", a second with "Ø" over a different period. After
  pinning, the configuration opens immediately. For an entity of type
  **counter**, the large value is not the meter reading but the **increase**
  in the selected period (abbreviation "+") — the reading since commissioning
  can still be set via "Current". This applies to newly pinned tiles; existing
  ones stay as they are configured. Period (hour/day/week/month/year) and
  whether it is **Current** (started calendar period, "day" from midnight) or
  **Rolling** (fixed window relative to now, "day" = last 24 hours) together
  determine what key figures and sparkline are computed over. As the **main
  value** (the large number), besides "Current" you can also choose
  min/average/max/sum; additionally, an optional **key figures row** shows up
  to three of the remaining key figures smaller below. Combinations that make
  no sense (e.g. sum for a non-summable entity, or a key figure already chosen
  as main value) are grayed out. The sparkline is active by default and shows
  the raw points stored in Zeitarchiv for the last 24 hours; alternatively it
  can be condensed to one point per 5, 15 or 30 minutes or per hour. Entity,
  display of the last update, decimal places and title are editable directly in
  the tile. The period label (e.g. "Month" under the main value) can be
  shown/hidden separately — independently of the display of the last update;
  both can be shown at the same time. If the last value is too old, the card
  border is highlighted in yellow or red. From when on, you set per tile under
  **Mark as stale**: **Default** (yellow after 15 minutes, red after 1 hour),
  **Daily** (26 or 48 hours, for daily values), **Rare** (3 or 7 days, for
  counters that only report on activity) or **Off**. All settings of a value
  tile are in a dedicated, larger settings popup (⋮), since considerably more
  options come together here than with chart/table tiles.
- **Add tile:** the "+" tile opens a popup with tabs for charts, tables, value
  tiles and sections, each with a search field (sections instead with a name
  field). Charts and tables can be pinned directly from the list or created
  anew via "+ New chart"/"+ New table" (ends up on this dashboard
  automatically after saving); value tiles are selected via the entity search.
  A chart or table can be pinned to several dashboards at the same time.
- **Clicking a tile:** A value, chart or table tile opens a popup for viewing
  without leaving the dashboard. Clicking a bar, a line or a table value in it
  opens the entity in the matching period (see [Period and
  comparison](#period-and-comparison) and [Tables](#tables)). The **‹** button in
  the header leads back to the chart or table.
- In the opened view of a saved chart or table, **Used in** shows on which
  dashboards the entry is placed. One dashboard is linked directly; with
  several, the counter opens a compact list with links. The assignment is still
  changed in the respective dashboard.
- Chart tiles from size 2×2 (in Precise mode from 3×3) can show a legend via
  the tile menu (⋮) ("Show legend") — appearance and content match exactly the
  legend of the underlying chart, including its "Show values" and decimal
  places setting; clicking the legend shows/hides the respective series
  without navigating to the chart, a double-click shows only that series (see
  [Key figures and legend](#key-figures-and-legend)).
- **Precise mode** (dashboard editor): doubles the tile grid from 3 to 6
  columns at half the row height — existing tiles keep their visual size
  because their size value is doubled automatically. **Fill gaps** lets later,
  smaller tiles fill free gaps in the grid instead of strictly following the
  pinning order. Both switches can be combined independently of each other. On
  narrow displays the presentation deliberately stays single-column even in
  Precise mode so that tiles remain readable and usable.
- **Period navigation** (dashboard editor, off by default): shows a
  reference-date bar on the right of the title row (‹ date ›, calendar, step
  Day/Week/Month/Year, "Today"). It moves the whole dashboard to another day:
  each tile shows the period of its own range that contains this day — the
  month tile the whole month, the year tile the year, rolling windows
  ("last 24 h") end at the end of that day, value tiles show the state at the
  end of the period. Charts with a fixed period stay unchanged. While looking
  back, automatic refresh is paused. The day is part of the address
  (`?date=YYYY-MM-DD`) and is not saved.
- **Lock dashboard** (editor, "Locked" switch): blocks rearranging, resizing
  and removing tiles on the view itself — protects against accidental moving
  on, for example, a permanently displayed wall tablet. Renaming and deleting
  the dashboard remain possible in the editor; only the tile view itself is
  locked.
- **Deleting a dashboard** only removes the tile arrangement of this
  dashboard — the underlying charts/tables are kept and can be pinned
  elsewhere again via "+ Add tile".
- The fade-in/out animation of the tile charts (appearing briefly rather than
  instantly) applies centrally to all tiles on all dashboards and can be
  switched off under **Settings → Appearance**.

## Energy dashboard

A standalone view (not an entry in the normal dashboard system) that shows a
household's energy flow as a Sankey diagram: from grid import and generators
via a central node to consumers, storage units and feed-in. It is switched on
and off via a fixed tile at the top of the dashboard overview and is
afterwards also reachable in the **Dashboards** menu.

### Setup

On first activation (and later at any time via the pencil next to the title,
**"Edit roles"**), the role assignment shows every possible role as its own
tile: grid import, feed-in, any number of generators, any number of storage
units, any number of consumers, costs, PV yield forecast and CO₂. A click on a
tile opens a popup with the corresponding fields; for generators/storage/
consumers the **"+"** tile creates a new row, the drag handle (⠿) reorders
existing rows. Input in a popup only takes effect after clicking **"Apply"** —
so a popup opened by accident can be closed safely without changing anything.
The whole assignment is only saved for good with **"Save"** at the bottom of
the page.

**"Take from Home Assistant"** first shows what would go into the form from
the roles of the Home Assistant energy dashboard: **before → new** for each
proposal, with a checkbox, grouped into grid, generators, storage and
consumers. Only unambiguous new entries are ticked in advance; replacing a
counter you already chose, further counters for a grid field that is already
filled and uncertain proposals have to be ticked by hand. If Home Assistant
names several counters for grid import or feed-in, they can be taken over
together.
Entries taken over are marked on their tiles and can be reverted with
**"Undo"**; here too, nothing is saved until **"Save"**.

The **"General"** area additionally sets the name of the central node
(default "House"), the threshold for the anomaly marking (see
[below](#status-data-quality-and-anomalies)) and **"Visible tiles"** — which
of the optional cards (self-sufficiency & storage, consumer shares, supply
shares, cost analysis, CO₂ balance, daily load profile, balance & data
quality) are displayed at all. The energy flow itself cannot be switched off.

### Required and useful entities

The role assignment selects exclusively from already archived entities — so
nothing additional has to be set up beforehand for the energy dashboard that
does not already arrive in Zeitarchiv anyway.

| Role | Required? | Expected value |
| --- | --- | --- |
| Grid import (one or more counters) | **yes** | Meter reading of electricity drawn from the grid (kWh, ascending) |
| Feed-in (one or more counters) | no | Meter reading of grid feed-in (kWh, ascending) |
| Generators (any number) | no | One yield counter each (kWh, ascending) with its own name — e.g. rooftop system and balcony power plant kept separate |
| Storage: charge / discharge (any number of storage units) | no | Two meter readings each (kWh, ascending) — values across several storage units are added up |
| Storage: state of charge (SOC) | no | Instantaneous value in percent, not a counter — with several storage units averaged capacity-weighted |
| Storage: capacity | no | Total capacity in kWh (entity or fixed value; Wh entities are converted automatically) — only needed so that the state of charge is additionally shown in kWh and weighted correctly with several storage units |
| Consumers (any number) | no | One consumption counter each (kWh, ascending) with its own name and optionally a freely named group — everything not assigned individually automatically remains visible as "base load" |
| Electricity price (import/feed-in) | no | Currency/kWh entity (currency: see Settings → Appearance); without a suitable entity, a fixed amount in the subunit (cents, pence, rappen) as a substitute |
| Standing charge | no | Amount per month in the currency (entity or fixed amount); converted to the period day by day and shown separately from the energy price |
| CO₂ intensity | no | g/kWh entity; without a suitable entity, a fixed value as a substitute |
| PV yield forecast | no | kWh for "rest of today" and "tomorrow", e.g. from a Forecast.Solar integration |

Only grid import is required — all other roles merely unlock additional tiles,
rings or badges; without a storage role, for example, the storage tiles and
the efficiency ring simply stay hidden. The selection fields show only
entities with a suitable unit or counter type for the respective role from the
start.

**Several counters for grid import or feed-in.** If your connection has separate
registers for peak and off-peak or a second meter, add them in the popup of the
tile with **"Add counter"**. All views then use the sum; the energy flow keeps a
single node.

- Only choose counters that measure **side by side**. A total counter already
  includes its tariff counters; both together would be counted twice.
- One common electricity price applies. For peak and off-peak, use a price entity
  that switches with the tariff: the costs are calculated hour by hour.
- A click on the tile or on the node in the energy flow shows how much each
  counter contributes.

**After a meter replacement.** If the new meter delivers its values under a new
entity, this keeps the earlier years intact:

1. Add the new meter in the popup of the tile with **"Add counter"**. Do not
   replace or remove the old one, otherwise its values are missing from all
   earlier periods.
2. Once the old meter delivers no more values, open its entity page and use
   **Mark as historic** in the "Configuration" tab (see [Historic](#historic)).

Without the mark, the "Long-term" view keeps waiting for values from the old
meter and leaves out the days after the replacement. The same applies to
generators and storage: add the new one as another entry and mark the old one.

For grid import, feed-in, generators, storage (charge/discharge) and
consumers, a **kWh total counter** is expected (Home Assistant device type
`total_increasing`), not an instantaneous power in watts — many device
integrations offer both in parallel; here the kWh counter entity counts, not
the watt entity. Storage SOC, storage capacity, electricity price, CO₂
intensity and PV forecast, on the other hand, are deliberately instantaneous/
measured values (`measurement`), not counters.

### Costs, standing charge and missing prices

The costs consist of up to four parts, shown separately in the cost analysis
(💰): **grid import** (energy price × imported kWh), **standing charge**,
**feed-in revenue** and, if enabled, the **self-consumption payment**. The
**balance** is import plus standing charge minus revenues.

**Entering the energy price and the standing charge.** Both can be an *entity*
or a *fixed value*; if an entity is chosen, it takes precedence. Best use an
**entity or a helper** (e.g. a helper of type “Number”): each value applies
from its point in time, and earlier months stay correct after a tariff
change. A **fixed value applies retroactively to all periods** — if the tariff
changes, the dashboard recalculates the past with the new value too. The
energy price is entered in cents (or pence, rappen) per kWh, the standing
charge in the currency itself **per month**. A fixed price (grid, feed-in,
self-consumption) below 1 almost always is an amount in the currency (e.g.
0.0764 instead of 7.64) and would be counted 100 times too low; the field then
shows a hint with a one-click correction. It is only a hint — saving is not
blocked.

**Dynamic tariff and average price.** If the energy price is an entity, the cost
analysis also shows the **average electricity price** per kWh (costs ÷ grid
import, energy without a price is not counted). For week, month and year the
dashboard calculates the costs **hour by hour** (grid import, feed-in,
self-consumption, costs per consumer, CO₂) as soon as the hourly values of the
meters involved exist. Right after setup these are filled in
retroactively; until then a price per day or month applies, and the tile says
so. Rolling windows and the comparison with the previous period still use the
price per period section.

**Standing charge.** The dashboard converts the monthly amount to the selected
period day by day (monthly value × 12 ÷ 365 per day; a running period only
counts the time elapsed so far). With a helper, its last value applies until
the next change, even if it has not reported for a long time.

**Helpers that rarely change.** If a price entity only reports when it changes
(typical for a helper holding the tariff), set **gap detection to “Off”** in
the entity’s settings. Otherwise the last energy price only applies shortly
after it was reported, then the price is missing and the entity shows up as
stale in the status.

**When a price is missing.** If there is no valid price for part of the energy
(for the standing charge: of the days), the dashboard leaves that part out —
the amount is then too low. This does not sit quietly in the status but
directly at the costs:

- a **warning triangle** appears after the cost amount in the header and in
  the key figures bar (the explanation is in the tooltip),
- the cost analysis outlines the affected tiles in yellow, names the share
  (e.g. “Price missing for 4 % of the energy”) and explains the cause below,
- the energy report lists the same line under the costs.

A gap is only reported from one percent of the energy, so that a single time
slice at the start of the period, before the first known price, does not warn.

### Setting retention correctly

The [retention period](#retention-enforcement) set per entity affects the
energy dashboard to different degrees — not every role needs the same period:

- **Grid import, feed-in, generators, storage (charge/discharge/SOC) and
  consumers** should be retained generously — at least **2 years**, when in
  doubt **Unlimited**. The self-sufficiency, self-consumption, SOC and
  efficiency trends in the ring popup each evaluate the last three calendar
  years (as does the monthly course in the energy report); a shorter period
  makes these trends gappy over time.
- **Electricity price and CO₂ entities** (if connected via an entity instead
  of a fixed value) are factored in per displayed period bucket. If values are
  missing because the retention period has since removed them, the cost/CO₂
  balance for that past period turns out smaller — the costs then show this
  with a warning symbol (see [Costs, standing charge and missing
  prices](#costs-standing-charge-and-missing-prices)). If you mainly need current to a few months old
  analyses, **90 days** or **365 days** suffice here and save storage: dynamic
  tariffs and CO₂ signals often update every minute and grow correspondingly
  fast.
- **Storage capacity and PV yield forecast entities** are read exclusively as
  the current value — regardless of the period currently displayed, no
  archived, old value is ever needed. The shortest available period (**30
  days**) suffices here; more retention brings no advantage for these roles
  but needlessly costs storage with frequently updating sources.

### Energy flow and consumer groups

The Sankey shows sources (grid import, generators, storage discharge) on the
left, sinks (consumers, storage charge, feed-in) on the right, with the
central node in between. The remainder — grid import plus generation minus
consumers minus feed-in minus storage charge — appears automatically as
**"base load"**, without a sensor of its own. Navigation works as with charts
via hour/day/month/year with forward/back.

A consumer with an assigned group hangs on the central node in two stages in
the Sankey (node → group → device), an ungrouped one directly on it like a
generator — keeps the flow clear with many individual consumers. Groups are
created directly when assigning a consumer (select an existing one or create a
new one via free text) or can be managed centrally via the dedicated
**"Groups"** button next to the consumers heading (rename, delete — affected
consumers merely become group-less again, their values remain unchanged).

The consumer shares table (see below) shows at most the eight largest
entries; with more consumers, **"show more"** reveals the rest — the donut
next to it always shows all, independently of that. If you have created
groups, you can additionally switch in the role assignment under **"Consumer
shares" → "Show by group"** whether the table shows each consumer
individually or grouped. Grouped, each group gets a total row (with an arrow
to collapse it) and its devices indented below; ungrouped devices stay
individual. If a sub-meter is in a group, its devices belong to it too and
sit one level deeper. The donut always shows only the individual devices.

### Devices behind a sub-meter

If several devices hang behind a **sub-meter** (e.g. a distribution board for
the workshop), add the sub-meter like any other consumer and assign the devices
to it in the respective consumer under **“Behind sub-meter”**. The sub-meter
already counts its devices, so the balance (baseload, consumption,
self-sufficiency, daily load profile) only counts the sub-meter itself, never
its devices on top.

- **Energy flow:** central node → sub-meter → its devices and the **rest**
  (“Workshop, other consumers” = meter minus devices, never negative).
- **Consumer shares:** the sub-meter is a row with its devices and the rest
  indented below it; shares refer to the total consumption, the total and the
  costs only count the top level. The donut shows the individual devices, not
  the sub-meter on top.
- **One level only:** a consumer that has devices itself cannot hang behind
  another. A device has either a group or a sub-meter; the sub-meter itself may
  be in a group.
- **Removing:** if you remove a sub-meter, its devices stay as separate
  consumers.
- **Check:** if the devices add up to more than the sub-meter (measurement
  error or wrong assignment), the status reports **“Sub-meter plausible”** with
  the values; the node then shows the sum of the devices.

### Key figures, rings and badges

Directly below the Sankey are five KPI tiles (generation, consumption, grid
import, storage, feed-in) for the selected period; with several storage units
or generators, their tooltip additionally shows the breakdown per device. A
click on a tile opens a chart popup for the period currently set: stacked bars
per source for generation and consumption (with the base load for consumption;
switchable to lines and percentage shares), charge and discharge side by side
for storage (plus the state of charge as a line for hour and day if a
state-of-charge sensor is set), and bars (switchable to a line) with the
previous period (previous day, previous month, …) as a dashed line for grid
import and feed-in (with several counters stacked per counter; the previous
period is then their sum and only shown with the bars); the previous period is
the calendar period, while the
percentage on the tile compares rolling windows, so the two can differ
slightly while a period is still running. The rows below, or "Open entity" for
grid import and feed-in with one counter, lead to the entity with the same period; the popup
loads when opened and does not refresh by itself. Generation, grid import and
feed-in without a configured source are disabled; storage only appears if one
is configured. The link
"← back to the energy dashboard" on the entity page (as well as the one from
the energy report, see below) leads back exactly to this period, not to the
default view.

Below that, two donut-plus-table cards sit side by side: **"Supply shares"**
(generators, grid import and storage — the supply side) on the left and
**"Consumer shares"** (the individual consumers plus base load — the
consumption side, see [Energy flow and consumer
groups](#energy-flow-and-consumer-groups) above) on the right. Hovering a
table row with the mouse highlights the corresponding donut segment; entities
with their own assignment are additionally linked.

A storage unit counts in "Supply shares" with its **net use** (discharged
minus charged) instead of the pure discharge — otherwise a generator with its
own storage (e.g. a solar bank) would be partly counted twice: once with its
full yield, once via the storage, although part of it has not yet reached
consumption at all. Net use can be negative (period mostly charged); the donut
then shows only the positive shares, the table the row nevertheless including
the minus sign.

The **"Self-sufficiency & storage"** card below shows four rings —
self-sufficiency, self-consumption, storage state of charge and storage
efficiency (with several storage units each combined capacity-weighted, so
that an empty and a full storage unit do not falsely appear as "50 %"). A
click on a ring opens its monthly trend of the last three calendar years.

Optional badges in the header area summarize the CO₂ balance (🌱) and the cost
balance (💰) — one click each opens the details, containing in each case an
additional third tile "Balance" (CO₂ emitted minus avoided) or the
already-known balance, both highlighted in color: if the balance is in the
plus (more avoided or earned than caused or paid), this is celebrated
specifically with a star and a short notice text instead of just being shown
as a number. A key figures bar above the Sankey additionally bundles
self-sufficiency, avoided CO₂, cost balance and the PV yield forecast for
"today" and "tomorrow" at a glance.

### Status, data quality and anomalies

The **"Status"** chip (✓ or ! when there are problems) opens a popup with the
balance check and the remaining data quality checks: stale sensor values,
counter resets, wrong unit, wrong counter type and doubly assigned entities.
The same popup lists anomalies — consumers or groups that are well above their
average of the last periods. The threshold for that (default +50 %) can be
adjusted in the role assignment under **"General"** or switched off entirely.

**"Balance uncertain"** appears when consumers, grid feed-in and storage
charging add up to more than generation, grid import and storage discharging
delivered. Small deviations from rounding or from meters reporting at different
times do not count: the warning only appears above 0.05 kWh or 0.5 % of the
energy delivered, whichever is larger.

### Daily load profile

For day/hour, shows the hourly consumption of the last 7 calendar days; for
month/year, instead the consumption averaged by weekday (Mon–Sun) over the
selected period, so that it becomes visible on which weekdays more is
typically consumed.

### “Long-term” tab

Two tabs sit under the title: **Overview** (the energy flow with all cards,
unchanged) and **Long-term**. The Long-term tab compares periods with last
year, built like the comparison table of the weather dashboard: column groups
**Last month**, **This month** and **This year**, each with last year next to
it and the difference to last year's value below. The rows are generation,
feed-in, grid import and consumption. Green means favorable (more generation
and feed-in, less grid import and consumption), red unfavorable.

- **Reference day:** the “‹ date ›” bar with calendar and “Today” at the top of
  the card shows the periods as of an earlier day. The day is part of the
  address (`?date=`) and applies to this tab only; the overview has its own
  period selection.
- **Last year:** “So far” compares a running period with the same stretch of
  last year, “Complete” with the whole period of last year; last month is the
  same in both cases. “Show difference” shows or hides the difference line.
  The browser remembers the choice (columns, last year, difference).
- **Column highlighting:** the setup (**Comparison and long-term**) tints
  columns of the “Periods compared” table: **Off**, **Alternating pairs**
  (default), **Main columns** or **Custom selection**. With the custom
  selection, you mark the periods with a star in the **Columns** menu; the
  selection is remembered by the browser.
- **Ratios and storage:** Below consumption are self-consumption and
  self-sufficiency (calculated as on the overview); their difference to last
  year is in percentage points (pp). With storage assigned, rows for charge
  and discharge are added, without a green or red rating.
- **PV system, weather-adjusted:** If a generator has a **system capacity**
  (kWp) in the setup, the **specific yield** (kWh per kWp) appears. If the
  weather dashboard also has **irradiation** (W/m²) assigned, **Yield per
  irradiation** shows how much of the irradiated energy the system generated;
  this tells a weaker year from a worse summer. Only generators with a capacity
  count. If the sensor has fewer than 80 % of the hourly values in a period,
  it shows “–”. The sensor measures horizontally while roofs are tilted
  differently, so the value is a comparison across years, not an efficiency.
- **Consumption** here is the balance generation + grid import + storage
  discharge − feed-in − storage charge, the same calculation as the trends and
  the monthly course of the report. “This year” compares by calendar (1 Jan up
  to the reference day); the tiles on the overview compare over a rolling 365
  days instead, so their percentages differ.
- **Missing data** is not 0: if a period has no value, it shows “–”, with the
  start of the archive as a hint if it falls inside the period.
- **What has changed?** A card with the consumers whose consumption changed most
  compared with last year (period This year, reference day and last-year mode
  as in the table). Bars to the right (red) mean more consumption, to the left
  (green) less. Devices behind a sub-meter are included in the sub-meter; “Other
  (base load)” is the rest up to the consumption from the balance. A consumer
  that has values in only one of the two periods is not listed.
- **Records:** Strongest generation day, highest feed-in, highest consumption and
  highest grid import as daily values since the start of the archive, with date
  and a link to the day (for roles with exactly one entity). Records appear only
  from one year of archive. Days directly after a missing day do not count,
  because the next reading carries the difference of several days there and
  would give a false record; in a tie the earlier day counts.
- **Years:** Above the monthly comparison, “Last 5”, “Last 10” or “All” sets how
  many years the monthly comparison, “Years × months” and key days show. The
  average and range are formed only from these years. Records always count since
  the archive began. The browser remembers the choice.
- **Characteristic days per year:** Six key days in three pairs, one bar per year with the
  number of days and their share of the days evaluated: **Almost
  self-sufficient** (self-sufficiency of 90 % or more, i.e. grid import at most
  10 % of consumption with at least 0.5 kWh consumption) and **Surplus days**
  (more feed-in than consumption), **Sunny days** (from 4 kWh per kWp, needs the
  system size on every generator) and **Dull days** (below 10 % of the year’s
  daily average), **Battery heavily used** (discharge from 80 % of the battery capacity) and
  **Battery barely used** (below 10 %). A box appears only if the roles for it
  are set up; the battery pair also needs the battery capacity (the sum for
  several batteries). “Full year” counts calendar years, “Until today” counts only up to
  today’s calendar day in every year so the current year is comparable. Clicking
  a row opens the year calendar: 12 months of 31 days with the key days filled,
  clicking a day opens it in the energy dashboard. Only days with all values
  count, without the day after a missing day. You set the thresholds in the setup
  under “Key days”; an empty field uses the default.
- **Hiding areas:** In the setup under “Long term” you can switch every block
  of the “Periods compared” table (ratios, battery, PV system weather-adjusted)
  and every card of the tab (monthly comparison, years × months, what has
  changed?, records, key days per year) on and off. The Energy block is always
  visible. Cards you switch off do not even load their data.
- Totals from 10,000 kWh on are shown in MWh. The meters must deliver kWh, as
  on the overview.
- **Monthly comparison:** Below it, a line chart shows the monthly values per
  year (generation, feed-in, grid import or consumption in kWh), one line per
  year. The dashed line is the average of the completed years, the area their
  range (“Range of previous years” hides it). The running month is not yet
  complete and appears only in the tooltip.
- **Years × months:** The table lists all years of the archive one below the
  other (newest on top), one field per month: the monthly value on top, below
  it the deviation from the average of this month over the completed years,
  colored by favorability. The yearly total is on the right, the average at the
  bottom. Clicking a field opens the month of the entity (for roles with exactly
  one entity). A triangle at the top right of a field marks gaps or counter
  decreases in that month; the tooltip gives the count. Gaps mark only months
  clearly above the usual level of the role (at least 10 and three times the
  median), because meters that report rarely have many gaps in every month;
  counter decreases are always marked. The month in which the archive starts
  in the middle of the month is only partly covered and does not enter any
  average. The findings come from the daily counts of the data quality
  overview; entities not measured there yet
  count as not checked, not as “no findings”. Months before the start of the
  archive show “–”, never 0.

### Energy report

An icon next to the period navigation (active only for month/year) opens a
print-optimized report for the currently selected period — key figures
including previous-year/previous-month comparison, cost and CO₂ balance
(including the CO₂ comparison as a car trip distance), consumer shares
including cost per consumer, and for annual reports additionally a monthly
course and all anomalies of the year. A link at the top leads back to the
normal view at any time. The page itself produces no new file format and no
library runs in the background — the **"Print / Save as PDF"** button merely
calls the browser's print dialog, where you can choose "Save as PDF" instead of
a real printer as usual. There is no automatic dispatch by e-mail — the
report, like everything in Zeitarchiv, stays exclusively local.
Home Assistant can send an overview of the monthly values, see
[Monthly report by email](#monthly-report-by-email).

### Link to a period

A link in Home Assistant, for example on a dashboard, can open the energy
dashboard or the energy report at a certain period. It starts with the address
Home Assistant shows when you open Zeitarchiv from the sidebar, for example
`/c1c17729_zeitarchiv`:

| Link | opens |
|---|---|
| `…_zeitarchiv/energiedashboard` | the energy dashboard |
| `…_zeitarchiv/energiedashboard/2025` | the year 2025 |
| `…_zeitarchiv/energiedashboard/2025-11` | November 2025 |
| `…_zeitarchiv/energiedashboard/2025-11-03` | 3 November 2025 |
| `…_zeitarchiv/energiedashboard/report/2025` | the energy report for 2025, also with a month |

## Meter readings

**Dashboards → Meter readings** shows the readings of all chosen meters at one
reference date, for example for a meter reading appointment. The menu entry
appears as soon as at least one counter is in the archive.

- **First start:** if grid meters are assigned in the energy dashboard, the page
  shows them with their reading and you take them over with one click. **Choose
  other meters …** opens the selection by groups (grid, producers, storage,
  consumers); other meters such as water or gas are added there one by one.
- **Meters and reference dates:** the dialog has two tabs.
  - **Meters:** put them in the order of your round, enter the meter number per
    meter, add or remove meters.
  - **Your reference dates:** named days, valid **yearly** (day and month) or
    **once** (full date).
- **Reference date:** **Now**, **Month end**, **Quarter end**, **Year end**, your
  own named dates, or a day from the calendar. The last day of the period is
  meant and the search runs up to the end of that day; optionally up to a time.
- **Display:** the last stored value before the reference date with the time it
  was measured; nothing is estimated. If it is older than one hour, the time of
  the next value is shown too. Decimals are cut off, not rounded.
- **Change and history:**
  - **Since …** shows the increase since the previous reference date, rounded;
    the reading itself keeps all digits. Resets count as in the charts.
  - The comparison with the previous year is green or red depending on whether
    the change is favourable for the role in the energy dashboard; otherwise it
    stays neutral.
  - A period that is **still running** or a **Partial period** is compared with
    the same part of the previous year.
  - If values are missing at a period boundary for more than two days, **Data
    gap** is shown instead of a comparison.
  - The bars show the last 12 months, 8 quarters or 5 years, depending on the
    chosen quick selection.
  - A click on the row opens the earlier reference dates.
- **Report:** the **Report** button opens a page for printing or saving as PDF
  through the browser:
  - **Reading record:** all readings at one reference date with the time of
    measurement and the meter number below the name, optionally with a field for
    remarks and signature lines; in print both sit at the foot of the page.
  - **Usage in period:** reading at start and end, increase, previous year and
    monthly values, for a month, quarter, year, a yearly date of your own or any
    range. The default is the last finished year.
  - **Data gaps:** if values are missing at a month boundary, the affected months
    show **Gap** instead of a number; with a gap in the previous year the
    previous value stays empty. A gap means more than two days without a value,
    for [meters read by hand](#recording-type) only more than 40 days.
- **For scripts and AI:** the readings are also available through the
  [export API](api-reference.md) (`/api/v1/export/readings`, with the read
  token) and the AI tool for meter readings (needs an integration that knows
  it). Both show shared meters only.
- **Copying:** the button per meter copies the number only, **Copy all** the whole
  list with name, number, reading, unit and time of measurement.
- **Retention:** for yearly readings, keep the meters for at least two years; the
  list warns about shorter periods.

## Weather dashboard

A standalone view for weather values, built like the energy dashboard: you
assign roles (outdoor temperature, precipitation, humidity, …) to one entity
each and the page is built from them. It is switched on and off with a fixed
tile on the dashboards overview and is then available in the **Dashboards**
menu directly below the energy dashboard.

### Roles

The role decides how values are calculated; setup only offers entities of the
matching type for each role and rejects wrong assignments.

| Role | Type | Figures |
|---|---|---|
| Outdoor temperature (required) | Measurement | Max and min with time, mean |
| Precipitation (amount) | Counter | Sum, rain days, wettest day |
| Rain (on/off) | Switch | Rain minutes, rain days, rainiest day |
| Humidity, pressure, wind, gust, radiation | Measurement | Max and min with time, mean |
| Brightness (preferably the south sensor) | Measurement | Sunshine duration, sun hours, day class |
| Brightness dawn | Measurement | Start and end of day, day length |
| Wind direction, sun elevation | Measurement | only for the weather summary and daylight |
| Weather condition | State (e.g. weather entity) | Kind of precipitation (rain, snow, sleet, hail), snowfall days |
| Flow temperature | Measurement | Heating curve on the Heating tab |
| PV power | Measurement (W, kW, MW) | Daily yield against expectation from brightness |

A rain sensor that only reports on and off is enough: the page then shows rain
minutes and rain days instead of millimetres. If you have both, both rows are
shown side by side. Many on/off sensors also report “rain” in fog, dew or when
the sensor is wet; the drying time then counts too. You set when a day counts
as a rain day in setup (default 1 mm or 10 min).

The optional role **Weather condition** tells what kind of precipitation it
is. Assign a weather entity (`weather.*`) or a sensor with the same values
(rainy, snowy, …), selected individually in the archive; sensors with
translated text or a numeric code do not fit. The weather summary and the rain
tile then say “Snow”, “Sleet” or “Hail” instead of “Rain”. Without it, they
say “Precipitation” at or below 1 °C, since an on/off rain sensor cannot tell
rain from snow. The role also feeds the snowfall figures on the
[Long-term tab](#long-term-tab-weather) of the weather dashboard.

In the **Display** section you can hide blocks of the comparison table (key days, precipitation, rain, humidity, pressure, wind, gust, radiation); the outdoor temperature and additional sensors are always shown, and the tiles at the top do not change. The period of a column is in the tooltip of its heading ("ⓘ"), not on a line of its own. For max and min, the day appears as a small line under the value in the month, previous month and year columns; the difference to the previous year can be switched on and off in the "Previous year" menu with "Show difference" (remembered by the browser).

Under **Display → Cards** every block of the tabs can be hidden on its own, grouped by tab: Overview (Weather conditions, Periods compared, Day overview, Monthly comparison), Precipitation (Precipitation, Precipitation per month), Temperature & climate (Temperature & climate, Temperature comparison, Humidity comparison), Wind & sun (Wind & sun, Hours of sunshine, Daylight, The last days compared, Day length over the year, PV and brightness) and Long-term (Records, Key days per year, Monthly values per year, Years compared, day by day). Only blocks with an assigned role are offered. A tab is missing when all its blocks are hidden. Only the Heating tab stays separate in the "Experimental" block.

The **Suggest** button in the readings section fills the roles that are still empty, based on device class, unit, names ("outdoor", "rain", "gust") and the weather integration; entities on the same device as the outdoor temperature are preferred. Roles that are already assigned stay unchanged, and nothing is saved until you press Save. Close calls are marked "check" and list further candidates. Wind direction, sun elevation (name with "sun height" or "elevation", not azimuth) and the PV power of the system (name with PV, unit W/kW, no forecast; a balcony system ranks lower) are suggested as well, as are heating counters (names with heating, heat pump, heating element …), and so are further temperature and humidity sensors (indoor rooms as well) for "More sensors" as long as none is set. Matching entities that are not archived yet are named; a link opens the selection assistant (topic Weather).

**Additional sensors** (temperature or humidity, for example cellar or attic)
become their own rows, shown on the **Temperature & climate** tab, and are never averaged with the outdoor temperature. Backups include the assignment; the
selective restore brings it back as a whole ("Weather dashboard configuration").

### Tiles and comparison table

Tiles and comparison table share one card whose title names the day (Today, Yesterday, otherwise Looking back; a click on it jumps back to today). The tiles show the current value and the day's range for each role. The **Overview** holds temperature, precipitation, rain, humidity and pressure; wind, gust and radiation have their own **Wind & sun** tab, additional sensors the **Temperature & climate** tab (each appears only when something is assigned), with the same tiles and the same comparison table. The **Temperature & climate** tab also has the **Temperature comparison** chart: daily averages of the outdoor temperature and all additional sensors for 7, 30 or 90 days.
The table below has the columns **Today, Yesterday, This month, Last month**
and **This year**, each optionally with a **Last year** column next to it; the
header shows the concrete period (“November”, “2026”). A note in brackets after
a row name (e.g. “from 60 % of clear sky”) appears small in a second line, so
the first column can stay narrow. The difference to last
year sits next to the current value and is deliberately neutral in colour, as
warmer is not automatically better. For max and min a tooltip shows when the value
occurred (the hour for today and yesterday, otherwise the day); the period of the last year is in the tooltip of the “Last year” column heading.

You choose the **last year** comparison with the “Last year ▾” button (Off, So far, Complete); it shows the state even when closed.
With the **reference-date bar** (as on the dashboards: ‹ date ›, calendar; no step buttons, ‹ › always moves one day, "Today" appears once an earlier day is chosen) the table shows the periods as of an earlier day: Today, Yesterday,
Month, Last month and Year then refer to it, and the stretch of last year ends on the same
calendar day. The date is part of the address (`?date=2026-01-15`), so the view can
be linked; "Today" resets it. The bar also applies to the tiles: for an earlier day they show the value at the end of the day, the day's minimum and maximum and, for precipitation and rain, the previous day. You choose the
columns with **Columns ▾**; a click on a tile opens the entity.

**So far** compares the running period with the same stretch of last year
(1–2 Nov 2026 against 1–2 Nov 2025), **Complete** with the whole period of last
year. Completed periods (yesterday, last month) are the same in both cases. If
a period has no data it shows “–”, never 0; a tooltip tells when the archive
begins. The browser remembers the column selection.

**Column highlighting.** In the setup under **Display**, **Column
highlighting** tints columns of the “Periods compared” table: **Off**,
**Alternating pairs** (default), **Main columns** or **Custom selection**. With
the custom selection, you mark the periods with a star in the **Columns**
menu; the selection is remembered by the browser. The energy dashboard has the
same setting, on its [Long-term tab](#long-term-tab).

### Sun, light and weather summary

With a **brightness** (lx) the weather station gives more. The evaluation is not an official
measure: the station does not separate direct and diffuse light, and the south sensor
saturates at about 98,800 lx. The thresholds are in setup under **Sun and daylight**.

- **Weather summary** (Overview): a symbol and one word for the sky (overcast, cloudy, fair,
  sunny, twilight, night), a short sentence from temperature, wind (Beaufort, with direction
  if **Wind direction** is assigned) and precipitation (rain, snow, sleet or
  hail with the role **Weather condition**, see [Roles](#roles)), plus details such as gusts, daily high and
  low, sun hours and "light until … yesterday". The class limits follow the sun threshold but
  can be set yourself in setup. For an earlier day it shows that day's summary. Under
  **Display** you choose the layout: **Large** (centred header above four tiles),
  **Compact** (header on one row, lower tiles) or **Strip** (header on one row, the tiles as
  one row without boxes; default). The information is the same in all of them.
- **Sunshine duration**: an hour counts as sunny if its mean reaches the sun threshold
  (default 25,000 lx). It appears as a row in the comparison table, as a tile and as the
  **Sun hours** curve on the Wind & sun tab.
- **Daily picture** (Overview): one card per day for the last 14 days, sunny, changeable or
  overcast by the share of bright hours with sun. A click selects the day.
- **Daylight** (Wind & sun): with the role **Brightness dawn** the curve shows night, twilight
  and day, plus start and end of day, day length and a comparison of the last days, and the
  **day length over the year** (one line per year, from hourly values with an interpolated
  threshold crossing). The times show what the
  sensor sees, not the sun position. With the role **Sun elevation** (a sensor with the
  height of the sun in degrees, for example a template sensor from `sun.sun`) the table also
  shows the sun position at the start and end of day; a high value points to shading.
- **Long-term**: monthly comparison, key days, yearly overview and records also know sun
  (sun hours, sunny and overcast days). A real comparison with the previous year is possible
  once the brightness has been archived for a year.
- **PV and brightness** (Wind & sun): with the roles **Brightness** and **PV power** the card
  compares the daily yield of the system with the expectation. The expectation is learned
  from the previous 28 days (median hourly power per brightness level). Deviations above
  15 % are marked, but only on days with a meaningful expectation. The expectation is a
  dashed frame behind the bar. Clicking a day selects it: the chip at the top names its
  deviation, the chart below shows by hour whether the system deviates in the morning or
  evening (green band: within range). It is a measurement, not a
  forecast: temperature, curtailment and a full battery lower the output without a defect.

### Precipitation tab

Once a precipitation entity is assigned, the **Precipitation** tab shows the
running total since the start of the year as a line, plus last year and the
average of the completed previous years (dashed, with the range from the driest to
the wettest curve). A headline sums it up, for example "412 mm until 02.11., 21 %
below the mean (520 mm, from 3 years)"; the comparison with the mean needs at
least two completed previous years. The bars along the bottom are the daily
values. Tiles name rain days, the wettest or rainiest day, the longest dry spell
and a running dry spell. With an on/off rain sensor the page counts rain time in
hours and rain minutes; if both kinds are assigned, **Amount/Duration** switches
between them. 29 February counts to 28 February, a gap holds the running total,
and the line ends after the last real value.

### Monthly comparison

On the overview, below the table, sits the monthly comparison: one line per year,
the last previous year stronger, the current year strongest, plus the average
(dashed) and optionally the range of previous years. The average contains only
completed previous years and says how many years it comes from; the running month
only shows its state so far. For temperature a sentence sits above the chart, such
as "November so far mean 3.6 °C, 1.2 K colder than the mean of 2023–2025 (1–2, from
3 years)": the running month up to yesterday against the same stretch of previous
years. It appears from two previous years with enough values.

### Long-term tab (weather)

**Characteristic days per year** counts by the fixed thresholds of the German
Weather Service: frost day (minimum below 0 °C), ice day (maximum below 0 °C),
summer day (maximum from 25 °C), hot day (from 30 °C). Each kind has its own small chart with its own axis (every ice day is also a frost
day, every hot day also a summer day), so rare kinds stay readable next to frost days;
the dashed line is the average of the completed years. "All years" or "Last 5" limits
the selection. The current year is marked with *.
Pointing at a bar shows the split across months in the tooltip. Only completed days
with at least 18 hours of values are counted. The same numbers appear as **Characteristic days** rows under the
outdoor temperature in the comparison table (for month and year columns).

With the role **Weather condition** (see [Roles](#roles)), snow is counted too:

- **Snowfall days** is one more kind next to the characteristic days: a day
  with snow or sleet according to the weather condition, lasting at least as
  long as set for rain days.
- **Snow seasons** lists one row per season (1 July to 30 June) with first and
  last snow, days with snow, the longest streak and, with a precipitation
  assignment, the precipitation of those days (water equivalent of the whole
  days, not snow depth). A running season is marked, and a season without
  snow says so.
- The **records** add the longest snow streak, the earliest first snow and the
  latest last snow.
- Only days since the weather condition is archived are counted; earlier
  winters are missing.

**Mean temperature per month and year** shows one row per year, one column per month and
the annual mean on the right. The colour shows how far a month deviates from the mean of
that month over all completed years in the archive (blue colder, red warmer). Each cell
shows the temperature on top and the difference in kelvin below. A
comparison exists only once a month has at least two completed years; until then the
values are shown uncoloured. The annual mean appears from six months with values; the
current year is marked with * and does not count towards the mean. At most the last ten
years are shown.

The selector above the table (Temperature, Precipitation, Sun; depending on which roles are
assigned) switches the same table to **precipitation** and **hours of sunshine** per month and
year. There the cells are totals, and the deviation is given in percent of the mean of that
month. If there is only a rain sensor (on/off), the table counts hours of rain. The year
column is the total and appears only for complete, completed years, because it would be too
low with missing months. The current month shows only the figure so far and is not compared.
Months with too few values stay empty. The colour scale below the table shows which side
means drier or wetter (for sun: less or more sun).

**Years compared, day by day** stacks all years as a matrix: one row per year (the
newest on top), one column per calendar day, coloured by the daily value. You can
choose mean, max or min of the outdoor temperature, or precipitation (white to blue).
Shifts in the seasons stand out: a heat wave or an early frost lines up vertically
across all rows. Grey cells are days without enough values, blank is before the archive
began and from today on; a day without a value is never drawn as 0. A click opens the
day in the entity. 29 February has a column of its own.

**Records** (warmest and coldest day, highest and lowest value, strongest gust,
wettest day) appear once the archive holds at least a year of daily values and apply
since the archive began. They sit at the top of the Long term tab in three coloured
groups (temperature, wind and rain, sun) with large key figures; each row links to the day, a streak to its first day,
and a streak that is still running ends "today". A single measurement error can set a record: **Open day**
jumps straight to the entity on that day, where faulty values can be marked; only after
they are deleted for good do the records exclude them.

### Heating tab

As soon as one or more energy counters of the heating are assigned under **Edit roles →
Heating energy** (heat pump, heating element, convectors, electric underfloor heating), the
**Heating** tab appears. The counters are added up to a total; counters in Wh or MWh are
converted to kWh.

The **scatter chart** shows every heating day as a point: daily mean outdoor temperature
against kWh, one colour per heating season. Each season gets a smoothed line that follows the
points, including the bend where consumption flattens out in frost; it covers only the days
below the **heating limit** (default 15 °C, shown as a vertical line). With too few days (for
example in early autumn) a straight line is drawn instead. Below the chart, a linear fit gives
the slope as "kWh per kelvin" per season; it applies from 0 °C to the heating limit. Room temperature (default 20 °C) and heating limit can be changed at the
top, as can the selection of counters, without reloading; the browser remembers the values.

**Heating curve.** With the optional role **Flow temperature** (the flow
temperature of the heating in °C, e.g. of the heat pump) assigned, a **Flow
temperature** chip appears above the scatter chart. It switches the chart to
the daily mean of the flow temperature against the outdoor temperature, one
colour per heating season, with the slope in “K/K” per season below. The
daily mean is diluted when the heating is off for part of the day or heats
water; the curve then gets flatter and noisier.

The **degree-day figure** (G20/15 to VDI 3807) counts, for each day, room temperature minus
daily mean, but only on days below the heating limit. **kWh per degree day** is the
weather-adjusted consumption: it lets you compare cold and mild winters, which the plain total
cannot. The table shows, per month and for the whole heating season (fixed 1 Oct to 30 Apr),
kWh per degree day for the last three seasons, with degree days and kWh in small type below,
plus the change against the previous season as a pill (green less, red more, neutral under
1.5 %). A "Same period" row (1 Oct–yesterday) compares the running season with the same
stretch of earlier seasons, so the start of a winter does not look like a slump. Only completed days with enough temperature values count.

With several counters, **Share per counter** shows stacked bars per month for a selectable
heating season, with each counter's share in percent.

**Heating and sun** (experimental, with brightness assigned): with "Colour points by
sunshine" the scatter plot gets a colour and shape per day class (sunny, changeable,
overcast). Three tiles compare kWh per degree day by class, a bar shows how the heating days
are split, and a chip states the result. A difference is only stated if it stands out from
chance (at least 8 days per class), otherwise it says "No clear difference"; classes with
fewer than 30 days carry a note. The result only holds for this house: the sensor measures at one point,
PV-controlled heating can reverse the effect, and thermal mass lets the previous day count.

## Entities and histories

**Entities** lists all known entities, searchable via the name or the entity
ID. Via **Columns ▾**, twelve additional columns can be shown/hidden (type,
first/last value, resolution, retention, unit, records, size, value filter,
gap/outlier threshold, Historic; the last one is off by default) — the selection applies globally to the whole add-on,
not just in the current browser. The **Filter ▾** menu offers its options as
chips, one row per group — **Type** (default/counter/switch/state),
**Category**, **Room** and **Unit** (one of the units actually occurring),
each group only while its column is shown:

- Several chips can be chosen: within a group they combine with OR, between
  groups with AND (the hint is behind the ⓘ in the menu header).
- The footer shows the number of matches while you choose; **Reset** in the
  header clears all filters.
- A selected unit is unselected by clicking it again.

A click on a row opens the **history view** of that one entity.

Every entity has three equal-ranking views, reachable via the tab row below
the name: **History** (the diagram), **Edit values** (see [Cleanup](#cleanup))
and **Configuration** (see [Configuring an
entity](#configuring-an-entity)). All three carry the same header — display
name, favorite star, below it entity ID, type and the way back to the list —
so that switching only exchanges the content below. The options menu of the
history view therefore contains only actions and presentation switches, no
navigation anymore.

### Deleting several entities

**Select** (to the right of “Favorites only”) shows a checkbox in front of every
row and a selection bar at the top; without this switch the list stays compact.
The selection is kept while you search, filter and page. The checkbox in the
table header only acts on the rows currently visible. **Show selection** lists
all marked entities, each can be taken out again with ×, and **Clear
selection** empties the selection. **End selection** hides the column and
discards the marks.

**Delete …** opens a dialog “Permanently delete N entities?”. It shows a single
list: entities that are still used in charts, tables, tiles or the energy
dashboard are at the top, highlighted in yellow, with the kind of use. This
does not prevent the deletion, it only makes visible beforehand what will
point to nothing afterwards. Below that the dialog offers to **create a backup
first**; the box is ticked if there is no backup yet or the latest one is
older than seven days. The backup covers the whole archive; you bring single
entities back from it with the restore wizard (see
[Backup / Restore](#backup--restore)). If the backup fails or you cancel,
nothing is deleted.

Deletion is final, there is no soft delete. Charts and tables that mention a
deleted entity remain and show **“Entity missing”** — as a badge in the chart
and table list, as a note above “Used in” and as a warning symbol on the tile
title. The references are deliberately not removed: if Home Assistant keeps
sending values, the integration recreates the entity. If you no longer need it,
take it out in the editor of the chart or table.

### Categories

Categories group entities by topic, for example heat pump, solar or weather.
They are independent of the favorite star: the star says "important", the
category says "belongs to". Each entity has at most one category; new entities
arrive without one.

They are created and ordered on the **Categories** tab next to "List" and
"Selection & history". When first opened it offers suggestions to take over
(Solar, Heat pump, Battery, EV, Weather, Consumers, Grid); deselect what does
not fit. Afterwards they are ordinary categories of your own. Each row can be
renamed, colored (the color comes from the chart palette) and deleted; deleting
releases the assigned entities, the entities themselves are untouched. The
**order** of the rows sets the sorting in the list: change it by dragging the
handle or with the arrows. At most 30 categories, names up to 40 characters and
each name only once; colors may repeat.

The list shows the **Category** column as soon as at least one category exists;
**Columns ▾** can hide it. Clicking the heading sorts by the order of the
categories (not alphabetically), entities without a category come last. You
assign in selection mode: mark entities, choose **Set category ▾** and click
the category (or "No category" to release). A single entity can be set in its
configuration, in the **Category** field.

The **Category** group appears in the **Filter ▾** menu: several categories
can be chosen at once, **No category** shows what still needs sorting. If you
hide the column, the filter is reset.

In the **selection assistant** the confirmation step has a **Set category**
field. It is preset to the category of the same name as the topic; if there is
none, it is offered as "new" and created when you apply (the step says so).
As long as you do not use categories yet, the field stays on "No category". The
category applies to the entities that newly join the selection now, even before
their first value arrives; those that already have a category keep it unless
you tick **Also re-sort entities that already have a category** (greyed out
while “No category” is chosen). Topic and category stay separate.

The **Selection & history** tab shows how each entity gets into the archive.
At the top the **Ways into the archive** (Zeitarchiv, Manual in HA, Pattern,
Label, Excluded …) appear as cards with their count; a click on a card
filters the table. Below sits the **history** as a collapsible strip with the
latest change; expanded it lists all changes, where possible with **Undo …**. The
**Selection assistant** starts from the button in the tab row. The search
filters while typing, and **Category: … ▾** filters by category (display only, as
in the list, including "None"); the category is also shown under the name of
each entity. The bar for changing several rows appears once rows are selected.

The **export** has the **Category** filter too, so that, for example, all heat
pump entities can be exported in one go with "Select all entities". Backups
include the assignment. The selective restore brings it back by the category's
name (a missing category is created): for an entity that no longer exists
locally together with it, for existing entities as its own field group
**Category** under "Settings".

### Period navigation

- Choose hour, day, week, month, year or decade as the base unit; forward/
  back arrows page by one unit each.
- **Clicking the already selected unit again jumps back to the current
  period** — "Day" to today, "Month" to the current month. The same gesture as
  in the energy dashboard. Outside the current period, the **Back to now**
  button next to the arrows takes you there too.
- **Current** ("up to today") shows the current, not yet completed period,
  e.g. "this week so far" — even before any data exists for the rest of the
  period, the axis extends to the full calendar boundary (e.g. to Sunday for
  "Week").
- **Rolling** (switch in the options menu) instead shows a fixed time window
  relative to now, e.g. "last 24 hours" or "last 30 days", independent of
  calendar boundaries. For "Month" this is exactly 30 days, not a calendar
  month — "one month before January 31" would be ambiguous.
- **Clicking the diagram:** Clicking a bar or the line opens that period one level
  finer: from the year the month, from the month or week the day, from the day the
  hour. "Rolling" is then off on the open page, the saved setting stays. On the
  phone, tapping selects the period and the link below opens it.

### Presentation

- **Chart type:** line or bar; for switch entities (`switch`,
  `binary_sensor` etc.) additionally a timeline that shows the ON intervals as
  continuous bars instead of individual points.
- Lines can be smoothed (options menu), which visually suppresses short-term
  noise without changing the underlying values.
- **Raw values** shows every single stored measurement in the period instead of
  aggregated points — useful for closer inspection of short periods, limited
  by the query limit for very long periods.
- For switches, **Display** (**Duration**, **Count**, **Both**) chooses what
  the bars or the line show — the time switched on, the number of switch-ons,
  or both (see [Display mode](#display-mode)). It starts with the display mode
  of the entity.
- The options menu shows only what actually has an effect for the current
  presentation: **Points** and **Raw values** belong to line charts, **Show
  values** to bars. When switching the chart type, the offered options change
  accordingly.
  - **Decimal places**, **Dynamic Y axis** and **Average line** are hidden for
    the chart types where they have no effect; for on/off entities there are
    no decimal places, since they show “On”/“Off” or durations.
  - With the legend set to “Off”, **Statistics in legend** and **Legend
    size** are hidden.
- **Dynamic Y axis** scales the axis to the actual range of values of the
  displayed period instead of starting at 0 — makes small fluctuations more
  visible, but can also exaggerate the visual size of changes. For bar charts
  the axis is unaffected and always starts at 0, because a bar would otherwise
  suggest a wrong order of magnitude.
- **Show values** displays the numeric values directly next to the data
  points. Bars with the value 0 have no number, the tooltip still shows
  the 0.
- **Average line** places a dashed horizontal line at the average of the
  displayed values across the chart, with the value next to it on the right.
  It is independent of the legend: the legend states the number, the line shows
  where it lies in the picture. Zoom does not change it — it belongs to the
  loaded period, not to the currently visible section.
- **Decimal places** overrides, for this view, the global display setting of
  the entity (Automatic or fixed 0–3).

### States

If an entity reports text instead of a number — such as a thermostat with
"Heating"/"Idle", a robot vacuum with "Charging"/"Cleaning" or a washing
machine's programme —, Zeitarchiv archives it as a **state**. For this the
entity has to be **selected individually** in the integration; text sensors
deliberately do not come along via a pattern such as `sensor.*` or a
selection by area, device or label (otherwise version numbers, device IDs and
the like would end up in the archive). The first value decides whether an
entity reports numbers or states; if it changes later, the deviating values
are discarded.

- The history view shows a **timeline** with one colour per state. If the
  entity drops out (`unavailable`/`unknown`), the section appears hatched in
  grey as "unavailable" instead of continuing the last state.
- The translation from Home Assistant is shown where one exists ("Heating"
  for `heat`); the raw value is in the tooltip.
- Below the timeline are the number of changes, the longest section and the
  unavailable time, followed by the legend with **duration and share** per
  state — as chips or as a table (Options → Legend style). Clicking a state
  hides it.
- The **change log** below lists the sections, newest first (Options →
  Change log). Hovering over a row frames the band in the timeline; clicking
  a band jumps to its row. When you zoom in, KPIs, legend and log only cover
  the section.
- Under **Edit values**, correcting means choosing one of the known states;
  adding and compacting are not available for states.
- At most 50 different states are accepted per entity, new ones beyond that
  are discarded — a safeguard against sensors with free text.

- **Display per period:** The history view offers **Timeline**, **Shares**
  (stacked bars per day, month or year, as a percentage of time), **Changes**
  (how often a state began), **Heatmap** and **Donut**. As long as you do not
  choose, it shows the timeline up to a week and the shares from a month on.
  Your choice is kept when you switch the period; only the heatmap exists from
  a month on and falls back to that default before. Clicking a bar jumps to the
  period below it. The choice is not saved, it applies only to the open page.
- **Heatmap:** A grid of weekday and hour. Each cell shows the share of time the
  entity spent in one state — the darker, the more often. Here the legend picks
  exactly one state instead of hiding states ("unavailable" cannot be picked).
  Without a choice it draws the state whose share varies most over the week,
  not the most frequent one. Pale cells rest on fewer than three observations.
- **Donut:** The shares of the chosen period (only of the zoomed section if you
  zoomed) as a ring, in every period. Hidden states are left out and the shares
  spread over the rest.
- **Marked values:** The **Marked values** option (options menu) draws the
  sections marked for deletion as bands with a warning edge behind the
  timeline, see [Seeing marked values](#seeing-marked-values). It does not
  exist for shares and changes. It is only available on the entity page, not in
  the chart editor or on tiles.

From the "Month" period on, the shares come from precomputed summaries; up to
a week they come from the stored changes.

The **timeline** can also be chosen over long periods. If the visible section
holds more periods than the chart is pixels wide, most would be narrower than a
pixel. It then draws a **column per pixel** instead of single bands, stacked by
the shares of the states; a state of 1 % or more stays visible. Over a column
the tooltip names the time span, the shares and the number of starts. Zooming in
makes the columns finer until the single periods show again; the note below the
chart says which applies. With very many changes the general limit for raw
values applies in year and decade. The server then precomputes the columns from
the hourly summaries: they are not finer than an hour, and zooming only makes
them wider.

#### States in charts and on dashboards

- **Chart editor:** State entities are added like other entities, but **only
  together with other state entities** in the same chart — not even with
  switches. If you add them next to number or switch entities, the states are
  removed again with a notice. The **chart type** then offers Timeline,
  Shares, Changes, Heatmap and Donut:
  - **Timeline:** one row per entity in a shared timeline. If a row has more
    periods than the chart is pixels wide, all rows draw a column per pixel
    with the shares of the states (see above); the tooltip then names the time
    span, the shares and the starts.
  - **Shares** and **Changes:** a separate chart per state entity.
  - **Heatmap:** a weekday-and-hour grid per state entity, from the "Month"
    period on. With several entities "Name · state" is shown above each grid and
    the colour scale is dropped. Clicking a state in the legend picks it for
    that entity; it is saved with the chart. In shorter periods the default
    applies, the choice is kept.
  - **Donut:** one donut per state entity with the shares of its states; the
    name is shown above only when there are several entities.
  - Without an explicit choice the same default as in the history view
    applies (timeline up to a week, shares from a month on).
  - The legend style (chips or table) can always be chosen; the table lists
    entity, state, duration, share and changes. The editor's **CSV export**
    contains the displayed state names.
- **Chart tiles** on the dashboard behave like the editor; there too, states
  drop out when mixed with other series. A timeline also condenses into columns
  on the tile when it has too many periods for its width. A heatmap tile shows the grid compactly
  and falls back to the default in periods shorter than a month.
- **Value tile of a state entity:** shows the current state with a colour
  swatch and "since …". A 1×1 tile adds the last 24 hours as a strip, from
  two columns on the shares of the last 7 days — optionally as a **donut**
  over the tile's period. KPIs (average, min/max …), sparkline, decimal places
  and the stale marker do not exist for states; a state that has not changed
  for days does not count as stale.
- **Tables** and comparison tables do not support states yet.

#### Notices for discarded values

If values are discarded because the type does not fit (number instead of text
or the other way round) or an entity reports more than 50 states, a message
appears in the **notice center** (bell in the header); it disappears seven
days after the last occurrence. With the matching integration it also appears
as a repair in Home Assistant.

### How averages are calculated

For measurements (temperature, power, humidity …), each value counts for as long
as it applied, not for how often it was reported. Home Assistant calculates the
same way.

**Example:** a heat pump reports 422 W at 15:00 and 0 W at 15:05. The hourly
average is about 35 W, because it only ran for five minutes. Counting reports
would give 211 W.

- **Silence:** if the sensor reports nothing, the last value still applies. So an
  hour without a report has a value too.
- **Outage:** time in which the entity is unavailable in Home Assistant does not
  count. For this, the integration has to report outages. Until it does, and for
  all values from before, a value applies for at most 12 hours, the value 0 for at
  most 24 hours.
- **Min and max** only come from values reported in the period. Yesterday
  evening's value is therefore not today's maximum. This also means that the
  average can occasionally be above the maximum. Only if nothing was reported in
  the whole period, the value that still applies is shown.

Counters, switches and states are not affected.

**After the update**, Zeitarchiv recalculates older months in the background, one
sensor every 30 seconds. Meanwhile "Recalculating averages" is shown in the
header, and older averages can change, above all for devices that switch on and
off often. The stored raw values stay unchanged. Months whose raw values no longer
exist keep their previous values. Values that were already condensed before the
update, by resolution or compaction, keep their average within the time window.

### Zooming into a section

When a period contains many measurements — raw values of a frequently
reporting sensor, for example — the points lie denser than the screen can keep
apart. Then a section can be magnified:

- **On a computer:** hold **Ctrl** and turn the mouse wheel. The wheel alone
  continues to scroll the page, so nothing happens by accident. Dragging with
  the Ctrl key held moves the section.
- **Dragging out a section directly:** hold **Shift** and drag the mouse across
  the desired period. On release, the diagram shows exactly that section.
- **With the buttons** in the toolbar: **+** halves the section, **−** doubles
  it, the third button shows everything again.
- **On the trackpad and on the phone:** pinch with two fingers apart or
  together. A swipe with one finger scrolls the page as everywhere else.

When a section is active, the **Section** button in the toolbar shows its time
span (e.g. "14:20 – 16:05"); a click on it shows the whole period again. The
section is deliberately transient: it is not saved, and changing the period or
changing something in the options menu restores the full view.

Below the diagram there is always a line that says where you stand: how many
data points are currently drawn and whether a section can be magnified from
them.

This is only offered where there is something to uncover — with few points
(such as twelve monthly bars in a year) the button stays gray. With the
**timeline**, on the other hand, it is always available: switching events of a
few minutes are narrower than a pixel in a month view and only become visible
when zooming in.

### Seeing marked values

If you "delete" values on the cleanup page, you only flag them at first —
they are gone only after the final cleanup under **Housekeeping → Storage →
Final cleanup**. Until then they disappear from the history but are still
there.

**Marked values** (options menu) shows where: the affected time segments are
highlighted in the diagram. Consecutive marks form a continuous field, widely
separated ones stay separate. This makes it possible to look once more before
the final deletion whether really only the intended spots were hit. The
setting applies per entity and is off by default.

If there are marks in the displayed period, a button with their count appears
in the toolbar. It leads, as you choose, to the cleanup page (where individual
marks can be taken back) or directly to the "Undo" preview, which shows what
the most recently marked deletion would restore.

Both are links, not actions — deliberately: the most recently marked deletion
can include far more values than the button shows (it counts only the period
currently displayed), and it can lie completely outside of it. The preview
shows the affected rows with count before anything happens.

In the table under **Housekeeping → Storage → Final cleanup**, each entity name
leads directly here, with the display already switched on.

### Comparison

Via the options menu, the current view can be overlaid with the previous
period or the previous year. The label adapts automatically to the selected
period (e.g. "Previous day" in the day view, "Same day last year" for the
year comparison of a day view) and appears directly in the button, so the
active comparison option remains recognizable without opening the menu.

For the periods **Year** and **Decade** there is only the previous period: for
"Year" it is the previous year, a second entry would be named the same there;
for "Decade", a previous-year comparison would shift the decade by only one
year and thus overlap almost completely with the one shown.

### Key figures and legend

Current/Min/Max/Ø/Σ (average/sum) of the displayed period can optionally be
shown directly — as compact chips or as a small table (adjustable via the
legend style). Both presentations are clickable to show or hide individual
series without leaving the period.

With many series in one chart, a **double-click** (or Ctrl/⌘-click) on a legend
entry shows only that series; on a phone, press and hold. Doing the same again
shows all of them. Series that are not listed in the legend ("In legend" off)
stay visible.

### Saving the view

**Save as chart** (options menu) stores the current view — including all
chosen options and any additionally added entities — as a standalone chart,
which afterwards can be edited like any other chart and pinned to a dashboard.
If the page currently shows a past period (for example the year 2025), the
chart shows that period too. The entity's own page still opens with the
current period.

### Saved options

All options in the options menu (Rolling, Raw values, Marked values, chart
type, Show points, Show values, Dynamic Y axis, Average line, legend
statistics and key figures, legend style) are saved **per entity**
permanently and applied again automatically on the next visit. The starting
values for newly opened entities can be changed under **Settings →
Appearance**; "Reset options to default" (in the entity's options menu) puts
only this one entity back to those starting values. The zoomed section is not
part of this: it describes no property of the entity but only the currently
viewed image section, and therefore applies only until the next change.

## Charts

The chart overview lists all saved charts as tiles with search, sorting and
favorites switch (see [Searching and sorting
overviews](#searching-and-sorting-overviews)). Each tile names the chart type,
the number of entities and the period. If a chart contains line and bar series
at the same time — a temperature next to a counter, say — both types are
named.

Own editor, reachable via **Charts** → new chart or editing an existing one
(tile menu ⋮).

### Entities and presentation

- Entities are added through the search field: the match list shows favorites
  first and can be narrowed with chips by **Type** and **Unit**. Once something
  is selected, matches with a fitting unit come first ("Fits an existing
  axis"). Under **Selected** the chosen entities can be renamed, reordered,
  hidden and removed with ✕. Clicking the color dot opens the color picker:
  “Auto” (palette by order), one of the eight palette colors, or a custom
  color. The color applies in the chart and its dashboard tiles; palette colors
  follow the theme, custom colors stay the same.
- A chart holds up to 50 entities. Large charts load in parts; if one fails,
  the rest stays and the missing series can be loaded again. With too many raw
  values only the densest series are left out. From nine series on, the tooltip
  shows only the panel under the pointer (a click on an empty spot lists all
  values), and lines whose colour repeats are dashed.
- Overlay entities; different units automatically get separate Y
  axes so that, e.g., temperature and humidity remain sensibly readable in one
  chart.
- Under **Selected**, the **Display** list per series chooses how an entity is
  drawn: **Auto** (the app decides by entity type — counters and switches as
  bars, everything else as a line; the current result is shown in brackets),
  **Bar**, **Line** or **Area** (a line with a stronger fill, even if the
  chart option “Area” is off). The choice exists for counters and measured values;
  switches stay bars (or the timeline, see below).
- Points on/off, raw values, dynamic Y axis, show values, average line,
  decimal places, legend statistics — the same options as in the history view
  of a single entity, but here configured per chart instead of per entity;
  decimal places applies uniformly to all entities of the chart.
- The editor menu shows only the options that do something for the chosen
  chart type:
  - Timeline: no **Points**, **Area** and **Line style**.
  - Donut of state entities: no **Aggregation**.
  - Bar charts: no **Dynamic Y axis**.
  - Durations: no **Decimal places**, since durations always show hours and
    minutes.
  - **Orientation** only with at least two entities (with one, “Horizontal”
    would be a single bar); in the horizontal view **Rolling** and **Dynamic
    Y axis** are hidden.
  - With the legend set to “Off”, **Statistics in legend** and **Legend
    size** are hidden.
- **Area** (only here, not in the history view of a single entity) subtly
  fills the area under line series — on by default, matching the previous
  appearance of the dashboard tile.
- **Average line: Flat/Moving** (only here; the history view has only the flat
  line) — nested directly under "Average line". "Flat" is the previous
  horizontal line at the overall average, "Moving" instead draws a trend curve
  over line series that smooths short-term noise (e.g. weather data over a
  year) — the raw curve remains visible, just more subtle. Only for line
  series; for bar series (counter/switch) the choice has no visible effect.
- **Stacked** (only here, from two bar series in the chart): shows bar series
  of the same unit stacked on top of each other instead of side by side —
  composition and total sum at a glance, such as the daily consumption of
  several consumers. Directly below it, you can additionally switch to
  **Shares (%)** instead of absolute values; the tooltip continues to show the
  original value in parentheses as well. With stacking active, comparison and
  average line are not available — a stacked series no longer starts at 0, and
  neither could then be drawn meaningfully.
- For switch entities, the **Display** list per series (**Duration**,
  **Count**, **Both**) chooses between the time switched on, the number of
  switch-ons and both (duration as bars, count as a line on a second axis).
  It starts with the display mode of the entity; see [Display
  mode](#display-mode).
- For switch entities only (`switch`, `binary_sensor` etc.), a **timeline** is
  available as in the history view — here as a multi-row presentation with one
  row per entity, so that the ON intervals of several switches can be compared
  directly one below the other.
- For **state entities** (text instead of a number) there are Timeline,
  Shares, Changes and Donut; they can only be combined with other state
  entities, see [States](#states).

### Donut instead of time series

Via **Display type**, a chart can be shown as a donut instead of a time series
— one share per entity instead of a time axis, for example to compare the
consumption share of several devices in a total. **Aggregation** determines
which value per entity forms the size of its share: Sum, Average or Last
value. The donut is only offered with at least two entities; a single value
would be a full ring without information. State entities still work with one,
and so does a single on/off entity, whose donut splits the period into “On”
and “Off” (also in tiles and the Lovelace card). The donut shows a value in
the middle: the total (for an on/off entity the on-time, for a state entity
the largest state), and the value of a slice while you hover over it; in
tiles and the Lovelace card only when there is room for it. In donut mode, resolution, raw values, timeline, points, area, stacked,
orientation, dynamic Y axis and average line drop out — all time-axis/bar
concepts without an equivalent once there is no time axis anymore. **Rolling**
remains available: it still determines which time window is queried at all, not
its granularity. Legend statistics, key figures and style as well as decimal
places continue to apply unchanged.

### Period and comparison

The same period bar as in the history view (hour to decade), with a
**Rolling** switch for a rolling instead of calendar window (e.g. "last 24
hours" instead of "today").

**Ranking comparison:** For day, week, month or year, a resolution is
additionally available that condenses the complete period into a single total
per entity — handy, for example, for directly comparing the daily/weekly/
monthly/annual consumption of several consumers. Each entity gets its own
category on the axis, with **Orientation** either vertical or horizontal
(horizontal reads better with many or long entity names, since the names then
appear spelled out instead of rotated/truncated). The orientation choice is
always available regardless of the selected resolution — **Horizontal**
switches by itself into this ranking comparison if needed (resolution
"Full"), **Vertical** back to "Automatic"; a manual detour via the resolution
is not necessary. **Compare**, **Rolling**, **Dynamic Y axis** and
**Stacked** are disabled or not selectable at this resolution, since they
would add no meaningful statement for a ranking comparison of individual totals
or would contradict it (Stacked wants to merge all entities into ONE category,
the ranking comparison gives each its own).

**Compare** sets the previous period or the same period of the previous year
against the current one — as in the history view of a single entity. Not
available with active raw values, with the ranking comparison or with active
stacking (see above). Conversely the same applies: raw values, timeline,
donut, stacked, orientation and resolution "Full" are disabled as long as
Compare is active — Compare takes precedence instead of being silently
switched off in the background when toggling.

**Long-term:** With the period **Year** and exactly one entity, Compare also
offers **Long-term**. Every year is then drawn as its own line from January
to December: the current year bold, older years paler, plus the average of the
previous years as a dashed line (**Ø line**, can be switched off). The
**Years** field (2, 5, 10 or All) sets how many previous years are shown in
addition to the current year; years without data are left out. Below the
chart, a year × month table shows each year's value and its deviation from the
average, either as values or as deviation per month. The current year is
compared with the average up to the same day. Long-term is not available with
"Rolling".

**Clicking opens the period:** Clicking a bar opens the entity in exactly that
period, so from a month chart the day. With a line, it opens the period one level
finer than the one shown; a value of the previous period or previous year opens its
own.

- With Ctrl or ⌘, the click opens a new tab.
- **On the phone**, tapping selects the period. Below it there is one row per
  entity with its value; the row is the link.
- Bars without a matching period (such as 15 minutes) open the next larger one.
- Donut, timeline, heatmap and diagrams with states have no such click, nor does
  the moving average. While you **Customize**, it is off.

**Comparison on the dashboard:** A chart's tile shows the comparison saved
with it, like the chart page, without a setting of its own. For long-term, the
year × month table is left out, and the legend names only the current year and
the average, the other years as "+N years". A 1×1 tile draws only the current
year and the average.

### Differences from the history view of a single entity

When viewing, a chart always shows the **current period**. When
**customizing**, ‹ and › next to the period label page back to past periods,
as on the page of a single entity; clicking the label opens a calendar for a
direct jump. **Back to now** or clicking the selected period again returns to
the current period. The period shown is saved: a chart saved at 2025 still
shows 2025 later, when viewing and on the dashboard. A chart saved in the
current period always shows whatever is current. Choosing a comparison (such
as "Previous year" or "Long-term") returns to the current period. Comparisons refer to the period shown.
[Zooming into a section](#zooming-into-a-section) works while **customizing**
and in the popup of a dashboard tile.

### Several panels

A chart can be split into up to eight **panels**: separate plots below each
other with one time axis and one zoom, for example temperature above and
consumption below.

- **Create:** while customizing, under **Selected** with **+ Panel**. Each
  panel has a title, a height and its own Y axes.
- **Assign:** drag the handle of a row onto a panel or use the field **Panel in
  the chart**. Empty panels are removed when saving; removing a panel moves its
  series into the neighboring one.
- **Legend:** one header per panel, which can be collapsed.
- **Zoom:** with the mouse, a section can be moved here without Ctrl.
- **Comparing:** the earlier period appears as pale bars next to the current
  ones, for lines as a dashed line. The grouping is then "Automatic".
- **Shares (%):** each panel with stacked bars adds up to 100 % on its own.
  Series hidden in the legend do not count.
- **Show values:** bars carry numbers if all of them fit in a panel, otherwise
  none do. Zooming in makes room; bars do not become finer then.
- **Thresholds:** "Color the curve" colors the whole bar by its value; stacked
  bars keep their color.
- **Not together with panels:** long-term comparison, previous year with running
  total or target, horizontal, resolution "Full", donut, timeline and state views.
- Dashboard tiles and the Lovelace card show all panels, but without zoom.
  On a tile, a click opens the history with zoom. If the tile is too low,
  panels are dropped from the bottom and "+N panels" says so.

### Order, names and visibility

Several entities can be rearranged by dragging or via arrow buttons — this
determines the order in legend, statistics display and color assignment. There
you can also assign, per entity, a deviating display name for this chart only
(effective in legend, statistics and tooltip) and permanently hide the series
via the eye icon — unlike showing/hiding by clicking the legend (see [Key
figures and legend](#key-figures-and-legend)), this is saved with the chart,
not just remembered for the current view.

### CSV and image export

**CSV** (next to "Customize") downloads the currently displayed chart data —
for the time series a timestamp grid with one column per entity, for the donut
one row per entity with the value actually shown. The small icon at the top
right of the chart itself instead saves a PNG snapshot of the current view.
Both files carry the same name made from chart title and period, e.g.
"Household_appliances_September_2026_to_10.09.2026" — a running period
("today"/"up to today") is resolved to the actual date. Available only here,
not on the dashboard tile or in the history view of a single entity.

### What is saved — and what is not

Entities including names/order/visibility, display type (including aggregation
for donut), period including the Rolling switch, resolution (including
orientation for the ranking comparison), dynamic Y axis, show values, average
line (including flat/moving), decimal places, legend statistics, area,
stacked/shares (%) and timeline are all saved with the chart and then also
apply to its preview on dashboards. A past period shown and **Compare**
(including running total and target entity, or years and Ø line for
long-term) are saved too; the dashboard tile shows the comparison as well
(see below). **Points on/off and raw values, on the other
hand, are not** — both are pure view settings for the current visit and are
back to their initial value on the next opening.

A saved chart always shows the currently available data when viewed, not a
frozen snapshot from the time of saving. The opened view shows under **Used
in** the dashboards on which the saved chart lies as a tile and links directly
there. Charts that are pinned nowhere anymore are listed under [Housekeeping →
Unused items](#housekeeping).

## Tables

The table overview lists all saved tables as tiles with search, sorting and
favorites switch (see [Searching and sorting
overviews](#searching-and-sorting-overviews)); each tile names the number of
its rows and columns.

Own editor, reachable via **Tables** → new table or editing an existing one
(tile menu ⋮).

### Rows

A row is a quantity: a single entity, a group of several entities (condensed
into a sum value), a formula (see [Formulas](#formulas)), or a purely visual
divider line without data of its own. A divider line can optionally show a
section name as its own heading — adjustable independently per divider line,
not globally for all. **+ Blank row** adds an empty row instead of the line; the
editor calls it "Blank row". In a swapped table (swap axes) it becomes an empty
column.

Each row can be **hidden** via its menu: it disappears from preview and tile
but is still included in calculations — handy for a helper row that only a
formula should access without appearing in the table itself. Also in the row
menu: **Bold** highlights individual rows, independent of the global "Bold
label" setting under [Presentation](#presentation-1) (which affects the entire
label column). Row labels are limited to 30 characters.

Rows can be rearranged by dragging or via arrow buttons and duplicated via
their card (⧉), including all options; formula rows with automatically
corrected letter references.

### Columns

A column is a period: freely named (e.g. "Today", "Aug last year", "2026"),
with a period type (hour, day, week, month, year or decade) and an offset
relative to today (0 = current, −1 = previous, etc.). This makes it possible,
for example, to place the same month over twelve consecutive years side by
side in twelve columns. The label can contain placeholders such as `{jahr}`,
`{monat}`, `{quartal}` or `{woche}` (also English: `{year}`, `{month}`,
`{quarter}`, `{week}` — both spellings work in every language, the insert
helper uses the one of the interface). `{wochentag}` (Monday) and
`{wochentag_kurz}` (Mon), in English `{weekday}` and `{weekday_short}`, name
the weekday of the start of the column — e.g. `{wochentag_kurz} {tag}.{monat_nr}.`
for “Mon 12.10.”. All placeholders resolve automatically to the
respective period of the column (insert helper directly in the label field,
with live preview of the resolved value). The time zone of the app (option
`timezone`) is decisive, not that of the browser — so even while traveling,
`{jahr}` shows the year of the period the table actually queries.

**Year-over-year comparison** automatically sets the offset of a column to the
same period one year earlier (leap-year safe) — it always shifts exactly one
year, so it is not sensibly usable with period type "Decade". If next to a past
column (previous day, previous month, previous year …) there is a column with
offset 0 of the same period type, the past column automatically compares only
the part of its period elapsed so far ("same point in time" comparison) — a
day still in progress is thus compared fairly against "previous day up to the
current time" instead of against the complete previous day.

Like rows, columns carry a short label for unambiguous reference when talking
about the table ("column 3") — for rows a letter (also the formula reference,
see [Formulas](#formulas)), for columns a number (purely for display, without
function in formulas).

Like rows, a column can also be **hidden** via its menu — it is still
calculated, for example so that a hidden previous-year column can still show
its percentage deviation on a visible column (see "Comparison" under
[Presentation](#presentation-1)). **Multi-level header:** Columns with the
same, non-empty group label (e.g. "2025" above several month columns)
automatically get a common, spanning header row above them. Columns can be
duplicated like rows (⧉).

### Time reference

Above the columns, **Time reference** sets what the table counts from:

- **Relative to today** (default): offsets count back from today.
- **Calendar year:** the table belongs to a year. The default is the current
  year, which moves on with 1 January; ‹ › pins a specific year.
  - Month columns with offset −11 … 0 are January to December (offset 0 =
    December); quarters −3 … 0 are Q1 to Q4. Anything that has not started yet
    stays empty.
  - These columns are not treated as comparison columns. A previous-year
    comparison belongs to the column with the same offset (March to March of the
    year before).
  - Hour, day and week columns count from today in the current year, and from 31
    December in a past year.

**Add 12 month columns** adds January to December in one step and switches a
relative table to the current year. The top left corner names the year shown.
When viewing, ‹ › pages through the years; this is not saved.

On a dashboard and in the Lovelace card, the current year follows a date
selection in an earlier year, a pinned year stays.

### Aggregation and formatting

- **Aggregation per row:** Automatic (sum for counters, otherwise the average),
  Ø average, Min, Max or Σ sum. Min/Max use the true extreme values of the
  underlying raw data, not the average of the smallest available time slice.
  For measurements (`state_class: measurement`), “Σ Sum” in week and month
  columns adds up the hourly values, not the daily values; a value stored as
  24 hourly values per day then counts 24 times. For daily values, store only
  one point per day or use “Current value”.
  - For switches the list also offers **Σ Switch-ons**: how often the switch
    was switched on in the period. For a period whose count is not recorded
    yet there is no value (see [Display mode](#display-mode)).
- **Duration format per row:** for rows with the unit h (entity, group and
  formula rows), **Display** in the row menu can be set to “Automatic” or
  “Duration (DD hh:mm)”: hours then appear as days, hours and minutes. This is
  display only — values and totals stay in hours.
- **Decimal places per column:** Automatic or fixed 0–3.
- **% share** (row menu "Options"): shows instead of the absolute value the
  percentage share of the sum of all entity/group rows of the same column since
  the last divider line.
- **Hide at 0** (row menu "Options"): automatically hides an entity/group row
  as soon as it has either no value or 0 in all visible columns — a
  decommissioned device, for example, without having to hide and show it
  manually.
- **Sum row** (its own row type): sum or average of all entity/group rows since
  the last divider line, updates automatically when rows are added or removed
  above it.
- **Color scale** (column option): colors the cells of a column by their value
  relative to the other entity/group rows in the same section of the same
  column — lighter for low, stronger for high values. Formula, sum and divider
  rows are neither colored nor taken into account for the scale.

### Formulas

Formula rows reference other rows via their letter label (A, B, C …), e.g.
`A / B * 100`. Only rows *above* the formula row can be referenced. When
rearranging rows (dragging or arrow buttons), the letter references in
existing formulas are corrected automatically, so that a formula continues to
reference the same logical row as before the move — not simply the same
position.

Supported are `+ − * /`, parentheses, row letters and number literals (comma
or period as decimal separator, e.g. `A * 3,5`) — no functions such as
rounding or absolute values. A formula row automatically adopts the unit of
the first referenced row unless specified separately in the field provided
for that. Via its row menu, a formula row can additionally be visually
**highlighted** — independent of the general "Bold" (see [Rows](#rows)).

### Presentation

Purely visual settings, they never affect the calculated values:

- **Highlighting:** zebra stripes, highlight first column, highlight header,
  bold label.
- **Comparison:** set comparison columns (previous day, previous month,
  previous year …) apart visually, show percentage deviation from the
  associated comparison column.
- **Sum column:** An extra column (left or right of the periods, label of
  your choice) shows the sum over the periods for each row. Each column
  card has “Include in sum”, so with 8 days you can leave out the oldest.
  Hidden columns never count. Counters and switches are summed, as are rows
  with the aggregation “Σ Sum”; average, minimum, maximum and states show
  “–”. Formula rows evaluate their formula again on the sums, so a quotient
  like “A / B” gives ΣA ÷ ΣB. If included columns overlap in time (e.g. week
  and day), the header cell warns because values are counted twice. The column
  also appears in dashboard tiles and the CSV export.
- **Numbers / units:** show/hide units, align them in a fixed column or show
  them smaller, align the decimal separator column-wise, spell out missing
  values as "No data" instead of as a dash.
- **Layout:** borders (horizontal/grid/none), density (comfortable/compact),
  header/value alignment (left/center/right, default right-aligned in each
  case), all value columns equal width ("Even columns", the label column is
  unaffected). **Freeze first column** and **Freeze header** keep the label
  column or header row visible while scrolling — Freeze header limits the
  preview/tile to a fixed height with its own scroll bar for that. Column
  widths can be adjusted via a drag handle on the right edge of each header
  cell (double-click resets a column to automatic width); without a manual
  width, each column adapts to its content.

The **CSV** button exports the currently visible rows/columns (including
% share/unit settings) as a semicolon-separated file.

**Clicking a value** opens the entity in the period of the column, also in a
table with swapped axes. A quarter column opens the year. Groups, shares (%),
formulas and totals have no link, and while you **Customize** it is off. On
dashboard tiles and in the Lovelace card the values are not links either; in the
popup of a table tile they are.

Saved tables always show current values when viewed — like charts, not a
frozen snapshot from the time of saving. Under **Used in**, the dashboards on
which the table lies as a tile are directly reachable. Tables that are pinned
nowhere anymore are listed under [Housekeeping → Unused
items](#housekeeping).

## Statistics

Shows entity count, records, storage requirements and growth over time, as
well as breakdowns by type, resolution and retention. An internal scheduler,
independently of page views, records a real inventory snapshot at most hourly,
so that the growth view remains meaningful even without regular visits to the
page.

The row of tiles at the top names, besides the inventory, also the **growth**:
"New records" counts the last 24 hours, "Ø/hour" and "Ø/day" give the same
measurement as an average over 24 hours and seven days respectively. "New
records" and "Ø/day" carry the same unit — if one is clearly below the other,
the last day was quieter than the week before (or vice versa). All three come
from the same inventory snapshots, so there is no separate event log for it;
as long as less than 24 hours of history exist, a dash is shown there.

All tables can be sorted by clicking their column headings, like the entity
list. The growth diagram adapts its two Y axes dynamically to the respectively
visible range of values.

In the storage usage, **Index** leads to a detail page. It breaks down which
SQLite tables contain entity metadata, write safety and cleanup,
charts/tables/dashboards, statistics histories, and settings and maintenance
histories. For each table and area, the number of entries, occupied data
pages, associated SQLite indexes and their total size are shown. Internal
structures and free SQLite pages are reported separately. The actual
measurement series remain in the hot buffer (current month, uncompressed),
archive and rollups, not in the index.

The index detail page also shows the completely free storage that can be
reclaimed by compaction. SQLite reuses these pages automatically during
operation. A manual **Optimize index** action rewrites the database file
compactly; during this, write access pauses briefly. A recommendation appears
only at an index size of 50 MB or more, at least 10 MB of reclaimable storage
and at least 25 % free pages. In this case, the index in the storage usage is
also marked **Optimization recommended**. Before execution, Zeitarchiv checks
the free disk space and afterwards the SQLite integrity; no automatic
optimization takes place.

During optimization, Zeitarchiv first waits until write operations already in
progress have completed. New transmissions from the Home Assistant
integration pause at the maintenance lock. If the optimization takes longer
than the HTTP timeout, the integration keeps the affected batch and retries it
without a fixed retry limit. Stable event IDs ensure that a batch sent again
or already partially processed does not create duplicate measurements. In
normal operation, therefore, no values are lost due to the optimization.

The integration queue, however, exists only in memory and is limited to 5,000
new events. If it fills up during an exceptionally long backlog, further new
events are dropped; a restart of Home Assistant or the integration likewise
discards values not yet transmitted. Queue size and dropped events are visible
on the integration's device page under **Diagnostic**.

The storage breakdown links directly to import reports and backups, since
these also occupy storage but are not included in the pure entity statistics.

## Configuring an entity

Via the gear icon in the entity list or via the **Configuration** tab of an
opened entity. Every setting applies **only to this one entity** and
overrides the global default from **Settings → Archiving**. New global
defaults never apply retroactively to entities that already exist.

The page is divided into six sections: **General**, **Recording**,
**Retention**, **Display**, **Checks** and **Custom link**, with a jump line at the
top. Each
field is one row with a short line; the detailed text is behind the info button
(i). The **customised** badge shows that a value differs from the current
global default (the default is in the tooltip), a click on it resets the field to the
default after a confirmation, and the jump line and section
heading count such fields. Fields that cannot be set for the entity's type
show their fixed value with the **fixed** badge; the reason is behind the info
button.

### Where do I start?

The fields act at very different points. This classification matters
more when configuring than the order in the form:

| Acts on … | Fields | Reversible? |
| --- | --- | --- |
| **What is stored at all** | Resolution, value change filter | No — what was not stored is gone |
| **How long it stays** | Retention | Yes, until the next deletion |
| **What is shown** | Display name, decimal places, display mode, custom link | At any time |
| **What cleanup marks** | Gap detection, outlier detection, historic | At any time |

The first two fields discard measurements on arrival. Everything below can be
changed as often as you like without losing anything.

One exception to this clean separation: **decimal places** is not purely
visual — the value change filter uses the same rounding to decide whether two
values are "equal" (see below).

### App display name

Optional, up to 40 characters. Overrides the presentation **only in
Zeitarchiv** (lists, selection fields, diagrams, tables) — Home Assistant's own
`friendly_name` and the entity ID remain untouched. A tag icon marks
everywhere where a custom name is active. Leaving it empty restores the HA
name.

### Category

Assigns the entity to a topic, for example heat pump or solar (see
[Categories](#categories)). The choice applies immediately. Without any
categories the field links to the management page.

### Historic

For entities that intentionally receive no new values, such as archived meters.
With **Mark as historic** the entity no longer counts as inactive: it is missing
from the "Inactive entities" list, from the number on the status tile and from
the notice about them. Data, charts and rotation stay unchanged, and the mark
can be removed at any time. All marked entities are listed in Housekeeping under
"Historic entities", where the mark can also be removed. If values still arrive after marking, the
list shows "still delivers values" with the number of new values; the mark stays
in place anyway, so a running sensor marked by mistake gets noticed.

### Recording type

Counters only. **Recorded continuously** (the default) is meant for counters that
Home Assistant reads itself. **Read manually** is for counters whose reading you
enter by hand, for example water, electricity or the wallbox once a month.

The reading on 1 December means the consumption in November. As a normal value it
would appear in December. With "Read manually", Zeitarchiv therefore stores the
reading with the time **23:59 on the last day of the previous month**; tables,
charts and the energy dashboard then show the consumption in the right month.

- **Unchanged readings** are not stored, and there is no sign of life. A month
  without any consumption therefore shows "–" instead of 0.
- **Resolution and value change filter** are fixed for as long. Your settings apply
  again as soon as you switch back to "Recorded continuously".
- **Mistyped?** Enter the correct reading again right away; it also counts for the
  previous month. If the wrong reading was too high, delete it afterwards under
  **Edit values**.
- **Inactive:** the counter only counts as inactive after 40 days without a new
  reading. A forgotten reading is noticed without a notice every month.
- **Day view:** The whole monthly consumption appears on the last day of the month.
- **When switching:** It applies to new values only. If the current month already
  has a value, the next reading in that month keeps its time.

**You enter the reading in Home Assistant**, and Zeitarchiv takes it from there. You
need two things once:

1. A helper of type "Number" for the reading (Settings → Devices & services →
   Helpers), here `input_number.kaltwasser`.
2. A template sensor that turns it into a counter. The helper alone is not enough,
   it has no state class:

```yaml
template:
  - sensor:
      - name: "Cold water reading"
        unique_id: kaltwasser_abgelesen
        state: "{{ states('input_number.kaltwasser') }}"
        availability: "{{ has_value('input_number.kaltwasser') }}"
        unit_of_measurement: "m³"
        device_class: water
        state_class: total_increasing
```

Then archive the sensor in Zeitarchiv and set it to "Read manually". Every month you
only enter the new reading in the helper.

### Reading for the previous month

Only with "Read manually": up to which day a reading counts for the previous month
(1, 3, 5, 7, 10 or 15, default 5). Later readings keep their time and count for the
current month. Below it you see by when the next reading has to be entered and with
which time it is stored.

### Resolution

**Minimum interval between two stored values.** Selectable: raw data, 30
seconds, 1, 5, 15 minutes, 1 hour. "Raw data" stores every incoming state
change and is the default for newly detected entities. The setting applies only
to newly arriving values; already archived ones remain unchanged.

What becomes of values arriving too densely depends on the entity type:

- **Counters** (consumption, generation, anything with a steadily rising
  reading): the last value per time window is kept, the rest discarded —
  counter readings can still be carried on exactly from it. The time window
  lies on a fixed clock grid (with "5 min." always at the full five-minute
  mark), not relative to the last stored value — so after a pause (restart,
  connection dropout) the grid does not shift.
- **Standard entities** (temperature, humidity, power …): all raw values of a
  time window are condensed into one row — average (by duration, see [How
  averages are calculated](#how-averages-are-calculated)) plus min/max, so that a
  short outlier (e.g. a temperature spike) is not lost without replacement. The
  row's timestamp is the end of the time window. If a value other than the average
  applies afterwards, such as 0 W after switching off, it is stored as a row of its
  own right behind it.
- **Switch entities**: resolution is locked to "Raw data" so that a real state
  change can never be discarded by a time window. Duplicates (unchanged state)
  are still caught by the independent [value change
  filter](#value-change-filter) instead.

If you want to see condensed values over a longer, freely selectable period,
use the aggregation in charts and tables — or, for already archived months,
the [compaction target](#compaction-target) below.

### Compaction target

**Target time grid for retroactive compaction of already archived months** —
independent of the resolution above, which applies only to newly arriving
values. Selectable: Off, 30 seconds, 1, 5, 15 minutes, 1 hour.

Two ways in which a month is actually compacted:

- **Manually** in the entity's editing area, **Compact** tab — choose period
  and target resolution, view the preview, confirm. Not reversible.
- **Automatically**, if enabled under **Housekeeping → Compact**: runs in the
  background as soon as an archived month has reached the minimum age set
  there. **Off** by default.

For counters, the last value per bucket is kept (counter readings can thus be
carried on exactly), for standard entities average as well as min/max per
bucket. An already compacted month is never compacted again for standard
entities; for counters only to a still coarser target. The default for new
entities is the global default under **Settings → Archiving**.

**Not available for switch entities** — a retroactive compaction could
compress away a real state change (ON/OFF).

### Retention

How long values are kept: Unlimited, 30 days, 90 days, 365 days, 2 years, 5
years. The default for new entities is **Unlimited**.

**The field alone deletes nothing.** It only defines what counts as "too old".
Whether and when deletion actually happens is controlled by **Settings →
Retention**: if automatic enforcement is off there, the data keeps
accumulating no matter what is set here. A look at **Housekeeping → Retention**
shows how much would be removed at the next enforcement.

### Decimal places

"Automatic" shows up to three places and omits trailing zeros (4 instead of
4.000). A fixed selection (0–3) rounds to exactly that many places and pads
(4.00 with two places).

**The setting acts beyond the display:** the value change filter decides, using
the same rounding, whether a new value equals the previous one. If you set the
decimal places from 3 to 1 and have the filter active, you thereby also discard
more values — 21.04 °C and 21.03 °C both become 21.0 °C, i.e. one filtered
value. "Automatic" behaves like 3 here.

### Value change filter

Skips values that, according to the decimal places rule, equal the last stored
one — saves considerable space with sluggish sensors.

With decimal places set to "Automatic" the filter compares three places. For
energy counters (type counter in Wh, kWh or MWh) the rounding is never coarser
than 1 Wh: a counter in MWh is compared to six places, otherwise every change
below 1 kWh would be lost and hourly values would be useless. A number of
decimal places you chose yourself applies unchanged. This affects future values;
values already stored stay as they are.

**At the latest after the configured sign of life a value is stored anyway**
(1, 3, 6, 12 or 24 hours, default 6 hours), even if nothing has changed. This sign of life is the difference between "the sensor reports an
unchanged 21.0 °C" and "the sensor reports nothing at all anymore" — without
it, the two could not be distinguished in the data. Detection of inactive
entities does not depend on it: it counts every received value, including one
the filter discarded.

Active by default for newly detected entities.

### Sign of life

The longest interval the [value change filter](#value-change-filter) allows
between two stored values: 1, 3, 6, 12 or 24 hours, default 6 hours. The field
only appears while the filter is active; the default for new entities is under
Settings → Archiving.

A shorter sign of life stores a value more often for quiet sensors, a longer
one saves space. It has no influence on [gap detection](#gap-detection): that
counts pauses between **received** values, not between stored ones.

### Ignore values

Discards measurements that **exactly** match one of the entered values as soon
as they arrive — they never reach the archive. Meant for sensors that briefly
report **0** when Home Assistant starts, until the integration has the first
real value from the hardware.

The switch is **Off** by default; the previous behavior applies. With **On** a
text field appears: separate several values with a **semicolon** (`0; -1`), a
decimal comma is allowed, at most ten values. It starts out with `0`. Turning
it off keeps the list; it just no longer applies.

- **Genuine values are lost too.** If the entity legitimately reports 0 during
  normal operation (PV power at night, an empty battery), those values are
  missing from the archive. Only enter values that never occur for real.
- **New values only.** Stored values stay; imports (CSV, Home Assistant,
  Symcon, VictoriaMetrics) ignore the list.
- **Not for switches.** 0 is a real state there ("off"); the field is locked.
- For counters, the *Mark bad values automatically* rule (see *Counter
  decreases*) already catches zeros at startup after the fact. *Ignore values*
  prevents them in the first place.

### Gap detection

From which pause the cleanup page marks a **gap**: 1, 5, 15, 30 minutes, 1, 3,
6, 12, 24 hours — or Off. The marking is pure analysis; it changes nothing in
the data.

**How it is counted depends on the entity.**
- **Without value change filter and with raw data**, stored equals received.
  The intervals between stored values are counted, as it has always been.
  Imported values (CSV, Home Assistant, Symcon) count only for such entities:
  for entities with filter or resolution (the default for new entities) there is
  no assessment for the period before recording, not even for imported values.
- **With value change filter or resolution**, Zeitarchiv deliberately does not
  store every value. There, storage would show long quiet stretches as gaps
  although the sensor is sending, and the sign of life would influence the
  result. So Zeitarchiv records, as each value arrives, how long the pause
  before it was, even if the value is not stored. These **pauses between
  received values** are counted. Filter, resolution and sign of life do not
  change that. The entity's configuration page says from when this applies.

**Limits**
- Pauses under 5 minutes are not recorded; “1 minute” counts like “5 minutes”
  with this method.
- Recording starts with the first value after the upgrade. Before that,
  entities with filter or resolution have no assessment; the cleanup page says
  from when it counts, and data quality and housekeeping show “–” instead of a
  zero until then.
- If a sensor only sends on change (Home Assistant does not report unchanged
  states), a long pause is normal. Choose “Off” or a large threshold there.
- The pauses are deleted after the entity's retention, after two years at the
  latest; at most 50,000 per entity. With unlimited retention the number under
  “Total” therefore decreases over time without any data changing.
- Whether an entity has failed is shown by **Inactive entities**, which uses the
  last received value.

**Recommendation for the threshold.** Zeitarchiv suggests a threshold per entity:
the smallest step at which it would have fired at most about once a week (4
notices per 30 days) over the last 60 days. A notice should be something rare,
otherwise it is ignored; the entity itself provides the yardstick. The
recommendation is available after at least 14 days of observation (for stored
values also after 30 intervals); an entity that has been silent for more than
seven days gets none, because without a value there is no pause.
- **Too sensitive:** the current threshold fires more than three times as often
  as the target.
- **Not suitable:** even 24 hours fires too often, typical for sensors that only
  send on change. “Off” is recommended.
- **Could be finer:** the current threshold is at least two steps above the
  recommended one; shorter failures would go unnoticed. Only a hint.
- **Fits**, **Switched off** and **No recommendation yet** (with the reason in
  the tooltip) complete the assessment.

If the entity is used in the **energy dashboard** and the recommendation is “Off”, it is not covered by “Apply recommendations” (all) but only when you select it yourself, then with a note in the confirmation: there, “Off” carries the last value forward without limit and does not report a stale series. For a tariff helper that only sends on change that is right, for a price sensor that otherwise reports regularly it is not.

The recommendation never changes anything by itself. It appears in
**Housekeeping → Gap detection** and on the entity's configuration page and is
applied with one click. If you set an **Own threshold** there for several
entities and it is finer than recommended, the pop-up says for how many that is
the case and offers **Apply recommendation** for the same selection. Your own
threshold can still be set.

### Outlier detection

Marks **implausible single values** on the cleanup page: shifted digits,
transmission errors, sensor dropouts. High values are not what is meant — a
hot day or a washing machine that is currently running are not outliers. Like
gap detection, pure analysis, with no intervention in the data.

A **multiple** can be set: 10, 20, 50, 100 — or Off. The default is 50×. A
smaller number means more sensitive.

**Multiple of what? Of what is usual for this entity.** That is the core of the
matter, and it depends on the type:
**Counters** (consumption, generation, anything with a steadily rising
reading) — the reference is the **usual increase**: the median of the last 50
increases. An increase that is a multiple of that is marked. The counter
reading itself plays no role.

> An electricity meter usually grows by 0.0016 kWh per measurement. The
> largest *real* increase over a month was 10 times that. If, on the other
> hand, a digit slips — 10,123 becomes 101,230 —, this one increase is 56,941,875
> times that. Between normal operation and a real error lie six orders of
> magnitude; any threshold in between only hits the error.

A steadily running counter never triggers. Decreases are **not** marked here —
there is a separate mark for that, **Counter decrease**.

**All other sensors** (temperature, power, humidity …) — the reference is the
**usual fluctuation of the last fifteen values**: how far a value typically
lies from the middle of this window. A value that lies a multiple farther away
than that is marked.

> A room temperature oscillates around 21 °C, usually ±0.3 °C. At 20×, what is
> more than 6 °C off gets marked — a single measurement of 60 °C, that is, not
> the normal ups and downs.

Fifteen values as the window means: a slowly drifting signal does **not**
stand out, because the reference moves along. Only what breaks out of its
immediate neighborhood stands out.

If a sensor reports the same bad value up to seven times in a row (−127 °C, for
example) and then a usual value again, each of them is marked. If the sensor
stays at the new level, only the jump is marked.

A **lasting level change** (a cloud over the system, an appliance switching on)
counts as **one** jump: the first value is marked, the following ones on the new
level are not, as long as they stay close to it. Only a value in the usual range
ends the jump.

**Why a multiple and not a percentage?** Because a percentage means different
things on two sensors of the same kind. 5 % is a full 0.6 on a freshly
connected counter (reading 12) and a full 60,000 on an old one (reading
1,200,000) — the same setting would be strict on one and ineffective on the
other, although both measure the same consumption. The same holds for the
scale: a jump from 20 to 60 is 200 % in degrees Celsius, but in Kelvin (293 to
333) only 13.6 %. A multiple of the usual knows no such dependency: the same
setting means the same on every sensor.

**Two limits worth knowing:**

- **The first values of a period are not checked.** Only when enough history
  exists (five values or five increases) is there a reference.
- **A completely constant signal is skipped.** If all values in the window are
  equal, there is no "usual fluctuation" against which a multiple could be
  measured — then nothing is marked rather than guessing. Rare in practice,
  because the value change filter thins out constant series anyway.

**For switches the setting is not available.** For values that can only be 0 or
1, the usual fluctuation is mathematically always zero — the detection would
never mark anything. A control that demonstrably does nothing would be false
information; the field is therefore grayed out and states the reason.

**What the threshold actually does is shown below the field:** the share of
values it marks across the complete history, with bar and absolute number. If
the rate has not been calculated yet or belongs to a different threshold,
**Check now** appears instead; if it is already there, it can be refreshed
with **Recalculate**. The calculation reads the entire inventory of the entity
and therefore runs only on click.

**Recommendation for the threshold.** Below the field there is an assessment. It
does not count how much is marked, because real errors (a shifted digit is
10,000 to 10,000,000 times the usual) are found at **every** level and say
nothing about the threshold. What is counted are **borderline cases**: flags
that disappear with the next coarser setting (up to 100×), i.e. normal
behavior that is wrongly flagged. This is counted per 30 days over the last 60
days, so a sensor reporting every ten seconds is comparable to an hourly one.

- **Recommended** is the smallest level from which **all coarser ones** have at
  most 4 borderline cases per 30 days (about one per week). All coarser ones,
  because a coarser level can occasionally flag more than a finer one because of
  the jump rule.
- **Too sensitive:** the current level yields more than 12 borderline cases per
  30 days.
- **Could be finer:** the current level is quiet enough, but a finer one would
  also be within the target; it would catch more without flagging more often
  by mistake.
- **Could be coarser:** the current level is above the target (more than 4 but
  at most 12 borderline cases per 30 days); a coarser one would be quieter.
- **Fits:** the current level is the recommended one.
- **Not suitable:** even at 100× there are more than 4 hits per 30 days. These
  can be real errors (then cleanup helps) or detection does not suit this
  entity. The app changes nothing here.
- **Barely effective:** for at least half of the values there is no usual
  variation (e.g. wind force in whole steps). Recommending a level would be a
  false all-clear. From 20 % skipped values a note is added.
- **Off:** entities set to "Off" are not measured and therefore get no
  recommendation. 50× is the usual setting. To switch several back on at once,
  use **Own threshold** in **Housekeeping → Outlier detection**.
- **No recommendation yet:** observed for less than 14 days, fewer than 500
  judged values, no value for more than 7 days, or not measured yet.

"Off" is never recommended, as it would hide exactly the errors this is about.
A recommendation never changes anything by itself.

> **After updating from an older version:** The threshold used to be a
> percentage (5, 10, 25, 50, 100 %). Saved settings are carried over once to
> the new ladder, by their position on it — the most sensitive old step becomes
> the most sensitive new one (5 % and 10 % → 10×, 25 % → 20×, 50 % → 50×,
> 100 % → 100×). "Off" stays off. Since the numbers now mean something
> different, it is worth a look at the rate below the field.

### Display mode

Only for switches (see below for which domains count):

- **ON/OFF (raw value)** shows the state as 0/1.
- **Time (duration)** instead shows the cumulative on-time per period,
  formatted readably (e.g. `1h 29m`) — useful for presence, door and motion
  sensors.
- **Count (times switched on)** counts how often the switch was switched on
  per period (off → on).
- **Time and count** shows both: the duration as bars and the count as a line
  on a second axis.

The mode of the entity is the default in the history view, charts, dashboard
tiles and the Lovelace card; there it can be changed per series (history
view: options menu → **Display**; chart editor: per series, with **Duration**,
**Count** or **Both**). Raw values and the timeline always show the 0/1 state.

Bars and lines of on/off entities always show durations (e.g. `2h 7m`)
instead of bare numbers, whichever mode is set — on the entity page, in the
chart editor, in dashboard tiles and in the Lovelace card. The mode only
applies to the raw 0/1 values (timeline); there the legend does not offer
“Min”, “Max” and “Ø”, which would only show 0 and 1.

**Counting switch-ons.** The count is stored per hour together with the
on-time, so it is available for every period. Months that were archived
before the count existed show no number: the period then says that the number
of switch-ons has not been recorded yet (never 0, and a sum over a period with
unknown parts is unknown as well). Under **Counting switch-ons** in the
entity's configuration, a line states for how many archived months the count
is still missing. They are calculated afterwards from the archive
automatically after the update, or at any time with **Recalculate from the
archive** (progress in the bell). Months whose raw data no longer exists
remain unchanged.

The domains `binary_sensor`, `switch`, `input_boolean`, `light`, `fan`,
`automation`, `script`, `remote`, `siren`, `humidifier`, `update` and
`calendar` (state `on`/`off`) as well as `device_tracker` and `person` count
as switches — for the last two, `home` counts as "on", any other state
(`not_home` or a named zone) as "off". For `automation`, "on" means enabled,
not "currently running"; for `update`, "on" means an update is available.

### Custom link

A button in the **history** of the entity, also in the popup of a value tile. It
opens an address of your choice matching the period shown, such as a camera's
recordings of the same day.

- **Label:** The name of the button, up to 40 characters. If empty, it is called
  "Open link".
- **Address:** A page in Home Assistant (starts with exactly one `/`) or an address
  with `http://` or `https://`, up to 1000 characters. Without an address there is
  no button.
- **Preview** shows the finished address for today. If an address is rejected, the
  reason is shown there.

Clicking a placeholder inserts it into the address. The examples apply to the day
view of September 5, 2026:

| Placeholder | Meaning | Example |
| --- | --- | --- |
| `{start:YYYY-MM-DD}` | First day of the period | `2026-09-05` |
| `{end:YYYY-MM-DD}` | Day after the end of the period | `2026-09-06` |
| `{start:YYYY}` | Year of the start | `2026` |
| `{start:M}` | Month of the start, without a leading zero | `9` |
| `{start:D}` | Day of the start, without a leading zero | `5` |
| `{start:unix}` | Start in seconds (Unix time) | `1788559200` |
| `{end:unix}` | End in seconds | `1788645600` |
| `{start:ms}` | Start in milliseconds | `1788559200000` |
| `{end:ms}` | End in milliseconds | `1788645600000` |
| `{entity_id}` | Entity ID | `sensor.strom` |
| `{name}` | Name of the entity in Zeitarchiv | `Strom` |

- **The end is exclusive:** It is the beginning of the next period, even if the one
  shown is still running. With "Rolling" it is the end of the window shown. If the
  period ends in the middle of a day (hour, "Rolling"), `{end:YYYY-MM-DD}` gives the
  following day.
- The time zone of the app applies (option `timezone`). Inserted values are encoded
  for addresses, the rest stays as you entered it.
- Placeholders are not allowed in the server name.

**When the button appears** depends on the placeholders in the address:

| Address contains | Button appears for |
| --- | --- |
| a placeholder with `end` | every period, including "Rolling" |
| only placeholders with `start` | hour and day, not with "Rolling" |
| no period | every period, including "Rolling" |

**Pages in Home Assistant** are only available when Zeitarchiv is opened there; with
direct access the button is missing. If you return to Zeitarchiv within 30 minutes,
it opens the page you came from again, after a jump from the popup the dashboard.
This works from Home Assistant 2026.2. Other addresses open in a new tab.

**Example Grafana:** Grafana expects the period in milliseconds. Because of
`{end:ms}`, the button appears for every period.

```
https://grafana.example.org/d/abc123/strom?from={start:ms}&to={end:ms}
```

**Example camera recordings (Reolink):** In the media browser of Home Assistant,
open the camera's recordings for any day and copy the address from
`/media-browser/` on. It ends with year, month and day without leading zeros.
Replace only these three numbers with placeholders and leave the rest unchanged, it
contains the ID of your camera:

```
/media-browser/browser/app%2Cmedia-source%3A%2F%2Freolink/playlist%2Cmedia-source%3A%2F%2Freolink%2FDAY|EXAMPLE-ID|0|main|{start:YYYY}|{start:M}|{start:D}
```

Here the button appears for hour and day, because the media browser always shows
exactly one day.

### What applies retroactively — and what does not

Resolution, retention and decimal places act **only on values arriving or
being calculated in the future**, never retroactively on already archived
data. A coarser resolution therefore does not thin out the existing inventory,
and a finer one does not bring back anything that was never stored.

Gap and outlier detection, on the other hand, **always act immediately on the
whole inventory**: they are recalculated from the raw values of the displayed
period on every visit to the cleanup page, none of it is stored, and the data
itself remains untouched. A changed threshold therefore applies immediately
and retroactively — there is no inventory of old marks that would have to be
caught up. (The only exceptions are the rate and the recommendation below the threshold
field: they belong to a full scan over the entire history and are refreshed in
the background or on click.)

### Data management

At the bottom of the page there are two final actions:

- **Delete all values** removes all data of this entity (current month,
  archive, rollups) but keeps the individual configuration (resolution,
  retention etc.). Useful for starting again from zero with a wrongly
  configured source without having to set the settings anew.
- **Remove entity** additionally deletes the configuration as well. If Home
  Assistant continues to send the entity, it is automatically created anew
  with the current global defaults at the next received value.

Both actions require an unambiguous confirmation before execution (entering
the entity name) and cannot be undone afterwards. Charts or tables that use
this entity simply show no more data for it from that point on.

## Cleanup

Reachable via the **Edit values** tab of an opened entity, containing three
areas:

### 1. Clean up

Detected outliers, gaps, duplicates and repeats that are equal after rounding
are shown as a list, each with a short reason — visible when the mouse pointer
is on the marker. It names the rule the mark is based on and the
immediately preceding value with its time:

> `3 h 50 min since previous value 21.2 °C at 08:10`
> `21.56 is 23× farther from the median of the last 15 values (24.27)`
> `than usual (±0.12) — previous value 22.06 at 11.08.2026 00:01:41, next value 22.1 at 11.08.2026 00:03:12`

The reason names the previous and the next value, so you can see whether the
reading returns to normal afterwards (bad value) or stays high (real jump).

**Course above the list.** With the markings **All**, **Outliers** and **Counter
decreases**, a chart shows where the conspicuous values are. It follows the selected
period, also when you page back:

- **All and Year:** bars show the hits per month, next to a single case with the values
  before and after it. **Older** and **Newer** go through the cases one by one, clicking a
  bar jumps to the latest case of that month. The outliers of a day count as one case.
  - **Bad values**, **Resets** and **Outliers** at the top right show only that kind.
  - **Select these … values** ticks the wrong values of the case. The selection is kept as
    you go on; after deleting, the next older case is shown.
  - **Open month** and **Open day** switch to the more detailed period.
- **Month to hour:** the chart shows the individual values. If a month has very many
  values, it shows bars per day with the same buttons.
- **Clicking a highlighted value** shows it in the list, together with the values of the
  same dropout or spike (“Belongs to it”). **Select these … values** ticks them, **Open
  day** shows the day in more detail.
- **Dragging across a range** selects all conspicuous values in it, also across several
  pages of the list. Other values and resets stay untouched. On the phone, tap **Select a
  range** first.
- **With the keyboard:** arrow keys jump from hit to hit, Enter opens it.

If more than 5 % of the values are outliers, a note says “This doesn't look like
measurement errors.” Then the detection usually doesn't suit the sensor, for example a
fridge that keeps switching on and off. **Adjust detection** leads to the setting. Instead
of single cases there is an example, and clicking a bar opens the period.

**Sorting.** The columns **Value**, **Timestamp** and **Status** of the list
can be sorted by a click on the heading:

- **Value:** a first click sorts descending (shifted digits come first), a
  second one ascending (zeros come first), a third one back to time order.
- **Timestamp:** switches between newest and oldest first.
- **Status:** rows with findings first, then rows without findings first, then
  back to time order.
- The sort applies together with the filter and the period and is kept after
  marking values. With the periods “Year” and “All”, the first 5,000 values
  of the order are reachable; a note says so.

Select individual entries or all together and delete — this is initially a
**soft delete**: the values disappear immediately from every display (charts,
tables, raw values) but can be restored via "Undo (last deletion)" as long as
no final cleanup has taken place yet (see below).

For rising counters (Home Assistant `state_class` `total_increasing`, e.g.
energy meters), lower subsequent values are logged separately as possible
counter resets and marked under "Counter decreases"; they remain stored by
default, since a reset (e.g. meter replacement) can be a valid event and is not
automatically treated as an error.

**Colors: Can I do something?** The color of a marker says whether you can
clean up — not how bad the finding is. **Yellow** means you can do something
here (outlier, duplicate, repeat, counter decrease with “Probably a bad
value” or “Spike before”); a row with such a marker has a faint yellow background, and the
strongest marker of the row decides. **Grey** is information only (gap, “Still
open”). **Green-teal** means expected and fine (“Probably a reset”). Red is
reserved for errors and the delete button. The same colors apply in the key
figures table above the list, in the **Marking** filter menu and on the
[Data quality](#data-quality) page.

**Every counter decrease is assessed.** The label says what happened after the
decrease, and a reason is in the tooltip (on the phone as a grey line below):

- **Probably a bad value** — the reading jumped back to the old level
  afterwards (“Reading back at … afterwards (after … min)”), even after an
  outage of up to 24 hours. A candidate for deletion.
- **Spike before** — after a single spike upwards, clearly larger than a usual
  step of the counter, this value is the good one back at the earlier level. The assessment names the spike and the earlier
  level; mark the spike as an outlier, not this value.
- **Probably a reset** — the reading stayed low or slowly counted up again
  (“The reading did not jump back afterwards”), for example after a meter replacement or a reset. If the
  counter resets on a schedule, you can record that in the entity's
  configuration with **Allow decreases**. A decrease only as large as a usual
  step of the counter cannot be told apart reliably and often gets this label too.
- **Still open** — there are too few subsequent values for an assessment.

**Offset a jump.** If a counter jumps upwards and keeps counting from there, for example after a
device was replaced, there is no wrong value to delete: all values after it are correct, only the
jump counts as consumption. **Offset jump** takes it out of the consumption.

- **Three ways to get there:**
  - the button at the marked outlier in the list,
  - **Offset jump …** above the list when exactly one value is selected: the first one after the
    jump. This also works with outlier detection switched off and for old values,
  - an event under [To check](#to-check).
- **Actual consumption in this time:** what was really used between the two values. If you don't know, leave
  it at 0. Below you can see what changes for the day, month and year.
- **What changes:** consumption in charts, tables and the energy dashboard, also in archived
  months. The stored values stay unchanged, and the counter reading still shows the jump.
- **Jump over several readings:** **To check** offsets it as a whole, in the list here it goes value by
  value. **Undo** always takes back everything that was offset together.
- **Undo** is in the row for as long as the offset exists. If the values at that point change
  later, a note above the list says so; **Remove offset** takes it back.

A single spike after which the reading is back at the old value is not such a jump: delete the
wrong value there.

The scheduled reset of a daily counter (“… today”) at midnight does not count
as a counter decrease and is neither marked nor counted.

On counters, the **Outliers** filter points out that a falling reading (e.g. a
0) is not an outlier but is listed under **Counter decreases**.

Repeats (subsequent values equal after rounding) can also be condensed
retroactively using the same six-hour sign-of-life rule as the ongoing value
change filter — useful if the filter was only activated later and older data
is still uncondensed.

### 2. Correct

Edit individual values directly (click on the value cell in the raw value
table) instead of deleting — for example to set a recognizable sensor outlier
to a plausible value instead of leaving a gap at that spot. The raw value table
shows the unit directly next to each value.

### 3. Add

Add a missing measurement point manually with timestamp and value — numbers in
German format with a comma as the decimal separator (e.g. `21,5`).

### Header and final removal

The header of the cleanup area shows both the record count in the currently
selected period and the visible total inventory including
outliers/gaps/duplicates/repeats across the **complete** history of the entity
— independent of the section currently displayed.

Soft-deleted values continue to occupy storage until they are physically
cleaned up under **Housekeeping → Storage**. There, a preview shows in advance
how many rows can actually be removed (including a breakdown by current month
and archive) before the step is actually executed. This step is final —
afterwards "Undo" is no longer possible.

Alternatively this runs automatically: the same area has a switch for
automatic cleanup (off by default) with an adjustable minimum age of the
deletion mark (1 week to 3 months). Only when a mark is at least that old does
the automation physically remove it — fresher marks remain untouched so that
"Undo" has a real time window even with the automation enabled.

## Data handling

This section explains in more detail what happens behind the scenes when
values are deleted, changed, added or cleaned up automatically — and how this
affects charts, tables, storage and recoverability in each case.

### The journey of a value

Every incoming value passes through the same stations, regardless of whether
it comes from the integration or was added manually:

```text
Incoming value
      │
      ▼
Hot buffer (current month, uncompressed)
      │
      │  Rotation: automatically at the first value of a new calendar month,
      │  or caught up manually (e.g. for an entity that was silent for a long time)
      ▼
Archive (completed months, compressed)  ──►  Rollups (hour/day · month · year)
      │                                                     │
      │                    Retention                         │
      │     removes entire overdue months from archive       │
      │              AND the associated rollups              │
      ▼                                                     ▼
              permanently removed — no "Undo"
```

For short, recent periods, charts and tables access the hot buffer, and for
longer/past periods the archive and rollups — this switch happens
automatically and is not visible when viewing. The rotation itself changes
nothing about the values; it only moves the current month from the hot buffer
into the archive as soon as it is completed.

### Retention enforcement

The retention period configured per entity (gear icon → **Retention**, see
[Configuring an entity](#configuring-an-entity)) is not applied continuously,
but only when retention enforcement actually runs:

- **Manually** via **Housekeeping → Retention** — with a preview that shows
  what a run would remove before it is actually executed.
- **Automatically**, if a schedule (daily or weekly, with time) is set under
  **Housekeeping → Retention**. A single maintenance scheduler regularly
  checks in the background whether the next planned run is due; if the app was
  not active at the planned time, **at most one** missed run is caught up,
  never several at once.
- A run always affects **only whole, completed calendar months** — a month is
  removed completely as soon as its end is older than the retention period,
  never partially. The archive month and the associated rollup rows
  (hour/day, month, year) are removed simultaneously so that the two never
  diverge; in the current month (hot buffer), overdue rows are removed
  directly.
- Entities marked **Unlimited** are skipped completely.
- Retention, backup, import and rotation never access the inventory at the
  same time — if one of these operations is already running, an automatic
  retention run that falls due at the same time does not wait but is skipped
  for that slot (the next regular slot runs normally).

**Important:** Unlike a changed resolution (which acts only on newly arriving
values, see [Frequently asked questions](#frequently-asked-questions)), a
shortened retention period acts **retroactively** on already stored, completed
months at the next run. Raising a period or setting it to Unlimited, on the
other hand, is harmless at any time — it never deletes anything; what has
already been removed is gone for good.

This deletion is **not** the soft delete from the Clean up tab but immediately
final — there is no preliminary stage and no "Undo". A backup before a
retention period that is activated for the first time or shortened
significantly is therefore recommended.

### Deleting values: three levels

Values that are removed via **Clean up** (individually or as a selection) go
through three clearly separated levels — only the last of them is final:

```text
Value present
      │
      │  Clean up → "Delete"
      ▼
Marked as deleted (soft delete)
  · disappears immediately from charts, tables, raw value lists, export, statistics
  · the file on disk remains unchanged
  · still counts toward occupied storage
      │                                    │
      │  Clean up →                        │  Housekeeping → Storage →
      │  "Undo (last deletion)"            │  "Clean up" (with preview)
      ▼                                    ▼
Value visible again                 Physically removed
                                       · archive or hot buffer file rewritten
                                       · affected rollups recalculated
                                       · final, no "Undo" possible anymore
```

On the marking ("Delete"):

- Nothing is removed from a file — it is merely noted that this occurrence
  (entity + timestamp) is to be hidden everywhere from now on. With two values
  with exactly the same timestamp (duplicate), only one of the two can thus be
  deleted deliberately without taking the other along.
- Each deletion (one click on "Delete", whether one value or a whole
  selection) forms a **batch** of its own.

On "Undo (last deletion)":

- Undoes **only the most recently executed batch** — there is no longer
  history and no jumping back across several deletions. A second click on
  "Undo" without an intermediate new deletion does nothing anymore.
- Works only as long as the batch has not yet been physically cleaned up (see
  below) — afterwards the mark no longer exists, so there is nothing left to
  undo.

On "Clean up" under **Housekeeping → Storage**:

- This is the only step in this chapter that actually changes files on disk:
  the affected archive or hot buffer file is rewritten without the marked rows,
  and the rollup values depending on it are recalculated. If all values in an
  entire archive month are marked as deleted, the month file (including rollup
  rows) is removed completely instead of being rewritten empty.
- A preview shows in advance how many rows can actually be removed (broken down
  by current month and archive) before the step is confirmed.
- Afterwards the affected values are irretrievably gone — even a new backup
  cannot undo this within the app (only a restore from an **older** backup
  created before this step would bring the values back).

### Changing and adding values

**Correct** (editing an existing value) and **Add** (adding a missing
measurement point manually) work technically **differently** from deleting:
these are direct write operations, not the marking model described above.

> ⚠️ **There is no "Undo" for Correct and Add.** Unlike with deleting, no mark
> is set; instead the value is overwritten or added directly in the hot buffer
> or archive file immediately. A value corrected or entered wrongly by mistake
> can only be fixed by correcting it manually again — or, if noticed too late,
> by restoring a previous backup. Before more extensive manual corrections, a
> short look at **System → Backup / Restore** is therefore worthwhile.

With "Correct", if several values share the same timestamp (duplicate), only
the first value found for that timestamp is adjusted, the others remain
unchanged. If the value changes between loading the page and confirming the
Correct dialog (e.g. because it has been deleted in the meantime), simply
nothing happens — without an error message.

### Gaps, duplicates, repeats and counter decreases in detail

The four additional marks in the Clean up tab (besides outliers) each follow a
rule of their own:

| Category | Rule | What "Clean up" concretely does |
| --- | --- | --- |
| **Gap** | The time distance between two consecutive values exceeds the threshold set per entity (**Gap detection**, in minutes; "Off" disables the detection completely; for entities with filter or resolution the pauses between received values count, see [Gap detection](#gap-detection)) | Only a mark, no automatic action — gaps are shown, not deleted |
| **Duplicate** | Two or more values share exactly the same timestamp (not just a similar one) | The chronologically first stored value is kept, all further ones at the same timestamp are proposed for deletion |
| **Repeat** | A value is (after rounding to the configured decimal places) identical to the last *kept* value — the same rule that is also used continuously for condensing when new values arrive (see [Value change filter](#value-change-filter)) | The first value of a series of equal values is kept, all following ones are proposed — **unless** 6 hours have already passed since the last kept value (sign-of-life rule), in which case an unchanged value is kept as well |
| **Counter decrease** | Only for counter entities: a value is lower than the immediately preceding kept value | A mark with an assessment (Probably a bad value, Spike before, Probably a reset, Still open), **never** deleted unasked — a decrease can be a real event (e.g. meter replacement, reset after restart). The scheduled zeroing of a daily counter at midnight does not count |

Important: these marks are **not mutually exclusive**. One and the same value
can, for example, be marked simultaneously as an outlier **and** as part of a
duplicate — the **Mark** selection above the list only chooses which values
carry a particular mark; it does not divide the list into separate,
non-overlapping groups. Each entry of the selection names its hit count in the
selected period; categories without hits are not selectable.

## Data quality

One page for all entities instead of each one separately, under **System →
Housekeeping** (section “Data quality”, button **Open view**), with two tabs:

- **To check**: what looks wrong in the last 30 days, to work through.
- **All findings**: the count over the entire history, to look things up.

### To check

Outliers and counter decreases report individual values. This tab combines those
of the last 30 days into **events**: a spike on a counter is one line there, not
an outlier plus a decrease. The check runs in the background, for new values at
most hourly. It opens with **Open** (wrong values and “Please check”); the number
on the tab says how many there are.

**Period.** To the right of the groups you can switch to **Last 90 days** or
**Last 12 months**, e.g. to mark old errors of all entities in one go. The older
values are only measured then, with a progress display; with many entities this
takes a while. The next time you open the page it is back to 30 days, and the
number on the tab always refers to the last 30 days.

**Groups**

- **Wrong values**: a spike or dropout of a counter, or a sensor reporting a
  known error code (e.g. −127 °C).
- **Please check**: cannot be decided for certain, e.g. a short jump, a counter
  falling back to an older reading, or too few values afterwards.
- **No error**: a counter restarting, a new or temporarily different level.
- **Done**: what you marked, offset or confirmed.

If the same thing happens several times for one entity, it is one line
(“3 times, last …”). Opened, it shows the most recent event.

**Opening an event**

- The **history** shows wrong values as red diamonds, closely spaced ones as a
  red bar. Anything off the scale sits at the edge with an arrow and its value.
  The value with a ring is only the **consequence**: it is correct and is not
  marked.
- Next to it is what the values amount to: consumption (counters) or mean in the
  period shown, with and without them.
- **Mark wrong values** marks exactly these values. Nothing is deleted, **Undo**
  restores them. In an archived month, daily and monthly values only change after
  the final cleanup.
- **Offset jump** is available when a counter jumped upwards and keeps counting from
  there. If it is spread over several readings, it is offset as a whole. The jump then no longer counts as consumption, see [Clean up](#1-clean-up).
- **Values are real** or **Acknowledge** changes no data, the entry counts as
  done. The cleanup page and “All findings” still show the values as an outlier or
  decrease.
- **Stop reporting restarts** sets the counter to report only bad values,
  **Allow decreases** allows them altogether: dropouts are then no longer
  reported either.

**All wrong values at once.** If there are several events with values that are
certainly wrong, **Mark all … values** marks them together. A popup names the
events first, **Undo** takes all of them back together. “Please check” is never
included.

**Counters with a rule of their own** are listed collapsed below: those with
allowed decreases and those that report only bad values, each with **Report
again**, plus counters whose bad values are marked automatically.

With many short jumps there is no button for marking: the values are then usually
real and the threshold is too strict. **Adjust threshold** leads to the
configuration of the entity.

### All findings

**Duplicates, counter decreases, outliers and gaps** of all entities at a
glance, also linked from the notice “New findings in data quality”. The page
does not recalculate anything itself: it reads the same total counts that also
provide the hit counts on the **Edit values** page — both show the same numbers,
over the **entire history** of the entity.

**Layout**

- **Key figures** at the top: how many entities are affected (of all) and the
  total per finding type. They change neither with the search nor with the
  filter.
- **Status line** below: “All n entities measured · last measured at most … ago”.
  While the first measurement is still running it says “n of m entities
  measured” with a progress bar; if measurements are older than six hours, the
  line gives their number.
  - **Measure again** at the right of the line measures all entities that have
    received new values since their last measurement; silent entities are left
    alone. The measurement runs in the background, the page shows the progress
    and reloads afterwards.
- **Search, finding and period**: search by name or ID, restrict to one finding
  type and choose the period (7 days, 30 days, 1 year, **Total** — default).
  Sorting is by clicking a column heading; on the phone, where the headings
  are missing, there is a separate **Sorting** selection. Search, sorting and
  page are kept while paging and when changing the period.
- **Table**: one row per entity with a finding, one column per finding type,
  plus **As of** (when the numbers were last measured). A click on a number
  opens **Edit values** of the entity with the matching filter; a click on the
  row unfolds the most recent individual findings (up to five per type, with
  reason). The circular arrow in the **As of** column (on hover, always visible
  on the phone) measures only this entity again. Every row has a checkbox (the
  one in the table header selects all on the page); the selection bar offers
  **Measure again** for the selected entities.

**Colors** follow the same rule as in Edit values (see [Cleanup](#cleanup)):
**yellow** means you can clean up (duplicates, counter decreases, outliers),
**grey** is information only (gaps). The counter decrease cell is yellow as soon
as the number is above zero — even if only scheduled resets are behind it: the
overview only knows the number, the assessment (Probably a bad value, Probably
a reset, Still open) is only visible in Edit values. Counters with **Allow
decreases** show “allowed” in italics, counters of the class `total` show
“n/a”, because Home Assistant allows them to decrease and they are therefore
never checked for decreases.

**Remove duplicates (bulk action).** For the period **Total**, the selection
bar shows **Remove duplicates …** as soon as the selected entities include
some with duplicates (the others stay untouched). It shows a preview per entity; after confirming,
the result appears with **Undo**. As with deleting in Edit values, this is
a soft delete at first; the value stored first chronologically is kept. Undo
applies per entity only to the most recently deleted batch, i.e. the run you
just did. There is no bulk action for outliers and gaps: outliers have to be
looked at one by one, and gaps have no rows to delete. Values of the last 30
days that are certainly wrong can be marked together under [To check](#to-check).

**How it is measured.** The maintenance scheduler works through one entity
after the other in the background, within a time budget per run. An existing
measurement is only renewed if the entity has received **new values** since
and the measurement is at least six hours old; silent entities count as
current and therefore do not show up as “outdated”. New entities appear once
the measurement has reached them. After an update that changes the counting,
the first round over all entities can take a while.

**Notice.** An info notice says how many findings in how many entities have been
added since you last visited the page. It can be muted like the other
notices; there is none on the first visit after an update.

## Housekeeping

A menu item of its own under **System**, below Statistics — collects in one
place what is otherwise easily overlooked, with the same side navigation as the
settings:

| Area | Shows |
| --- | --- |
| **Data quality** | Outliers and counter decreases of the last 30 days in three numbers (Wrong values, Please check, No error); a click opens [To check](#to-check) with the matching filter. Below them the totals over the entire history with the link to [All findings](#all-findings) |
| **Outlier detection** | All entities with outlier detection and the assessment of their threshold (too sensitive, not suitable, barely effective, could be finer/coarser, fits, off), with the **borderline cases per 30 days** per level, the **real errors** (hits that remain even at 100×) and the recommended level (see [Outlier detection](#outlier-detection)). Filters above the table show one assessment each; it starts with **Enabled** (threshold not "Off"), "Switched off" and "All" remain available. The recommendation can be applied wherever it differs ("too sensitive", "could be finer", "could be coarser"): individually, with checkboxes, or together with **Apply recommendations** (for the rows of the selected filter that have a differing recommendation). With the field **Own threshold** and **Set on selection** or **Set on all** (the rows of the selected filter) you set a threshold of your choice for several entities at once, e.g. to switch all entities under "Switched off" back on. Because old values are checked as well, a larger number of new findings may be reported once afterwards. A popup first shows the breakdown and the affected entities, afterwards a notice offers **Undo**, and the numbers are remeasured. For "not suitable" a button leads to cleanup. This only changes the setting, not data. |
| **Gap detection** | All entities with method (stored or received values), configured threshold, number of gaps found (from data quality, sortable, “–” if not yet measured for the current threshold) and start of recording (see [Gap detection](#gap-detection)). The recommended threshold and the assessment of the current one are added (see [Gap detection](#gap-detection)). With checkboxes and **Apply recommendation** or **Apply recommendations** (all too sensitive and unsuitable ones) the recommendation is applied; with the **Own threshold** field and **Set on selection** or **Set on all** a freely chosen threshold is set for several entities at once (or detection is switched off); a pop-up first shows the split and the affected entities, afterwards a notice offers **Undo**, and the gaps are measured again. This only changes the setting, not data. |
| **Inactive entities** | Entities without a new value for a selectable threshold (1 to 30 days; manually read counters only after 40 days). Entities never received always appear regardless of the threshold. Usually harmless (standby, rare sensor), but an early hint of a dead integration or a renamed/removed HA entity. |
| **Duplicates** | Duplicate timestamps of the last 30 days detected archive-wide, per entity — the same hourly background snapshot that also triggers the "Duplicates found" notice. Removable via "Remove duplicates automatically" on the respective cleanup page, or with the **Remove automatically** switch in the section header (see below). |
| **Storage** | Free storage on the host file system (tile with utilization bar — a different question from the numbers below, not Zeitarchiv's own storage consumption). The "Check storage" button triggers two separately reported checks at once: **Index consistency** (does the derived index cache match archive/hot buffer — deviations can be fixed via "Repair index") and **Data integrity** (are the raw data in the hot buffer itself still readable — damaged rows almost always arise from an unclean restart, power failure or hard kill, and are not repairable; the affected entity and month are listed, the value remains irretrievably lost). Below: permanently remove marked records from hot buffer and archive. The "Show marked records" button lists them beforehand in a searchable way — first per affected entity with count and last marking time (search field, pagination), a click on a row shows below, in the same dialog, the individual marked points in time including value. Purely read-only: the actual undoing of an individual mark continues to run via the entity itself (see [Cleanup](#cleanup)). Below that, the switch for automatic cleanup (off by default) and the minimum age of the deletion mark for it — removes only marks that are at least that old so that "Undo" for a row that was just deleted does not lead nowhere. If the preview reports "Deletion marks without matching raw data row", the associated raw data row had already been removed by a compaction or an expired retention — both have since cleaned up the affected marks themselves, so this number tends toward 0 over time. |
| **Retention** | Overview of currently due and already deleted records; preview of due deletions; schedule for automatic enforcement (daily or weekly with weekday); run history. |
| **Compact** | Switch for the automatic, retroactive compaction of archived months (off by default) and the minimum age for it — affects only entities with a compaction target set (see [Configuring an entity](#configuring-an-entity)). The manual Compact action, on the other hand, lies with the respective entity itself, in the editing area. |
| **Activity** | The latest Correct, Add, Clean up, Compact and Retention operations in a list, with entity, trigger (manual/automatic), row count and status — filterable by entity, action type, status and period. A click on a Compact or Clean up row shows its detail (target resolution, affected period, rows before/after). Backup is not included there — it affects the whole installation, not individual records. |
| **Rotation** | Entities with a previous month not yet archived (normally happens automatically at the next received value) — can be caught up manually if needed, e.g. when an entity has sent no values for a longer time. |
| **Unused items** | Charts and tables that are pinned to no dashboard — open or delete directly. Disappears from the list automatically as soon as pinned anywhere. |

Each area is linked from the matching system notice (see below) if something is
currently pending — Housekeeping itself does not have to be visited regularly
for that.

**Where the outlier assessment comes from:** Determining it means reading the
complete history of an entity — for all entities at once that would be too
expensive on every page visit. Zeitarchiv therefore calculates one entity
after another in the background and refreshes each about every six hours.
Anyone who does not want to wait will find the **Check now** button on the
entity's configuration page. "No recommendation yet" with the reason "not
measured yet" thus means the measurement is still to come. After an update
every entity is measured once more, which takes a while with large histories.

### What is running right now

Some actions take noticeable time: a Symcon trial run over a few hundred
variables takes minutes, a cleanup over many years of history seconds to
minutes. So that it is never unclear whether something is still happening,
they show their status — depending on where they are triggered — in up to
three places:

- **On the button.** It turns pale for the duration of the request, gets a
  small rotating ring and cannot be pressed a second time. If it takes longer
  than three seconds, a clock additionally counts along in the button.
- **Below the button.** Where there is an honest number (imported rows, checked
  variables, cleaned months), a progress bar with "X of Y" appears. If there is
  no reliable total, the display deliberately shows only the number reached so
  far instead of estimating a percentage — and where there is nothing to count
  at all (index check, rotation), it stays with the button.
- **At the bell.** A second, colored badge on the **left** of the bell (the red
  one on the right stays reserved for problems), and in the panel above it the
  section **Running now** with operation, current step and, where available, a
  bar. It flashes briefly when an operation starts or finishes — not
  permanently. If several run at once, their number appears in the badge.

The bell is the most reliable place: only it knows all twelve operations, and
they keep running in the background even if the page is switched or the tab
closed. And some of them — backup, cleanup, retention, rotation, index
optimization — pause all other write access for their duration, including
ingestion from Home Assistant. If Zeitarchiv seems sluggish for no apparent
reason, the explanation is there.

Three of these operations start on their own, without anyone having pressed
anything: the storage index check shortly after the app starts, the
subsequent build-up of the hourly analysis after a change in the energy
dashboard, and the recalculation of aggregates when Home Assistant suddenly
delivers a different measurement type for an entity. They too appear in the
list.

### System notices

The notice center (bell in the header) collects hints that disappear
automatically as soon as their cause is resolved — no separate "done" status
needed. Besides update availability, recommended index optimization and failed
backup/retention runs, Zeitarchiv checks, among other things:

- Storage index check incomplete or with deviations found (usually already
  repaired automatically)
- Damaged raw data found in the hot buffer (irretrievably lost rows, usually
  after an unclean restart)
- Maintenance scheduler or storage index background reconciliation has not
  responded for more than 5 minutes (self-healing protection)
- No automatic backup schedule active
- Retention configured for entities, but automatic enforcement switched off
- Last import failed or only partially completed
- Final cleanup possible, duplicates found, rotation pending
- Inactive entities, three-tiered by age (1/3/7 days, with increasing
  severity; manually read counters only after 40 days)
- Entities marked as "Historic" that have delivered values again since being
  marked
- The outlier detection threshold does not fit at least one entity (too
  sensitive, or many hits even at 100×). A single notice for the whole
  installation, even with a hundred affected entities: it names the count per
  kind and leads to the list (see [Housekeeping → Outlier detection](#housekeeping)).
  Pure information, hence mutable
- Daily load profile in the energy dashboard is still being completed
  retroactively after a configuration change
- Free storage on the host file system is running low (two-tiered:
  warning/critical) — a different question from Zeitarchiv's own storage
  consumption
- Unpacked import source data is still in the data directory (from 100 MB and
  at the earliest one day after the last change). They deliberately stay so
  that mapping and trial run can be repeated without uploading again — after a
  completed import they can be removed under **Import** with "Delete data".
  Pure information, hence mutable
- Connected Home Assistant integration is outdated or a newer version is
  available (separated into bugfix/feature update)

All notices except genuine errors can be muted via the 🔕 icon (1 hour to
permanently) — viewable and restorable early under **Settings → Notices**.

### Tips

A short practical tip about app features also rotates in the notice center —
30 tips in total, changing daily. Under **Settings → Notices**, the tip display
can be switched off completely or a dialog can be opened with all tips and
their current status; in it, the currently displayed tip can be hidden for the
rest of the day without interrupting the rotation.

## Import and export

Reachable via **Import** with the tabs Home Assistant (opened first), Symcon,
VictoriaMetrics, InfluxDB, CSV file and Reports:

### Symcon

Upload the ZIP of the `db` folder, optionally add a `settings.json` for names
and units. Then: check the variables and map them to the desired Home
Assistant entities. If source and target units differ (e.g. `klx` in Symcon vs.
`lx` in Home Assistant), a notice appears and a conversion factor can be
entered (here `1000`). Before the actual import, the mapping can be checked
once more.

Without **Fill archive gaps**, already completed months with an existing
archive file are skipped as a whole, even if they actually contain gaps — see
"Duplicate protection" further below.

### CSV

Freely map separator as well as time, value and target column, and check the
result before the actual import (preview of the first rows with detected
values).

**Totals per period.** If a file holds totals (e.g. monthly yields) instead of
running meter readings, tick **Values are totals per period … store them as a
running meter reading**. The option only works for counters: with a sensor,
switch or state entity as target it is greyed out and unticked (a sensor would
have received summed-up values). The check also applies per target column
when the form is submitted by other means.

### Home Assistant

Take over existing recorder data directly from the running Home Assistant
instance, without Symcon or an uploaded file. Only entities already known in
Zeitarchiv are available for selection — that is, those configured by the Home
Assistant integration that have transmitted at least one live value.

The recommended **Full import** connects both sources automatically. The
individual modes remain available for targeted imports:

- **Full import:** first determines the raw history actually available and
  supplements the older hourly statistics before it. The interface is placed,
  for each entity individually, on the next full hour from the first retrieved
  raw value — but only if the statistics extend gaplessly up to that hour
  there. The last known raw state is carried forward at this boundary;
  statistics buckets end exactly before it. If there is a gap between the two
  HA sources themselves, nothing is rounded: the boundary then lies exactly at
  the first available raw value so that Zeitarchiv does not artificially
  enlarge this gap. This way Zeitarchiv never creates an overlap and never
  enlarges an existing gap between the sources.

- **Raw history:** individual measurements via the Home Assistant REST API.
  Home Assistant, however, keeps these by default for only a few days, thus
  covering only the most recent past.
- **Long-term statistics:** hourly/daily aggregates that Home Assistant retains
  permanently by default (mean or running sum, depending on what the entity
  carries in Home Assistant) via the Home Assistant WebSocket API — thus also
  covering considerably older periods, but only as an aggregate instead of an
  individual measurement. Available only for entities with a Home Assistant
  `state_class` (usually `sensor.*` entities), recognizable by the marking
  "Not supported" in the "Kind" column for all others.

Procedure: choose import mode and period (the available presets differ by
source — for long-term statistics, for example, "Last year" is additionally
available), optionally "Check availability" for a preview of which entities in
Home Assistant actually have data of the chosen source and for which period.
The marked entities are checked; if none is marked, all listed ones, so with an
active filter only the hits. The selection stays unchanged, the check marks
nothing. The check
result is kept per source/resolution — even after a page change or a switch
between full import, raw history and long-term statistics, until the next
restart of the add-on. A status chip to the right of "Check availability"
shows the running check status and afterwards the time of the last check; from
15 minutes on, a notice appears that the state may be outdated.

The table shows for each entity type, unit, category and room (the latter two
only if categories or rooms exist), "Kind" and "Available" from the availability
check, the **status**, the **last import** and optionally the **import mode**.
"Columns" shows and hides columns (the choice is remembered per browser; the
import mode is hidden at first); a click on a heading sorts.

- **Status:** "Not checked", after "Check availability" "Data available" or "No
  data", after a preview "Importable" (with the number of new rows), "Complete"
  (nothing left to import), "No data" or "Error". The result of the preview
  takes precedence over that of the check.
- **Last import:** time of the entity's last completed import, whether from
  Home Assistant, CSV, Symcon, VictoriaMetrics or InfluxDB; "never" if there is
  none. It also stays when the corresponding report is deleted. Sorted
  ascending, the never-imported entities come first. The **import mode** names
  the kind of that import.
- **Filters:** the **Selection ▾** menu (category, room, type; also in the
  VictoriaMetrics and InfluxDB tables) looks like the filter menu of the
  entities list: chips, **Reset** and the number of matches. In addition,
  chips above the table with a count: "Never imported", "Data
  available" (after a check or preview) as well as "Importable", "Complete" and
  "Errors / no data" (after a preview). The chips can be combined: "Never
  imported" and "Data available" give exactly the entities that are still
  missing. Search, filters, sorting and page are kept when the table is redrawn
  after a check or preview.
- **Marking:** the header checkbox marks the rows of the current page, "Mark
  all filtered" all hits of search and filters, also on other pages (and
  removes the marking again).

The preview (dry run) fetches the data per entity from Home Assistant just
like the import and therefore runs in the background with a progress display
(entity by entity); it writes nothing. Its result appears as the status in the
table, the detailed list per entity below it, collapsed, under "Preview
details".

With the full import, raw and statistics periods are chosen separately. The
dry run reports for each entity both ranges used, the calculated interface,
deliberately discarded transition values and the carried-forward raw value
anchor. Entities without long-term statistics are still imported completely
with their available raw history; a failure of one source does not prevent
successfully retrieved values of the other source from being processed.

The current calendar month is always imported automatically into the hot
buffer, independent of the data already present. Without the option "Fill
archive gaps", an already completed month with an existing archive file is
skipped completely — as with Symcon and CSV (see "Duplicate protection"
further below). Only with the option activated are such months supplemented
row by row with missing timestamps; existing timestamps and values remain
unchanged.

After a dry run, a debug file can be downloaded as a ZIP. It contains all
retrieved, adopted and discarded values relevant for diagnosis including
reasons, source ranges and interface, month assignment, import plan and
current archive/hot buffer state. Access tokens and authorization headers are
not included. Since the export nevertheless contains measurements and entity
metadata, it should be shared only selectively.

This import requires the add-on permission `homeassistant_api` as well as a
Home Assistant installation with Supervisor (not available with Home
Assistant Container).

### VictoriaMetrics

One-off import of the history from **VictoriaMetrics** that the Home Assistant
`influxdb` integration has written to.

**Requirement:** The series must be named after the entity, e.g.
`sensor.living_room_temperature_value`. This is the case if the data was
written with this setting in the `influxdb` configuration of Home Assistant:

```yaml
influxdb:
  measurement_attr: entity_id
```

Without it the series have other names, usually the unit, and the import finds
no data. Setting it later only affects new values.

Sequence: check the address, choose the period, mark entities, optionally
"Check availability", preview (dry run), start the import.

- **Address:** The default is the internal add-on hostname. It contains an
  installation-dependent part and can be adjusted. Signing in with a user and
  password is not supported.
- **Check connection:** Also reports when the address is correct but there are
  no series ending in `_value`. Whether they are named after the entity only
  shows with "Check availability".
- **Mapping:** The selection offers entities that have already sent at least
  one live value to Zeitarchiv. The lookup uses the entity ID, not the display
  name. Values stored under a former entity ID are not found.
- **Values:** The stored numeric values are read, not aggregated ones; on/off is
  stored as 1/0. State entities with text cannot be imported.
- **Large volumes:** "Entire history" goes back 10 years at most; use "Custom
  period" for anything older. Each entity is limited to 10 million values per
  import; split the period if there are more.
- **Cancel:** The import runs in the background and the page may be left. On
  cancelling, entities already written are kept.
- **One-off:** There is no continuous synchronisation. Existing timestamps and
  values are never replaced; completed months with an existing archive are only
  supplemented with the option "Fill archive gaps" (see
  [Duplicate protection](#duplicate-protection)).

### InfluxDB

One-off import of the history from a standalone **InfluxDB 1.x** that the Home
Assistant `influxdb` integration has written to (InfluxDB 2.x and 3.x are not
supported).

Sequence: check the address and database, enter a user and password if
needed, choose the period, mark entities, optionally "Check availability",
preview (dry run), start the import.

- **Address:** The default is the internal add-on hostname. It contains an
  installation-dependent part and can be adjusted. For an https address with a
  self-signed certificate, turn off "Verify certificate".
- **Credentials:** User and password are optional. The password is not stored,
  appears in no import report and is kept in memory only for the duration of
  the query. After reloading the page it has to be entered again.
- **Mapping:** The selection offers entities that have already sent at least
  one live value to Zeitarchiv. The lookup uses domain and entity ID, not the
  display name. A renamed entity or one with a changed unit sits in several
  series in InfluxDB; they are merged into one time series.
- **Values:** The stored raw values are read, not aggregated ones. State
  entities are mapped via their text.
- **Large volumes:** The entities are retrieved and written one after another.
  The import runs in the background with progress per entity and may be left
  by navigating away. If it stops, the entities written so far are kept; a
  repeated import only adds what is missing.
  - **Sections:** An entity with very many values (rule of thumb: more than
    2 million) is split automatically into sections of whole months, which are
    retrieved and written section by section. The display names the section
    and its period, the report the number of sections. Splitting by hand (e.g.
    by quarter), as was needed before, is no longer necessary. A single month
    with more than 10 million values is still rejected.
  - **Cancel:** The "Cancel" button in the progress display ends the import
    before the next section. The write in progress is still completed; months
    already written are kept, and a repeated import skips them.
- **One-off:** There is no continuous synchronisation. Existing timestamps and
  values are never replaced.

### Reports

Every import actually executed (Symcon, CSV or Home Assistant) remains
traceable here with source, mapping, runtime, imported and skipped records and
any errors. Pure previews (e.g. "Check availability") produce no report. The
list can be filtered by source and status (takes effect immediately on
selection) and sorted by any column; a click on a row opens the detail view
with JSON download. Reports can be displayed page by page and deleted
collectively when no longer needed. Home Assistant reports distinguish raw
history and long-term statistics in the full import and report newly archived
values, additions to the current month, filled archive gaps and values rescued
from an invalid current archive into the hot buffer separately.

#### Remove duplicates automatically

The **Remove automatically** switch in the "Duplicates" section (Housekeeping) lets the hourly run mark duplicate timestamps of the last 30 days for deletion by itself. It is **off** by default.

- **Turning it on:** Clicking the switch first shows a confirmation with a preview: how many duplicates the first run would remove, from which entities, and which ones the automation leaves alone. The first run cleans up the last 30 days, after that only what is new.
- **Mode:** "Only with the same value" (default) removes rows with the same timestamp *and* the same value, so nothing is lost. "Also with differing values" keeps the largest value per timestamp, like the button on the cleanup page. Counters set to "Allow decreases" are always handled only with the same value, state entities never.
- **Nothing is deleted for good:** The values are marked as with manual cleanup (the entity's "Marked" tab, origin "Duplicates · automation"). Under **Latest automatic runs** you can undo a run as a whole or per entity; undone timestamps are not removed again. This works until the automatic cleanup removes marked values for good.
- **Notice:** Every run with findings appears as a notice in the bell; it disappears after you visit Housekeeping.
- **Exception per entity:** With **Exclude** in the table or in the entity's configuration ("Remove duplicates automatically") an entity stays out of it; its duplicates can still be removed by hand.
- **Safeguard:** If a run (after the first) finds more than 500 duplicates for one entity, the automation pauses for it, marks nothing and reports it: that many new duplicates usually point to a problem at the source. **Resume …** then cleans the entity up immediately if you want. One run marks at most 20,000 values; the rest follows in the next run.

New duplicates hardly occur in normal operation: ingest rejects a second value for an existing timestamp (see "Duplicate protection"). The automation mainly concerns legacy data and special cases such as a restore or moving data back from the archive.

### Duplicate protection

The current calendar month always lands in the hot buffer and is deduplicated
row by row in the process: only timestamps not yet present there are added.

For already completed archive months, the same applies to all sources: if an
archive file already exists for a month, the entire month is skipped — even if
it actually contains gaps. The option **Fill archive gaps** lifts this
deliberately: then even completed months are supplemented with missing
timestamps.

In all cases: existing measurement points of the same entity and the same
timestamp are skipped — even with a different event ID — and never replaced. A
repeated Symcon or CSV upload of the same source therefore duplicates nothing,
nor does a repeated Home Assistant import over the same period.

To **replace** values with a new import (for example meters in MWh that were
imported rounded to 1 kWh in the past), the old ones have to go first:

1. For meters in MWh, update the integration first; otherwise rounded values
   keep coming in.
2. Create a backup.
3. Use **Delete all values** under [Data management](#data-management) of the
   entity.
4. Import again.

Only
what the source still has comes back. By default, Home Assistant keeps raw
values for about 10 days; before that there are only hourly values from the
long-term statistics.

Without deleting, an import adds fine values between the rounded ones. If one of
them is behind its neighbor only because of the rounding, it takes over that
reading, so no additional consumption appears.

### CSV export

Under **System → Export**, a wizard leads to the file in four steps:

1. **Entities:** tick what should be exported — filtered by search term or by
   type, category and unit, or all at once. The **Filter ▾** menu is the same
   as in the entities list: chips, **Reset** and the number of matches.
2. **Period:** everything, one year, one month, or a free from/to range. Pick a
   year for an annual backup, a single month for an analysis.
3. **Resolution:** raw values, minute, hour or day. A coarser resolution makes
   the files much smaller; the timestamp then shows the start of the interval.
   Ordinary sensors are averaged by duration (see [How averages are
   calculated](#how-averages-are-calculated)), intervals without a report are
   missing from the file. Counters and switches use the last value of the interval
   (in local time).
4. **Review and download:** shows the row count of the largest file in the
   chosen period and blocks the download if it exceeds the limit.

One entity produces one CSV, several automatically produce a ZIP with one CSV
each. Several entities in one shared file are deliberately not offered: raw
values have their own timestamps per entity, so the file would consist mostly of
empty cells. The columns are `timestamp` (local time), `unix_ts` and `value`.

The export limit of 10 million rows applies per file. For per-second values
(about 2 million rows per year), one year is still possible, several years raw
are not — adjust the period or the resolution. The row count shown beforehand
is an estimate: values marked for deletion are not subtracted, and a partially
covered month is calculated proportionally by time.

The **Download CSV** button in a row of the list still downloads the complete
history of that entity as raw values immediately.

### Monthly report by email

Zeitarchiv does not send emails itself. Home Assistant can, however, fetch the
values through the [export API](api-reference.md#export-api-for-scripts-and-grafana-port-8127)
and send them with its own mail service. The API does not provide the finished
energy report as a PDF, costs or self-sufficiency, only the values of the shared
entities.

1. In Zeitarchiv, under **Settings → Connection → API access (read-only)**,
   allow read access, create a read token and share the entities you want.
2. In Home Assistant, set up the **SMTP** integration and add a recipient
   there.
3. Add the token to `secrets.yaml`: `zeitarchiv_auth: "Bearer zr_…"`
4. Add the query to `configuration.yaml` and restart Home Assistant:

```yaml
rest_command:
  zeitarchiv_month:
    url: "http://c1c17729-zeitarchiv:8127/api/v1/export/query?entity_ids={{ ids }}&start={{ start }}&end={{ end }}&resolution=1M&format=wide"
    headers:
      Authorization: !secret zeitarchiv_auth
    timeout: 60
```

5. Create an automation that sends the previous month on the first of the month:

```yaml
alias: Monthly report by email
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: template
    value_template: "{{ now().day == 1 }}"
actions:
  - variables:
      end: "{{ today_at('00:00').replace(day=1) | as_timestamp | int }}"
      start: "{{ (today_at('00:00').replace(day=1) - timedelta(days=1)).replace(day=1) | as_timestamp | int }}"
  - action: rest_command.zeitarchiv_month
    data:
      ids: sensor.grid_import,sensor.solar_yield
      start: "{{ start }}"
      end: "{{ end }}"
    response_variable: response
  - condition: template
    value_template: "{{ response.status == 200 and response.content.data | count > 0 }}"
  - action: notify.send_message
    target:
      entity_id: notify.my_email
    data:
      title: "Monthly report {{ start | timestamp_custom('%m/%Y') }}"
      message: |
        {%- set row = response.content.data[0] %}
        {%- for s in response.content.columns %}
        {%- set w = row[s.key] %}
        {{ s.name }}{{ ' (' ~ s.agg ~ ')' if s.agg in ['min', 'max'] }}: {{ w | round(1) if w is not none else '–' }} {{ s.unit }}
        {%- endfor %}
```

Adjust the entities after `ids` (at most 16, separated by commas, without
spaces) and the entity of the recipient (`notify.my_email`). If Zeitarchiv does
not run as an app in this Home Assistant, use the host name or IP address of the
device in the address.

Counters give the consumption of the month, measurements the average with minimum
and maximum, switches the on-time in seconds. "–" means there is no value for
that month. If Zeitarchiv does not answer or returns an error, no email is sent;
the trace of the automation shows the reason.

### Meter report by email

For the meters of the page **Meter readings** the API delivers the report “Usage
in period” as ready-made text (reading at start and end, increase, previous
year). Token, sharing of the meters and SMTP as above. In `configuration.yaml`
(then restart Home Assistant; if `rest_command:` exists already, add only the
entry below it):

```yaml
rest_command:
  zeitarchiv_meter_report:
    url: "http://c1c17729-zeitarchiv:8127/api/v1/export/report?period={{ period }}"
    headers:
      Authorization: !secret zeitarchiv_auth
    timeout: 60
```

The automation that sends the previous month on the first of a month:

```yaml
alias: Meter report by email
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: template
    value_template: "{{ now().day == 1 }}"
actions:
  - action: rest_command.zeitarchiv_meter_report
    data:
      period: month
    response_variable: response
  - condition: template
    value_template: "{{ response.status == 200 and response.content.meters | count > 0 }}"
  - action: notify.send_message
    target:
      entity_id: notify.my_email
    data:
      title: "Meter report {{ response.content['from'] }} to {{ response.content.to }}"
      message: "{{ response.content.text }}"
```

`period: quarter` or `year` sends the last finished quarter or year (adjust the
condition for the day then). The API does not send a PDF; that is created only
when printing in the browser.

## Backup / Restore

Menu item of its own **System → Backup / Restore** (not under Settings):

- **Create backup:** complete inventory (index, hot buffer, monthly archives,
  rollups) as a ZIP, directly downloadable. In addition to, not instead of, the
  automatic Home Assistant snapshots — a Home Assistant snapshot backs up the
  add-on state as a whole, a Zeitarchiv backup is portable independently of it
  and can also be kept outside Home Assistant.
- **Import existing backup:** upload a backup ZIP file by drag &amp; drop or via
  the file dialog — e.g. one that comes from another Zeitarchiv installation or
  was kept externally (Home Assistant reinstallation, device move). The file is
  checked completely (checksums, ZIP structure, index integrity) before it
  appears in the list as a restorable backup — with a file that is too large or
  damaged, the existing inventory remains untouched. Upper limits: 2 GiB
  upload, 5 GiB unpacked.
- **External target:** additionally copies every successful backup to a network
  storage (NFS or SMB/CIFS). The storage is set up in Home Assistant (Settings →
  System → Storage → Network storage, usage “Media” or “Share”, not “Backup”) and
  then appears for selection in the **External target** card — with free space;
  a folder that is not a mounted share is disabled so backups do not end up on
  the local disk unnoticed. Optionally a subfolder. **Test connection** writes,
  reads and deletes a test file. The **External** column of the list shows
  “transferred”, “failed” or “not transferred” per backup; on failure there is
  **Transfer again** and a notice. Local backups are kept until they have been
  transferred; only then does retention apply. With “Number to keep” = 1 only the
  newest backup stays local. At the target only files matching
  `zeitarchiv-backup-*.zip` are deleted. Typical errors: with NFS the NAS export
  refuses access (`root_squash`, or the Home Assistant address is not allowed),
  with CIFS the user or share permissions are wrong.
- **WebDAV as external target:** instead of a network storage the app uploads
  backups via WebDAV (e.g. Nextcloud, ownCloud, a NAS). In the **External
  target** card enter the address of the target folder (for Nextcloud
  `https://…/remote.php/dav/files/<user>/<folder>/`) and the user. The
  **password** is stored only in the add-on options (Settings → Add-ons →
  Zeitarchiv → Configuration → WebDAV password) so that it does not end up in
  the backups themselves; restart the add-on after a change. A self-signed
  certificate can be allowed with “Do not check certificate”; with an `http://`
  address the credentials are sent unencrypted. The file is first uploaded under
  a `.part` name, checked and only then renamed. If the server rejects large
  files (error 413), raise the upload limit on the server. At the target only
  files matching `zeitarchiv-backup-*.zip` are deleted, ordered by the time in
  the file name.
- **Schedule:** automatically on a schedule (interval, time, weekday if
  applicable), with automatic cleanup of older backups by count and/or age so
  that storage does not grow without limit. The cleanup also runs hourly
  without a new backup, so a lowered "Number to keep" takes effect within an
  hour. The newest backup is always kept, even if it is older than "Max. age".
- **Check:** checksum check of an existing backup without applying it — useful
  to confirm the integrity of a backup before an actual need for restoration
  arises. Applies equally to self-created and imported backups.
- **Restore:** opens the restore assistant, a page of its own with four steps
  (Type → Selection → Review → Done). First you choose **what** should be
  restored:
  - **Everything:** replaces the entire data set. The swap is only scheduled
    and applied at the **next restart of the Zeitarchiv add-on**, before the
    database is opened again. After the click the page offers "Restart now";
    "Later" postpones the restart (the restore stays scheduled). At restart
    the previous state is moved into a restore rollback, not deleted (see
    below).
  - **Individual entities:** brings back only the chosen entities (archive,
    rollup and hot buffer) from the backup, **without a restart**. The list
    compares every entity with the current state (missing now, differs,
    identical; row count and time span) and can be searched and filtered. Your
    per-entity settings (name, retention, filters …) are kept; if the entity
    no longer exists it is created anew, with its settings, from the backup.
    Deleted data points of the entity follow the backup afterwards. Writes
    pause briefly during the swap.
  - **Settings:** brings back dashboards, charts, comparison tables, field
    groups of the entity settings (name, retention, filters, counter, display, category)
    and general settings one by one, also without a restart. Matching is done
    by name. By default an object that does not exist currently, or differs,
    is added as a **copy** and nothing existing is changed; optionally a
    differing object can be **overwritten**. If you pick a dashboard, the
    charts and tables it needs are included automatically and its tiles then
    point to the right objects. Tiles for entities that no longer exist are
    skipped. Credentials (API token, WebDAV login) and operating state (last
    and next runs) are never restored. **Be careful with retention:** if it is
    shorter in the backup than now, the next retention run permanently deletes
    older data. Retention is therefore never preselected and the review warns
    about it.

  Before anything runs, the **Review** step shows what will be added, changed
  and kept; the button only becomes active once you tick the confirmation.
  After a restore, a short look at **Statistics** is recommended to check
  whether the expected entities and record counts are back.
- **Selective restores:** every restore of individual entities or settings
  creates a small partial rollback (the files of the selection or the
  overwritten settings rows). The list below the backup table shows the last
  three with time, source and size; "Undo" brings back the state before, "Delete
  rollback" removes it. When undoing entities, values that arrived for these
  entities since the restore are lost.
- **Run history:** lists the last 100 backup runs and restorations actually
  applied (its own trigger "Restoration") with time, status, duration (e.g.
  "15 min", otherwise "—") and size. A failed or interrupted run is marked red; a click on the row shows the
  reason for the error.
- **Restore rollback:** the intermediate state created automatically on
  restoring, immediately before the last restoration, listed with time and
  size. Two actions: "Restore this state" undoes the last restoration (runs via
  the same restart mechanism as above — the current state is itself kept again
  as a new rollback), or "Delete rollback" removes it immediately. Only the
  latest one is ever kept — a rollback undoes only the immediately preceding
  restore, not a longer history; anything further back is retrieved via a
  regular backup. A new restore replaces it automatically, it does not count
  among the regular backups and therefore needs no schedule of its own.

## Demo mode

Lets the app run completely separated from the real archive data with
synthetic showcase/test data — a household with rooftop PV system, wallbox,
balcony power plant, home battery and around 50 further sensors, all with
prefix `demo_`. Handy for a first impression before connecting to Home
Assistant or as a permanent shop-window instance, e.g. for screenshots or for
trying things out without changing your own system.

### Turning it on

Demo mode is an add-on option, not a click in the app itself:

1. In Home Assistant, go to **Settings → Add-ons → Zeitarchiv →
   Configuration**.
2. Enable the option `demo_mode` and save.
3. Restart the add-on (the Supervisor offers this by itself after saving).

After the restart, the app works exclusively with the demo data — the real
archived values remain unchanged in a completely separate directory
(`<data directory>/demo` instead of the real data directory) and are never
read, changed or overwritten at any time. If no demo history exists yet at the
first start in this mode, the app generates it automatically (5 years,
takes a few minutes in the background — the app is reachable normally in the
meantime but shows complete values only afterwards).

The app also sets up a ready-made interface: the energy and weather dashboards are configured (including
storage, dynamic electricity price, CO₂ and heating counters), and three dashboards ("Overview", "Energy",
"Weather") show saved charts and comparison tables. On first start and on "Regenerate" all of it is created
anew; on "Supplement now" only if it was never created — your own changes stay.

Changing the option **always** requires a restart, like any add-on
configuration change — there is no switch that changes between real and demo
data without a restart.

### The "Demo data" section

As long as relevant, an additional section "Demo data" appears under
**Settings** between **Diagnostics** and **About Zeitarchiv**, in one of three
states:

**Demo mode active.** Shows the scope (entities/values) and occupied space of
the demo instance, when it was last supplemented automatically and when the
next supplement is due. Three controls:

- **Supplement automatically** (choice: Off, every 5/15/30 minutes, hourly) —
  keeps the demo instance at the current date by itself without anyone having
  to act. Default is **Off**.
- **Supplement now** — immediately supplements the values since the last run
  without touching the existing history. The same happens automatically when
  "Supplement automatically" becomes due.
- **Regenerate** — discards the complete demo history and rolls it anew (with a
  confirmation prompt). Useful for starting again with "fresh" 5 years. The predefined dashboards, charts, tables and the setup of the
  energy and weather dashboards are created anew as well (your own charts and tables stay).

There is deliberately no "Remove" here: as long as the instance itself runs in
demo mode, deleting would pull its own running database out from under it. For
that, first turn off demo mode as described above and restart.

**Demo data is being generated.** Appears shortly after turning on (first
start) as well as while "Supplement now"/"Regenerate" are running — a progress
bar shows the status per entity. Other pages of the app remain normally usable
in the meantime but show the new or complete values only after completion.

**Demo mode is off, but demo data is still present.** Appears when the option
was deactivated again without removing the demo data beforehand — it stays on
disk until removed manually. Shows occupied space, approximate entity count and
the time of the last change, plus the **Remove demo data** button (with a
confirmation prompt, **final**: values, configuration and index of the demo
instance are deleted completely). A notice in the bell additionally reminds you
as long as the data stays.

### Safety and limits

- Demo and real data never share a directory — not even when switching. Turning
  demo mode off makes the real data visible again, unchanged since the last
  time.
- Demo mode is intended for a single app instance, not for parallel operation
  with a second one that writes to the same directory at the same time.
- The connected Home Assistant integration can display the operating mode
  (production/demo mode) of an instance via a sensor entity of its own — see its
  [documentation](https://github.com/bertel2020/HA-Zeitarchiv).

## Log

A menu item of its own under **System**, right next to the settings — shows the
current app messages in the interface, without a detour via the Home Assistant
sidebar.

| Element | Effect |
| --- | --- |
| **Source**: Live / Supervisor history | "Live" reads the limited buffer of the running process — reacts fastest. "Supervisor history" reaches further back but takes somewhat longer to load when opened. |
| **Level** | Filters the display to a minimum severity (All, Errors, Warnings, Information, Debug). Affects only the presentation — not the application log level itself (see below), which determines what is written at all. |
| **Area** | Shows only the messages of one topic: AI access, Ingest and API, Maintenance and backup, Import and export, Edit data, HTTP requests or Other. Like the level it only affects the display, including the download, and combines with level and search. The mapping is listed in [logging.md](logging.md#log-page-level-area-and-retention). |
| **Search log** | Free-text search within the currently loaded lines. |
| **Refresh now** / **Automatic (15 s)** | Manual or automatic reloading. The automatic one pauses while the browser tab is hidden and catches up as soon as you return. |
| **Download** | Downloads the current view as a text file. |

Above it lies the actual setting, **Logging**:

| Setting | Options |
| --- | --- |
| **Application log level** | Errors, Warnings (default), Information, Debug. |
| **Log HTTP requests** | Off, Failed requests only (recommended), All requests. |

For normal operation, `Warnings` and **Failed requests only** are the
recommended settings — both take effect immediately, without a restart.
`Debug` and the entity trace (see [Settings in detail →
Diagnostics](#settings-in-detail)) are intended to be time-limited for
troubleshooting and generate noticeably more data. Credentials are always
masked before output; write captures and entity traces can nevertheless
contain entity IDs and measurements and should remain active or saved only as
long as necessary.

The log is not stored permanently: the live view keeps the last 2,000 entries in
memory and is empty after the app restarts; the Supervisor history shows only the
current container start. Entries below the configured level are not recorded at all.
If you want to look something up later, download it first.

## Settings in detail

| Area | Contains |
| --- | --- |
| **Appearance** | Language (Automatic/German/English — default German; "Automatic" follows the browser language; untranslated places appear in German), number and date format (Automatic/German/English UK/English US — "Automatic" follows the browser: `en-GB` → `1,234.5` and `07/10/2026`, `en-US` → `10/07/2026` with a 12-hour clock, `de-*` → `1.234,5` and `07.10.2026`; independent of the language; CSV exports and file names stay unchanged), currency (Automatic/EUR/GBP/USD/CHF — "Automatic" takes it from Home Assistant, otherwise euro; amounts are not converted, enter your prices again after changing it), start page (overview/energy dashboard/weather dashboard), color scheme (Zeitarchiv/Home Assistant/Modern), light/dark/automatic, font size, dashboard tile fade animation, wide layout (experimental; Off/On, default Off — from 1200 px window width the overview, dashboards, charts, tables, entities, housekeeping, import, export, statistics, backup / restore and log use up to 1920 px, centered beyond that; the energy and weather dashboard use the full width; applies to the whole installation; other pages such as settings stay at 1120 px), starting values for the chart options of the entity history view |
| **Archiving** | Default values for newly detected entities (never act retroactively on existing entities): resolution, retention, decimal places, value change filter, gap/outlier detection |
| **Notices** | Switch the tip display on/off and dialog with all tips (see [Housekeeping](#housekeeping)); overview of muted system notices with remaining duration, individually re-enableable early |
| **Connection** | Show/regenerate API token, last received value, number of writes and auth errors since start, connected integration version with "last seen" time (notice for outdated or newly available version); **API access (read-only)** with a second token that can only read (off by default, its own selection of shared entities, "Try the API", examples with the addresses of your own system, see [API reference](api-reference.md)); **Requests through the integration**: who has been reading through the integration since the app started (card, AI access, other integrations by name), with the last request and how often the app was busy or a request failed |
| **AI access** | Switch for read-only access by AI services (default Off), scope of the released entities (All, All except the selected, Only the selected) with exclude presence, individually switchable tools, notes for the model, setup guide. Everything saves immediately. Under **Usage**: last use, calls today and in 7 days, rejected calls (access off or tool switched off), breakdown by tool and account kind and **Recent changes** to the release. The counters are kept per day for 90 days and the last 50 changes are stored; the content of the questions, the notes text and entity names are not part of it, and the app does not record who made a change |
| **Diagnostics** | Record the next write once completely (sensitive raw data, automatic deletion after 60 minutes at the latest); trace a single entity for 15 minutes including ingest result; download diagnostic report; process start and uptime; **Background processes** overview (last run/status of each maintenance scheduler task) |
| **Reset** | Deletes data permanently — in two levels: **Delete measured values only** (entities, configuration, dashboards and settings are kept) or **Reset everything** (additionally entities, dashboards, saved charts and tables, activity log and settings, as on a fresh installation). The API token, the backup settings and all backup files are kept; the Home Assistant integration recreates entities with the next value. Key figures (entities, records, size) say beforehand what would be deleted. By default **a backup is created first** — if it fails, nothing is deleted. To confirm, you type the word “DELETE”. Not available in demo mode |
| **Demo data** | Only visible with active demo mode or a leftover demo instance — see the separate section [Demo mode](#demo-mode) |
| **About Zeitarchiv** | Version (with notice as soon as an update is available), time zone, data directory, links to documentation/changelog/bug report |

Diagnostics, chart options, AI access and API access (read-only) are collapsed by default; the header shows the status (e.g. on/off, last use, number of entities).

Options that do nothing without their prerequisite are greyed out or hidden
and keep their saved value, so they are there again when you switch the
prerequisite back on:

- **Table editor:** “Align units” and “Smaller units” while units are hidden;
  “Set comparison columns apart” and “Deviation from comparison” while the
  table has no comparison column.
- **Energy dashboard setup:** “Show by group” for the consumer shares while
  the “Consumer shares” tile is hidden; the “Key day thresholds” while the
  “Characteristic days” section is unticked.
- **Weather dashboard setup:** the share-of-clear-sky thresholds without “By
  sun position” and the “Sun elevation” role, the rain day amount and
  duration without their sensor role, and the heating thresholds without the
  “Heating” tab.
- **Backup:** the time of day while “Create automatically” is off.
- **Archiving:** “Default sign of life” while the default value change
  filter is off.
- **Cleanup:** “Minimum age of the mark” while “Automatic cleanup” is off.
- **Compaction:** “Minimum age” while “Automatic compaction” is off.
- **Entity settings:** “Decimal places” is hidden for on/off and state
  entities, which have none.

A newly generated API token under **Connection** replaces the previous one
immediately — the Zeitarchiv integration must then be updated with the new
token, otherwise further write attempts fail.

Application log level, HTTP access logging and the log view itself are not a
settings section but are on the separate page [Log](#log).

## Frequently asked questions

**Does a changed resolution affect already stored values?**
No. A changed resolution acts exclusively on values arriving in the future,
never retroactively on already archived data.

**Does a changed retention period affect already stored values?**
Yes, as soon as retention enforcement runs next — unlike with the resolution,
this is deliberately meant to be retroactive here: a shortened period then also
removes long-archived, overdue months. Details and how to handle this safely
(preview, Unlimited, backup beforehand) are under [Data handling →
Retention enforcement](#retention-enforcement).

**Is a deleted entity really gone?**
After "Delete all values" or "Remove entity", yes, for good. Beforehand, a
backup is worthwhile (see above) in case the deletion was a mistake.

**Why does a chart see no new values despite an active integration?**
Usually a suitable archive filter is missing in the integration (see [First
steps](#first-steps), step 4/5), or token/host in the integration configuration
do not match **Settings → Connection**.

**Can I use a chart or a table for several dashboards?**
Yes — one and the same chart or table can be pinned to any number of
dashboards; there is only one shared definition, and changes take effect
everywhere at the same time.

**What happens to a tile when the underlying chart or table is deleted?**
The tile disappears from all dashboards on which it was pinned.
