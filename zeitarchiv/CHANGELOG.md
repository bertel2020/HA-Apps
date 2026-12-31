# Changelog

> ### 🗂️ Your data stays yours. Do you like the archive?
>
> Zeitarchiv is a hobby project and stays free. You can help in three ways:
>
> - ⭐ **Star it on GitHub**: it makes the project easier to find
> - 🐞 **Report a bug or an idea**: as an [issue](https://github.com/bertel2020/HA-Apps/issues/new)
> - ☕ **Tip the archivist**: [Buy Me a Coffee](https://buymeacoffee.com/bertel2020) · [Ko-fi](https://ko-fi.com/bertel2020) · [PayPal](https://paypal.me/RobertoMartins)
>
> 🇩🇪 [Änderungen auf Deutsch](https://github.com/bertel2020/HA-Apps/blob/main/zeitarchiv/CHANGELOG.de.md)

## 1.73.0 - 2026-12-31

### Highlights

- Tables with a calendar year: January to December stay in place, and you can page through the years
- Meter readings: all chosen meters at one reference date, ready to copy or print as a report
- Meter readings for scripts and AI through the export API and a new AI tool
- Several fixes for tables and for slow saving with very large entities

### New

- **Tables with a calendar year:**
  - “Time reference” ties a table to the current or a fixed year, January to December stay in place
  - “Add 12 month columns” creates the yearly overview in one step
  - Page through the years with ‹ › when viewing
  - Update the integration too for the year and paging in the Lovelace card
- **Meter readings** (Dashboards menu):
  - All chosen meters at one reference date: now, month, quarter or year end, your own dates or any day
  - Per meter the increase since the previous reference date, with comparison with the previous year, bars and earlier dates on click
  - Meter numbers, order of your round, copy a single reading or the whole list
  - Pick meters from the energy dashboard, one by one or by group
  - “Report” prints a reading record or the usage in a period, with comparison with the previous year and monthly values
  - A new tip points to the page
- **Meter readings for scripts and AI** (shared meters only):
  - Export API: `/api/v1/export/readings`
  - Finished report, e.g. for an e-mail: `/api/v1/export/report`
  - AI tool for meter readings (needs the matching integration version; administrators only)

### Fixed

- **Tables**:
  - Saved column widths are kept
  - After a month change the previous month is there right away; it could be missing for up to an hour
  - The average over a quarter or year no longer counts a partial month like a full one
  - Comparisons with the previous year are correct around 29 February
  - Tiles and card compare against hidden columns, like the editor
  - With a dashboard date inside the running period, the comparison stops at the same point in time
  - Editor: the sum column stays correct after moving or copying columns, and a copied group row no longer changes the original
- Right after a month change, the last value of the previous month could be missing
- **Slow saving with very large entities**:
  - The outlier check needs much less memory
  - Values that arrive late are saved faster
  - The log now shows what a slow save was waiting for

## 1.72.0 - 2026-12-30

### Highlights

- Charts with panels: several panels below each other share the time axis and the zoom, with up to 50 entities per chart
- Clicking a bar, a line or a table value opens the entity in the matching period, plus a custom link per entity
- If a counter jumps upwards, the jump can be taken out of the consumption
- Linked dashboards: links beside the title lead straight to other dashboards

### New

- **Charts with panels**: Several panels below each other share the time axis and the zoom
  - Each panel has its own Y axes, title and height; lines and bars can be mixed
  - Assign series in the editor by dragging or with a select field, up to eight panels
  - The legend is grouped by panel
  - Grouping selectable in the “Options” menu, from raw values to 1 day
    - With “Automatic”, bars become finer when you zoom in
  - Compare, shares (%) and values on bars work here too
    - “Color the curve” also colors bars by thresholds
  - Dashboard tiles and the card show all panels, without zoom
- **Charts**
  - Up to 50 entities in one chart
    - Large charts load in parts; if one fails, the rest stays and the missing series can be loaded again
    - With too many raw values only the densest series are left out, not the whole chart
    - From nine series on, the tooltip shows only the panel under the pointer; a click on an empty spot lists all values
    - Lines whose colour repeats are dashed
    - Each series can be shown as an area
  - Charts and history: Buttons to zoom in, zoom out and reset
- **Click through to the entity**
  - Clicking a bar or a line opens the entity in the matching period
    - In the history of an entity it goes one level finer, for example from the month to the day
    - On phones, tapping selects the period, with one link per entity below
  - Tables: Clicking a value opens the entity in the period of the column
  - Dashboards: Both also work in the popup of a tile, the “‹” button leads back to the chart or table
- **Custom link per entity**: A button in the history opens an address of your choice, matching the period shown
  - Label and address are in the entity's configuration, placeholders insert the period, entity ID and name
  - Works for websites such as Grafana and for pages in Home Assistant, such as a camera's recordings of the same day
  - When you return from Home Assistant, Zeitarchiv opens the previous page again
- **Offset jump**: If a counter jumps upwards and keeps counting from there, the jump can be taken out of the consumption
  - Under “To check” or in “Edit values”, also for old values
  - You can enter the real consumption in that time, a preview shows day, month and year
  - The stored values stay unchanged, and “Undo” works at any time
- **Linked dashboards**: Links beside the title lead straight to other dashboards
  - Choose up to six destinations in the dashboard editor, including the energy and weather dashboards
  - The selected day carries over, and a link at the destination leads back

### Changed

- **Charts**
  - Chart toolbar (entity page and chart editor): tidier at medium widths
    - “Back to now” is an icon next to the arrows
    - On narrow screens the menus get their own line
  - With a comparison, “Show values” now also labels the bars of the previous period or previous year
  - “Resolution” in the chart editor uses the app’s own dropdown
  - Month names in the period bars are abbreviated
    - Only if all numbers fit next to each other, otherwise only above the current bars as before
- **Gap detection**: The pop-up warns if your own threshold is finer than recommended
  - “Apply recommendation” is available right there for the same selection
- **Energy dashboard**: “Balance uncertain” no longer appears for small deviations from rounding or from meters reporting at different times
  - The warning only appears above 0.05 kWh or 0.5 % of the energy delivered, whichever is larger

### Fixed

- The first time label of timeline charts is no longer cut off
- **Charts: handling and display**
  - The mouse wheel and a swipe with one finger scroll the page again when the pointer is over a zoomable chart
    - Zooming still works with Ctrl and the mouse wheel or with two fingers; also applies to the history of an entity
  - On narrow screens, the dates below a chart no longer stand right next to each other
    - If space is tight, fewer dates appear; also applies to dashboards, the card and the history of an entity
  - Numbers on the Y axis are no longer cut off when series are shown or hidden via the legend
  - On phones, charts with three or more units now show only two axes, so the curves have enough room
  - The CSV export no longer freezes the browser tab for minutes with very many values, such as minute values
- **Periods and resolutions**
  - All resolutions from “1 day” to “2 years” now follow the calendar
    - Until now February and March could end up in one bar, and the tooltip often named the month or year before
    - In the month of a clock change, two days could share a bar or be named after the day before
    - Individual bars therefore show different values than before; also applies to dashboards
  - A rolling quarter, year or decade now also counts the partial first month
    - Until now it was missing, totals were too low and rise accordingly after the update
  - Rolling periods (week, month, quarter, year): With automatic grouping, the partial first day or hour now counts too
    - Totals and switch-on times were slightly too low when the period began in an earlier month
- **Tooltip and comparison**
  - Dark instead of white in dark mode: in charts, in the history of an entity, in the energy dashboard and in the statistics
  - For the rolling average, the time appears instead of “Invalid Date”, and the dot has the color of the line
  - No longer cut off on phones in the popup of a key figure in the energy dashboard
  - The tooltip is no longer cut off at the left edge on phones, long names wrap
  - Charts and history of an entity: Tooltip, axis and heading show the time of the server, even if the browser runs in a different time zone
  - Comparison with an earlier period: The tooltip shows the right period and all values
    - For bars, the heading names the period shown instead of the previous year
    - After a leap year, the previous year's value is no longer missing from March on; also applies to the history of an entity
    - Daily values no longer lose their comparison on the days after a clock change
- **Switches, text states and counters**
  - Switches: With automatic grouping, months in which a switch stayed on without changing now count towards its on-time
    - The on-time at the start of a month is also correct when several months are archived at once or earlier months are imported later
  - States with text values: Changing, deleting or adding values at the end of an archived month now also corrects the following month
    - Duration per state and the number of starts were wrong there until the next change
  - Switches and text states: Months archived incorrectly in the past are now corrected automatically, once, in the background
    - On-times and counts at the start of a month, and the doubled hour at the end of daylight saving time, could be wrong
    - Existing values may change; the first archived month and months without raw values stay as they are
    - While it runs, the header shows “Checking earlier months”
  - Counters: If you change the last value of an archived month, the consumption of the following month is now correct too
- **Dashboards**
  - Rolling periods such as “Last 7 days” show all values on an earlier date as well
  - Tiles for states show the state at the end of an earlier period instead of the current one
  - The “back” link of a chart no longer points to the chart of a tile popup you looked at before
  - Weather and energy dashboard: Clicking a period now opens the entity correctly even if “Rolling” is set there
- **Import, saving and data maintenance**
  - Imported values: History and charts now also show them for a time when the sensor was reported as unavailable
    - Until now a flat line or a gap remained there, although “Edit values” showed all values
    - Import values from earlier imports once more to make them appear too
  - Large archives: The app now also saves new values quickly while it searches for duplicates, counter decreases or outliers in the background
    - Until now this could slow it down for minutes, up to the message that the database is temporarily busy
    - Batches repeated by Home Assistant now take hardly any time
  - Selection & history: “Undo” now covers all entities of a job instead of only the first 50
    - If the history of an older entry does not know all its entities, “Undo” is no longer offered there
  - Data quality: Under “To check”, wrong values no longer cover the label in the chart on phones
    - The last value to the right of the line is no longer cut off there

## 1.71.0 - 2026-12-26

### Highlights

- **Data quality**: New tab "To check", one line per event instead of many individual findings
  - The history shows which values are wrong and which are only a consequence
  - Mark wrong values with one click, restore them or confirm them as real
  - Mark all values that are certainly wrong at once, with confirmation and undo
  - Shows the last 30 days, optionally 90 days or 12 months
  - Also shows the effect on consumption or the mean
- **Housekeeping**: Clearer structure
  - "Data quality" shows in three numbers what needs checking; the previous overview is now the tab "All findings"
  - The section "Counter decreases" is now part of "To check", including the bulk action and the counters with allowed decreases
  - "Outliers" is now called "Outlier detection" and sits next to gap detection
- **Edit values → Clean up**: A chart above the list shows where outliers and counter decreases are
  - For every period: bars per month with "All" and "Year", otherwise the individual values
  - With bars, go through the cases one by one with "Older" and "Newer", and select wrong values directly
  - Clicking a value shows it in the list, dragging across a range selects all conspicuous values in it
  - A note when very many outliers suggest that the detection doesn't suit the sensor

### New

- **Energy dashboard**: Several counters for grid import and feed-in, e.g. peak and off-peak
  - All views use the sum; a click on the tile or node shows the share of each counter
  - "Take from Home Assistant" takes over all grid counters entered there
- **Manually read counters**: New "Recording type" in the configuration of a counter
  - With "Read manually", a reading at the start of a month counts for the previous month, in tables, charts and the energy dashboard
  - The deadline can be set (day 1 to 15 of the month)
  - Such a counter only counts as inactive after 40 days
  - The reading is entered in Home Assistant as before; the manual has an example
- **Charts**: Show a single line via the legend
  - A double-click (or Ctrl/⌘-click) on a legend entry shows only that series; doing it again shows all of them
  - On a phone, press and hold; works on the chart page and in dashboard tiles
- **Outlier detection**: Set it for several entities at once, under Housekeeping → Outlier detection
  - "Own threshold" for a selection or all rows of the filter, also to switch entities back on
  - With preview and undo

### Changed

- **Charts**: With "Show values", bars with the value 0 no longer have a number; the tooltip still shows the 0
- **Outlier detection**: When it is set to "Off", the page no longer says "Recommendation: Switched off", which read like advice

### Fixed

- **Import**: Energy meters in MWh keep a precision of 1 Wh; before, they were rounded to 1 kWh, which made hourly values unusable
  - Applies to Home Assistant, InfluxDB and VictoriaMetrics; for new live values, update the integration as well (1.14.0 or later)
  - Statistics that Home Assistant keeps in kWh but shows in MWh are covered too; the import preview now names the unit in which the values arrive
  - Values already stored stay rounded; the manual describes under "Duplicate protection" how to replace them
- **Counter decreases and outliers**: Bad values, resets and the correct values after them are told apart more reliably
  - An outage longer than 30 minutes counts as a bad value if the counter then jumps back to its old reading (up to 24 hours), also across midnight
  - Small outages are recognised as bad values too, if the counter keeps counting meanwhile or returns to exactly its old reading
  - A normal step of the counter before a decrease is no longer called "Spike before"
  - A counter that quickly counts up again after a reset no longer counts as a bad value; the bulk action and the automatic rule no longer mark its values
  - The correct value after a long outage is no longer marked as an outlier
  - If a sensor reports the same bad value several times in a row (e.g. −127 °C), all of them are marked at once
  - The notice gives the correct number of returning decreases; a long outage used to count several times ("36 of 12")
  - For hour to month, the cleanup page also takes the values before and after the period into account
- **Energy dashboard**: Several meters for one role
  - A producer without values in the period no longer sets the savings to 0
  - Under "Long-term", the days after a meter replacement now count too, once the old meter is marked as historic
- **Gap detection**: Bulk action under Housekeeping
  - Changes exactly the entities shown in the popup, even if new measurements finish in the background
  - No longer waits for each entity during a backup or import
  - "Undo" keeps the selected filter
- **CSV import**: Dragging and dropping a file uploads it only once; before, the second upload failed with a server error
- **Compacting**: The preview now always responds
  - In browsers without a month picker, the month can also be typed as 2026-11, 11/2026 or 11.2026; before, nothing happened with some inputs
  - While the preview is being calculated, a note appears and the button is locked
  - Preview and run are much faster for measurements when a sensor reports less often than the target resolution
- **Entity page**: When comparing with bars, the tooltip shows the previous period in the same lighter color as its bars and the legend

## 1.70.1 - 2026-12-20

### Fixed

- **Overview and dashboards**: A nonsensical timestamp in a single entity no longer makes the pages fail with "Internal Server Error"
  - Timestamps outside the years 2000 to 2100 are ignored; where a date would appear, a dash is shown
  - If a single part of the overview fails (a tile, the notice strip), only that part is missing; the reason is in the log
- **Export API**: The entity list no longer fails on a nonsensical timestamp
  - `first` and `last` are then empty, `first_ts` and `last_ts` still show the number, so the entity can be found
- **CSV import**: Rows with a timestamp outside the years 2000 to 2100 are skipped
  - E.g. when milliseconds are read as seconds; before, this created values in the far future
- **Storage**: A damaged or nonsensical timestamp in the data no longer spreads
  - A damaged line in the hot buffer is skipped instead of being merged with the next one; a complete line behind it is kept
  - The storage check and the index ignore timestamps after 2100; an entity's range is repaired at the next start, with a note in the log
  - Monthly summaries (counters, switches, states) skip such rows; before, archiving a month could fail or hang
  - Adding a value by hand is refused for a time before the year 2000

## 1.70.0 - 2026-12-18

### Important

- **After the update**: averages and counter summaries are recalculated in the background
  - Measurement averages are now taken by duration, so older averages can change (see Changed)
  - About 40 minutes for 80 measurements; until then old and new months stand side by side
  - Counter summaries are rebuilt and read from the raw values until then; the raw values stay unchanged
- **Integration**: update the Zeitarchiv integration as well; outages only stay out of the averages with its new version

### New

- **Charts**: zoom into a time span on the chart page, in the tile popup and on the entity page
  - Ctrl + mouse wheel, Shift + drag, or two fingers on a phone; the chip with the shown span resets it
  - Offered where there is something to enlarge (more than 200 drawn points, e.g. resolution "Auto")
  - Automatic refresh pauses while a selection is shown
  - Zooming in loads finer values for the shown span, down to the stored raw values (measurements drawn as a line; counters and switches keep their buckets)
- **Energy dashboard**: a link in Home Assistant can open the energy dashboard or the energy report at a certain year, month or day (see the user guide)
- **API for other integrations**: other integrations in Home Assistant can read energy values (see the API reference)
  - The monthly values of the energy dashboard, so they can show older years
  - The energy of single counters per hour, day, month or year, e.g. a wallbox, up to 16 counters per query
  - Each counter names its rule and whether it came from the hourly summary; the gap list can be left out
  - A second query waits up to 5 seconds instead of being refused at once
  - **Connection**: Settings → Connection lists who reads through the integration since the app started
    - Lovelace card, AI access, other integrations by name (e.g. Home Energy Center) and the integration itself
    - With the last request and how often the app was busy or a request failed
- **Export API**: scripts and Grafana (Infinity) can read the archive (see the API reference)
  - **API access (read-only)**: a second token that can only read, under Settings → Connection
    - Works for the connection test and the export, never writes, not the card, AI access or the integration’s energy values
    - Its own selection of shared entities; people and device trackers excluded by default
    - Off by default; can be shown and copied like the API token, regenerated or removed
  - Entity list with kind, unit and time span; values raw, per minute (1, 5, 15), hour, day or month for measurements, counters, switches and states
  - Times with offset, long queries in parts, and a marker up to which values are final
  - One row per value, or one column per entity for tables and spreadsheets
  - OpenAPI description for Postman and other tools; "Try the API" under API access (read-only)
  - Examples for curl, Python and Grafana with the addresses of your system

### Changed

- **Averages**: measurements are averaged by duration, like in Home Assistant; older averages can change because of this
  - Example: 422 W for five minutes, then off, gives an hourly average of about 35 W instead of 211 W
  - An hour without a report shows the last value; outages do not count once the integration reports them
  - Min and max only come from values reported in the period
  - Older months are recalculated in the background after the update, the raw values stay unchanged
    - One entity every 30 seconds, e.g. about 40 minutes for 80 measurements
    - Until it is done, old and new months stand side by side, so the same sensor can show slightly different averages
  - Also applies to resolution, compaction, CSV export and the AI assistant; counters, switches and states stay as they were
- **Counters**: counters with the state class "total_increasing" now count resets and small drops like Home Assistant
  - Single hours can be negative; existing summaries are rebuilt in the background
  - With decimal places "Automatic", the value change filter never rounds energy counters coarser than 1 Wh, so a counter in MWh stores every change from 1 Wh instead of only from 1 kWh
- **Energy dashboard**: "Take from Home Assistant" shows a proposal first
  - Before → new for each entry, choose with checkboxes; nothing changes until you confirm
  - Also offers to replace grid import or feed-in if Home Assistant uses another counter, and lists uncertain entries (both not ticked)
  - Entries taken over are marked and can be undone
- **Backup**: if the SQLite check fails, the error message and log now say what SQLite found
- **Dashboards**: the buttons next to the date in the period navigation are labelled "±1 day", "±1 week", "±1 month" and "±1 year"
  - They set how far ‹ and › jump; the labels now say so
- **Settings**: Diagnostics, chart options, AI access and API access (read-only) are collapsed by default
  - The header shows the status, e.g. on/off, last use or number of entities
- **Housekeeper**: the outlier and gap tables start with the filter "Enabled"
  - "All" and "Switched off" are still there
  - "Set for all" without a filter now only affects enabled entities
- **Tables**: blank rows are easier to recognise
  - The editor shows "Blank row" instead of "Separator line"
  - In a swapped table it becomes an empty column
- **Archiving**: the note on the compaction target now says that it only takes effect later

### Fixed

- **Tables**
  - "Current value" now shows the last measured value in every period
    - Before, it was an average of the last interval, so the same sensor could show different numbers in Today, Week and Year
    - Affects measurement sensors; counters and switches stay as they were
  - "Σ Switch-ons" shows a plain whole number
    - No unit "switch-ons" any more, and no "11,0" when the column has fixed decimals
- **Charts**: with "Show values", numbers on narrow bar charts no longer run into each other
  - If a number is wider than its bar, every second one sits one line higher; wide charts stay as they are
- **Weather dashboard**: the rain tile no longer shows "0.0 mm · 0 min" next to "last rain on …" when nothing fell today
  - Minutes are written "Min." throughout the weather dashboard, so they are not mistaken for "mm"
- **Switches**: a switch that has been on since before the start of a period counts from the start of the period
  - Before, "rain minutes" of today showed 0 after midnight if the sensor had not changed since the evening

## 1.64.0 - 2026-12-12

### New

- **Energy report**: the monthly report per consumer can be called a charging report or a consumption report
  - So it also fits heating or hot water; the consumer's name is the large heading
  - Suggested from the name when switched on (wallbox, car → charging report); existing reports stay charging reports
- **Energy dashboard**: "Week" period between day and month
  - Calendar week Monday to Sunday, title with week number and dates, comparison with the previous week
  - Load profile of the chosen week, anomalies against the three weeks before
  - Tile popups switch between 7 daily and 168 hourly values; storage shows the state of charge per hour
  - Also in the Lovelace card (shares, key figures, storage with the hourly state-of-charge curve, load profile of the selected week) and for the AI assistant
- **Energy dashboard**: "Daily overview" card with the day calendar from the monthly report
  - Power yield and consumption per day, strongest and weakest day marked
  - In the Month and Day views; in "Day" the shown day is outlined
  - Clicking a day shows both values, "Open day view" jumps to that day
  - Can be switched off in the setup under "Visible tiles"
- **Dashboards**: copy or move value tiles to another dashboard
  - Two icons at the top of the tile settings (copy, move); pick the target dashboard and section
  - The tile keeps all its settings and is added at the end of the section

### Changed

- **Energy report**: the report button in the energy dashboard is now there for every period
  - Hour, day and week open the monthly report of that month
  - The report has its own period bar (Month | Year, ‹ ›) above it, not printed; "← Energy dashboard" returns to where you came from
- **Energy dashboard**: Cost per consumer is now labeled "Grid price" and can be switched off
  - Calculated as consumption × grid import price, as if everything came from the grid; a footnote says so and shows what was actually paid for grid import
  - One switch in the setup under "Costs" applies to the dashboard, the energy report and the AI assistant, replacing the report option "Cost column"
- **Weather dashboard**: "Precipitation since the start of the year" split into two parts, one above the other
  - The total with previous years and Ø on top, the daily values with their own scale below
  - The daily bars are much taller and no longer cover any line
  - Both parts can be hidden separately in the setup under "Display"
- **Energy dashboard**: the current battery level now sits in the row next to the forecast instead of in the "Self-sufficiency &amp; storage" card
- **Energy report**: printout without a header, title and page number are in the footer; Chrome no longer prints its own header on the first page either
- **Day calendar**: in dark mode the cells keep their hue and only get lighter or darker instead of turning brownish
- **Energy report**: monthly charts show days instead of weeks
  - One narrow bar per day, the comparison month only appears as an average line
  - New below: generation and consumption as a running total, with the comparison month up to the same day
  - If the comparison month is only partly recorded, the comparison line and the running total are left out
- **Energy report**: more configurable
  - Each section can be switched on or off on its own and sorted by drag and drop or with arrows; costs and CO₂ are separate sections
  - The "Energy report" card in the setup starts collapsed and shows how many sections are active
  - Comparison "None" leaves out comparisons in the monthly and yearly report
  - Sub-options: running total, storage per day, cost column for consumers
  - The report no longer depends on the dashboard tiles; existing settings are carried over
- **Polish**: "Samowystarczalność" instead of "Autarkia" for self-sufficiency, as is common in Polish

### Fixed

- **InfluxDB import**: data in an additional retention policy is now found when a continuous query condensed it
  - e.g. `mean(value) AS mean_value` or grouped only by `entity_id`; previously "Check availability" showed no data
  - With "All retention policies", condensed data is only used before the raw data starts, so counters don't jump back and forth

## 1.63.0 - 2026-12-06

### New

- **Languages**: French, Spanish, Portuguese (Portugal), Polish, Dutch and Italian as a beta
  - Machine-translated and marked "(Beta)" in the language selection; English fills any gaps
  - Matching number and date formats (1.234,5 · 07/10/2026, Polish 07.10.2026, Dutch 07-10-2026 and €1.234,56); "Automatic" picks language and format from the browser
  - Plural forms follow the language, e.g. French "0 entité", Polish "2 pliki" / "5 plików"
  - The app options in Home Assistant (time zone, demo mode, WebDAV password) are translated as well

- **Energy report**: clearer, with selectable sections
  - Key figures as tiles showing the change against the comparison, self-sufficiency and self-consumption with fill bars; tables with share bars
  - Compare with "Previous month", "Same month last year" or "Both"; if the comparison month was only partly recorded, a note replaces a misleading percentage
  - Charts with axes, grid lines and a more distinct comparison period
  - Producer table with specific yield (kWh/kWp) from the system size
  - New setup card "Energy report": switch "Summary", "Day calendar", "Storage in detail" (full cycles, state of charge, days full/empty) and further sections on or off
  - Printouts always use the light design, with title and "Page x of y" in header and footer (Chrome and Edge)
  - Also readable on a phone; the report button now shows up there in the energy dashboard too

- **Energy**: "Charging report" per wallbox or consumer
  - One-month printable sheet with the energy charged per day
  - Optionally with an amount (fixed price per kWh or the grid price from the cost analysis); with "Supplied by"/"Charged by" a signature line is added
  - Set up in the consumer dialog under "Create charging report"

- **Tables**: display "Duration (hh:mm)" for rows in hours
  - Hours keep counting past 24 instead of turning into days, e.g. "36:15" instead of "01 12:15"
  - Selectable next to "Duration (DD hh:mm)" in the row options under "Display"

- **Energy**: Polish złoty (zł) as a currency
  - Selectable in the settings and picked up automatically when Home Assistant is set to PLN
  - Fixed prices in gr/kWh, standing charge in zł/month; price entities in gr/kWh are recognised

### Fixed

- **Charts**: legend entries tell screen readers whether a series is shown

## 1.62.0 - 2026-12-05

### New

- **Counter decreases**: detect and mark spikes made of several values that were too high
  - If several values before a decrease were too high, the assessment now reads "Spike before" instead of "Probably a reset" and names how many
  - New button "Mark values before" in Housekeeping and in the cleanup view: it marks only the values that were too high, and the decrease then disappears on its own
  - If the reading was too high for longer, the assessment reads "Reading too high for longer before", with a "View period" link
  - This only counts as a spike after a clear jump upwards; an ordinary reset stays "Probably a reset"
- **Tables**: period type "Quarter" for columns
  - With offset in quarters and year-over-year comparison like the other periods
  - Until now the `{quarter}` placeholder only showed the quarter of the month, while the value was still the month
- **Tables**: "Swap axes" under Display → Layout
  - Periods become rows and values become columns, so small tables fit next to a chart
  - Applies to the table page, dashboard tiles, the Lovelace card and the CSV export; formulas and sums work as before
- **Statistics**: section "Largest entities"
  - The ten entities using the most storage, switchable to the most records
  - With their share of the archive as a bar and "Avg. per record"; a click opens the entity

### Changed

- **Selection & history**: rebuilt
  - The selection assistant is a button in the tab row instead of a banner
  - "Ways into the archive" shows the origins as cards with a count; a click filters the table
  - The history is a collapsible strip with the latest change, and the table uses the full width
  - Search is live, the category is picked from a menu; the bar for several rows only appears once something is marked
- **Selection assistant**: topic tiles with a large number, all the same height
- **Wide layout**: more pages use the full width
  - CSV export: all twelve months in one row, preview next to the options, and an extra "Data range" column in the entity list
  - Backup / Restore: backups on the left, history and rollbacks on the right
  - Log: both settings side by side, the log grows with the window height
  - Restore, Edit dashboard and the selection assistant
- **Statistics**
  - With wide layout, "By type" and "By resolution" sit side by side; key figures, growth and storage usage use the full width
  - Index details: with wide layout, the tables sit two by two on large screens
  - Storage usage loads faster and adds up to the "Size" tile (up to one hour old); the tile now says "excluding backups and index"
  - "Growth over time" shows one point per day for "Year" and "Total"
- **Backup**
  - "Number to keep" and "Max. age" also apply without a new backup: old backups are cleaned up hourly, and a lowered count takes effect within the hour
  - The newest backup is always kept, even if it is older than "Max. age"
  - The run history shows up to 100 runs instead of 10, durations are readable ("15 min"), and the page loads faster
- **CSV export**: the row estimate in the assistant is much faster
- **Log**: automatic refresh pauses while the tab is hidden; a selected line stays selected as long as nothing new arrives

### Fixed

- **Statistics**
  - Switching to a period with too little data left the previous history in place; a note is shown instead
  - Times in the growth chart use the server's time zone and the configured format
  - The links in the storage table use the accent colour, and the subtitle no longer promises a breakdown by retention
- **Sort arrows**: the backup list, reports, the sort menu of the card view and the long-term energy comparison now show the direction like all other tables (↓ ascending, ↑ descending)
- **Backup**: the triggers in the run history are translated, and "Check" keeps the sorting and page of the backup list
- **Log**: the filters keep their label after a selection ("Level: Warnings"), and when falling back to the local buffer the reason is shown
- **CSV export**: the selection column was wider than needed, and the hint on a disabled download did not appear

## 1.61.0 - 2026-12-03

### New

- **InfluxDB import**: counters that reset daily, monthly or yearly
  - The preview asks for the reset cycle of each counter and suggests one
  - The import adds the 0 at the start of each period so consumption is right; running totals stay unchanged

### Fixed

- **Search** on Charts, Tables and Dashboards: cards that don't match are now hidden
- **Failed loads**
  - Energy dashboard, weather dashboard, dashboard tiles, entity list and CSV export show an error with “Try again” instead of staying empty, reporting “no values” or hanging on “Loading …”
- **Phone and tablet**
  - Entity titles, long chart and table names and the “Import mode” choice fit the screen
  - The entity lists in import no longer scroll sideways
  - Larger touch targets for small controls
- **Keyboard and screen readers**
  - Tooltips, “Favorites only” and the trend rings in the energy dashboard work with the keyboard
  - Menus close with Escape and when tabbing on; focus is kept in the mobile menu and when sorting and paging
  - Skip link to the content, a heading on the overview, named checkboxes in import and an announced entity picker in charts
- **Appearance**
  - Secondary text and the warning colour have more contrast (all colour schemes)
  - Tooltips no longer cause sideways scrolling and stay inside the window
  - Unknown addresses show a page with a link to the overview instead of raw data
- **Weather dashboard**: for heating meters that are read by hand, the time of the reading counts; a reading in the evening of the last day of the month belongs to the current month
- **InfluxDB import**: long entity IDs wrap in preview and result; “1 domain” instead of “1 domains”

## 1.60.0 - 2026-12-01

### New

- **Weather dashboard**: heating meters that are read by hand (for example once a month)
  - New “Recording” choice in the “Heating meter” dialog: “Continuous” or “Read manually”
  - The consumption between two readings applies to all days in between; degree days count every day, not only the reading days
  - A reading on the first of the month counts towards the previous month; the monthly table shows the reading periods in a tooltip
  - The “Heating” tab shows one point per reading period and the number of readings; manually read meters stand on their own, separate from the continuous ones
  - If more than two months lie between two readings, a note below the monthly table names this gap
- **Housekeeping**: filters and recommendations for outliers and gap detection
  - Chips above the table filter by assessment (too sensitive, not suitable, could be finer, fits, switched off, no recommendation yet) and show the count
  - Outliers: “Could be finer” and “Could be coarser” replace “Fits” when the recommendation differs from the current level
  - Outliers: “Apply” is offered on every row whose recommendation differs, not only on “Too sensitive”
  - “Apply recommendations” acts on the rows of the selected filter; the preview and “Undo” stay
- **Import**
  - CSV import: optional period (from – to), so that only the values of a gap are imported
- **Appearance**: with wide layout, the data quality page and an entity's pages (History, Edit values, Configuration) also use the full width
- **InfluxDB import**: choose the retention policy
  - New “Retention policy” field: server default, a single policy or all; “Check connection” fills the list
  - Until now the import read only the default policy; long-term data in another policy is no longer hidden

- **Counter decreases**: new setting “Report only bad values” for counters that reset at arbitrary times
  - Resets count as normal and are no longer reported
  - Bad values, spikes and open decreases are still reported; “Mark bad values automatically” stays available
  - Housekeeping offers the setting on rows rated “Probably a reset” and lists these counters separately

- **Charts**: thresholds per series, for example for a temperature history with target and limit values
  - “Thresholds” button for each entity under “Selected”: up to six values with color, line style (dashed, dotted, solid, off) and label
  - “Range below” colors the range down to the next threshold, “Range above the highest” the one above
  - “Color the curve” draws the curve in the color of the threshold for each range; the legend dot then shows the colors as a gradient
  - Single thresholds can be hidden; if one lies outside the visible range, a note appears below the chart
  - Dashboard tiles and the Lovelace card show the thresholds too, without labels
- **Tips**: Seven new tips in the message center, including the Lovelace card, the history popup of tiles, line and bars per series and “Fill archive gaps”

### Changed

- **Switches**: duration and count in charts and tables
  - Charts: “Count, duration in the legend” draws only the count; the duration (average and total) appears in its own legend row, without a second axis
  - Tables: the on-time of a switch shows as a time (“18m”) instead of a bare number of seconds
  - “1 switch-on” instead of “1 switch-ons”
- **Weather dashboard**: the hint on “Weather condition” explains that it changes the wording of the weather summary and has no display of its own

- **Weather dashboard**: snowfall days use the rain sensor when one is assigned
  - Snow only counts while the “Rain (on/off)” sensor is on, so a weather service reporting snow without any precipitation no longer makes a snowfall day
  - Without that sensor, the weather condition alone decides, as before
- **Weather dashboard**: hours with rain no longer count as sunshine
  - With a “Rain (on/off)” sensor assigned, an hour in which it was on for more than 30 minutes is no sun hour, however bright it was
  - Affects sun hours, the sun class of the day (sunny, mixed, overcast), characteristic days and records; earlier values change retroactively
  - Without that sensor nothing changes
- **Charts**: the legend settings have their own “Legend” menu next to “Compare”
  - “Statistics in legend”, the figures, “Legend style” and “Legend size” moved there from “Options”
  - Applies to the chart editor and to an entity's history

### Fixed

- **Value change filter**: the keep-alive now also works for entities that send nothing for days
  - The last value is written again once the keep-alive has expired, so tables show the unchanged reading instead of “–”
  - “Last received” and gap detection keep showing real reception
- **Import**: CSV and Symcon import show the rows added with “Fill archive gaps” in the preview and the result, instead of “0 records imported”
- **Entities**: the list keeps its sort order when you change page, rows per page, search or filters, and when you come back from an entity
- **Data cleanup**: choosing the year or month in the calendar no longer closes the popup
- **Confirmation dialogs**: long entity IDs wrap instead of being cut off
- **Archive**: months are stored in time order
  - Day and hour views, switch durations and gap detection could be wrong for months that were archived out of order; a check at start repairs existing archives
  - Compacting keeps a counter's real timestamps, so the consumption of the last window no longer moves to the next day or hour (months compacted earlier stay as they are), and keeps the reading before every reset
- **Data safety**
  - “Reset with backup first” deletes only after the backup is confirmed to exist
  - An interrupted partial restore is rolled back at the next start; leftover temporary folders are removed
  - Readings with a timestamp more than 15 minutes in the future are discarded; a single one could hide the whole current month
  - A damaged entity no longer stops rotation, closing of resolution windows or automatic compaction for the others
  - A half-written last line in a data file no longer fuses with the next reading
- **Energy dashboard**: current month and year
  - Yearly report and trend popups show the whole month instead of the last day
  - “Strongest and weakest day” no longer counts hours of today as days; the detail bars no longer mix in the previous month
  - Cost gaps of the self-used PV power no longer show up as a missing grid price; the average charge level is weighted by time
  - Invalid numbers (“nan”, “inf”) in the setup are rejected
- **Imports**
  - Forms with more than 1000 fields work (many entities or Symcon variables)
  - Home Assistant and VictoriaMetrics import fetch and write in batches, so long histories of many entities no longer exhaust memory
  - An unexpected error on one entity or variable no longer takes the others with it; a cancel no longer leaves the preview empty; InfluxDB shows a message after a cancel between two entities
  - Symcon upload shows errors such as a full disk; imports no longer block live recording for their whole duration
  - Passwords in an InfluxDB or VictoriaMetrics address no longer end up in the import report
- **Notices**
  - Muted notices stay muted in Home Assistant, whatever language the request uses
  - “Retention configured but not active” no longer shows while the schedule is on; “Backup not responding” can be muted
  - With restricted AI access, notices that name entities are no longer passed on; the owner's notes are not sent while access is off
- **Performance**: the notice list is cached briefly, the backup progress no longer scans the data folder twice a second, and a paused CSV download no longer holds up recording
- **Weather dashboard**: precipitation per month counts dry sections as 0 with a rain sensor; the heating tab works with sensors in °F or K; inch counters keep their unit; the data check respects a custom period
- **Charts and tables**
  - The entity page shows a load error with retry instead of an empty chart when the server answers with an error
  - Rolling year or decade no longer fails on 29 February; absurdly large period offsets answer with an error message
  - Table formulas stay valid after switching the number format (comma or point); from the 27th row on, rows get no letter instead of starting again at A
  - Numbers from 1000 on are no longer rounded in front of the decimal point (123 456 stayed “123 500”); applies to the Lovelace card as well
  - Charts without data lose their old legend; saving a new chart, table or dashboard cannot create it twice
- **Demo**: “Add” keeps the weather and appliance cycles of an existing day instead of rolling them again
- **AI assistant**
  - Data coverage of counters over a short period is calculated correctly (it never exceeded 0.2)
  - Saving the settings is all-or-nothing, and unchanged values no longer count as a new configuration
- **Accessibility**: drop-down pickers announce their state to screen readers; the mobile menu closes with Escape and takes focus when opened
- **CSV export**: with hourly or minute resolution, the repeated hour at the autumn clock change is no longer merged into one value
- **Clock change in autumn**: switches and states are no longer counted too long during the repeated hour; both hours appear as separate bars
- **Entity migration**: a previous month that has not been archived yet (in the first days of a month) is included in the migration, the export and the previews; deleting the source no longer loses it
- **Entity migration (continued)**: the minimum and maximum values of compacted data are carried over as well
- **Backup**: deleted points, compacted months and state texts in a backup always match the files of the same entity, even when data changes while the backup runs
- **Backup check**: verifying a backup no longer leaves small temporary files in the backup folder
- **Retention**: an interruption while old data is removed no longer leaves orphaned rollup rows behind; the next run finishes the job
- **Responsiveness**: settings and row actions (delete, undo, preview) no longer hold up recording or the health check while the database is busy
- **WebDAV backup target**: “Test connection” only sends the password to a saved address or to an https address with certificate check; other addresses have to be saved first
- **Weather dashboard comparisons**
  - “Currently dry” keeps counting across New Year instead of starting again on 1 January
  - The previous-year column “up to now” no longer counts one day more in the evening
  - The day column compares exactly one day with one day around 29 February
  - The daily-course summary leaves out the unfinished current day when comparing
- **Imports**
  - A custom period covers whole calendar days in the local time zone (the first hour of the first day used to be missing)
  - The history range of the VictoriaMetrics and InfluxDB imports names its limit of 10 years
  - Leftover upload files after a crash are removed on start
  - While an import or a preview runs, recording of other entities is no longer held up; only the entity being checked is locked briefly
- **Energy dashboard**
  - Costs per consumer follow the device, not its name: two devices with the same name no longer show the same costs
  - The daily load profile puts every hour in its own column; an outage no longer shifts the later hours
- **Translations**: a few remaining German texts in import errors, the energy dashboard checks, the log source and the demo are translated; labels with an apostrophe no longer break drop-down selections

## 1.58.0 - 2026-11-27

### New

- **Appearance**: With wide layout, the energy and weather dashboard use the full
  width instead of stopping at 1440 px
- **Weather dashboard**: heating curve on the “Heating” tab
  - New optional assignment “Flow temperature” in the Heating setup
  - A “Flow temperature” chip above the scatter chart switches it to the daily mean of the flow temperature against the outdoor temperature
- **Weather dashboard**: new optional assignment “Weather condition”
  - A weather entity or a sensor with the same values (rainy, snowy, …) tells whether it rains, snows, or hails
  - The summary and the rain tile then say “Snow”, “Sleet”, or “Hail” instead of “Rain”
  - Without it, at or below 1 °C they say “Precipitation”, since an on/off rain sensor cannot tell rain from snow
  - The “Long-term” tab counts snowfall days, lists each snow season (first and last snow, days, longest streak), and adds snow records; only days since the weather condition is archived are counted, earlier days after importing its history from Home Assistant
  - With a precipitation assignment, the table also shows the precipitation of those days (water equivalent, not snow depth)
- **Weather and energy dashboard**: column highlighting in the comparison table
  - Setting "Column highlighting" in the setup of each dashboard: off, alternating pairs (default), main columns, or own selection
  - With own selection, periods are marked with a star in the "Columns" menu; the selection is stored per browser
- **Tables**: duration format per row
  - Hours can be shown as "DD hh:mm" (setting "Automatic" or "Duration" per entity, group, and formula row)
  - Display only: values and totals stay in hours
- **Switches**: number of switch-ons
  - Choose “Duration”, “Count”, or “Both” per switch on the entity page and per series in the chart editor; “Both” draws the duration as bars and the count as a line on a second axis
  - The display mode of the entity is the default for charts, tiles, and the Lovelace card
  - Tables: new row option “Σ Switch-ons”
  - Months already in the archive are counted afterwards, automatically after the update or with “Recalculate from the archive” in the entity settings; until then a period shows that the count is not recorded yet

### Changed

- **Entities list**: the filter menu shows its options as chips instead of tick lists
  - One row per group (type, category, room, unit) instead of three long columns, and the menu no longer scrolls inside itself
  - The footer of the menu shows the number of matches while you choose
  - New “Reset” in the menu header; the hint on OR/AND combination sits behind the ⓘ
  - A selected unit can be unselected by clicking it again (the “All units” row is gone)
- **CSV export**: step 1 uses the same filter menu as the entities list instead of three separate drop-downs (type, category, unit), with chips, “Reset” and the number of matches
- **Imports**: the filter menu of the import tables (Home Assistant, VictoriaMetrics, InfluxDB) looks like the one in the entities list: chips, “Reset” and the number of matches
- **Tables**: notes in brackets after the row name (e.g. "(from 60 % of clear sky)") appear in a second line; the first column can be narrower
- **Energy dashboard**: fixed prices (grid, feed-in, self-consumption) are entered in cents; a value below 1 now shows a hint with a one-click correction (e.g. 0.0764 instead of 7.64)
- **Charts**: “Donut” can only be chosen with at least two entities; with a single value it was a full ring without information (state entities still work with one)
  - A single on/off entity is the exception: its donut splits the period into “On” and “Off” (also in tiles and the Lovelace card)
  - The donut shows a value in the middle: the total (or the on-time of an on/off entity, or the largest state of a state entity), and the value of a slice while hovering it; in tiles and the Lovelace card only when there is room for it
- **Edit values**: the columns can be sorted
  - “Value”: a click sorts descending (shifted digits come first), a second one ascending (zeros come first), a third one back to time order
  - “Timestamp”: switches between newest and oldest first
  - “Status”: rows with findings first, then rows without findings first, then back to time order
  - The sort applies together with the filter and the period and is kept after marking values
  - With “Year” and “All”, the first 5,000 values of the order are reachable; a note says so
- **Counter decreases**: after a single spike upwards, the good value that follows is no longer shown as “Probably a reset”
  - The assessment reads “Spike before” and names the spike and the earlier level; mark the spike as an outlier
  - On counters, the “Outliers” filter now points out that a falling reading (e.g. a 0) is listed under “Counter decreases”
- **Outliers**: the reason names the next value as well as the previous one
  - The row then shows whether the reading returns to normal afterwards (bad value) or stays high (real jump)

### Fixed

- **Archive**: an empty (0 byte) archive file no longer blocks the rebuild, the consistency check, or the energy dashboard; it is skipped like a missing file
- **CSV import**: “Values are totals per period … store them as a running meter reading” only works for counters
  - With a sensor, switch, or state entity as target the option is greyed out and unticked; before, a sensor would have received summed-up values
  - The check also applies when the form is submitted by other means, per target column
- **Charts**: "Raw values" is saved with the chart again; the switch in the editor no longer jumps back after reopening
- **On/off entities**: bars and lines show durations (e.g. “2h 7m”) instead of bare numbers, whichever display mode is set
  - Applies to the entity page, the chart editor, dashboard tiles, and the Lovelace card
  - The display mode now only applies to the raw 0/1 values (timeline)
  - In the timeline the legend no longer offers “Min”, “Max” and “Ø”, which would only show 0 and 1
- **Charts**: the editor menu no longer shows options that do nothing for the chosen chart type
  - Timeline: “Points”, “Area” and “Line style”
  - Donut of state entities: “Aggregation”
  - Bar charts: “Dynamic Y axis”
  - Durations: “Decimal places”, since durations always show hours and minutes
  - “Orientation” only with at least two entities (with one, “Horizontal” was a single bar); “Rolling” and “Dynamic Y axis” are hidden in the horizontal view
  - Legend “Off”: “Statistics in legend” and “Legend size” are hidden (chart editor and entity page)
  - Entity page: “Decimal places”, “Dynamic Y axis” and “Average line” are hidden for the chart types where they have no effect; for on/off entities “Decimal places” is gone (also in the settings of a value tile), since they show “On”/“Off” or durations
- **Settings**: options that do nothing without their prerequisite are greyed out or hidden, and keep their saved value
  - Table editor: “Align units” and “Smaller units” while units are hidden; “Set comparison columns apart” and “Deviation from comparison” while the table has no comparison column
  - Energy dashboard setup: “Show by group” for the consumer shares while the “Consumer shares” tile is hidden; the “Key day thresholds” while the “Characteristic days” section is unticked
  - Weather dashboard setup: the share-of-clear-sky thresholds without “By sun position” and the “Sun elevation” role, the rain day amount and duration without their sensor role, and the heating thresholds without the “Heating” tab
  - Backup: the time of day is hidden while “Create automatically” is off
  - Archiving: “Default sign of life” is hidden while the default value change filter is off
  - Cleanup: “Minimum age of the mark” is hidden while “Automatic cleanup” is off
  - Compaction: “Minimum age” is hidden while “Automatic compaction” is off
  - Selection assistant: “Also re-sort entities that already have a category” is greyed out while “No category” is chosen
  - Entity settings: “Decimal places” is hidden for on/off and state entities, which have none

## 1.57.0 - 2026-11-24

### New

- **Weather dashboard**
  - Durations in the table (rain minutes, wettest day) get a second line in hours or days and hours
  - On phones the legend of the comparison charts can be collapsed (from five lines)
- **Phones**
  - Import tabs and selection bars with many entries scroll with arrows; legends with many years no longer cover the chart
- **Energy dashboard**
  - Meters in Wh can be assigned to the roles (grid, feed-in, generation, storage, consumers); values are shown in kWh
- **Entities**
  - A changed unit no longer mixes the archive: if an entity reports Wh instead of kWh (or W instead of kW), the new values are converted to the stored unit; other unit changes are reported as a notice
- **Import**
  - CSV and Symcon import: new option “Fill archive gaps” adds only missing timestamps to months that already exist; existing values stay unchanged
  - InfluxDB, VictoriaMetrics, Symcon and Home Assistant import (long-term statistics): the preview points out when the unit of the source (for example Wh) differs from the stored one (for example kWh) and shows the factor
  - Home Assistant and VictoriaMetrics import: a running import can be cancelled; nothing is written if it is cancelled while fetching, and entities already written are kept
  - CSV import: the form shows the stored unit of the target entity, so the file can be prepared in the right unit
  - Home Assistant statistics: fewer connections when fetching, also for the availability check
- **Tables**
  - New row option “In Σ column” (Automatic, Yes, No)
    - “Yes” adds up the cell values of the row, also for measurements and formulas; “No” leaves the row out

### Fixed

- **Weather dashboard**: on the iPhone the room selection no longer shows gaps between the floor and the room chips
- **Archive**: robustness
  - A failing entity no longer stops the repair of the rollup files for the others; errors are logged per entity
  - Old open ingest claims (older than 7 days) are discarded instead of being reported at every start
- **Tables**
  - Missing values are no longer calculated as 0: a period without data shows “–”, and formulas that use it stay empty instead of showing a made-up result
    - Counters without data in a period now show “–” instead of 0; real zeros stay 0

## 1.56.0 - 2026-11-20

### New

- **Weather dashboard**
  - Precipitation: the tab is built like Temperature & Climate and Wind & Sun
    - “Today” tiles, a reference-day bar, “Precipitation compared” (7 days, 30 days, 12 months or a custom period, against the previous period or the previous year)
    - New hourly values for one day, as amount or as duration in minutes per hour
    - Daily bars in the annual chart are fully opaque and wider; the right axis shows its unit
  - Heating in m³
    - A gas meter in m³ is no longer counted as kWh; with only gas meters the tab calculates and labels everything in m³
    - With meters in Wh, kWh or MWh, gas meters stay out with a note
- **Dashboard**
  - “Align legends”: cards that start in the same row get legends of the same height, so the charts end at the same level; new dashboards start with it switched on, existing ones stay unchanged
  - The edit form is a card with the groups “Layout” and “Behaviour”; Delete, Cancel and Save sit at the right

### Changed

- **Charts**: shares (%) next to bars without a stack
  - The axis stays absolute; the segments show their share of the stack, the total stands above the bar
  - A pure stack without neighbours is still drawn from 0 to 100 %

### Fixed

- **Weather dashboard**: refinements
  - Room lines are drawn in their colour again instead of black
  - The gap above the legend no longer grows large when the chart was hidden
  - On phones the room tiles show the floor below the room name; large values are smaller; the heating-period selection wraps instead of overflowing
  - “Share per meter” on the Heating tab always shows all meters, also when one is switched off above
  - The text “last rain” says “on 17.11. at 23:52” instead of “at” when it did not rain on the same day
- **Energy dashboard**: the legend of the annual balance no longer covers the “kWh” unit on phones, also with several producers
- **Tab rows**: wide tab rows and the Settings/Housekeeping menu show arrows when tabs are hidden at the edge; a tap scrolls further, the active tab is centred on load
- **Import**: Table on the Home Assistant tab
  - After an import the table now updates right away (“Last import”, status), no page reload needed
  - A previous dry-run result no longer stays in the “Status” column after importing
  - The “Available” column no longer overlaps “Status” with long date ranges
- **Migration**: counters
  - Overlapping values of the source are no longer interleaved with a running target counter; from the first value of the target on, only the target counts, the preview warns about it
  - This removes inflated consumption on the day of the switch
- **Archive**: robustness after a crash or power failure
  - Archive files and backup ZIPs are written to disk before they are renamed
  - Empty rollup files are rebuilt from the archive at startup
  - Null bytes in the hot buffer no longer make a row unreadable

## 1.55.0 - 2026-11-17

### New

- **Entities**: filter
  - A “Filter” menu replaces the four selection fields for type, category, room and unit
  - The chosen values appear as tags below the bar; remove them one by one or with “Reset all filters”
- **Charts**: appearance per series
  - Average line “Rolling only”: shows only the smoothed line, the raw line is hidden (the tooltip still gives the real values)
  - “In legend” chip per series: switched off, the series stays in the chart and the tooltip but no longer appears in the legend and statistics
- **Import**: Table on the Home Assistant tab
  - New columns “Category” and “Room” (only if categories or rooms exist), “Status”, “Last import” and “Import mode”; the columns can be shown, hidden and sorted via “Columns”, the choice is remembered per browser
  - “Last import” covers every kind of import; entities that were never imported can be found with “never” and the filter “Never imported”
  - The preview (dry run) writes its result into the table: importable, complete, no data or error; filters and a legend sit above and below the table
  - The previous detailed list stays below the table, collapsed as “Preview details”
  - “Check availability” without a marked entity checks all listed entities and fills “Status” (“Data available” or “No data”); new “Mark all filtered” button; filter chips can be combined (e.g. “Never imported” and “Data available”); search, filter and sorting survive a check
  - The preview runs in the background with a progress display
- **Import**: Filters
  - The “Selection” menu filters the Home Assistant, VictoriaMetrics and InfluxDB tables by category, room and type; chosen values appear as tags that can be removed one by one
  - New state filters: “Not imported for over 30 days”, “Not supported” and “Marked” (Home Assistant), “Data available”, “No data” and “Marked” (VictoriaMetrics, InfluxDB)
  - Symcon: “Not mapped”, “Mapped”, “Unit differs”, “Without name” and “Marked” show what is still to do in the mapping
- **Import**: Cancelling checks
  - “Check availability” (Home Assistant, VictoriaMetrics, InfluxDB) can be cancelled while it runs
- **Import**: Wide layout
  - The Import page follows the “Wide layout” setting; the columns of the import tables share the width evenly
- **Import**: Symcon, VictoriaMetrics and InfluxDB tables
  - Columns can be sorted by clicking the heading
  - VictoriaMetrics and InfluxDB also show “Category” and “Room” (only if categories or rooms exist) and “Last import”, with the filter “Never imported” and the button “Mark all filtered”
  - “Check availability” also works without a marked entity (VictoriaMetrics, InfluxDB) and then checks all listed ones
  - “Check connection” can be cancelled, e.g. after a typo in the address

### Changed

- **Weather dashboard**: refinements
  - Room selection: the floor name no longer wraps, and there are no large gaps on phones
  - Comparison charts keep their drawing area, even when the legend has several rows
  - Room tiles show only the icon on phones, the values sit on one line
  - With more than eight rooms there are further shades, so no colour appears twice
  - The range selection wraps on phones
  - Coming from the weather dashboard, only the link back to it is shown
- **Import**: Tabs
  - New order: Home Assistant, Symcon, VictoriaMetrics, InfluxDB, CSV file, Reports; Home Assistant opens first
  - InfluxDB is no longer marked as experimental

### Fixed

- **Compacting**: Value at a month boundary
  - The last window of a month (e.g. 31.12. 23:55–24:00) was stamped with the start of the next month and could not be shown, corrected or deleted in "Edit values" while still counting in monthly and hourly values
  - It now stays inside its month (23:59:59); existing data is repaired automatically on start

## 1.54.0 - 2026-11-16

### New

- **Gap detection**: Recommendation for the threshold
  - The configuration page shows the recommended level and an assessment below the threshold field (too sensitive, fits, could be finer, not suitable); the recommendation is available after 14 days of observation
  - Housekeeping → Gap detection lists all entities with method, threshold, gaps found and assessment
  - Recommendations can be applied one by one, by selection or all at once; for several entities at once a custom threshold also works
  - A popup first shows the breakdown and the affected entities, afterwards there is “Undo”
- **Outlier detection**: Recommendation for the threshold
  - The assessment counts borderline cases, i.e. flags that disappear with the next coarser setting; real errors such as shifted digits do not count against the threshold
  - Below the threshold field and in Housekeeping → Outliers each entity shows its assessment (too sensitive, fits, not suitable, barely effective, off) with the borderline cases per level
  - Housekeeping → Outliers replaces the list of entities above 1 % rate with this overview, with filters, bulk action, popup and “Undo”
  - Only “too sensitive” is applied; “Off” is never recommended
  - The notice “Outlier detection marks an unusual amount” counts too-sensitive and not-suitable entities
  - After the update Zeitarchiv measures every entity once more, which takes a while with large histories
- **Weather dashboard**
  - “Daily course compared” card in the overview
    - Temperature, precipitation or hours of sunshine per day for 7 days, 30 days, 12 months or a custom period (up to ten years)
    - Comparison with the previous period or the same period last year as a dashed line, or none; one line sums it up
    - From about two months on the card shows weekly values
    - Can be shown or hidden in the card selection
  - Periods on “Wind & sun”
    - “PV and brightness”: 7, 14 or 30 days or a custom period (up to three months)
    - The hourly chart shows either the selected day or the average over the period; the tooltip gives yield and expectation in kWh
    - “The last days compared”: 7, 14 or 30 days
- **Value change filter**: The sign of life is adjustable
  - 1, 3, 6, 12 or 24 hours, per entity (with an active filter) and as a default under Settings → Archiving; previously fixed at 6 hours
  - Gap detection gains a “3 hours” level for it; “1 day” is now called “24 hours”
- **Entities**: Rooms from Home Assistant in the entity list
  - New column “Room” (via “Columns”) and a “Room” filter with “No room”; the floor shows as a tooltip
  - The room also shows below the title of an entity’s pages
  - Rooms are read only; change them in Home Assistant
  - Needs the integration (it passes the rooms on); without it there is no column and no filter
- **Import**: The InfluxDB import splits large entities into sections automatically
  - Entities with more than 10 million values are no longer rejected; splitting them by hand is no longer needed
  - New “Cancel” button in the progress display
  - The import only holds the interface up briefly per section
- **Data quality**
  - Measure again
    - “Measure again” in the status line, the selection bar and each row refreshes the numbers right away instead of waiting for the next automatic measurement
    - The status line shows the progress while it runs
  - Choose which kinds of findings trigger the “New findings in data quality” notice
    - Settings → Notices; gaps are off by default
    - The data quality page still shows everything

### Changed

- **Weather dashboard**
  - “Daylight” on “Wind & sun” consists of three cards
    - “Daylight”, “The last days compared” and “Day length over the year” each have their own heading with a hint and can be hidden individually
  - The day overview reads “2.4 h of sun of 3 h of daylight” instead of “of 3 h sun”
- **Gap detection**: With a value change filter or a coarser resolution it counts pauses between received values
  - The sign of life, filter and resolution no longer distort it; counting starts with the update, the start is shown on the configuration page
  - The automatic raising of the threshold and the notice “Gap detection can structurally never apply” are gone
  - The Housekeeping section “Configuration” (entities for which gap detection can never apply) is absorbed into “Gap detection”, see New
- **Inactive entities**: Detection is based on received instead of stored values
  - A sign of life of the value change filter no longer hides a failed entity
  - Applies to Housekeeping, the status tile and the note for “Historic”
- **Entities**: The entity list remembers its filters
  - Search, favorites, type, category and unit are still set when you open an entity and come back
- **CSV**
  - Export: The limit per CSV file rises from 5 to 10 million rows
  - Import: The preview no longer flags values like “34.049” as ambiguous when the column clearly shows the decimal point
- **Data quality**
  - “n/a” for counter decreases is now explained
    - A sentence below the table names the reason (state_class total), also on touch devices
    - The expanded row says the same when there are no individual findings
  - The status line now reads “last measured at most … ago” instead of “oldest measurement … ago”
  - Clearer loading and filters
    - Expanding a row shows a spinner with a note that large entities can take up to a minute, and offers “Try again” if loading fails
    - Search and filters use the same dropdowns as the rest of the app

### Fixed

- **Back links**
  - The “← back to …” link on entity and cleanup pages now also appears inside Home Assistant, where the browser does not pass on where you came from; settings, backup and logs are recognised as origin too
  - The cleanup page opened from the data quality page now always offers the way back, also inside Home Assistant
- **Data quality**: “Hide permanently” on the “New findings” notice now sticks instead of coming back when the numbers change

## 1.53.0 - 2026-11-15

### New

- **Weather dashboard**: Additional sensors and rooms
  - Up to 100 additional sensors (was 20)
  - New setting “Tile size of additional sensors” (automatic, small, medium, large) for the tiles on the “Temperature & climate” tab
  - Rooms get a colour in the “Rooms” dialog (eight colours, assigned automatically and changeable); it shows on the room selection above the charts, on the tiles, on the room rows of “Periods compared” and on the room labels in the setup
  - The “Rooms” dialog arranges floors and rooms (drag the handle or use the arrows); the order applies to the table, the room tiles and the room selection above the charts
  - In the room selection above the charts, a click on a floor hides or shows all its rooms

- **Weather dashboard**: “Periods compared”
  - “Collapse all” and “Expand all” above the table; floor headers show their number of rooms
  - New setting “Floors in the table” decides whether the table starts expanded or collapsed

- **Weather dashboard**: Choose the years and periods shown
  - “Temperatures compared”: a fourth button “Custom period” opens a choice of start and end day (up to ten years, ending at the latest today; remembered; the axis shows the year for periods longer than a year)
  - “Years compared” (3, 5, 10 or “All”) for the precipitation chart and table (the average still uses all complete years) and for “Day length over the year”
  - “Heating periods” (automatic, 3, 5, 10 or “All”) for the scatter charts, the slope tiles and the monthly table on the “Heating” tab; the “Heating season” menu moved to the right

- **Weather and energy dashboard**: Free choice of years on the “Long term” tab
  - Next to “Last 5”, “Last 10” and “All”, a “Period” button opens a choice of “From year” and “To year”
  - It applies to all cards of the tab (records, characteristic days, matrix and the other charts) and is remembered
  - Weather dashboard: “Monthly values per year” now follows the choice instead of always showing the last ten years

### Changed

- **Weather and energy dashboard setup**: Unsaved changes are easier to see
  - “Save” turns into the main button with a note “Unsaved changes” as soon as there is something to save
  - Leaving through a link of the app (menu, tabs) asks in the app’s own dialog instead of the browser’s

- **Weather dashboard**: Calmer overview
  - Large numbers on the tiles, in the headline and in the records are one step smaller
  - The top row of the weather situation tiles is as tall as the bottom one: rain no longer shows “yesterday”, wind no longer shows direction and gusts (both are still in the tile’s tooltip)
  - Records: “Sunniest month” is now a large value next to “Sunniest day”

- **Weather and energy dashboard setup**: “Save” and “Cancel” stay at the bottom edge of the window while you scroll

- **Outlier measurement in the background**: Needs noticeably less CPU on large entities
  - It no longer builds explanatory texts while it only counts, and reads each entity once instead of twice
  - The overview of flagged values and the cleanup page show the same numbers as before

- **Log**: Slow maintenance steps are now reported
  - A step that takes more than 5 seconds appears as “Slow maintenance step” with its name and duration
  - The outlier measurement also names the entity and its number of values when one takes more than 3 seconds

### Fixed

- **Entity list**: Saved column widths now use the available width
  - Widths dragged earlier no longer keep the table narrow on wide screens
  - The proportions are kept; “Reset column widths” still restores the defaults

- **Statistics**: “Growth over time” now shows the same size as the “Size” tile
  - The chart and the tile’s sparkline now include rollups and hot buffer
  - Older data points stay as they were, so the curve jumps once when the first
    new point arrives
  - A tooltip on the “Size” tile and a note under the chart say what is counted
  - The total under the storage breakdown is now called “Total storage used”

## 1.52.0 - 2026-11-15

### New

- **Weather dashboard**: More sensors made clearer
  - Optionally one tile per room with temperature and humidity instead of two
    tiles; set under “Display” → “Additional sensors in the overview”, the
    default stays “Individually”
  - Each sensor can hide its tile in the overview; the table and the charts
    keep showing it
  - The “Rooms” button for the more sensors tidies up rooms set by hand
    (rename, merge, delete); the room shows as a chip on the tile

- **Setup**: Warning about unsaved changes
  - In the weather and the energy dashboard the setup asks before changes are lost
  - Unassigned tiles are dashed and grey, so they stand out
  - The dialogs are wider and the entity search list shows more rows
  - The section cards have more depth

- **Entity**: “back to the weather dashboard” after a click on a tile

### Changed

- **Weather dashboard**: In the setup, “Display” now follows right after
  “More sensors”
- **Weather dashboard**: The outdoor lines in the comparison charts are named
  “Outdoor temperature” and “Outdoor humidity”

### Fixed

- **Weather dashboard**: The tiles of the more sensors show the humidity icon
  instead of the thermometer and are coloured instead of grey

## 1.51.0 - 2026-11-14

### New

- **Housekeeping**: Remove duplicates automatically on request
  - New "Remove automatically" switch in the Duplicates section, off by default
  - The hourly run marks duplicate timestamps of the last 30 days, either only
    with the same value or keeping the largest value
  - Every run appears as a notice and can be undone as a whole or per entity
  - Single entities can be excluded; if too many new duplicates show up, the
    automation pauses for that entity

- **Import**: InfluxDB as another import tab (experimental)
  - One-off import of the history from an InfluxDB 1.x that the Home Assistant
    `influxdb` integration has written to
  - Address, database and optionally user and password; certificate checking
    can be turned off for self-signed https
  - Renamed entities and unit changes are merged into one time series
  - Very large histories can be imported too: entities are fetched and written
    one after another, with progress per entity

- **Import**: “Check connection” for VictoriaMetrics and InfluxDB
  - Tests address, credentials and database before anything is marked
  - Says whether the data of the Home Assistant integration was found and
    rejects an unsupported InfluxDB version

- **Weather dashboard**: “Restore defaults” for sun and daylight
  - Resets the brightness fields to their default values
  - Nothing is saved until you press “Save”, so the step can still be discarded

### Changed

- **Import**: A hint next to “Check availability” says that entities have to
  be marked first

### Fixed

- **Performance**: Permanently high CPU load fixed
  - The outlier measurement no longer looks up the language for every row, so
    the server stays idle between writes

- **Import**: Clicking the address field of the VictoriaMetrics import or the
  date pattern field of the CSV import no longer opens an entity list

## 1.50.0 - 2026-11-13

### New

- **Dashboards**: History popup instead of a page change
  - Clicking a chart, table or value tile opens its history as a popup over
    the dashboard; the dashboard stays where it was
  - Period, navigation, comparisons and options work as on the page itself;
    “Edit” and “Open as page” lead to the full page
  - On smartphones the popup slides up from the bottom
  - Energy dashboard popup: same frame and close button as the tile popup,
    larger, axes in the app format

- **Charts**: Several stacks in one chart
  - With “Stacked” on, every bar series in “Selected” can be assigned to a
    stack; bars without a stack stand next to the others
  - Stacks can be added, named and dissolved; entries are assigned by
    dragging or with the “Stack” field
  - The tooltip lists the entries of a stack together, with the sum below;
    “Shares (%)” is calculated per stack
  - The legend groups the entries of a stack: as a header row in the table, as
    a shared capsule with chips, each with the sum
  - Also at resolution “Full” and horizontal: every stack sits in its own
    category, the other entries stand next to it
  - The order within a stack can be changed in the stack block, the colors
    stay the same
  - Also together with the previous-year/previous-period comparison: every
    stack gets a paler comparison stack next to it
  - Also applies on dashboards and in the card; without a choice everything
    stays in one stack as before

- **Charts**: Line or bar per series
  - In “Selected”, every row of a counter or measurement has an “Appearance” field: Auto, Bar or Line; “Auto”
    stays as before (counters as bars, measurements as lines)
  - This allows, for example, a total consumption as a bar next to stacked single bars, or a daily value as a line
    over bars
  - A line also has “Own axis”: small values next to large ones stay readable, and the axis takes the color of
    the line
  - Lines do not take part in stacks and in “Shares (%)”
  - Also applies on dashboards, in the popup and in the card

- **Weather dashboard**: Sunshine and sky condition by sun position (Settings →
  Sun and daylight)
  - Brightness is related to a clear sky at the current sun elevation, so the
    same percentages apply all year
  - Applies automatically once the “Sun elevation” role is set; without it,
    or with the switch off, the fixed lx values stay in use
  - Adjustable: the share for sunshine (default 60 %) and a calibration of the
    clear-sky curve to your own sensor

- **Tables**: New “+ Blank row” adds an empty row between sections; it is a
  separator with the line hidden (option “Hide line”)

- **Entities**: The selection assistant offers matching dashboard roles
  - Under “Selection & history”, recently added entities show which empty role
    in the weather or energy dashboard they could fill; “Assign and open the
    dashboard” opens the setup prefilled, saving happens there
  - For the energy dashboard, the energy configuration of Home Assistant is the
    basis (grid, producers, storage, consumers); the setup has a button “Take
    from Home Assistant” for it
  - Hits in the list show which empty role of the weather dashboard they could
    fill
  - A new view “Dashboards” lists the roles still empty per dashboard, with
    suggestions as a standard table

- **Dashboards**
  - Title and period bar stay at the top while scrolling
    - Applies to dashboards with period navigation and the overview; in the
      weather and energy dashboards the tab row with the period controls stays
      in place
    - In the weather and energy dashboards the period controls sit in the tab
      row, which stays in place while scrolling; on the “Long term” tab it
      holds the year selection
    - On smartphones the bar scrolls with the page
  - Unlock by clicking the lock
    - The lock next to the title asks for confirmation and switches editing
      back on, no detour via Dashboards → Edit needed
  - Link back to the dashboard on chart, table and entity pages
    - Opening a tile shows “← back to dashboard” (or “to the overview”) at the
      top, even if the browser does not report the originating page
    - “Used in” now opens the default dashboard as the overview, like the
      navigation

  - Cards with a soft shadow in the weather and energy dashboards, same
    spacing below the top bar everywhere

### Changed

- **Dashboards**
  - Load faster, especially with many entities and on slow systems
    - Tiles, weather and energy dashboards refresh long periods less often and
      without flicker
    - The tile menu no longer repeats the entity list per tile
    - The bell in the top bar does not poll while the tab is hidden
    - Comparison tables of the weather and energy dashboards and the temperature
      chart of the weather dashboard load faster
  - Value tiles without a line through the number when low
    - On low tiles (precise mode, smartphone, large text) the line above the
      min/max values no longer runs through the main value; the sparkline is
      shortened instead

- **Weather dashboard**
  - The hint for the “Sun elevation” role now mentions the “Solar elevation”
    sensor of the Sun integration
  - The daily picture starts with the current day and looks back to the right
  - The wind tile of the overview shows today’s low and high again
  - Entries switched off in the legend of the heating chart and the monthly
    comparison are kept, also after changing room temperature or heating limit
    and after reloading

- **Tables**
  - “Equal columns” no longer truncates the label column
    - The width follows the longest label instead of the width at the time the
      option was switched on; widths set with the drag handle still apply
  - Formulas follow their rows when deleting and duplicating too
    - Row letters stay alphabetical from top to bottom; formulas such as
      “A / B” are updated when deleting, duplicating and when switching to or
      from “Separator”, not only when moving
    - If a formula points at a deleted row it shows “?” and the cell shows an
      error instead of a wrong value

- **Selection assistant**: Recommends less
  - Temperature & climate: only sensors with an area; targets and offsets are
    listed under “More matches”
  - System & server: only the main values of the host, no single values per VM,
    container, disk or app
  - Batteries: “Battery low” only if the device has no percentage value
  - Doors & windows: opening sensors are listed under “More matches”
  - Duplicates: the same device from two integrations is listed once; the
    other one appears under “More matches”
  - Pre-selection: only the key points are ticked; some topics start without
    ticks
  - The tile shows “recommended” and how many of them are “new”

- **Housekeeping**
  - Outliers: A lasting level change is marked only once, no longer up to eight times
    - After the update the background runs re-measure the outlier rates; until then they show as “not measured”, for
      power sensors they are expected to drop noticeably
  - Counter decreases: more accurate classification as a bad value
    - A decrease counts as a bad value if the reading reaches the previous value again within 30 minutes (the first
      following value always counts); before, the longer of 30 minutes or 10 values applied, for slow senders hours
    - A decrease across midnight that returns straight away is a bad value, not a daily reset
    - A run of low values counts as one bad value and is marked as a whole
    - Counter outliers: after a decrease the reading before it stays the reference, the good value after it is no
      longer marked as an increase; after a pause the threshold is scaled with the gap
  - The “Entire period” row shows the old numbers first after deleting and undoing and recounts in the background,
    with a note under the table; the click no longer waits up to 20 seconds
  - The duplicate numbers of the matrix and of removal are explained side by side
  - Safer after a crash: rollups interrupted during rotation, removal of marked values, import or rebuild are
    caught up at startup
  - The forms of the interface can no longer be submitted from foreign websites
  - Error messages of jobs no longer show server paths, only the cause and the file name

### Fixed

- **Weather dashboard**: The rain tile no longer breaks the page when there is
  no sensor tile for it

- **Housekeeping**
  - Compact: Values marked as deleted flowed into averages and last values and could not be brought back; they are
    now dropped as with removal
  - “Undo” reverts exactly the deletion shown; a second submit finds nothing
  - Duplicates: removal keeps the highest value, and ticking a single duplicate marks exactly that row
  - Add raw value: “21.5” was stored as 215; the input is read strictly, the message names the stored value
  - Adding and correcting values updates hints, counter decreases, min/max and the last value at once; NaN and
    infinity are rejected
  - Bad-value rule: an error with one counter no longer holds up the others
  - The cleanup view shows a note when an action fails; the last page of long periods no longer uses all the memory
  - Period jump: with the browser in a different time zone than the add-on, a jump to today’s date around midnight
    landed one period off
  - English interface: marking reasons and dates in cleanup were partly German

## 1.40.0 - 2026-11-10

### New

- **Appearance**: Wide layout (experimental) under Settings → Appearance, off
  by default
  - Overview, dashboards, charts, tables and entities use more width on large
    screens (from 1200 px up to 1920 px), energy and weather dashboard up to
    1440 px
  - At most 5 cards per row (weather dashboard: 6 tiles); the hints behind the
    (i) start collapsed
  - Per dashboard: 4 tiles per row (from 1500 px), a hint suggests it and can
    be dismissed

- **Energy dashboard**: Layout like the weather dashboard
  - New "Comparison" tab with "Periods compared": balance and consumers in one
    table, with reference date, previous-year columns, filter and sorting;
    "Measured" shows how much your own meters record
  - With several producers the table lists them individually, with the
    specific yield per plant (can be switched off in the setup); in the annual
    balance the generation is then stacked by producer
  - "Breakdown of consumption" as a stacked bar per period ("Comparison" tab) and per year ("Long term" tab)
  - "Long term" shows one quantity over all years, month by month, as a table
    or lines, and now also an overview
    - Annual balance with self-sufficiency and self-consumption, two new
      records, new notable days ("Days without grid import", "High feed-in")
    - "Years compared, day by day" as colour fields
    - "Yield and weather": yield per sunshine hour and consumption against
      temperature, once the weather dashboard knows the values
  - "What has changed?" is gone, the consumer table shows the change

- **Weather dashboard**: More sensors by room and floor
  - Up to 20 additional sensors (was 5), temperature and humidity only
  - "Periods compared" with a collapsible block per room, the room comes from
    the area in Home Assistant (and can be set by hand); with floors the rooms
    sit below them (needs the new version of the integration); the Lovelace
    card shows them as well
  - "Averages only" shows one row per sensor
  - "Temperatures compared" and "Humidity compared": rooms can be shown and
    hidden
  - "Precipitation" tab: new table "Precipitation per month" (4 years, with the
    wide layout 5 from 1440 px; plus average, deviation, rain days); the chart
    lists the range and the daily values in its legend, and the daily values
    have their own axis

- **Demo mode**: The demo now comes with a ready-made interface and covers 5
  years of history
  - Energy and weather dashboards set up, three dashboards ("Overview",
    "Energy", "Weather"), five rooms for "Temperature & climate"
  - "Regenerate" recreates everything; your own charts and tables are kept

- **Charts**: The legend can be switched off and shown in two sizes (Normal,
  Small), per chart or as the default under Settings → Appearance

- **Tables**: New row aggregation "Current value", e.g. for the battery level;
  a hint in the editor helps when a label and the period type do not match

- **Refresh**: Open tables, charts and an entity's history reload their values
  every minute while the tab is visible
  - A chip shows the state, explains pauses and offers "Refresh now"
  - Can be switched off under Settings → Appearance

### Changed

- **Weather dashboard**: "Temperatures compared" shows 7 days, 30 days or 12
  months (was 7, 30 or 90 days)

### Fixed

- **Energy dashboard**: The "Long term" tab stopped working as soon as an
  area was switched off in the setup
- **Charts**: The values in the legend no longer run past the edge on narrow
  screens but wrap onto a second line
- **Dashboards**
  - In precise mode a tablet in portrait (521–820 px) now shows two instead of
    three tiles per row, as in normal mode
  - The state donut adjusts its size when the tile changes
  - A copy now takes over precise mode, "Fill gaps" and period navigation from
    the original

## 1.31.1 - 2026-11-08

### Changed

- **Charts**: The previous-year comparison shows the comparison series over the
  whole previous-year period (for a running month, the whole month of last
  year)
  - The "up to the same day" total and the comparison tables stay on the same
    reference day

### Fixed

- **Security**: A sensor's unit is now escaped in chart tooltips (monthly
  comparison and precipitation in the weather dashboard)
- **Charts**: A chart can no longer be saved with more than 25 entities; such a
  chart could not be displayed afterwards
  - The editor blocks the 26th selection with a notice
  - A chart that is already too large stays editable
- **Chart editor**: A server error is shown as an error with "Try again"
  instead of "No data"; after clearing the selection, a request still in
  progress no longer shows anything
- **Tables**: A loading error in the table editor is shown as an error instead
  of empty cells
- **Messages**: A message that directly followed a confirmation disappeared
  immediately
- **Mobile menu**: The closed menu can no longer be reached with the Tab key
- **Year comparison**: The legend calculates the previous year up to the same
  day and shows the correct year, even if the browser is in a different time
  zone
- **Weather dashboard**:
  - A slow earlier selection no longer overwrites a later one
  - Enter in a text field of the setup no longer submits the form
  - The monthly comparison stays visible with "Try again" after a loading
    error
  - The limits of the sky classes can be left empty even with a very low or
    high sun threshold
  - An unknown pressure unit no longer produces a trend; PV power is also
    recognised with "KW" or "w"
  - A value that has held since the evening before now also fills the start of
    the day when an evaluation begins on exactly that day (1 January, the
    start of a month for the notable days)
  - Record values no longer overflow their tile at medium widths
  - The dialogs have a name for screen readers
- **Demo mode**: The weather history had a duplicate data point at one spot

## 1.31.0 - 2026-11-07

### New

- **Weather dashboard**: Clicking a tile in the day overview opens the day in
  detail.
  - Light curve with the sun threshold
  - Temperature, precipitation and wind of the day, where assigned
  - Fourth tile: air pressure, otherwise humidity, otherwise peak illuminance
  - "Set as reference day" applies the day to the whole page
- **Weather dashboard**: The setup explains what each role expects.
  - Short help with examples for each role in the selection dialog
  - "Precipitation (amount)" needs a counter (daily or total amount); sensors
    that only provide instantaneous values are shown greyed out under "Not
    selectable"
- **Weather dashboard**: The tiles have a new look, with an icon and a larger
  value.
  - Tile style selectable in the setup: "Badge" or "Tinted surface"
  - Applies to the overview and to the figures under precipitation and
    daylight
- **Weather dashboard**: The Heating tab starts with four tiles.
  - Consumption, kWh per degree day, degree days and heating days of the
    selected heating season, each compared with the previous season
  - The running season is compared with the same stretch of the previous one
  - The heating season selection is now at the top and applies to the whole page

### Fixed

- **Weather dashboard**: Winter months were missing from the monthly overview
  and from the notable days when the temperature stayed the same for a long
  time
  - The last value now counts for up to 12 hours; a longer outage stays a gap
  - Daily means become more accurate as a result
- The buttons at the bottom of dialogs in the weather and energy dashboards and
  in the migration had no gap between them

## 1.30.0 - 2026-11-05

### New

- **Weather dashboard**: More from the weather station's brightness sensor.
  - **Sunshine duration**: New role "Illuminance"; shown as a table row with
    hours of sunshine and the sunniest day. The threshold from which an hour
    counts as sunny is adjustable
  - **Daylight**: New role "Illuminance dusk/dawn". The Wind & sun tab shows
    the curve of the day with night, twilight and day, start and end of the
    day, day length and a comparison of the last days; the thresholds are
    adjustable
  - **Weather conditions**: A card on the overview summarises sky, wind
    (Beaufort), rain and temperature, with a symbol, a short sentence and
    details such as gusts, daily high and low and sun hours. For an earlier day
    it shows the summary of that day
  - **Day overview**: On the overview one card per day shows the last 14 days as
    sunny, changeable or overcast, with the hours of sunshine out of the bright
    hours. A click selects the day
  - **Hours of sunshine**: On the Wind & sun tab a curve shows the course of the
    south brightness over the day; the hours above the sun threshold are
    shaded, and the headline gives the hours of sunshine and the peak
  - **Sunshine tile**: The hours of sunshine today are also shown as a tile on
    the Wind & sun tab, with the previous day below
  - **Sun in the long-term view**: The monthly comparison also shows the hours
    of sunshine per month, the key days add sunny and overcast days per year,
    the year overview colours each day by its class, and the records name the
    sunniest day and month and the longest sunny and overcast streak
  - **Heating**: The degree-day table only shows months with values and the
    Δ column only once two completed heating periods exist; it uses the full
    width
  - The hint texts behind the (i) are collapsed by default on the whole page
  - **Switch cards on and off**: In the setup under "Display" the cards can be
    hidden individually; only cards with an assigned entity are offered. A tab
    without any card is dropped
  - **Additional sensors**: Humidity sensors (unit "%") can be added like
    temperature sensors; the Temperature & climate tab shows them in a
    separate "Humidity comparison" chart
  - The card selection is grouped by tab; the Heating tab and its settings are
    in a separate "Experimental" block
  - The weather series of the demo data have five years of history so the
    long-term cards have something to show; everything else keeps its period
  - The demo data contains both brightness sensors, wind direction and sun
    elevation with a history; the brightness now varies between overcast and
    sunny days
  - **Suggest** also recognises wind direction, sun elevation and PV power
  - **Experimental**: On the Heating tab the scatter plot points can be coloured
    by sunshine, and a table compares kWh per degree day on sunny, changeable and
    overcast days; a difference is only stated if it stands out from chance
  - **Experimental**: With the new role "PV power" the Wind & Sun tab shows the
    daily yield against the expectation from brightness, with marked deviations
    and the ratio by time of day
  - **Weather summary**: With the new role "Wind direction" it names where the
    wind comes from; a chip shows how long it was light yesterday. The limits of
    overcast, cloudy, fair and sunny can be set in the setup
  - **Daylight**: One line per year shows the day length over the year. With the
    new role "Sun elevation" the comparison of the last days also shows at which
    sun position the sensor reports day (a hint of shading)
  - **Weather summary**: The card comes in three layouts (Large, Compact,
    Strip), selectable under "Display"; the sentence only wraps between
    sentences
  - **Monthly overview**: The "Mean temperature per month and year" table can
    be switched to precipitation and hours of sunshine. The colour shows the
    deviation from the month's mean in percent, the last column is the total of
    complete years; the current month is shown without a comparison
  - **Daylight** (experimental): The table of the last days has fewer columns
    (twilight and sun elevation as pairs) and shows the change in day length
    from the previous day; today is shown as "ongoing". The day-length curve over
    the year gets smoother and, depending on location, starts above 0 h
  - **PV and brightness**: The expectation is a dashed frame behind the yield, a
    chip names the deviation. Clicking a day shows below how the system did
    against the expectation hour by hour on that day, with a band for "within
    range"
  - **Records**: The card now sits at the very top of the Long term tab and
    shows the records in three coloured groups (temperature, wind and rain,
    sun), with the key values large; each row leads to the day. A streak that is
    still running ends "today"
  - **Heating**: The degree-day table shows kWh per degree day large for each
    period, with degree days and kWh small below; the change sits next to it
    as a coloured pill. "Heating and sun" shows three tiles with a share bar
    and a result chip instead of a table
- **Overview**: At the top, tiles that lead to the dashboards and pages replace
  the statistics tiles, with colour and an info line
  - Which tiles (up to 10) and in which order can be set under Settings →
    Appearance
  - The statistics tiles are optional: "Only when something needs attention"
    shows a slim strip when something is open in Housekeeping, "Always" shows
    them as before. Existing installations keep them, new ones start with the
    strip; the figures are still under System → Statistics
- **Lovelace card, dashboard elements**: Besides charts and tables, the card
  shows ready-made parts of the dashboards (source "Dashboard element")
  - Tables: periods compared from Energy and Weather, and years × months from
    Energy, each with the figures of the dashboard
  - Charts: monthly comparison from Energy and Weather (years as lines with
    average and range), the weather year overview as a heatmap, as well as
    consumption or supply shares and the daily load profile from Energy
  - Key figures: tiles with value, change to the previous period and trend from
    Energy (generation, consumption, grid import, feed-in) and from Weather
    (value with high and low, or daily total)
  - The energy key figures can add self-sufficiency and self-consumption (change
    in percentage points) and, if a storage is set up, the storage with balance,
    state of charge, charge and discharge
  - A larger storage card shows the storage with a battery symbol (charge level),
    balance, change, charge and discharge; for a day with the curve of the state
    of charge
  - Energy long-term: records as tiles, key days per year (until today or whole
    years) and "What has changed?" with a choice of how many consumers
  - Shares, load profile and Energy key figures have a period (day, week, month,
    year) and an offset in periods back
  - Roles and formulas stay set up in the dashboard; elements that are not set
    up are missing from the choice
  - Administrators only; needs the current integration

### Changed

- **Charts**: Tiles and the chart page show the Y axes better.
  - **Tile**: The unit is shown at the top of each axis
  - **Chart page**: With two axes the right one is no longer cut off, and only
    the left one draws dashed grid lines
  - The "Save as image" icon at the top right of the chart has been removed

### Fixed

- **Import**: When an earlier month is imported afterwards, the first day of the
  following month now shows the correct increase for counters instead of 0.
- **Index repair**: After "Repair index" the card is no longer red, and the
  notification in the bell disappears.

## 1.20.0 - 2026-11-03

### New

- **Weather dashboard**: A new page for weather values, built like the energy
  dashboard.
  - Outdoor temperature, precipitation, humidity, pressure, wind, gust and
    radiation are each assigned to an entity
  - Tiles with the current value; table with Today, Yesterday, month and year
    against the previous year (reference date selectable via the dashboards bar)
  - Precipitation with a counter or with an on/off rain sensor
  - Monthly comparison of the years as lines
  - Precipitation tab (running total, rain days, dry spells) and Long-term tab
    (characteristic days, records, year matrix)
  - With assigned heating counters: Heating tab with degree days and kWh per
    degree day
  - Switch on via the dashboards overview; included in backups and the
    selective restore, selectable as start page, demo data included

- **Energy dashboard**
  - **Long-term tab**: A new tab compares periods across the
    years, built like the long-term part of the weather dashboard.
    - Comparison table for This month, Last month and This year against the
      previous year, with a reference date; plus self-consumption,
      self-sufficiency, battery and, with the system size (kWp per generator)
      entered, the yield per kWp and per irradiation
    - Monthly comparison of the years as lines with average and range, matrix
      **Years × months** with the deviation from the average
    - "What has changed?" shows the consumers with the biggest change
    - Records since the archive began
    - **Key days per year** in three pairs (almost self-sufficient and surplus
      days, sunny and dull days, battery heavily and barely used), for full years
      or only up to today; a click shows the days in the year calendar
    - The key day thresholds are in the setup under "Key days"
    - "Last 5", "Last 10" or "All" limits the years for the monthly comparison,
      matrix and key days
    - In the setup under "Long term" the table blocks and every card can be
      switched on and off
  - **Date picker**: Clicking the date in the energy flow opens the
    calendar. Depending on the period it jumps to a day, month or year.

- **Entities**
  - **Categories**: In addition to the stars, entities can be grouped
    by topic, for example heat pump or solar.
    - New **Categories** tab: create, rename, color, reorder by dragging (with
      suggestions on first open)
    - Entity list: **Category** column, sorting and filter; assign in selection
      mode or in an entity's configuration
    - The selection assistant suggests a fitting category
    - Filter also in "Selection & history" and in the export
    - The selective restore brings categories back
  - **Key facts in the header**: Above the tabs of every entity you now
    see the key facts from the entity list (type, unit, first and last value,
    records, size, depending on the type value range or counter reading). The
    tiles on the Configuration tab are gone.

- **CSV export, file format**: The wizard has a final step "Format and
  download" with a preview of the first rows. With several entities you can
  choose a **combined file**, **side by side** (one column per entity, one row
  per point in time, from the minute resolution, for at most 50 entities) or
  **one below the other** (one row per value with entity and unit). Date and
  time can be written in separate columns, and the Unix time can be left out.
  The number and file format comes as "Standard" (comma, point), "German /
  Excel" (semicolon, decimal comma, UTF-8 byte order mark for umlauts in
  Excel) or custom with separator and decimal separator. Without changes you
  get the same file as before.

- **Tips**: Seven new tips in the message center, including the weather dashboard,
  categories, the long-term tab, data quality and AI access. The backup and CSV export
  tips now mention the external backup target and the shared file.

### Changed

- **CSV**
  - **Import, preview**: If the file has no time of day, a note under "Timestamp read as"
    says that 00:00 is used.
  - **Export, wizard**: The wizard is clearer.
    - The step bar is the header of a card and shows the choices made so far
    - The bar with "Next" stays visible at the bottom
    - Selected rows are highlighted, the per-row download is now "↓ CSV"
    - The period shows a note on the available data; two clicks select a range
      of several months or years
    - The resolutions sit side by side with a bar for the file size

- **Energy dashboard**
  - **Anomalies**: The check can be adjusted more easily.
    - New thresholds 200 % and 300 %, a note in the settings says when "Off" makes sense
    - With "Off", the row, list and comparison note disappear from the status dialog
  - **Comparison with the previous period**: When paging back,
    the previous period is calculated with only the energy amounts the comparison
    needs. The page loads faster; the numbers stay the same.

- **Configure an entity, restructured**: The configuration page is clearer.
  - Sections General, Recording, Retention, Display and Checks with a jump line
  - Each field has a short line; the detailed text is behind the info button
  - The "customised" badge shows deviations from the default and resets after a
    confirmation
  - Locked fields show their fixed value

### Fixed

- **Index check reported false alarms**: For entities with a resolution set
  (e.g. 15 min), the check kept showing "deviations" although index and data
  had the same row count, and the "Index deviations fixed automatically"
  notice came back. The end of the time window now counts as matching.

- **Interface**
  - **Entity list remembers the page**: Opening an entity from page 2 and going
    back used to land on page 1 again. The list now opens on the page last shown.
  - **Errors and waiting**: When a request fails, the restore wizard,
    entity and chart pages, export, statistics and entity migration now show a
    message (chart pages with "Try again") instead of blank areas or a false
    "Done". Saving in the editors and compacting can no longer be triggered
    twice; compacting shows "Wird verdichtet …". Slow answers no longer overwrite
    newer displays, which applies to the energy dashboard and tiles. Progress
    polling during ZIP import survives short hiccups.
  - **Keyboard use**: Dropzones in the import open with Enter or Space, headers
    of sortable tables are focusable and announce their sort order, dashboard
    sections announce their state, and hints also appear on focus.
  - **Texts**: Missing translations in the report, the Home Assistant import, the
    dashboard tiles and the settings were added; the warning colour in the energy
    dashboard follows the theme.

- **Ingestion and archive**
  - **Monthly files crash-safe**: A power failure or crash in the middle of a
    write could damage the current month's file or an archived month, and a
    damaged archive then stopped ingestion for all entities. Files are now
    replaced atomically, and a previous month that cannot be archived no longer
    holds ingestion up.
  - **Export, import list and statistics held up ingestion**: After a CSV
    export, later backups and maintenance runs could hang, and the import page or
    the statistics page stopped ingestion from Home Assistant during a long
    import. Deleting reports and backups answers "busy" after a few seconds while
    an import runs instead of waiting.
  - **Set resolution, long months**: For measurements with a set resolution
    (e.g. 30 s), ingestion read the whole month file for every value; at the end
    of the month that took a good 50 ms per value and slowed ingestion down. Now
    only the end of the file is read (under 1 ms). A value inserted afterwards or
    arriving late no longer shifts the mean of the running time window but gets
    its own window.
  - **Type change of an entity**: When Home Assistant changes the kind of an
    entity (for example measurement to counter), rebuilding the analyses held up
    ingestion of all other entities. It now locks only this entity.
  - **Pages stay usable**: Saving settings, muting notices, swapping tiles, the
    backup schedule and the backup import no longer compute in the event loop.
    With many archive files the whole server stood still there.

- **Security and access**
  - **Chart tooltips**: Entity names and units are shown as text in the
    tooltips of the energy dashboard, the chart editor and the entity page,
    never as markup.
  - **Invalid API token**: A token with special characters caused error 500
    instead of 401. When writing, the token is now checked before the content.
  - **Uploads and credentials**: Files that are too large are refused right away
    instead of filling the disk first. The VictoriaMetrics import no longer
    follows redirects and sends the credentials only to the address entered.
    "Delete all backups" leaves backups that have not yet been transferred to the
    external target.
  - **AI access, sharing and accounts**: The sharing of entities now applies in
    every tool. The energy overview shows consumers and generators that are not
    shared only as "Other (not shared)" (the totals stay complete), and with a
    restricted selection, notices that name entities are left out. User accounts
    without administrator rights can no longer query individual entities through
    the AI, as with the card; the energy overview and the notices stay available
    to them. Settings → AI access counts rejected calls.

- **Energy dashboard**
  - **Costs when a price changes within the period**: If a
    price (for example a tariff helper) changed in the middle of a month or year,
    all hours before the first change counted as "no price". Costs, average
    price, avoided costs and the costs per consumer came out too low. The price
    that already applied at the start of the period is now used. Past periods are
    therefore shown differently than before.
  - **Long-term**: Consumers appear with their Home Assistant
    name instead of the entity ID.

- **Weather dashboard, key days and rain days in other units**: Frost, ice,
  summer and hot days are now counted correctly for a sensor in °F or K
  (before, almost every day was a summer day), and rain days for a rain counter
  in inches.

- **Analyses**
  - **Minimum and maximum values in the analyses**: For measurements with a set
    resolution, the true minimum and maximum were lost because the month closing
    calculated only from the means of the time windows (a short frost was no
    longer visible in the hourly mean). Months that are closed or recalculated
    from now on keep the true extremes; existing analyses stay unchanged.
  - **Previous month of rarely sending entities**: Entities that had sent nothing
    since the month changed were missing from all analyses for the previous
    month. The previous month is now archived hourly.
  - **Time zone and number format**: Year, month and day boundaries in state
    charts, weather and long-term pages, the chart editor and tiles follow the
    server's time zone instead of the browser's (with a different zone a year
    began an hour early). Tables sort numbers in the selected number format,
    including English.
  - **Numbers at time boundaries**: A value exactly on the boundary between two
    periods now counts only for the later one. Daily values of the Home Assistant
    statistics land on the right day on days with a clock change.
  - **Min/max in the running month**: Lowest and highest values of the running
    month (for example for frost days) now come from the real extremes instead of
    the window means, as is already the case for completed months.
    - Applies to new data; existing rollups are not rebuilt

- **CSV**
  - **Import, files from Excel**: A CSV in "ANSI" format (Windows-1252, ä/ö/ü
    as single characters) or as "Unicode text" (UTF-16) made the upload fail with
    error 500, and afterwards the whole import page was unreachable. Such files
    are now converted on upload; a file that cannot be read at all is removed
    with a notice.
  - **Import, clock change and duplicates**: The repeated hour when the clock
    goes back to standard time now gets its own timestamps (before, it fell on
    the same time), and overlapping files no longer write the same points twice
    into the archive (they count as duplicates). Uploading and deleting the file
    are refused while an import or a preview is running.
  - **Export, formulas**: Texts from Home Assistant that start with =, +, -
    or @ get an apostrophe in front so that Excel does not execute them as a
    formula.

- **Selective restore, abort**: If restoring entities fails after the database
  was written, files and database stay in the old state. The Symcon names are
  replaced as the very last step.

- **Import reports of VictoriaMetrics imports** show up in the list and can be
  opened and deleted (before, they were invisible).

- **Comparison tables**: When saving, the same limits apply as for the query
  (at most 25 different entities, 100 columns); before, a table could be saved
  that could no longer be loaded afterwards. The card answers with a reason
  instead of error 500 for tables that are too large.

- **More robust input and shutdown**: An invalid entity ID or a broken number in
  the table view now gives an error message instead of a server error. On
  shutdown the storage only counts as cleanly closed if all background tasks
  have really stopped; otherwise it is checked on the next start.

- **Container**: The base image is pinned to a fixed version.

## 1.13.0 - 2026-11-01

### New

- **Energy dashboard, chart popup**: Clicking any of the five tiles now opens a
  chart for the selected period instead of a selection list or a direct jump to
  the entity. Generation and consumption show stacked bars per source
  (consumption including the base load), switchable to lines and percentage
  shares; storage shows charge and discharge side by side, plus the state of
  charge as a line for hour and day if a state-of-charge sensor is set; grid
  import and feed-in show bars (or a line) with the previous period as a dashed
  line. The rows below and "Open entity" lead to the respective entity as
  before.

### Fixed

- **Late values no longer overwrite an archive**: If values for the previous
  month arrived after the month change (for example from the integration's queue
  after an outage), the next rotation replaced the already archived month with
  those few values and the rest was lost. The archive is now extended,
  duplicates are counted once, and the month's daily and monthly figures are
  recomputed.
- **Energy dashboard, storage check for the month**: The message "Discharge
  exceeds charge — charge/discharge swapped?" wrongly appeared for the current
  month when the storage was full at the start of the month and the month had
  little PV yield. Without a state-of-charge sensor the storage capacity is
  now the allowance; if no capacity is set either, only a full year is
  checked.
- **Cleanup, deleting many rows**: With a page size of 1000, "Delete" did
  nothing when all rows were selected. The same limit affected bulk actions with
  very many entities (deleting entities, the usage check and the data-quality
  bulk actions). Both work again.
- **Cleanup, page size**: "Delete", "Remove duplicates automatically",
  "Condense repetitions", "Mark missing-value drops" and "Undo last deletion"
  reset the chosen page size to 20. It is now kept.
- **Charts, Wh and kWh**: Series in Wh and kWh in the same chart ended up on two
  separate axes with their own scale and could not be compared. They now share
  one axis in the largest unit present; pure Wh charts stay in Wh.

## 1.12.0 - 2026-10-31

### New

- **Lovelace card (app side)**: The app now provides the data for the new
  Zeitarchiv card of the integration: saved charts and tables, entities
  directly and sparklines. The card needs the matching version of the
  integration; with an older app it reports “App too old”.

- **Chart editor, series colors**: Under **Selected**, clicking a series' color
  dot opens the color picker: “Auto” as before, one of the eight palette
  colors, or a custom color. The choice applies in the chart and in all
  dashboard tiles of that chart. Palette colors follow the theme, custom colors
  stay the same everywhere.

- **Tables, sum column**: An extra column shows the sum over the periods for
  each row, on the left or right, with a label of your choice. Each column can
  be set to count or not, for example 7 of 8 days for a weekly sum. Counters
  and switches are summed; average, minimum, maximum and states show “–”.
  Formula rows continue to calculate on the sums, and the sum row adds up the
  sums of its rows. The column is also available in dashboard tiles and the
  CSV export.

- **Entity list, “Counter decreases” column**: An optional column shows for each
  counter whether decreases are reported (“Report”) or allowed (“Allowed”). It
  is hidden by default and can be switched on under “Columns”.

- **Fourth decimal place**: “4” can now be chosen for decimal places, in the
  entity configuration, the options menu, the chart editor, dashboard tiles and
  the table editor. A price such as 0.0796 €/kWh stays visible instead of
  appearing as 0.08.

### Changed

- **Chart tooltip**: When you hover a chart with several lines or bars, the
  tooltip now always shows all visible entities, each with its last known value
  at that point in time. Before, entities without a reading of their own there
  were missing, for example hourly bars next to a finer line. If a line's value
  is noticeably older than the others, its time and age appear below it, for
  example “10:30 · 5m ago”. Applies in the chart editor and in dashboard tiles.

- **Energy dashboard, anomalies in the month view**: The month is now compared
  with the same month in previous years instead of the previous months. A
  consumer with seasons, such as a heat pump, no longer shows up as “+1000 %” in
  winter. If there is no earlier year yet, the average of the last three months
  applies as before; the note in the dialog names the comparison.

- **Decimal places “Auto”**: Values below 0.1 now appear with four significant
  digits, for example 0.0796 instead of 0.08.

### Fixed

- **Chart tooltips**: Entity names and units are now escaped in the tooltip.
  Before, a display name containing HTML code could have been executed when
  hovering.

- **Cleanup, “Correct” tab**: Saving one row discarded all other unsaved entries.
  Now only the affected cell is updated. A new bar with “Save all (n)” and
  “Discard all” handles several open rows at once; when a row is opened, its
  current value is selected and can be overwritten directly.

- **Symcon import, ZIP upload**: If the upload fails without a message from the
  app, for example with 413 or 502 from a proxy, the error message now includes
  the HTTP status. Before, it only said “The ZIP could not be processed.”

- **Entity view and chart editor**: In the chart, long y-axis labels lost a digit
  on the left (“4,782 ct/kWh” instead of “24,782 ct/kWh”). The margin now follows
  the actual width of the labels and grows with them.
- **Energy dashboard, counter reset**: Counters for which decreases are allowed
  are no longer reported as “Counter reset detected”.
- **Energy dashboard, storage notice**: “Discharge exceeds charge” now appears in
  the month and year view only if at least 90 % of the period is archived, also
  with an SOC sensor. If the archive starts mid-month, the charge level at the
  start was missing and the notice was a false alarm.
- **Entity list**: Showing or hiding columns no longer jumps the list back to
  page 1.
- **Energy dashboard**: In the English interface the Sankey chart and the load
  profile heatmap still showed German labels (“Grundlast”, “(Ladung)”,
  “(Entladung)”, weekdays “Mo”/“Di”/…). They are now translated.
- **Rolling periods**: the first, partial daily bar stuck out to the left over
  the y-axis and covered its labels. The axis now starts slightly earlier so the
  bar sits fully inside the chart (chart editor and tiles).
- **Entity configuration**: The dropdowns (Resolution, Compaction target,
  Retention) now open directly below their button instead of beside the card.
- **Live resolution**: Entities with a resolution set (e.g. 15 min) regularly
  showed the notice “Index discrepancies fixed automatically”. The index now
  counts the merged values correctly from the start. The measurements were
  never affected.

## 1.11.2 - 2026-10-26

### New

- **Chart editor**: The search under “Add entity” splits search terms at spaces;
  every term must appear in the name or the entity ID, as in Home Assistant.

### Changed

- **Energy dashboard, average price**: The tile shows the price in the subunit,
  for example “28.8 ct” per kWh, the way you enter the fixed price.

### Fixed

- **Chart editor**: After adding an entity the search text stays, so several
  results of one search can be picked one after another.
- **Energy dashboard, price entities**: If a price entity delivers cents per kWh
  (unit “ct/kWh”), the app now recognises that from the unit and converts it
  correctly. Before, the costs were shown a hundred times too high. The setup hint
  now says an entity may deliver euros or cents per kWh.
- **Energy dashboard, missing price history**: If the price entity has no value at
  all in a period (for example in months before it was set up), the cost analysis
  now shows “Price missing for 100 %”. Before, the grid import costs were silently
  missing and only the base price showed up as costs.

## 1.11.1 - 2026-10-25

### Fixed

- **Tables**: A sum row placed directly below a separator stayed empty. In this
  case it now sums the section above.

## 1.11.0 - 2026-10-25

### New

- **Selection assistant**: Under Entities → “Selection & history” you tell it
  what you want to archive, for example energy or weather, and Zeitarchiv
  suggests matching entities from your Home Assistant, each with a reason and a
  confirmation before any change.
  - **Topics and search**: Energy, Weather, Temperature & climate, Air quality,
    Water & gas, Network, Batteries, System & server, plus the topics Doors &
    windows and Presence, which are marked as sensitive. Alternatively, a search
    finds matching entities, for example for “power” or a device name.
  - **Patterns**: For a topic the assistant suggests patterns such as
    `sensor.shelly_plug_*` and shows beforehand how many entities they cover.
  - **Applying**: The default is the label “Zeitarchiv” in Home Assistant,
    alternatively individual IDs. The integration applies the change within about
    a minute; data that is already archived stays unchanged.
- **Selection & history**: A new tab on the Entities page shows how each entity
  got into the selection (assistant, by hand in Home Assistant, pattern, area,
  device or label), with filter and search, plus the history of all changes.
  Entries can be removed, excluded and included again, also several at once;
  actions of the assistant can be undone.
- The assistant needs the Zeitarchiv integration 1.2.0 or later. With an older
  one the app only shows the suggestions.
- **Energy dashboard, cost analysis**: When the grid price comes from an entity
  (for example a dynamic tariff), a new tile shows the average electricity price
  per kWh. Energy without a price is not counted. If the price is only applied per
  day, month or year, a note says the costs can be inaccurate with a changing
  tariff.
- **Energy dashboard, costs with a dynamic tariff**: Grid import, feed-in
  revenue, self-consumption, costs per consumer and CO₂ are now calculated hour
  by hour for week, month and year when the price is an entity and the meters
  have hourly values. Before, the price from the start
  of the day or month applied to everything drawn in it, which could show the
  costs far too low or too high with a day-time or hourly tariff. While the hourly
  values are still missing (right after setup), the previous price per day
  applies, with a note.
- **Demo data**: New entity `sensor.demo_strompreis_dynamisch` with a dynamic
  electricity price (a new price every 15 minutes), for trying out the cost
  calculation in the energy dashboard. An existing demo gets the history
  retroactively with “Supplement now”.

### Fixed

- **Energy dashboard**: entities marked as “historic” no longer trigger a
  “Stale” message in the “Sensor values up to date” status, since they
  intentionally no longer receive new values.

## 1.10.0 - 2026-10-24

### New

- **Energy dashboard**: in the “Balance, data quality & anomalies” dialog the
  affected entities are now clickable: for detected counter resets and for
  unusually high consumption the name leads to the entity view for the selected
  period.
- **CSV import**: the import reads more files without manual work.
  - **Preview “read as”**: a second table shows how the timestamp and value of each row are read. Unreadable cells are red, ambiguous numbers such as “1.572” yellow.
  - **Time format**: detected from the first rows when uploading (Unix, ISO 8601, DD.MM.YYYY, also with time) and available as a choice. A custom pattern is no longer needed for dates such as 15.01.2026.
  - **Totals per period**: the option “Values are totals per period” builds the running sum of monthly or daily values and stores it as a meter reading, without recalculating the file first.
  - **Several columns**: a file with several value columns (e.g. PV generation, grid import, feed-in) can be imported in one go. With “+ Import another column …” you assign each column its own entity.

### Changed

- **Data quality**: when something is found, the row now reads “Counter reset
  detected” instead of “No counter resets”, and the heading is “Data quality:
  notices” instead of “check failed”.
- **Anomalies, comparison**: for “Day” the comparison uses the same weekday of
  the last three weeks, for “Hour” the same hour of the last three days
  (previously the three periods directly before). The dialog states the basis
  and notes that the current period is not complete yet.
- **Anomalies**: consumption only counts as unusual if, besides exceeding the
  percentage threshold, it is also at least 0.1 kWh above the comparison value.
  If a sub-meter rises because of an unusual device behind it, only the device
  is reported instead of both.
- **Energy flow colors**: the Sankey, its legend, the key figures, the energy
  report and the sections of the setup now use the colors from Home Assistant:
  solar orange, grid import blue, export purple, storage pink (charging) and
  teal (discharging). They are the same in every color scheme; in dark mode
  only the export color is slightly lighter.
- **CSV import, preview**: the dry run is more informative.
  - Skipped rows are listed with line number and reason (timestamp does not match the format, value is not a number, too few columns).
  - If values of a counter are below their predecessor, the preview warns that the history shows 0 there. The same applies to the first value, which has no predecessor; it names the way out (a row with the start value before it).
  - The help text explains that counters expect running meter readings.

### Fixed

- **Counter decreases**: “Mark bad-value decreases” in an entity’s cleanup now
  marks all returning decreases in the selected period (e.g. “All”), no longer
  only those of the last 30 days.

- **Rolling periods**: with a resolution of one hour or more (e.g. “1 day” or
  “6 hours” in the “Week” period) the bars sat next to the axis labels because
  they were aligned to the start of the window (e.g. 2:39 pm) instead of
  midnight. Charts and tiles now align them to the day boundary.
- **Tables**: in the column editor the placeholder of the “Group label” field is
  no longer cut off; the note that the group spans several columns is now in
  the tooltip of the field label.
- **CSV import**: numbers with a thousands separator (“1.572,4” as exported by Excel, or “1,572.4”) are now read. Previously such rows were skipped without notice.

## 1.9.0 - 2026-10-22

### New

- **States**: entities that report text instead of a number (e.g. a
  thermostat with "Heating"/"Idle" or a robot vacuum) are now archived when
  they are selected individually in the integration. The history view shows
  them as a coloured timeline with duration and share per state and a change
  log; outages appear as "unavailable". The import from the Home Assistant
  history takes them over as well. The demo data contains three examples
  (robot vacuum, washing programme, heating operation). From the "Month"
  period on, the history view shows the shares per day, month or year as
  bars; you can switch to timeline, changes, donut or a heatmap (weekday ×
  hour). The timeline stays readable over long periods too: where there are more
  periods than the chart is pixels wide, it draws a column per pixel with the
  shares of the states. In the chart editor, several states appear as rows of a
  shared timeline, as donuts or as heatmaps.
  Dashboard tiles show the current state with "for" and the last 24 hours as
  a strip, wide tiles the shares of the last 7 days, optionally as a donut.
  When values are discarded because the type does not match or an entity
  reports more than 50 states, a notice appears, with the matching
  integration also as a repair in Home Assistant. Comparison tables do not
  CSV import and export carry the text of states; the Symcon import can
  turn variables with a profile into states.
  support states yet.
- Lights, fans, automations, scripts, remotes, sirens, humidifiers, updates
  and calendars are now archived like switches (on/off) – with timeline and
  on-time. Previously they never reached the app. This also applies to the
  import from the Home Assistant history; live transfer additionally needs the
  matching integration.
- **AI access**: Claude, ChatGPT or Home Assistant's conversation agent can
  answer questions about the archive, such as "How did electricity use in July
  compare to last year?". Access goes through Home Assistant's MCP server, is
  read-only and off by default. Under Settings → AI access you choose whether all
  entities or only a selection are visible, whether presence is excluded and
  which tools the AI may use; you can also add your own notes for the model.
  The page shows usage per day, rejected calls and a history of changes. This
  needs the matching version of the integration. The log can be filtered by area.
- **Dashboards**: the new "Period navigation" switch in the dashboard editor
  adds a date bar with calendar and step size (day, week, month, year) to the
  title row. All tiles then show the period containing the chosen day; a notice
  reminds you that you are looking back.

### Changed

- **Chart editor**: entities are now added through a search field instead of
  a long list of checkboxes. Matches can be filtered by type and unit,
  favorites come first, and entities with a fitting unit are listed before
  those that would need another Y axis. "Selected" lists the chosen entities
  with their unit, and they can be removed there as well.
- **Consumer shares**: groups and sub-meters are collapsed by default so the
  top level stays in view.
- The "Import incomplete" notice now says what is missing (errors and rows that
  could not be imported) and points to the reports.

### Fixed

- Chart tiles stayed empty after a date change or the automatic refresh,
  although the legend showed values.
- The number above the tallest bar was cut off on tiles.
- Importing from the Home Assistant history could show doubled daily values for
  counters. Data that was already imported wrongly stays as it is: clear the
  entity and import again.
- The "Import incomplete" warning stayed forever because unavailable states were
  counted as errors.
- Dropdown menus whose button sits far to the left (e.g. "Gap detection" in an
  entity's configuration) no longer extend past the left edge of the window and
  are fully readable again.

## 1.8.0 - 2026-10-19

### New

- **Long-term comparison**: In the chart editor, “Compare” now offers
  “Long-term” for the period “Year” with one entity. Every year is drawn as its
  own line from January to December, with the average of the previous years as
  a dashed line; the “Years” field sets how many previous years (2, 5, 10 or
  All). Below the chart, a year × month table shows the values and the deviation
  from the average; the current year is compared with the average up to the
  same day.
- **Comparison in dashboard tiles**: A chart's tile now shows the comparison
  saved with it, like the chart page – previous year, running total with target
  and long-term. For long-term, the legend names the current year and the
  average; a 1×1 tile draws only these two.
- **Charts with a fixed period**: When customizing a chart, you can page back
  to past periods with ‹ and › or a calendar, like on the page of a single
  entity. A chart saved at 2025 still shows 2025 later, when viewing and on the
  dashboard; saved in the current period, it always stays current. “Save as
  chart” on an entity's page takes over the period shown there.
- **Back to now**: Like the chart editor, an entity's page now has a “Back to
  now” button whenever a past period is shown. In the chart editor, the
  navigation now sits next to the period selection, as it does there.

### Changed

- **Selection lists by keyboard**: The selection lists in filters, settings
  and housekeeping can now be used without a mouse: Enter, Space or Arrow Down
  opens the list, the arrow keys move through the entries, Enter picks one,
  Escape closes it.
- **Error messages for the WebDAV target**: If a transfer fails, the message
  now names the step that failed (such as “Upload”) and, with Nextcloud, the
  server's reason.
- **Import data not in the Home Assistant backup**: Uploaded Symcon and CSV
  import data no longer ends up in Home Assistant's backup – as was already
  the case for Zeitarchiv's own backup. It can be uploaded again at any time.
- **New logo**: Zeitarchiv has a new logo; the header shows its wordmark,
  matching the light and dark color scheme.

### Fixed

- **Chart comparison was not saved**: “Previous year”, “Long-term” and the other
  comparisons, including running total, target entity, years and Ø line, were
  back to “Off” the next time a chart was opened. They now stay with the chart.
- **Table tiles with quotation marks in column names**: If a column label
  contained a quotation mark, the deviation hint in the dashboard tile was cut
  off or missing. It is now shown in full.
- **Selection lists with apostrophes**: If a unit, a column header in the CSV
  import or an entity name in the activity filter contained an apostrophe, the
  entry could not be selected. This now works.
- **External backup after a lost connection**: If a stalled network storage
  came back while a new attempt was already running, the two transfers could
  get in each other's way and damage the copy at the target. Each attempt now
  writes to its own temporary file.
- **Typos in table formulas**: A number such as “1,2,3” or “2..5” in a
  calculated row used to give a wrong value without notice. The cell now shows
  a formula error.
- **Migration wizard on errors**: If the preview could not be calculated
  (for example for an unknown target entity), the wizard still moved to step 2
  and showed the error response there. It now stays in step 1 and names the
  reason.
- **Deleting in the chart and table editor**: If deleting failed, the editor
  still went back to the list, where the chart or table was still there. The
  editor now stays open and reports “Deleting failed.”
- **Chart options of an entity**: If a change in the options menu could not
  be saved, it still looked saved and was gone on the next visit. A message now
  appears; the same applies to “Reset to default”.
- **English interface**: The “Header row” selection in the CSV import showed
  “Ja”/“Nein” and the mark filter showed “Markierung:” in German. Both are now
  translated.
- **WebDAV backup to Nextcloud**: From Nextcloud 31 on, the transfer failed
  with “status 400” even though the connection test succeeded. Backups reach
  the target again.

## 1.7.0 - 2026-10-19

### New

- **Historic**: Entities that deliberately stop receiving values (for example a
  decommissioned meter) can be marked as “Historic”. They then no longer count
  as inactive, neither in the housekeeping list nor in the status tile or the
  notice. Data and charts stay unchanged. You set it on the entity's
  “Configuration” tab or directly in the list of inactive entities; a badge on
  the entity shows it, and a separate housekeeping section lists all marked
  entities. If values arrive after the mark, the mark stays, but the section
  warns (even when collapsed) and a notice points it out. The entities overview
  gets an optional, sortable column “Historic” (hidden by default).
- **Counter decreases**: A bulk button deletes all decreases rated “Probably a
  bad value”. Genuine resets and meter replacements are left untouched.

### Changed

- Notices stay up to date: for example “Import source data still present”
  disappears right after deleting it, and duplicates and outliers are
  re-evaluated after marking or restoring.
- The links for duplicates, outliers and counter decreases in housekeeping open
  the cleanup with the matching filter.
- The back link from data quality is kept after cleaning up and correcting.

### Fixed

- The chart option “Points” is saved and also applies to the tiles on the
  overview.
- The note “You can leave the page …” in the progress of an entity cleanup no
  longer appears several times in a row.

## 1.6.0 - 2026-10-16

### New

- **Data quality**: A new page shows outliers, gaps, duplicates and counter
  decreases per entity, with search, finding filter, sorting and period (7 days
  to all time). A status line and the “As of” column tell you how current the
  numbers are, and a notice points to new findings. The colors follow the
  question “Can I do something?”: yellow means you can clean up, grey is
  information only.
- **Remove duplicates** as a bulk action across several entities, with preview
  and undo.
- **Restore with selection**: A wizard guides you through the restore in four
  steps. You can restore the whole backup, single entities or just the
  settings. The last two run without a restart, add charts and tables as a copy
  by default and can be undone.
- **Delete several entities**: With “Select” in the entities overview you mark
  several entities. The dialog first tells you where they are still used
  (charts, tables, tiles, energy dashboard) and offers a backup. Charts and
  tables that mention a deleted entity show “Entity missing”.
- **Ignore values** per entity: Sensors that briefly report 0 at startup can be
  filtered this way. You name the values that should not be stored.
- **Edit values**: Counter decreases carry an assessment (“Probably a bad
  value”, “Probably a reset”, “Still open”) with a reason. The markings are
  colored by meaning instead of everything in red.
- **Settings → Reset**: You can delete just the measured values or the entire
  data set. Deleting requires typing a confirmation and offers a backup first.
  The API token, backup settings and the backup files are kept.
- Table column labels know the placeholders `{weekday}` and `{weekday_short}`.
- The type display names the entity’s `state_class`. For the class `total`,
  data quality shows “n/a” because it is not checked for decreases.
- Energy dashboard: “Show by group” in the consumer shares shows each group as a
  total row with its devices, collapsible.

### Changed

- Data quality is measured in the background within a time budget and only for
  entities with new values. Silent entities no longer count as outdated.
- The assessment of counter decreases is worded more clearly. The action is now
  called “Allow decreases”.

### Fixed

- Charts that mention a deleted entity load again instead of staying on
  “Loading …”.
- Daily counters (“… today”) no longer show the scheduled reset at midnight as a
  counter decrease, even for large entities over the period All time.

## 1.5.0 - 2026-10-11

### New

- **Energy dashboard: devices behind a sub-meter**. A consumer can now be
  attached behind another consumer (“Behind sub-meter” in the dialog,
  one level). Nothing is counted twice: consumption, base load and
  self-sufficiency use the sub-meter, and the devices break it down. Whatever
  the meter measures beyond its devices appears as “… other consumers”. Sankey,
  consumer shares, chart and energy report show the devices under their
  meter; if the devices count more than the meter, the status says so. If you
  remove a sub-meter, its devices are kept as separate consumers.
- **Energy dashboard: standing charge** in euros per month, as an entity or a
  fixed value. It is calculated pro rata per day, is part of the balance and has
  its own tile in the cost analysis and in the report.
- **Missing prices are visible**: If a price (energy price, feed-in tariff,
  standing charge) is missing for part of the period, the cost tile shows a
  warning symbol, the affected tiles are outlined in yellow, and a note gives
  the share. The report has a matching line.
- When setting up prices, a note recommends an entity or helper: earlier
  months stay correct after a tariff change, while a fixed value applies
  retroactively.

### Changed

- The list of network shares for the external backup target can be collapsed;
  shares that are not mounted are shown separately below.
- Price entities whose gap detection is set to “Off” are no longer considered
  stale, since they only report changes.

### Fixed

- A rarely changing price helper (e.g. “Number”) only applied from today in the
  current month; the rest of the month had no price. The last set price now
  also applies to the start of the month.

---

## 1.4.0 - 2026-10-11

### New

- **External backup target**: Every successful backup can additionally be
  copied to network storage (NFS or SMB/CIFS, mounted in Home Assistant under
  Settings → System → Storage) or a WebDAV server (e.g. Nextcloud). Set it up
  on the Backup page in the “External target” card, with “Test connection”.
  The local backup is kept. Retention at the target is “same as local” or
  “Never delete”; only Zeitarchiv backups are ever deleted. Backups that have
  not been transferred yet are not removed by local retention. The WebDAV
  password is only set in the add-on options so that it does not end up in
  the backups. “Number to keep” has a new step of 1.
- The backup table has an “External” column showing the transfer status. If a
  transfer fails, a notice appears; the local backup stays valid and the
  transfer is retried with the next backup.
- **CSV export as a wizard**: choose the time range and resolution (raw,
  minute, hour, day …), and export several entities at once. With several
  entities a ZIP with one CSV per entity is created automatically. The columns
  stay `timestamp`, `unix_ts` and `value`. The wizard estimates the row count
  beforehand and warns if a file would be too large.
- **Counter decreases**: The table is clearer. “Mark bad values” shows
  which values are affected and what will happen before you confirm; afterwards
  a message lists the marked values with links to the “Marked” tab and can be
  dismissed with “OK”. Below the table you see how many values are marked in
  total.

### Changed

- The “Counters with allowed decreases” list is styled like the table.
- Docs: operations guide for the external backup target, a note about using
  host `127.0.0.1` if `localhost` is not reachable.

## 1.3.0 - 2026-10-07

### New

- Number and date format as a separate setting (Appearance): German,
  English UK or English US, default “Automatic” following the browser.
  The format is independent of the language and applies to numbers, dates
  and times (en-US with a 12-hour clock) in the interface, charts and tables.
- Currency as a separate setting (Appearance): automatic from Home
  Assistant, euro, pound, US dollar or Swiss franc. It determines symbol,
  position and subunit (cent, pence, rappen) in the energy dashboard. Nothing
  is converted — when you switch, you enter your prices again.
- Stored notices (e.g. hints, cleanup and backup texts) appear in the current
  display language. Background tasks use the configured or last seen language.
- Demo data in English: the script (`--language en`) and demo mode generate
  English names and entity IDs. The default dashboard “Übersicht” shows as
  “Overview” in the English interface.
- Add-on configuration and port descriptions are translated into German and
  English. The Home Assistant integration passes the HA language to the API,
  so error messages come in that language.
- Uptime and age values (“3 days, 4 h”) are translated.

### Changed

- The language now defaults to “Automatic (browser)”, falling back to German.
  Existing installations without a stored choice follow the browser as well.
- Error texts of the settings routes are consistent and follow the language.
- Charts consisting only of switches open as a timeline by default; raw values
  are kept when changing the time range.

### Fixed

- Time zone: “Add value” and “Compact” calculate in the server’s time zone.
- The Sankey legend crashed on entries with identical names.

## 1.2.0 - 2026-10-06

### New

- English interface: The whole app is now also available in English. Choose
  the language in the settings (“Automatic”, German or English); the default
  stays German. The documentation is available in English as well.
- Counter decreases: When a counter reading drops, the app reports it and
  classifies it (“returns” = probably a bad value, “stays low” = probably a
  meter replacement). Housekeeping has its own section for it, and the
  cleanup page shows the classification on the value. Bad values can be
  marked for deletion in bulk in Housekeeping and undone again.
- Counters that reset on a schedule (e.g. daily) can be set to “Allow” in the
  configuration, so their decreases are no longer flagged. With “Report”
  there is also the rule “Mark bad values automatically” (off by default),
  which marks returning decreases itself every hour. If bad values repeat
  over several days, the notification bell points to a problem at the
  source.
- “Marked” tab: All values marked for deletion for an entity can be viewed,
  undone individually or as a batch, and removed permanently. Each batch
  shows its origin (manual, duplicates, repetitions, bulk action, rule) and,
  if automatic cleanup is on, when it will be removed. Pending cleanups also
  appear in the bell, the banner and the entity list.
- “History” tab: Shows per entity what was changed (marked, undone,
  corrected with old and new value, added, removed, compacted), grouped by
  day and filterable.
- Charts: When comparing with the previous year or period, the legend now
  also shows the total “up to the same day”. The legend style “Table” now
  also works for the year comparison with running total, and the table no
  longer breaks between number and unit on a smartphone.
- “Status” tile: A new tile in the overview’s row of figures and as a
  dashboard tile (size 2×2 or 1×1). It shows the inactive entities as well
  as open counter decreases, duplicate timestamps and marked values, linking
  to Housekeeping. The “+” popup for adding tiles is wider, has a fixed
  height and a “More” tab.
- Import: VictoriaMetrics as a fourth import tab for a one-off backfill.
- Tips: New tips on history, automatic cleanup and the legend table; the tip
  on counter decreases now describes the notification.

### Fixed

- The previous-year comparison and “Same point in time” counted partial
  periods in full (e.g. “2025 up to 06.10.” included the whole of October).
  The values now end on the chosen day.

Versions before the first bilingual one are in German only: see [CHANGELOG.de.md](https://github.com/bertel2020/HA-Apps/blob/main/zeitarchiv/CHANGELOG.de.md).
