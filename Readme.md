# TMDb Helper — Enhanced Fork

**Current version:** v7.6.5 &nbsp;|&nbsp; **Base addon:** [plugin.video.themoviedb.helper](https://github.com/jurialmunkey/plugin.video.themoviedb.helper) &nbsp;|&nbsp; **Skin:** Titan Bingie Mod &nbsp;|&nbsp; **Kodi:** 22 (Piers), portable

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

**Guides:** [`TMDb_Helper_7.6.0_Install_Instructions.md`](TMDb_Helper_7.6.0_Install_Instructions.md) (full step-by-step install, players, accounts) and [`TMDb_Helper_7.6.0_User_Guide.md`](TMDb_Helper_7.6.0_User_Guide.md) (menus, calendars, players, sync, settings; also as [`.docx`](TMDb_Helper_7.5.150_User_Guide.docx)).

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
- **Context menu:** mark watched / unwatched, plan to watch, hold, drop, set as watching, rating
- **Scrobbler:** reports progress on pause, marks watched at ≥ 75%, and clears the server resume point when it finishes
- **Menus:** Plan to Watch, Recently Watched, Watching, On Hold, Dropped, In-Progress (Movies / TV shows / Combined), Next Up, Account Info
- **Cross-device resume:** movies, and the episodes of regular shows whose season numbering matches TMDb's (anime excluded), with a progress bar in every list

### WeTrakr Service
- **Auth:** device-code sign-in with a QR code (`wetrakr.com/activate`); TMDb Helper's own app key is built in, no client secret is used
- **Watched indicators:** local database (marks, resume points, ratings), refreshed only when WeTrakr reports a change on the account
- **Context menu:** set as watched / unwatched, reset resume position, add or change rating, watchlist (Plan to Watch), drop, put on hold (shows)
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

Main changes only, newest first. Notes by version are in [`changelog.txt`](repo/plugin.video.themoviedb.helper/changelog.txt), which Kodi also shows under **Tools → Changelog**.

| Versions | Main changes |
|----------|--------------|
| 7.6.1–7.6.5 | New: **Tools > Sync Tools > Clean up MDBList In Progress** removes finished titles still shown as in progress. A play stopped in its first 1% no longer saves a resume point or replaces an older one. MDBList titles are no longer marked watched by a pause or resume, and TMDb Helper masks logins, tokens and keys in its own log lines. A damaged season layout file is now replaced, so shows split into seasons are remembered again. |
| 7.6.0 | New version number for the many changes made since 7.5.0; the same code as 7.5.236 |
| 7.5.236 | Fixed: turning **Next page item** on or off now rebuilds widgets that were already saved; they could stay without the Next Page item |
| 7.5.234–7.5.235 | Fixed: settings read while they were being saved could come back as their defaults (saved home rows were rebuilt at start, a switched-off service could count as on), and the MDbList sign-in could be lost or read as missing |
| 7.5.229–7.5.233 | Account Info shows the same rows for Trakt, MDBList, Simkl and WeTrakr; after Authorize, Revoke or Account Info the settings open again on that button; the Re-Use Language Invoker button asks OK / Cancel first |
| 7.5.228 | Fixed: Cross-Service Sync could stop part-way (often at 80%) until Kodi was closed, after it had sent a rating or a dropped / on hold change to Simkl |
| 7.5.227 | Sort by and Genre are on home screen rows with any skin, not only Titan Bingie Mod and Bingie |
| 7.5.225–7.5.226 | Settings regrouped into nine pages, with Context menu, Playback and Sync on pages of their own; the API keys are at the bottom of Accounts. No setting was added or removed and your choices are kept |
| 7.5.203–7.5.223 | Sort by and Genre in the context menu of movie and TV lists, anime and Asian included (off by default). Simkl list pages reuse the last answer for up to 10 minutes |
| 7.5.196–7.5.202 | Rating popup as soon as a movie or episode ends, with options to hold the questions until you stop watching and to re-rate (off by default) |
| 7.5.198–7.5.200 | Optional notification on scrobble, naming a service that fails. A Seren play is no longer sent to Simkl twice |
| 7.5.194 | Episode lists show the rating followed by the duration on the right |
| 7.5.192 | After Kodi starts, recently used list items are loaded into memory in the background. Needs `script.module.jurialmunkey` 1.0.4 (included in this repository) |
| 7.5.189–7.5.190 | "Watched episodes" in the Trakt, MDBList, Simkl and WeTrakr menus: tick several episodes and mark them watched at once. Restore Dropped Shows for Simkl (a show with no watch history or rating is removed from Simkl) |
| 7.5.186–7.5.188 | The Play button on a show's info page offers the next unwatched episode. Anime numbered as one long season (Jujutsu Kaisen episodes 25 to 47) is tracked on the right season and episode in Simkl, including by Cross-Service Sync |
| 7.5.184–7.5.185 | Saved season and episode lists are built again in the background (not while a video plays) after you watch or mark a title and, for lists used in the last 7 days, after a settings change, a watch service switch, a sign-in or sign-out, or when they run out, so More Episodes and season lists open at once |
| 7.5.179–7.5.183 | Now needs `script.module.jurialmunkey` 1.0.1 or newer, a fork that holds the cache code (1.0.3 is included in this repository). Saved season and episode lists are kept when a watch service does not answer; a video that fails to start no longer discards saved lists; Refresh Details rebuilds only that title; a settled film, ended show or public TMDb list that just ran out shows at once and updates in the background; fixed: hand-picked artwork could be lost when TMDb was unreachable. Calendars follow a new time zone or date / time format at once, and Refresh Details redraws an open calendar window |
| 7.5.178 | The add-on's data cache keeps recently used items in memory and saves in the background; its size grows and shrinks with use (items unused for 30 days are removed, limit 20–200 MB by free space) and a damaged cache file is rebuilt |
| 7.5.175–7.5.177 | Saved lists are kept longer (older seasons up to 14 days), stored compressed and limited to 50 MB; home rows stay saved across a Kodi restart, and watching or marking a title rebuilds only the rows that hold it and your personal rows. With Hide Watched off, trending and popular rows up to 3 days old show at once after a start and are then renewed. A mark made on another device can take longer to appear on a row you did not touch |
| 7.5.174 | Playback starts about 2 seconds sooner with players that open a direct address (Seren, POV and others); the next episode is prepared for Up Next only when Up Next is installed and enabled |
| 7.5.170–7.5.173 | Other seasons of a show stay saved and open at once after you watch or mark an episode; saved search results are kept when you mark something or change a list; an anime mark, rating or list change waiting for a watch service no longer discards the saved lists of every show; Clear All Cache now deletes the saved lists too; choosing artwork now discards only that title's lists; lists saved while a service was paused are kept |
| 7.5.169 | Fixed: menus could stay as they were after switching a watch service on or off, until Kodi was restarted. With Trakt off, the Movies and TV Shows menus now show the lists of MDBList, Simkl or WeTrakr |
| 7.5.165–7.5.168 | Saved season, episode and search lists are kept much longer: watching or editing one show no longer discards the lists of other shows, and add-on updates and most setting changes keep them |
| 7.5.164 | Fixed: the add-on left its database files open, which could make Kodi close by itself on Android after browsing for a while |
| 7.5.163 | Fixed: saved season and episode lists could be built again after a Kodi restart (with a watch service switched off, or after a library scan that changed nothing) |
| 7.5.162 | Fixed: an empty list could leave the busy circle on screen until Back was pressed (with "reuse language invoker" on) |
| 7.5.159 - 7.5.160 | Context menu: new switches to hide Select player and Choose default player; every context-menu switch now applies without restarting Kodi |
| 7.5.155 - 7.5.157 | Cross-Service Sync can also copy ratings, Dropped and On Hold, favorites (Trakt and WeTrakr), custom lists with the same name, resume points into Trakt and Reset resume position (each its own setting, Log only by default); Save changes while a service is paused is now on by default (the extra widget reload after a sync was removed in 7.5.161, so widget watched marks can stay old until the next play, mark or restart) |
| 7.5.153 - 7.5.154 | Season and episode lists you opened before (for example More Episodes from the info dialog) now stay saved also after Kodi is restarted: up to 30 days for a show that has ended, and until the next episode's air date (at most 14 days) for a show still airing. A saved list is checked against your watch services before it is shown and is built again when anything changed (#22). Search-as-you-type results and the keywords you searched for are kept up to 30 days too, also after a restart |
| 7.5.151 | Leaving Settings no longer reloads the menu (#21); Back to a TV show or season list is quick again and refreshes once if you watched something meanwhile (#22); the "Nothing here yet" pop-up for empty lists is gone (#23) |
| 7.5.146 - 7.5.150 | The jurialmunkey module is now 0.2.41.1 (request logs mask tokens again and the cache cleanup works); a TMDb ID that is not a number is treated as missing; Trakt calendar times use the right daylight-saving offset; container skins such as Bingie get late artwork and ratings as a fresh item; faster blur and crop images; Kodi library items no longer carry Kodi's file-type icon |
| 7.5.145 | Fixed: a TV season or show poster with no TMDb art of its own now shows the show's poster instead of staying blank, in calendars and lists (#20) |
| 7.5.140–7.5.144 | Skins that search as you type can opt a search into a short-lived cache: repeated, recent and predicted searches are served instantly instead of asking TMDb and the watch services again |
| 7.5.139 | No more error in the log when a video stops right as it is starting |
| 7.5.137 - 7.5.138 | Season artwork you choose shows in the TV calendar landscape view (#20); changing "MPAA rating prefix" applies to saved titles and widgets, and it is empty by default on new installations (#19) |
| 7.5.136 | The WeTrakr sign-in renews itself before it expires, with or without Account Manager; a "bad request" reply to a renewal no longer signs you out |
| 7.5.135 | Newest resume point is kept when Trakt, MDBList or Simkl lists two; WeTrakr unmarking an unmarked title no longer reports a failure; the rating box is titled Change rating when the title is already rated |
| 7.5.134 | Manage Artwork in the Movie and TV calendars shows the new art without closing the calendar; art chosen for a show reaches its episodes in the calendars and other episode lists (#20) |
| 7.5.133 | Trakt QR sign-in ends with "Trakt authorized"; MDBList, Simkl and WeTrakr are named in a startup notification; settings are read correctly while a sign-in saves its tokens (no more "Invalid setting type" or needless widget reloads) |
| 7.5.132 | Randomised lists (widgets and skin rows, e.g. Random Trending, Random Popular) now pick again on every reload instead of freezing on their first pick; a random widget does a full rebuild every reload |
| 7.5.131 | Going back to a show's season list after a long video no longer waits for the add-on's cache; the list is rebuilt once, after the watch is synced |
| 7.5.130 | The first list opened after a long video no longer waits for the add-on's cache cleanup; the background service does it when Kodi is idle |
| 7.5.129 | The setting "Show Restore and Drop rows at the top of lists" is now off by default on a new install (an install that already has it on keeps it on) |
| 7.5.128 | A widget list that was still being built while Kodi quit is no longer saved over the earlier one (In Progress could come back with one show after a quick exit on Android) |
| 7.5.127 | The menu on screen is refreshed once when you change a service or menu switch (an extra check that could refresh it again is no longer used); reopening on a page of a switched-off service still opens the main menu |
| 7.5.126 | Cross-Service Sync waits while Kodi is busy starting a video (scraping, source select, resolving, buffering, after a stop, the last 5 minutes), at most 15 minutes; it still runs during normal playback |
| 7.5.125 | Menu pages are no longer saved by Kodi, so switching a service no longer shows the old menu first; reopening on a page of a switched-off service opens the main menu |
| 7.5.121–7.5.124 | The episodes-left number is current after going Back to a show or season list; one switch hides every bulk row; MDBList API key moved to API Keys; menu pages are always kept for a quick Back (setting removed); the Simkl notification hold of 7.5.120 is removed |
| 7.5.120 | Simkl: when Simkl syncs at the same time as another service, its sync notification stays up about 8 seconds, so Kodi gets to show it |
| 7.5.118 | An episode another add-on plays on its own after one TMDb Helper started (for example Seren's next episode) is no longer reported as the episode TMDb Helper started |
| 7.5.115 | Faster moving between seasons: episode lists are kept for a short time and the neighbouring seasons are prepared in the background |
| 7.5.114 | The MDBList sign-in made in TMDb Helper renews itself (authorize once more to start it) |
| 7.5.108–7.5.113 | Sync button for skins; an emptied account list stays open; at most 3 request-limit pop-ups per service; switch to hide the Restore Dropped rows; duplicate settings rows removed |
| 7.5.98–7.5.107 | Numbering checks before episode and season marks reach Simkl; Drop / Hold menu entries switch to *Remove from …*; QR code for the TMDb user sign-in; MDBList lists open with the sign-in alone |
| 7.5.83–7.5.97 | Production Trakt app and Simkl AUTH V2 (**sign in to Trakt and Simkl again** when updating from an older build); QR codes on the sign-in windows |
| 7.5.59–7.5.82 | Daily request limits with optional saving of changes; service menus follow the main-menu switches; *Hide watched items* in your own lists; watch services start off on a new install |
| 7.5.0–7.5.58 | WeTrakr as a fourth service, including two-way Cross-Service Sync; sync runs with any two of Trakt, MDBList and Simkl; Context Menu in the Movie Calendar; Simkl numbering check |
| 7.0.9–7.0.137 | Calendar improvements; anime sync with Simkl; long seasons shown as separate seasons; copying of removals; playback from other add-ons; TheTVDB artwork and English plot fallback |
| 6.0.12–7.0.8 | The base of the fork: widget refresh fixes, MDBList and Simkl, Cross-Service Sync, Anime and Asian hubs, calendars, Tools menu |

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
