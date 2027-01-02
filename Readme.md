# TMDb Helper — Enhanced Fork

**Current version:** v7.6.18 &nbsp;|&nbsp; **Base addon:** [plugin.video.themoviedb.helper](https://github.com/jurialmunkey/plugin.video.themoviedb.helper) &nbsp;|&nbsp; **Skin:** Titan Bingie Mod &nbsp;|&nbsp; **Kodi:** 22 (Piers), portable

> A heavily extended fork of TMDb Helper focused on reliable widget refresh, MDBList, Simkl and WeTrakr integration, cross-service sync across Trakt, MDBList, Simkl and WeTrakr, native Anime and Asian Cinema & TV menus, and Seren-style calendars.

---

## Table of Contents

- [Install](#install)
- [Features](#features)
- [Players](#players)
- [Changelog](#changelog)
- [Known Limitations](#known-limitations)

---

## Install

**From the repository (recommended — Kodi then updates it automatically):**

1. In Kodi: **Settings → File Manager → Add source**, enter `https://minhgi.github.io/tmdbhelper-multiservice/` and give it any name (e.g. "TMDb Helper Multiservice").
2. **Add-ons → Install from zip file** → pick that source → `repository.tmdbhelper-multiservice-1.0.0.zip`.
3. **Install from repository → TMDb Helper Multiservice → Video add-ons → TMDb Helper**.
4. Install the players: **Settings → Playback → Install players → Install from URL**, see [Players](#players).

If the source cannot be browsed, use **Install from zip file → Web Location…** with `https://minhgi.github.io/tmdbhelper-multiservice/repository.tmdbhelper-multiservice-1.0.0.zip`.

This fork replaces the stock add-on (same add-on id, `plugin.video.themoviedb.helper`), so remove the original or let it be overwritten. The repository also carries `script.module.jurialmunkey` and `script.module.infotagger`, which the add-on needs and which are not in Kodi's official repository.

**Manual install:** download `repo/zips/plugin.video.themoviedb.helper/plugin.video.themoviedb.helper-<version>.zip` and use **Install from zip file**. Install `script.module.jurialmunkey` and `script.module.infotagger` the same way from `repo/zips/` first if they are missing. `script.module.jurialmunkey` must be 1.0.1 or newer, so when updating by hand from 7.5.178 or earlier, install the new module zip before the add-on zip.

**Guides:** [`TMDb_Helper_7.6.0_Install_Instructions.md`](TMDb_Helper_7.6.0_Install_Instructions.md) (full step-by-step install, players, accounts) and [`TMDb_Helper_7.6.0_User_Guide.md`](TMDb_Helper_7.6.0_User_Guide.md) (menus, calendars, players, sync, settings; also as [`.docx`](TMDb_Helper_7.6.0_User_Guide.docx)).

The full per-version list of changes is in [`changelog.txt`](repo/plugin.video.themoviedb.helper/changelog.txt); Kodi also shows it on the add-on information screen and under **Tools → Changelog**.

---

## Features

### Widget Reliability and Speed
- Instant widget refresh after every Trakt / MDBList / Simkl state change (mark watched, rate, scrobble, …)
- Disk-based widget directory cache that survives spurious skin unloads; written in one step, so it is never half-written
- The service rebuilds, in the background, the widget lists you opened in the last 24 hours (not while a video plays), and prefetches the next page of a list you are reading. Setting: **Widgets → Rebuild widgets in the background** (on by default)
- Lists open about twice as fast: the synced Trakt, MDBList and Simkl data is checked once per list instead of once per item
- Hub widget badges update in real time — no navigation required
- An account list opened by hand with nothing in it shows a "Nothing here yet" row instead of silently returning to the menu (no pop-up since 7.5.151)

### MDBList Service
- **Auth:** OAuth2 device-code flow with a QR code; the API key alone also counts as connected
- **Watched indicators:** local database unioned with Trakt, kept in sync automatically
- **Context menu:** mark watched / unwatched, watchlist, collection, rating, drop show, reset resume position, add/remove to list, new list, manage lists
- **Scrobbler:** reports progress on pause and marks watched at ≥ 75% completion
- **Menus:** Watchlist, Liked Lists, User Lists, Recently Watched (Movies / TV Shows / Combined, movies read from the server), In-Progress (Movies / TV shows / Combined), Next Up, Dropped Shows, Account Info (quota)

### Simkl Service
- **Auth:** Simkl AUTH V2 code sign-in with a QR code
- **Watched indicators:** local database unioned with Trakt and MDBList (anime included)
- **Context menu:** mark watched / unwatched, unwatched seasons and episodes, plan to watch, hold, drop, set as watching, rating
- **Scrobbler:** reports progress on pause, marks watched at ≥ 75%, and clears the server resume point when it finishes
- **Menus:** Plan to Watch, Recently Watched, Watching, On Hold, Dropped, In-Progress (Movies / TV shows / Combined), Next Up, Account Info
- **Cross-device resume:** movies, and the episodes of regular shows whose season numbering matches TMDb's (anime excluded), with a progress bar in every list

### WeTrakr Service
- **Auth:** device-code sign-in with a QR code (`wetrakr.com/activate`); TMDb Helper's own app key is built in, no client secret is used
- **Watched indicators:** local database (marks, resume points, ratings), refreshed only when WeTrakr reports a change on the account
- **Context menu:** set as watched / unwatched, unwatched seasons and episodes, reset resume position, add or change rating, watchlist (Plan to Watch), drop, put on hold (shows)
- **Scrobbler:** start, pause, seek and stop, marking watched at 75%; silent while `script.wetrakr` reports the same plays
- **Menus:** In-Progress, In-Progress Episodes, Next Up (with Anime / Asian / other progress menus), Watching, Plan to Watch, Recently Watched, On Hold, Dropped
- **Also:** Up Next source, Hide watched for In-Progress shows, two-way watched-mark sync with WeTrakr plus WeTrakr watchlist / collection, resume points, ratings and menu-action sync and Simkl ratings (each Log only by default)

### Resume Bars Follow the Services
- While a service with its playback progress indicator is on and has synced, a movie or episode that no service holds a resume point for has Kodi's own stored resume point cleared when its list is built, so a skin does not show a different bar next to the services' watched mark. Only Kodi's own resume point is removed; nothing on a service changes. An item no service shows as watched keeps Kodi's bar for 24 hours after Kodi last played it. Setting: **Accounts → Kodi's own resume points** (on by default)

### Trakt Additions
- Dropped shows (hidden from Progress and Next Up), User Lists (browse any Trakt username's public lists), Account Info
- Built-in client id matches the one the Account Manager issues tokens for

### Progress Menus with Anime / Asian Scoping
The Trakt, MDBList and Simkl menus each have:

| Row | Lists |
|-----|-------|
| **All In-Progress …** / **All Next Up** (Trakt: **All Next Episodes**) | Everything, unfiltered |
| **Movies and TV Shows Progress** | The same lists with anime and Asian titles left out |
| **Anime Progress** | The same lists, anime only |
| **Asian Progress** | The same lists, Asian only |

*Anime* = Japanese-language animation. *Asian* follows the Asian Cinema & TV menus: Chinese / Cantonese / Korean / Japanese / Thai language; movies without animation or documentary, TV shows with Drama and without animation, reality or talk.

### Anime and Asian Cinema & TV
- Two hubs in the main menu, each with **Movies** and **TV Shows** submenus and a scoped **Search Movies & TV Shows**
- **Anime:** native (no Otaku needed). Trending and Popular with five periods, Airing Next Season, genres, matched from AniList titles to TMDb (a saved table, filled from an offline copy of the Fribb anime-lists file and the ARM id service and checked against TMDb, remembers each match) so TMDb Helper opens every row
- **Asian:** Chinese, Korean, Japanese, Thai and Taiwanese lists built from TMDb Discover and Trakt (Trending, Most Watched, Top Rated, Genres, By Country), movies and TV

### Calendars
- **TV:** Your Calendar, Premieres, New and All Calendar open a scrollable one-day *show page* (header row per show, episodes under it; Left / Right change the day, also on an empty day). The Asian Drama and Anime TV calendars use the same page. Labels read `1x02. Title (Show)` Your Calendar covers 14 days back to 30 days ahead and shows the selected episode's rating; the Context Menu key opens the regular list options; the next and previous day or month are built in the background.
- **Movies:** Your Calendar, Your Calendar DVD, All Calendar, All Calendar DVD, the Asian Movies calendars (all five countries and each country) and the Anime Movies calendar open a Seren-style month poster grid (title, date, countdown badge, rating; Left / Right change the month, also on an empty month)
- The Kodi library *Next Aired* calendar is unchanged

### Sort by and Genre
- **Sort by** and **Genre** in the context menu of movie and TV show lists, anime and Asian lists included; both are off until turned on in **Settings → Context menu**
- On home screen rows too, with any skin (7.5.227). On some skins a row may not show the entries, they may do nothing, or a pick may show only after the row reloads
- Your own lists are sorted and filtered as a whole; on most other lists it is the titles of each page. An opened list that a genre leaves short is filled from the next pages (up to 10, or about 6 seconds)

### Tools and Settings
- **Tools** menu following Seren's: Sync Tools (clear last sync time, force a sync, rebuild database), Clear Cache tools, Open Settings, Backup / Restore Settings, Changelog
- Every settings category and setting, and every browse-menu row, has a one-line description when highlighted
- Account Info buttons for Trakt, MDBList, Simkl and WeTrakr under **Settings → Accounts**

### Cross-Service Sync
- **On-action mirror:** any context-menu action on one service is silently mirrored to all other enabled services
- **Bridge sync:** library reconciliation (Trakt, MDBList, Simkl, WeTrakr) about 10 seconds after startup and then every *Sync Interval* minutes (default 180; **Settings → Sync → Cross-service sync**; off until you turn on *Mirror actions across enabled services*; needs any two of Trakt, MDBList, Simkl and WeTrakr) (Seren's snapshot-delta design: shows are never pushed, season 0 is left out, Trakt is refreshed first, pushed-ledger and per-cycle cap)
- Shows a progress notification while it runs (follows the sync-notification setting; not shown during playback)
- **Playback from other add-ons (on by default):** Settings → Playback → Playback started by other add-ons sends movies and episodes played by add-ons such as Elementum or Seren to MDBList and Simkl (and to Trakt with Include Trakt); a service the playing add-on reports itself is skipped

- **Also kept in step (optional, Log only by default):** ratings, Dropped and On Hold, favorites (Trakt and WeTrakr), custom lists with the same name, resume points into Trakt, and Reset resume position; only changes made after the first run are copied

WeTrakr has its own sync settings (watched marks, watchlist and collection, resume points, ratings, menu actions).

| Action | Trakt↔MDBList | Trakt↔Simkl | MDBList↔Simkl |
|--------|:---:|:---:|:---:|
| Watched / Unwatched | ✅ | ✅ | ✅ |
| Watchlist | ✅ | ✅ add-only | ✅ add-only |
| Rating | ✅ | — | — |
| Collection | ✅ | — | — |
| Progress (resume) | Trakt→MDBList | Trakt→Simkl | ✅ only what Trakt does not hold |

| Action | WeTrakr |
|--------|---|
| Watched / Unwatched | both ways |
| Rating | both ways (season ratings stay on WeTrakr only); off by default, each direction its own setting |
| Watchlist | both ways (removal doesn't reach Simkl) |
| Collection | into WeTrakr only |
| Progress (resume) | Trakt → WeTrakr only; off by default |

### Daily Request Limits
- One notice with the time a limited service works again, and nothing is sent to it while it is paused
- *Save changes while a service is paused* (on by default since 7.5.157) keeps changes on this device and sends them later

### Other Enhancements
- **Fast awards lookup:** awards data stored in SQLite for fast, low-memory lookups
- **Asian drama aliases:** CJK and romanized title variants passed to Seren for better source matching
- **Install players from zip:** Settings → Playback → Install players accepts local `.zip` files
- **Faster ratings:** fetched in parallel instead of one at a time
- **Settings backup/restore:** timestamped zip of settings, databases, widget cache and players
- **Studio and network icons (extended colour pack):** to use them you need a **custom skin** that draws them (the stock Titan Bingie Mod does not) and the extra icon add-on **Studio Icons - Coloured - Modded** (`resource.images.studios.coloured`, from the lynxstrike repository), installed and enabled. The code to add to the skin is [below](#studio-and-network-icons-in-a-custom-skin).

### Studio and network icons in a custom skin

Add these four pieces to a copy of your skin (a skin update replaces its files).

**1. Turn the feature on.** Put these at the top of `Home.xml`, inside `<window>`:

```xml
<onload>Skin.SetBool(TMDbHelper.Service)</onload>
<onload>Skin.SetString(TMDbHelper.MonitorContainer,99950)</onload>
<onload>Skin.SetBool(TMDbHelper.EnableStudioIcons)</onload>
```

**2. Add the hidden list TMDb Helper fills** inside `<controls>` of every window that shows the icon, for example `MyVideoNav.xml`:

```xml
<control type="list" id="99950">
    <left>-1920</left>
    <width>1</width>
    <height>1</height>
    <itemlayout />
    <focusedlayout />
</control>
```

**3. Add the variable** inside `<includes>` in `Includes.xml`. A show gets `network.1.tileicon`, a movie gets `studio.1.tileicon`:

```xml
<variable name="StudioIcon">
    <value condition="!String.IsEmpty(Container(99950).ListItem.Property(network.1.tileicon))">$INFO[Container(99950).ListItem.Property(network.1.tileicon)]</value>
    <value condition="!String.IsEmpty(Container(99950).ListItem.Property(studio.1.tileicon))">$INFO[Container(99950).ListItem.Property(studio.1.tileicon)]</value>
</variable>
```

**4. Draw the icon** inside `<controls>` of the same window. Change `<left>` and `<top>` to suit your layout:

```xml
<control type="image">
    <left>40</left>
    <top>900</top>
    <width>161</width>
    <height>109</height>
    <aspectratio>keep</aspectratio>
    <texture background="true">$VAR[StudioIcon]</texture>
</control>
```

A second icon works the same way with `network.2.tileicon` and `studio.2.tileicon`.

---

## Players

The [`players/`](players) folder holds the player definitions used with this fork: the open-players pack plus players for Seren, Prism, Red Light (Fen Light shape), Otaku Testing and others. `players/tmdbhelper_players.zip` is the same set zipped.

Install from the URL (tested):
1. **TMDb Helper → Settings → Playback → Install players → Install from URL** (or **Update players from URL**).
2. Enter `https://raw.githubusercontent.com/minhgi/tmdbhelper-multiservice/main/players/tmdbhelper_players.zip` and confirm.

TMDb Helper remembers the URL, so a later update only needs a confirm. Kodi first asks whether to clear the existing players: **Yes** deletes the player files already in TMDb Helper's players folder, **No** keeps them (files with the same name are overwritten either way).

Or install from a file: download `tmdbhelper_players.zip` from `players/`, then **Install players → Install from zip file** and pick it.

Note for writing your own player files: `tmdb_type` is the correct key for the media type in these players, not `item_type`.

---

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for the main changes in each version.

---

## Known Limitations

| Limitation | Detail |
|-----------|--------|
| **Bridge sync removes** | Removals made on trakt.tv / mdblist.com / simkl.com directly are copied only while *Copy removals made elsewhere* is on (7.0.32; default = watchlist and collection, unwatching needs the highest option), and only after an item is missing on two runs in a row. Context-menu unwatches are mirrored in real time |
| **Progress sync direction** | Trakt → MDBList / Simkl, and between MDBList and Simkl for the resume points only those two hold. MDBList and Simkl **movie** progress is read from the server (cross-device); Simkl **episode** progress is read from the server only for regular shows whose season numbering matches TMDb's, never for anime |
| **Kodi's own resume bars** | Cleared only when a list is built: a list shown from a saved widget or row copy keeps an old Kodi bar until it is rebuilt, and the calendar and recommendation windows are not checked. Only items Kodi stored under TMDb Helper's own play address are covered |
| **Ratings bridge** | No MDBList GET ratings endpoint. Ratings sync only via the on-action mirror (context menu) |
| **Simkl episode numbering** | The scrobbler and context menu use TMDb episode numbers. For anime where TVDB and TMDb numbering diverge, episode marks may land on the wrong episode, and a regular show whose Simkl season numbering does not match TMDb's gets no Simkl progress bar. Full TVDB resolution is not implemented |
| **Hub widget static URLs** | Hub slot refresh only works when the slot's path contains a `reload=` token. Fully static paths update on next navigation |
| **Anime / Asian scoping is client-side** | Progress scoping classifies each title from its TMDb details (language, genres), so a title TMDb tags unusually can land in the wrong menu |
| **Trakt Anime calendar** | Limited to titles Trakt tags as anime; the anime movie calendar covers Japanese anime films and ignores the region setting |
