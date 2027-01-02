# TMDb Helper 7.6.0 — Complete Features & Functions Guide

**Version:** 7.6.0 (Enhanced Fork — Personal Build)
**Platform:** Kodi 20 (Nexus) and above; developed and live-tested on Kodi 22
**Base add-on:** [jurialmunkey's TMDb Helper](https://github.com/jurialmunkey/plugin.video.themoviedb.helper)
**License:** GNU GPL v3

---

## Table of Contents

1. [What Is TMDb Helper?](#1-what-is-tmdb-helper)
2. [What's New Since the v6.0.81 README](#2-whats-new-since-the-v6081-readme)
3. [First-Time Setup](#3-first-time-setup)
4. [Navigation & Menus](#4-navigation--menus)
5. [Anime and Asian Cinema & TV](#5-anime-and-asian-cinema--tv)
6. [Calendars](#6-calendars)
7. [Progress Menus (Trakt, MDBList, Simkl, WeTrakr)](#7-progress-menus-trakt-mdblist-simkl-wetrakr)
8. [Playing Things — Players](#8-playing-things--players)
9. [Item Context Menu](#9-item-context-menu)
10. [Widgets & Skins](#10-widgets--skins)
11. [Trakt, MDBList, Simkl and WeTrakr Integration](#11-trakt-mdblist-simkl-and-wetrakr-integration)
12. [Cross-Service Sync](#12-cross-service-sync)
13. [Kodi Library Integration](#13-kodi-library-integration)
14. [Tools & Maintenance](#14-tools--maintenance)
15. [Settings Reference (Plain Language)](#15-settings-reference-plain-language)
16. [Known Limitations](#16-known-limitations)
17. [Power User Appendix](#17-power-user-appendix)

---

## 1. What Is TMDb Helper?

TMDb Helper is a **browsing and widget add-on for Kodi**. It turns the data on TMDb, Trakt, MDBList, Simkl, WeTrakr, TVDb and AniList into movie, TV show, person and list menus, and it can hand any title to a *player* add-on (Seren, Prism, Red Light, Fen Light, Otaku Testing, Umbrella, POV and others) to play it. It does not host or find streams itself.

**Core concept:** Browse a list or calendar → select a title → TMDb Helper asks your chosen player add-on to play it → your watching is recorded to the accounts you connected.

**What this fork adds to the stock add-on:**

- **MDBList, Simkl and WeTrakr** next to Trakt: sign-in, watched marks, resume points, scrobbling, context-menu actions and menus.
- **Cross-Service Sync** between Trakt, MDBList, Simkl and WeTrakr (any two).
- **Native Anime and Asian Cinema & TV** menus (no Otaku add-on needed).
- **Calendars:** a Seren-style month poster grid for movies and a scrollable one-day show page for TV.
- **Progress menus** for each service, split into everything / movies and TV shows / anime / Asian.
- **Faster, more reliable widgets** (disk cache, background rebuild, instant refresh).
- **Tools menu, Account Info screens, a description under every setting and menu row.**
- **Players pack** hosted in the repository.

**Installing:** see `TMDb_Helper_7.6.0_Install_Instructions.md`. Section 3 below summarises it.

### Requirements

| Requirement | Detail |
|---|---|
| Kodi | 20 (Nexus) or newer (the add-on asks for Python API 3.0.1); tested on Kodi 22 |
| Add-on dependencies | `script.module.jurialmunkey` 1.0.4 or newer, `script.module.infotagger` (hosted in the repository), plus `requests`, `pil`, `addon.signals`, `beautifulsoup4` from Kodi's own repository |
| To play titles | A player add-on, and a player file for it (see section 8) |
| Optional | Trakt, MDBList, Simkl and WeTrakr accounts; OMDb, fanart.tv and TVDb keys |

---

## 2. What's New Since the v6.0.81 README

The public README stopped at v6.0.81. Everything below arrived in 6.0.82–7.6.0. The complete per-version list is in `changelog.txt`; Kodi also shows it under **Tools → Changelog**.

### Seren parity and sync engine (6.0.82–6.0.121)

- Simkl and MDBList **status-bucket menus** ported from Seren: Watching, On Hold, Dropped, Plan to Watch (Simkl); Dropped Shows, Collection, Liked Lists, User Lists, Next Up (MDBList).
- **Dropped shows** for Trakt and MDBList, hidden from Progress and Next Up.
- **Simkl Next Up, rating and "Set As Watching".** Simkl lists now include anime.
- **MDBList list management:** Add / Remove To List, New List, Manage Lists. Recently Watched Movies now reads from the MDBList server.
- **Reset Resume Position** for MDBList and Simkl.
- **Bridge redesigned** on Seren's snapshot-delta design: shows are never pushed, season 0 is left out, Trakt is refreshed first, a pushed-ledger and per-cycle cap prevent re-pushing, and Trakt sync now reads every page of its endpoints.
- **Account Info** screens for Trakt, MDBList (quota) and Simkl.

### Anime and Asian menus (6.0.121–6.0.143)

- Anime and Asian Cinema & TV became **two hubs**, each with Movies and TV Shows submenus and a scoped search. The Anime menu is native and AniList-backed. See section 5.

### Tools, descriptions and speed (6.0.144–6.0.159)

- **Tools menu** modelled on Seren's: Sync Tools, Clear Cache Tool, Open Settings Menu, Backup and Reset, Changelog.
- A **one-line description under every setting category, setting and menu row.**
- The changelog is also stored in `addon.xml` so Kodi's add-on information screen shows it.
- **Lists open about twice as fast:** the synced Trakt, MDBList and Simkl data is checked once per list instead of once per item (12 test lists: 11.7 s → 6.1 s).

### Widgets and notifications (6.0.149–6.0.157)

- **Background widget rebuild:** the service rebuilds, in the background, the widgets you opened in the last 24 hours (not while a video plays) and prefetches the next page of a list you are reading.
- A **"Nothing here yet"** row replaces silently returning to the menu when an account list opened by hand is empty; no pop-up is shown for an empty list (removed in 7.5.151).
- Cross-Service Sync shows a progress notification; progress bars are suppressed during playback.
- **Trakt User Lists:** browse any Trakt username's public lists.

### Calendars (6.0.160–6.0.182, 6.0.196–6.0.198, 6.0.202)

- Movie, Asian and Anime calendars; the movie calendar became a Seren-style month poster grid, the TV calendars a scrollable one-day show page. Left / Right now change the day or month even when it is empty. See section 6.
- **The All movie calendars no longer hide films made outside your country** (6.0.197). Trakt's country filter is the country a film was made in, not where it is released, so UK, Canadian or Japanese films releasing in your country were missing. The Asian and Anime calendars keep their own country filters.
- **Selecting a show you do not follow** in a TV calendar now lists the season that is airing there, not always season 1 (6.0.197).
- **Air time and a Today button** (6.0.198): every episode on the TV calendar pages shows its local air time, and the one-day pages have a **Today** button whenever another day is open. Episode times after the next daylight-saving change were one hour off and are now correct.
- **Badges and a watched tick on the TV calendar pages** (6.0.202): an episode that starts a show, opens a season or ends one carries a small badge (**New show**, **Premiere**, **Finale**; also **Mid premiere**, **Mid finale** and **Series finale** where Trakt marks them), and an episode you have already watched gets a green tick and a dimmed row (when watched indicators are switched on for at least one service, see section 3). An episode with no air date shows **No air date** in a show's Unwatched list (it used to show a 1601 date). The calendar pages are kept for 6 hours, so after installing the update the badges appear on pages you have not opened in the last 6 hours. The All TV calendar without a country or genre filter also no longer asks a logged-out user to sign in to Trakt.

### Progress menus (6.0.183–6.0.195)

- **Movies and TV Shows Progress, Anime Progress, Asian Progress** rows in the Trakt, MDBList and Simkl menus, with "All …" names for the unfiltered rows. See section 7.

### Asian improvements (6.0.206–6.0.208)

- **Asian Movies → Trending is cleaner** (6.0.206). Concert films (a film whose only genre is Music) are left out, and a rating from IMDb, TMDb or Trakt only counts once it has at least 50 votes (it was 5), so films with a handful of votes no longer sit at the top. **Most Watched** for Asian movies reads four pages of Trakt's list instead of eight, so it opens faster. Asian Drama is unchanged.
- **Asian Movies calendars use TMDb release dates** (6.0.207). Trakt's calendar held only 0–2 Asian films a month, so **Asian Movies → Calendar** and each country's Movies Calendar now list films by their TMDb release date, most popular first (up to 100 per month), with concert films, animation and documentaries left out. A festival premiere counts as a release date. The other movie calendars still use Trakt.
- **Asian Progress no longer needs the Drama genre** (6.0.208). In the Asian Progress and Movies and TV Shows Progress menus a TV show is Asian when it is Chinese, Korean, Japanese or Thai language and not animation, reality or talk; a Japanese mystery series with no Drama genre used to be listed under Movies and TV Shows. Documentary, news and kids series in those languages now count as Asian there too. The Asian Drama menus still ask for Drama.

### Simkl calendars, anime scores and recommendations (6.0.209–6.0.214)

- **The Asian Drama calendars come from Simkl's public calendar file** (6.0.209). In a test week Trakt's calendar held about 10 Asian shows and 15 episodes where Simkl's file held over 100 shows and about 190 episodes, with identical air times wherever both listed the same episode. The Asian Drama calendars (the menu one and each country's) now read that file for any day it covers (from yesterday to about five weeks ahead); other days still use Trakt. The file is public and needs no Simkl login, so it works even with the Simkl service switched off. Dramas only: sport, reality, talk, game, documentary, news, children and animation are left out.
- **The Anime TV Calendar comes from Simkl too** (6.0.210). In a test week Simkl's anime file listed 149 episodes where Trakt's anime tag listed 41. Simkl numbers every anime cour from episode 1, so each episode is placed in TMDb's season and episode by its air date in Japan, which makes the watched tick and the episode it opens right; an episode that cannot be placed (usually because TMDb has not filed the future episode yet) is listed as **E3**, opens the show and carries the show's poster (6.0.214; before that its row in the calendar window had none). Chinese animation (donghua) is listed too. Days the file does not cover use Trakt. **Tools → Clear Cache Tool → Clear Anime and Asian Lists Cache** also clears the saved Simkl files.
- **Anime scores for skins** (6.0.211). For Japanese and Chinese titles the monitor adds rating properties a skin can show: `myanimelist_rating` and `myanimelist_votes` (from MDBList, now passed on), `myanimelist_rank` and `myanimelist_popularity` (MyAnimeList through Tenrai, or through jikan-edge while Tenrai is down, 7.0.33), `anilist_rating` (0–10), `anilist_rank` and `anilist_popularity` (AniList). The ids come from the ARM service and the answers are saved for 12 hours. The author's copy of Titan Bingie Mod draws them in the home footer after the Letterboxd rating, as **MAL 7.0  #4725** and **AL 6.9**; that is a hand edit of the skin's `IncludesFooter.xml` and is not part of this add-on. See section 10.
- **Anime Recommendations** (6.0.212). For a Japanese-language animation title the item details menu (and the Related Lists context menu) has an **Anime Recommendations** row right after Recommended. It lists what AniList users recommend for that anime, most voted first, matched to TMDb (20 per page with a Next Page); the show page uses the first season's AniList entry, a movie its own, and the title itself is never listed. It is mostly a different and better-ranked set than TMDb's own Recommended (about one pick in seven appears in both). The row is offered only for Japanese-language animation (the language and the Animation genre both have to match, 6.0.213; before that live-action Japanese titles got it too and opened an empty list). 6.0.213 also fixed an empty list for anime that the ARM id service files without a season number, such as Hunter x Hunter. See section 4.

### Main menu switches (6.0.205)

- **Settings → Menus and lists → Main menu** has on/off switches for **Show Movies**, **Show TV Shows**, **Show Anime** and **Show Asian Cinema & TV**. Switch one off and its row leaves the add-on's main menu; all four are on by default. The other main-menu rows (People, Search, Discover, the service menus and so on) are not affected.
- **The watch-service menus follow these switches (7.5.63).** With *Show Movies* off, the Trakt, MDBList, Simkl and WeTrakr menus hide their movie rows; with *Show TV Shows* off they hide their TV rows; *Show Anime* off hides *Anime Progress* and *Show Asian Cinema & TV* off hides *Asian Progress*. *Movies and TV Shows Progress* goes when both Movies and TV Shows are off. Rows that cover movies and TV shows together stay, so a service menu is never empty. Only the rows are hidden, not the titles: *All In-Progress* still lists everything, anime and Asian titles included, and the *Anime Progress* and *Asian Progress* menus keep their movie and TV rows. A widget or link that opens a service menu or a Progress menu directly follows the switches too; custom nodes do not. The setting **Follow the main-menu switches in the service menus** (same place, below *Show Asian Cinema & TV*, on by default) turns this off, and the service menus then show every row.

### Watch services (6.0.203–6.0.204, 6.0.215)

- **A watch service that is switched off disappears from view** (6.0.204). With *Enable Trakt*, *Enable MDBList* or *Enable Simkl* off in Settings → Accounts, that service's row leaves the main menu (and the Trakt rows leave the Movies, TV Shows and People menus, which includes the public Trakt lists such as Trending and Popular), its entry leaves Tools → Sync Tools, its settings fold away (the Details context-menu switch, and for Trakt the page multiplier, next-episode sort, genre icons and request log), and its context-menu entry was already hidden. Everything comes back when the service is switched on again. The In Trakt Lists row of the item details menu and of the Related Lists context menu follows the Trakt switch too (6.0.215; it was the one Trakt-list row that stayed visible).
- **Another service stands in for Trakt** (7.5.169). With *Enable Trakt* off, the Movies and TV Shows menus show the entries of one other service instead: MDBList; if that is off too, Simkl; then WeTrakr. With Trakt on they look as before. Each service menu keeps all of its own entries. Menus now also update after a service is switched on or off, without restarting Kodi.
- **MDBList Watchlist TV shows / Movies** list only their own kind again (6.0.203). MDBList now returns the watchlist in separate movie and show groups, and the list showed both.

### Anime matching and Simkl anime Next Up (6.0.199–6.0.201)

- **A saved AniList-to-TMDb table** (6.0.199). The Anime lists remember which TMDb show or movie each AniList entry is. New matches come from the ARM id service (arm.haglund.dev) and are checked against TMDb before they are used; what ARM cannot settle is found by title search as before, so the lists work as before if ARM cannot be reached. A repeat list build no longer searches again for what is already saved, and a new show is no longer matched to an older series with a similar name (for example the 2026 KERORO instead of the 2014 one). See section 5.
- **Simkl Next Up lists far more anime** (6.0.200). Simkl numbers every anime cour from episode 1 and often has no TMDb id, or a wrong one. The TMDb show now also comes from the saved table, and the episode is placed by the length of the TMDb season or by matching the cour's AniList start date to TMDb's air dates. On the author's account 15 of 16 anime rows were placed (7 before). See section 7.
- **Tools → Clear Cache Tool → Clear Anime and Asian Lists Cache** also clears the saved matches (6.0.199). 6.0.201 makes sure no stray temporary file is left behind when the table cannot be saved. 6.0.202 asks TMDb for a franchise's seasons side by side, so the first Next Up open after the cache is cleared is quicker.

### Arctic Fuse 3 and version 7 (6.0.216–7.0.2)

- **Version 7 numbering** (7.0.0). Arctic Fuse 3 3.4.0 asks for TMDb Helper 6.17.9 or newer, and the signde repository that skin points to carries 6.17.9. Both builds use the same add-on ID and Kodi installs the highest version it can see, so the signde build would have replaced this fork. The fork is therefore numbered 7.0.0 and up: it satisfies the skin's version check and Kodi keeps this build, so automatic updates can stay on.
- **Cast and Crew rows in Arctic Fuse 3** (6.0.216). The skin builds those rows from `TMDbHelper.ListItem.Monitor.TMDb_ID`, `…TMDb_Type`, `…Season` and `…Episode`, which this fork's monitor did not set, so the Actors row was empty or wrong when a movie was selected. The monitor now sets all four for the focused item. Tested for movies; the TV-episode case is source-verified only.
- **No more `trakt_history_stats` errors** (7.0.0). Newer skins request a watch-history stats route, `info=trakt_history_stats`, that this fork did not have, so every request logged a "not valid route" error even with Trakt switched off (the Trakt switch was never the cause). The route now exists as an empty placeholder: it returns nothing and raises no error, so a skin widget that depends on it stays blank.
- **MDBList Next Up no longer treats every started show as finished** (7.0.1, 7.0.2). The cross-service bridge writes every started Trakt show to MDBList as a whole-show mark, plus whole-season marks. MDBList Next Up credited those marks, so a show you were halfway through counted as finished and the list (including Anime Progress → Next Up) came back empty. Next Up now ignores a whole-show mark for any show that has individually watched episodes, and credits a whole-season mark only for a season with no individually watched episode. See section 7.

### Speed on Bingie and on Android (7.0.3–7.0.6)

- **Re-Use Language Invoker switch** (7.0.3). Kodi can keep TMDb Helper's Python process loaded between calls, which makes widgets and menus start faster. It is **off by default**. *Settings → Expert → Other* shows its status and a *Toggle Re-Use Language Invoker* button; Kodi must be restarted to apply a change, and an add-on update keeps your choice. In the author's tests Kodi 22 RC1 crashed in some runs with it on and in none with it off (see section 16), so leave it off unless you want to try it, and switch it off again if Kodi starts crashing.
- **Skin row cache and background page build** (7.0.4). Titan Bingie Mod's hub rows and banners are cached on disk like widgets, so they open at once and refresh in the background after a sync; the same list opened with and without a `reload=` token shares one cache. While Kodi is idle (no video playing, no input for 30 seconds) the pages of your skin that have no cache yet are built in the background. Two switches in *Settings → Widgets and speed*, both on by default: *Cache the rows and banners of the skin* and *Build every page of the skin in the background*. Lists you open yourself (Show all, searches, details) are never cached. On the author's PC the six rows of the Movies page all came from the cache in 0.4–0.5 s each, and after a restart all 31 start-up list requests did.
- **Faster list opening** (7.0.5, 7.0.6). Lists with nothing to look up (Trending, Popular, a Trakt list) skip the TMDb ID lookup (7.0.5). Each list request now searches Python's own library first instead of every add-on's library folder, which matters most on Android where those folders sit on slow storage, and Titan Bingie Mod's cached rows no longer set row properties that the skin never reads (7.0.6). In Kodi's log on an Nvidia Shield a typical request went from about 1.65 s to about 1.3 s. Each widget still runs once every time you return to Home, and every add-on that starts with Kodi is its own Python process, so on a slow device the first minute after launch stays the slowest.

### Idle slowdown fix (7.0.7)

- **Widgets no longer slow Kodi down the longer one stays selected** (7.0.7). While a widget item was selected and Kodi was otherwise idle, the background service started a new read-ahead thread about five times a second and never joined it. On the author's Windows PC each unjoined thread kept one handle for good, so Kodi's handle count climbed by several thousand within an hour and it got slower. A finished read-ahead thread is now joined, only one read-ahead step runs at a time, and nothing is started once the queue is empty; in the author's tests the handle count then stayed flat through repeated idle periods and 80 moves through a widget row. This was measured on Windows only. The Nvidia Shield runs a different Python version and was not measured, so this fix is not known to cure slowness on the Shield, although it also stops the thread being started five times a second there.
- **Sync databases add their columns once per run** (7.0.7). The Simkl and MDBList sync databases now add their missing columns once per run instead of once per object. This removes about a thousand duplicate-column error lines a minute from Kodi's log and many database connections.

### MDBList In-Progress (7.0.8)

- **MDBList In-Progress lists every show you have started and not finished** (7.0.8). It used to list only the shows with an episode paused part-way in MDBList's playback list, so a show you were following between episodes was missing. It now works like Trakt's In-Progress: a show with a watched episode and a later aired episode still unwatched (the Next Up rule), or with an episode paused part-way, newest first. Dropped shows are left out, and a show whose only entry is a player started at 0% is no longer listed. Movies paused part-way are listed as before, and the Anime, Asian and Movies and TV Shows Progress lists follow the same rule. With *Hide watched* on (Settings → Menus and lists) these shows now stay in the list even when the local watched count, which counts MDBList's whole-show marks, reads "all watched"; a widget that was already cached keeps its old list until it refreshes. Each open reads MDBList's playback, watch history and dropped lists, so the first open can take a few seconds (about 12 s on the author's account, 3 s afterwards).

### Library, Next Up and playback progress fixes (7.0.9–7.0.12)

- **Adding an MDBList list to the Kodi library reads the whole list** (7.0.9). Adding an MDBList list to the library, or keeping it in the library monitor, only read the first 20 items of the list (up to 60 with the page multiplier raised) and left the rest out. It now reads the whole list, page after page, before adding it. If a later page cannot be read, the list is not added, rather than being added part-way.
- **MDBList Next Up leaves out dropped shows** (7.0.10). A dropped show that still had an aired episode you had not watched kept coming back as its next episode. Shows on your MDBList dropped list are now left out, as they already were in MDBList In-Progress. Opening Next Up makes one extra request to MDBList to read the dropped list; if that read fails, the list is shown as before.
- **Movies with the same title and year keep their own library folders** (7.0.11). Adding movies to the Kodi library overwrote a movie with another one that had the same title and year, so only the last of them was kept (for example two different films both called Watermelon (2026)). The second film now gets its own folder with its TMDb ID added to the name, as TV shows already did.
- **MDBList playback progress is saved** (7.0.12). While a movie or episode played, pausing or stopping it below 75% sent MDBList a progress value with many decimals, which MDBList rejects; the error was dropped without a trace, so the item never reached your MDBList In-Progress or the website. The progress is now rounded to two decimals, for the player and for the Trakt-to-MDBList resume sync, and a refused progress update is written to the Kodi log.

### Playback started by other add-ons (7.0.13–7.0.18) and scrobbling fixes (7.0.20–7.0.23)

- **Scrobble items played by other add-ons** (7.0.13). On by default from 7.0.57 (it was optional and off before): Settings → Playback, group Playback started by other add-ons. When another add-on such as Elementum plays a movie or an episode, TMDb Helper sends it to MDBList and Simkl like its own playback: the resume point while it plays or stops, and watched from 75%. Only an item whose TMDb ID is in Kodi's info for the playing video is reported; with no TMDb ID nothing is sent. A service the playing add-on reports to itself is skipped, and so is the watched mark when the service shows the add-on already reported it. Every report or skip is written to the Kodi log.
- **Include Trakt** (7.0.13). A second switch, off by default, shown only when Trakt is enabled and usable only when the first switch is on. It sends these items to Trakt as well. Leave it off if the playing add-on reports to Trakt itself, as Elementum and Seren do: each report adds a history entry on Trakt, so a second report is a duplicate.
- **Seren is recognised** (7.0.14, 7.0.15). Seren plays a plain stream URL, so Kodi never says which add-on started it. Seren 3.9.58 and later name themselves in a Home window property while they play, and TMDb Helper accepts that only when it matches the item that is playing. With Seren 3.9.58 or later, a service Seren reports to itself (Trakt, MDBList, Simkl, as set in Seren) is left to Seren instead of being reported twice; from 7.0.15 this covers Seren episodes as well as movies. Older Seren versions behave as before. Tested with Seren and with a stand-in player.
- **Elementum episodes are recognised** (7.0.18). Elementum tags an episode with the show's IMDb ID only and no TMDb ID, so before 7.0.18 an episode it played was treated as unidentified and nothing was sent (a movie was fine). TMDb Helper now looks up the show's TMDb ID from that IMDb ID (a cached TMDb lookup by ID, never a title search) and reports the episode like a movie. Tested with a real Elementum play of an episode: the progress reached MDBList and Simkl. A service lists a play as in progress only once it has passed a few percent, so a very short play shows nothing there.
- **A pause sent as playback starts no longer resets saved progress** (7.0.20). Kodi reports a pause the moment playback begins, before any playing time is known, and TMDb Helper sent it as 0% to MDBList and Simkl, which accepted it and replaced the progress they already held for that episode or movie. Nothing is sent now until playing time has been measured. Tested by replaying an episode that already had 12% saved: MDBList and Simkl kept 12% after the replay was started and stopped near the beginning. Trakt cannot keep a resume point across a new start: it drops the item's resume entry when a play begins, then records the next pause or stop.
- **The log shows what was sent to each service** (7.0.20). When a movie or episode starts from TMDb Helper's player, one line says what Trakt, MDBList and Simkl will get (or why one is skipped), and every post afterwards adds a line such as "Scrobble MDBList pause tv 33050 S1E2 at 12.0%: HTTP 200". A play that does not show up on a service can be traced from these lines. Tokens and keys are now masked in the lines a failed request writes to the log (jurialmunkey common 0.2.36, installed with this update). Older versions printed them, so delete any Headers: lines from a log made with an older version before posting it.
- **A movie or episode finished from a resume point leaves MDBList In Progress** (7.0.21). MDBList keeps an item's resume entry when the item is marked watched, and TMDb Helper only cleared that entry when it already knew its ID, which arrives with a later sync. A movie finished from a resume point therefore stayed in In Progress and went back to "watching" on the next sync. The entry is now looked up on MDBList when the item finishes and cleared, and the log says "Scrobble MDBList clear ...: 1 of 1 resume entries cleared". Tested in Kodi: a movie with a saved resume point, played past 75%, was watched on Trakt, MDBList and Simkl with no resume entry left on any of them.
- **Lists and widgets catch up as soon as you stop** (7.0.22). Stopping a play before the end could leave the In Progress widgets and the open list showing the old state until you opened the In Progress list yourself, and a finished episode's watched tick on Trakt could wait for the same. Trakt ran its refresh before MDBList and Simkl had posted, MDBList and Simkl did not refresh at all below 75%, and a play started by another add-on refreshed nothing. Now one step runs after every service has posted: Trakt's watched and resume data are synced, then the open list and the widgets are reloaded. The log shows "Post-stop refresh ...". Tested in Kodi with an early stop and with a finished movie and episode, and with a real Elementum episode played directly (not through TMDb Helper): an early stop refreshes, MDBList and Simkl mark the episode watched from 75%, Trakt from 80% (between 75% and 80% Trakt keeps it as a pause), and the refresh follows.
- **Simkl In-Progress shows and episode actions** (7.0.22). All In-Progress TV Shows on Simkl listed only shows with a part-watched episode, and Simkl removes that entry when the episode finishes, so a show dropped off the list while it still had episodes to watch. It now also lists every show Simkl has as watching with a watched episode and one still to watch, newest first. Set as watched and Set as unwatched now appear in Simkl episode lists, using TMDb season and episode numbers (Simkl numbers anime episodes the TVDB way, so an anime episode can land on a different one). Only the option that applies is shown: Set as unwatched when TMDb Helper recorded the episode as watched or the list shows it as played, otherwise Set as watched. With Cross-Service Sync on, the action is mirrored to Trakt and MDBList.
- **Watched and resume data stay in step with MDBList and Simkl** (7.0.23). Episodes you watched or unwatched on MDBList somewhere else (the website, another device or another add-on) kept their old state in TMDb Helper until you next watched a movie, because the change stamp TMDb Helper checked only moves for movies. It now also follows MDBList's episode, season and history stamps, so the next list you open picks the change up (within about ten minutes, the time the stamps are kept); resume points saved for episodes elsewhere are re-read the same way. Removing a resume point on MDBList moves no stamp and is not seen until the next pause or stop. On Simkl, an episode you unwatched on simkl.com could stay marked watched in TMDb Helper's own data, so the Simkl episode menu kept offering Set as unwatched; after a sync TMDb Helper now drops its own watched mark for the episodes of a show that Simkl lists with no watched episodes. A show that still has some watched episodes on Simkl is left as it is, so unwatching a single episode of such a show is not picked up. Tested in Kodi with an episode marked and unmarked on MDBList only, an episode resume point created on MDBList only, and a stale Simkl episode mark.

### Next Up and Trakt library fixes (7.0.16)

- **MDBList Next Up no longer stops at 20** (7.0.16). MDBList Next Up, and the Anime and Asian Next Up rows, stopped at 20 episodes with no Next Page item, however many shows you were following. It now lists the next episode of every show you are following, looking through your 200 most recently watched shows (it used to look at 60), and pages them like any other list: 20 per page with a Next Page item (for a widget, turn on Settings → Widgets and speed → Next page item), or all on one page by raising the page multiplier for Trakt basic lists. The first open after updating can take longer while TMDb details of the extra shows are fetched; they are cached after that, and a widget you had already opened can keep showing its old list until the next sync refreshes it.
- **Trakt lists are added to the library in full** (7.0.16). Trakt sends a list 100 items at a time, and adding a Trakt list or your Trakt watchlist to the Kodi library, or keeping it in the library monitor, only read the first page, so a list of 300 items arrived as 100. All pages are now read before the list is checked against the size limits (500 TV shows and 2,500 movies per list, unchanged); if a page cannot be read, the list is not added, rather than being added part-way. A free Trakt account can also be limited in how many items a list may hold, so check the count on trakt.tv if a list is shorter than you expect.

### List sort order (7.0.17)

- **One setting sorts your Trakt, MDBList and Simkl lists** (7.0.17). Settings → Context menu → List sort order. The choices are Service order (the default), Release date newest or oldest first, Date added newest or oldest first, and Title A to Z or Z to A. Service order changes nothing: every list stays as the service gives it. It applies however a list is opened (a menu, a widget or a skin row): on Trakt to the watchlist, collection, favourites, history, In Progress and Trakt lists you open; on MDBList and Simkl to watchlists, collections, history, In Progress, Dropped, Next Up and, on MDBList, any list you open. Changing it takes effect at once, also for widgets you had already opened.
- **What it does not touch** On Trakt, a sort already in a menu or widget path (for example one chosen with a list's own Sort by menu) wins over this setting. Trakt lists that are defined by their own order (Recently Released, Anticipated, Most Watched), Trakt episode lists (On Deck, Next Up), Trakt Dropped and Trakt charts (Trending, Popular and so on) keep their order, as do calendars and TMDb lists. MDBList and Simkl Next Up list episodes, so only the title sort changes them, and it sorts by the show's title. MDBList lists you open, public ranked ones included, are sorted too, and MDBList has no sort in the path to win over the setting: to keep a ranked MDBList list in its own order, leave the setting on Service order.
- **Release date and date added** Release date is TMDb's release date for a movie and first air date for a show. A title TMDb has no date for goes to the end of the list whichever way you sort (an unannounced film, for example). Date added comes from Trakt for watchlists, favourites and lists, and from Simkl for Plan to Watch; TMDb Helper gets no added date from MDBList, so with Date added its lists, and the Simkl lists other than Plan to Watch, stay in service order. The first time a list is opened with Release date, TMDb details are looked up for every title in it (one lookup each), so a long list can take a while; they are cached after that.

---

### Anime from the offline Fribb list (7.0.24–7.0.28)

- **Anime lists find the TMDb page in an offline copy first** (7.0.24). The Anime lists (and the anime part of Simkl Next Up) look up the TMDb page for each AniList title in an offline copy of the Fribb anime-lists file first, and only ask the ARM web service about titles that copy does not know. The service downloads the copy once a week (about 7.5 MB), and only after TMDb Helper has looked up an anime title once; until it exists, and whenever it cannot be read, the lists work as before. Every id is still checked against TMDb before it is used. See section 5.
- **Anime episode enrichment works for every anime the Fribb list knows** (7.0.25, 7.0.26). With Anime episode enrichment on (Settings → General), the episode titles, plots, pictures and run times of an anime come from AniZip for every anime the Fribb list knows, not only for shows you have already browsed in Seren. The right season of the series is found from the Fribb list, and a result is only used when the episode's air date agrees with TMDb's (within three days), so a wrong match shows TMDb's own data instead. English titles replace TMDb's only when AniZip has a real one, never "Episode 5". The data is fetched once per series part and kept for 30 days (one day while it is airing). Shows the list does not know still use Seren's cache as before. In earlier versions this setting was not connected to anything, so it had no effect; it is now. Turn it off to see TMDb's own data. An anime part that the Fribb list lists without its TMDb season is not matched to AniZip episodes, because for series like these the episode order often differs between AniZip and TMDb (Medabots showed AniZip's titles on the wrong episodes while the air dates still agreed) and a wrong title is worse than TMDb's own. If AniZip answers in an unexpected format, that is now handled like any other failure (the answer is skipped for ten minutes, and fetching pauses after two failures in a row) instead of asking again for every episode of the list.
- **Anime ranks and scores use the offline copy** (7.0.27). The MyAnimeList rank and popularity and the AniList rating, rank and popularity (section 5 and section 10) find the MyAnimeList and AniList page of a movie or show in the offline Fribb copy instead of asking the ARM web service for every title. ARM is only used when the copy cannot answer: it does not exist yet, it is older than two weeks and does not list the title, or it cannot be read. Titles that are not anime need no request at all while the copy is fresh. The copy is rebuilt once after this update (the service does it within a few minutes, once you have opened an anime list), then weekly as before.
- **Simkl Next Up asks TMDb for fewer seasons** (7.0.28). In Simkl Next Up, an anime cour of a long TMDb series (many seasons under one TMDb id) needs one TMDb season instead of every season to find its episode, when the offline Fribb list names that season and the episode it points to is the one airing nearest the cour's AniList start date. Anything else is looked up as before, so the episodes shown do not change. For a series with 25 seasons that is 2 TMDb requests instead of 26 on the first open after the cache expires; it makes no difference for shows with one season. Next Up also logs, per anime row, which way it found the episode and how many TMDb requests it needed (debug log).

### Sync removals, resume points and Simkl fixes (7.0.29–7.0.33)

- **Simkl options on an episode show their menu** (7.0.29). A Simkl episode has just one action, and picking Simkl from the episode's context menu used to run it at once, marking the episode watched or unwatched without asking. The menu now always shows its list first. An action started by name, such as a skin button for Simkl watched, still runs at once.
- **Trakt stop points and Simkl episode ticks** (7.0.30). After you stopped an episode early, its resume point only showed in the episode list once you had opened Trakt In Progress, because the playback points of a show were read with a request Trakt rejects (HTTP 400). They are now read from the list that In Progress uses, so the stop point shows straight away. And with Simkl as the only service showing watched marks, an episode you finished or set as watched on Simkl is now ticked in the episode list (an episode you only marked on the Simkl website still shows no tick).
- **A Simkl "not found" answer is no longer taken as watched** (7.0.31). When Simkl did not recognise a movie or episode by its TMDb id it still answered OK but recorded nothing, so the item stayed unwatched on Simkl while TMDb Helper showed it watched. TMDb Helper now reads the answer, tries once more with the IMDb and TVDB ids, and marks the item watched in its own lists only when Simkl took it. The same check now applies when a watched mark or a plan-to-watch add is copied to Simkl from the Trakt or MDBList menus. A show that Simkl lists as anime is recognised but its episode is still not added, because Simkl numbers anime differently.
- **Cross-Service Sync copies removals made elsewhere** (7.0.32). New setting on the Sync page, *Copy removals made elsewhere*: *Off*; *Log only* (writes what it would remove to the Kodi log and removes nothing); *Watchlist and collection* (the default at the time, *Log only* since 7.5.52: an item you take off a Trakt, MDBList or Simkl watchlist or collection on the website or in an app is taken off the other services too); or *Also watched history* (the same, and marking an item unwatched elsewhere unwatches it on the others; this deletes every play of the item on the other services, so it is a separate choice). Before this, such a removal was only never undone. Safeguards: an item must be missing on two sync runs in a row before anything is removed; if many items disappear from a service at once (more than 10, or 5% of what was synced) nothing is removed, because that looks like an incomplete read; an item that was played again on another service since the last run is kept and put back; a Simkl item that only moved to another status (dropped, on hold, completed) is not treated as removed; and everything the sync removes is first written, with its watch dates, to *bridge_removals.jsonl* in the add-on's data folder. Trakt removes an item from its watchlist when you watch it, so that now also takes it off your MDBList and Simkl watchlists. If you turn Cross-service sync back on after a long break, leave *Also watched history* off until one run has finished.
- **The sync no longer overwrites newer resume points** (7.0.31, 7.0.32). The sync copies Trakt's resume points to MDBList and Simkl. It used to send them on every run from a local copy that was not refreshed first, which could put a finished item back In Progress or overwrite progress made on MDBList or Simkl since. It now refreshes the copy first and sends nothing if it cannot; it sends a point only when the other service has none for the item or Trakt's is newer; it skips an item that MDBList or Simkl recorded as watched after Trakt saved the point (Trakt marks watched from 80%, they from 75%); and Simkl, which keeps one resume point per show, gets only the episode stopped most recently. Posts that get no usable answer are counted in the Kodi log.
- **MyAnimeList rank and popularity fall back to jikan-edge** (7.0.33). Tenrai is still asked first. When Tenrai cannot be reached, errors or answers with something unreadable, the rank and popularity come from jikan-edge (jikan.lucashdo.com) so they keep showing while Tenrai is down. jikan-edge is not asked about a title Tenrai says MyAnimeList does not have, and only the MyAnimeList id is sent. If Tenrai hangs instead of failing, the first open of each title waits for it and shows no rank; the rank appears from the second open. jikan-edge is a one-person service with no uptime promise, so it is a second source, not a guarantee. AniList scores are not affected. See section 10.

### Lists, widgets and Simkl scrobbling (7.0.34–7.0.38, 7.0.41, 7.0.45)

- **Trakt Next Up survives a Trakt timeout** (7.0.34). Before, a single Trakt timeout while the next episodes were being synced ended the whole sync with an error and the list failed to open. That show is now skipped for this sync and the rest of the list loads.
- **In Progress no longer hides shows you are partway through** (7.0.35, 7.0.36). With *Hide watched* on, a show you were partway through could vanish from the In Progress / Currently Watching widgets. MDBList's watched total also counted watched specials (season 0), and MDBList and Simkl can hold every aired episode of a show as watched after one whole-show mark, so the show read as finished. The MDBList total now counts regular episodes only (the stored data is rebuilt once after the update), and the In Progress list uses Trakt's own count, the same service that decides which shows belong in it. Other lists are unchanged.
- **Anime episodes are sent to Simkl as the anime entry first** (7.0.37, 7.0.38). Simkl keeps every cour of an anime as its own entry and places TMDb season and episode numbers by TVDB season, so a merged season could be refused (The Apothecary Diaries S01E49, Frieren S01E31) or accepted into the wrong cour with a success answer. A finished anime episode, and the resume point written when you pause, are now sent to Simkl first as the entry they belong to: its AniList and MyAnimeList ids and its number inside the entry. The entry comes from the offline Fribb list and is used only when the episode's air date agrees. If Simkl does not take it, or the episode cannot be matched to an entry, the TMDb numbers are sent as before. A mark that Simkl refused is no longer shown as watched in the lists for such an episode. Other shows and movies behave as before.
- **The number on a show's poster follows a mark** (7.0.41). The unwatched / watched number on a show's poster did not change when you marked one episode, because the MDBList and Simkl totals were only refreshed by the next periodic sync (the number shown is the highest of the Trakt, MDBList and Simkl totals). A mark now recounts the MDBList totals and moves the Simkl totals by the change. Bulk-marked seasons and shows are left alone, and specials count only toward their own season.
- **Trakt Next Up no longer hides a show because of MDBList or Simkl marks** (7.0.45). An episode Trakt names as the next one to watch was hidden by *Hide watched* when MDBList or Simkl had it marked watched (for example one day's bulk mark of a whole show), so the show vanished from the Trakt Next Up list. That list now uses Trakt's own watched state for its episodes, as In Progress already does for its shows.

### Long seasons shown as separate seasons (7.0.39–7.0.47)

- **Seasons as they aired** (7.0.39). A show that TMDb lists as one long season (The Apothecary Diaries is one season of 60 episodes, Jujutsu Kaisen one of 59) is shown as the separate seasons it aired in, in every skin: a Season 1, Season 2, Season 3 list, each opening its own episodes numbered from 1. The seasons come from a TMDb episode group, and only when the group is season-style (type Production or TV) and its seasons hold exactly the show's episodes, none missing and none twice; any other show keeps TMDb's own seasons. Only the numbers, names and counts that are drawn change: playing, watched marks, syncing and Next Up still use TMDb's real season and episode, and other add-ons such as Seren keep TMDb's numbers. Other lists (Next Up, In Progress, calendars, the show's page and its Up Next button) use the same numbers once the show's season list or page has been opened; the layout is remembered for a day. Switch it off with *Show long seasons as separate seasons* (Settings → Menus and lists, on by default; not used with *Flatten seasons*).
- **Episodes beside the season list reload after a mark** (7.0.40). In a skin such as Bingie the episodes shown beside the season list now reload at once after you mark an episode watched or unwatched, instead of only after reopening the window.
- **Skin buttons use the real numbers** (7.0.44). Bingie's Refresh details, Select artwork and episode info buttons sent the layout numbers (season 3 episode 2 of The Apothecary Diaries), which TMDb does not have. They are turned back into TMDb's own numbers (season 1 episode 50) before the request runs. Other shows are untouched.
- **Select artwork changes only that season** (7.0.47). A pick made on a laid-out season is kept for that season only; seasons with no pick of their own keep showing real season 1's artwork.

### Cross-Service Sync: runs on changes, anime episodes and anime un-watches (7.0.42–7.0.55)

- **Run when something changes** (7.0.42, 7.0.43, 7.0.46). New switch *Run when something changes* (Settings → Sync, on by default at the time, off since 7.5.52; it matters only while *Mirror actions across enabled services* is on). The sync no longer waits for its interval: it runs about 20 seconds after you mark something watched, change a list in Kodi or finish a video, and when Trakt, MDBList or Simkl report new activity (checked every 2 to 5 minutes, so a change made on a website or in an app is found too). *Sync Interval* stays as a safety net. A removal made elsewhere must now have been missing for 3 minutes before it is copied to the other services, and a run that leaves removals waiting is followed by another about 3 minutes later; a removal that never finishes (for example one Simkl keeps refusing) counts only for a few minutes, so it no longer causes extra runs after every change. MDBList's activity answer carries the server's clock, which differs on every request, so it is ignored; otherwise MDBList would have started a full sync every 5 minutes. A resume point that Simkl refuses twice in a row (a title it does not know answers 404) is no longer posted again on every run, only when it changes or after a day.
- **Anime episodes from Simkl** (7.0.48–7.0.50, 7.0.53). New setting *Anime episodes from Simkl* (Off / Log only / On; default *Log only*). Simkl numbers every anime cour from episode 1, so its anime episodes never matched the TMDb numbers Trakt and MDBList use. Each entry's episodes are now matched to TMDb seasons with the Fribb anime list; an entry that needs an episode offset, or shares its TMDb season with another entry, is only taken for episodes whose air dates AniZip and TMDb agree on (7.0.53 also places the second cour of a series that TMDb keeps in season 1, such as Solo Leveling, by episode counts, each episode confirmed by its air date). With the setting On, the episodes you watched on Simkl are copied to Trakt and MDBList with the date Simkl recorded, also when MDBList (which stores no date) is the service that sends them. An episode that cannot be matched with confidence, or whose TMDb season does not exist, is left out, never guessed. *Log only* writes what would be copied to the Kodi log and changes nothing.
- **Anime episodes to Simkl** (7.0.51, 7.0.52). New setting *Anime episodes to Simkl* (Off / Log only / On; default *Log only*) sends the anime episodes you watched on Trakt to Simkl. Each episode is matched to its Simkl entry with the Fribb list and the AniZip air date, checked by reading it back through the same mapping, and sent as an anime episode with Trakt's own watch date. Entries you dropped on Simkl are skipped, what Simkl already has is not sent again (an entry Simkl holds as completed in one go counts as already watched), and everything sent is written to *bridge_anime_simkl.jsonl* in the add-on's data folder. Episodes watched before this version are included.
- **Anime un-watches** (7.0.54, 7.0.55). New setting *Anime un-watches* (Off / Log only / On; default *Log only*): an anime episode you un-watch on Simkl is un-watched on Trakt and MDBList, and one you un-watch on Trakt or MDBList is un-watched on Simkl. Simkl is judged by the entry and episode number it really recorded, never by TMDb numbers, so a changed mapping cannot remove anything; entries moved to dropped or plan-to-watch, or that lose every episode at once, are left alone. It works on top of *Copy removals made elsewhere* (set that to *Also watched history*) and its guards. An episode played again on a service shortly after the bridge removed it there is kept and carried to the other services instead of being removed again (7.0.55).
- **Trakt's list lags after a bulk send** (7.0.50). After the bridge sends many episodes to Trakt, Trakt's own list takes a while to show them, so they looked removed and could be sent a second time. Episodes the bridge just sent are now remembered until Trakt lists them (24 hours at most) and are neither removed nor sent again meanwhile.

### Playback: one reload, skips and add-on plays (7.0.56–7.0.58)

- **One reload when a play ends** (7.0.56, 7.0.58). Finishing or stopping a play reloaded the open list (Bingie's season view, for example) and the widgets up to three times: MDBList and Simkl each reloaded as soon as they had posted, and Trakt reloaded last, after its sync. TMDb Helper now reloads once, after the slowest service has finished, for plays it started itself (7.0.56) and for plays another add-on started (7.0.58). The MDBList and Simkl indicators therefore appear when that reload runs, not slightly earlier. Kodi can still refresh a list by itself when you return to it. Checked with real plays on a Kodi 22 test instance (one reload line per stop, where three were logged before); not yet checked in Bingie's season view itself.
- **Skipping during a play updates Trakt** (7.0.56). Trakt works out the *watching* time from the last start or pause it received, so after a skip it kept showing the old time. A few seconds after the last skip TMDb Helper now sends Trakt the new position, once for a run of skips and not while the video is paused. MDBList and Simkl take a position on pause and stop only, so they are unchanged. Fast-forward and rewind (the speed buttons) are not covered.
- **Scrobble items played by other add-ons is on by default; Kodi library items are left out** (7.0.57). The switch (Settings → Playback → Playback started by other add-ons) is now on for new installs and for any install that never saved a value; a value you saved is kept. It covers every play an add-on started, not only Elementum. A Kodi library item that no add-on plays (a file played straight from your library) is not reported by this setting, for everyone who has it on; a library item played through an add-on's .strm file still counts. *Include Trakt* stays off by default. Turn the main switch off if you do not want these plays sent.

### Artwork language (7.0.59)

- **English fallback also works with "Prefer artwork from TMDb first"** (7.0.59). That setting used to stop TMDb Helper asking TMDb for English artwork, so after changing the language many clearlogos were missing and the English fallback did nothing. English is now requested whenever *Fallback to English when main language unavailable* is on (it is on by default).
- **Logos and landscapes are picked by language** (7.0.59). Your language first, then English, then artwork without a language; the TMDb votes only decide inside each group. Before, the highest-voted one won whatever its language, so an English logo with more votes could replace one in your language. An item already built keeps its artwork until it expires (14 days) or is refreshed; changing the language starts fresh.

### Tools menu: Clear All Cache (7.0.60–7.0.61)

- **Clear All Cache clears all the caches** (7.0.60–7.0.61; TheTVDB added in 7.0.69). Tools → Clear Cache Tool → Clear All Cache was called Clear Cache and opened a list where you picked one cache and confirmed each pick. It now asks once, then clears the TMDb, Trakt, fanart.tv, TheTVDB, OMDb and item details caches together (TheTVDB since 7.0.69). Clear Search History and Clear Anime and Asian Lists Cache keep their own entries. Since 7.5.172 it also deletes the saved season, episode, search and home row lists, and the recent searches used to prepare results; the first visit to each list afterwards is slower.

### Playback: no Trakt start after a stop (7.0.62)

- **No Trakt start after a stop** (7.0.62). When a video ended just after a jump to the end (for example Seren's automatic credits skip), TMDb Helper could send Trakt a start at about 100% after the stop had begun, so Trakt could show the finished item as playing again. The position update after a skip is now dropped once a stop has begun, and a stop waits up to 5 seconds for an update that is already being sent.

### Widget cache: language is now part of the cache key (7.0.63)

- **Clearlogos and other widget art could stay in the wrong language, or go missing, after a language change** (7.0.63). A widget or skin hub row caches its fully-built artwork on disk, but the cache key never included the add-on's language, so a widget built once under one language kept serving that same cached artwork forever after switching languages. The cache key now includes the language, so each language gets its own cached entry; it rebuilds the next time that widget loads. This does not cover a list opened and paged through in the full library window — that always went through a separately, correctly language-keyed cache.

### Tools menu: Clear Cache restored alongside Clear All Cache (7.0.64)

- **Clear Cache (the one-at-a-time picker) is back in the Tools menu, above Clear All Cache** (7.0.64). 7.0.60–7.0.61 (above) replaced it with Clear All Cache and dropped it from the menu, though the underlying picker kept working from Settings → Expert → *Delete cache*. Both are now in Tools → Clear Cache Tool: **Clear Cache** asks which of TMDb, Trakt, fanart.tv, TheTVDB (since 7.0.69), OMDb or Item Details to clear, one at a time; **Clear All Cache** clears all six together after a single question.

### Fixes taken from upstream (7.0.65–7.0.66)

- **fanart.tv artwork URLs are fully encoded** (7.0.65). Only spaces used to be replaced in a fanart.tv image address, so an address with any other character that needs encoding could fail to load its image. All of them are encoded now. Taken from upstream TMDb Helper.
- **The rating property shows one decimal place** (7.0.66). The rating window property (`TMDbHelper.ListItem.Rating`) shows 7.8 instead of 7.789. Taken from upstream TMDb Helper.
- **Next Up after a Trakt reset (rewatch) continues after your furthest episode** (7.0.66). After you reset a show on Trakt and rewatch it, Next Up offered the first episode you had not rewatched yet, so episodes you skipped came back again and again. It now continues after the furthest episode you have watched since the reset, and a show whose last aired episode you have watched since the reset no longer appears in Next Up. A Trakt show with an episode marked completed but no watch date could also be missing from Next Up after a reset; that is fixed too. The change applies the next time Trakt reports new watch activity; Next Up entries already cached are not recomputed before that.

### Artwork from TheTVDB (7.0.67–7.0.70)

- **Optional TheTVDB source for clearlogos and fanart** (7.0.67). Settings → General → Artwork → *Fill missing clearlogos and fanart from TheTVDB* (**off by default**). It only fills gaps: TheTVDB is asked only when TMDb and fanart.tv gave no clearlogo or no fanart, and it never replaces what they found or what you picked by hand. Clearlogo order: your language, English, no language. Fanart order: textless, then your language. Where the fanart.tv lookups (lists, widgets, service) are off, it only reads answers already stored, so it adds no network work there. To keep slow devices responsive it has a 4 second timeout, keeps its answers 30 days (also "nothing found") and is left alone for a few minutes after a failed login or request. Shows and seasons use the show's artwork; movies are found through their IMDb id. Turning the setting on or off rebuilds widgets once; items already built keep their artwork until rebuilt or refreshed. It uses the add-on's own TheTVDB login, so no key has to be entered.
- **Changing the artwork-language options refreshes the artwork (GitHub issue #9)** (7.0.68). Changing *Fallback to English when main language unavailable*, *Prefer artwork from TMDb first* or the widget fanart.tv lookup setting now refreshes artwork the way a language change does; before, items and widgets already built kept their old artwork. Turning Fallback to English off rebuilds items as you browse them (they are stored under a separate name only while it is off, so nothing changes while it stays on, and artwork you picked by hand is carried over); the other two rebuild widgets and rows. A running service now reads these options each time instead of once at start, so it follows a change without a Kodi restart.
- **TheTVDB is in the Clear Cache picker and in Clear All Cache** (7.0.69). Tools → Clear Cache Tool → Clear Cache lists TheTVDB right after fanart.tv. It clears the stored TheTVDB answers (clearlogo or fanart found, or "nothing found") and the TVDb list and genre caches, and makes no TheTVDB request. Items already built keep their artwork until they are rebuilt: use **Clear All Cache** (it also clears item details) or Settings → Manage artwork → **Refresh all artwork**, which now asks TheTVDB again (before, it reused the stored answer).
- **TheTVDB artwork follows the artwork quality setting** (7.0.70). TheTVDB only has the full image (fanart 1920 px, logo 800 px) and a smaller thumbnail (fanart 640 px, logo 400 px). The thumbnail is used when it is at least 80% of the TMDb size for your *TMDb artwork quality*: logos at quality High, Medium and Low, fanart only at Low. At Original, and for fanart at High and Medium, the full image is kept, because the thumbnail would be much smaller than TMDb's. Items built before this version keep their full-size TheTVDB image until they are rebuilt or refreshed.

### Startup reliability (7.0.71–7.0.72)

- **The background service no longer stops after one failed startup job** (7.0.71). At startup the Trakt login check, the MDBList sync and the Simkl sync could all make their first `import requests` at the same moment; Python then reported an import deadlock in one of them, and the error ended the add-on's whole background thread. Until Kodi was restarted, the watched-status sync, the library auto-update check, the Trakt token refresh, the widget cache cleanup, the bridge sync and the anime index update then never ran. `requests` is now loaded once before those threads start, and every startup and poll job runs on its own, so a job that fails is logged and skipped instead of stopping the others.
- **The cause of that import deadlock is removed** (7.0.72). The fanart.tv module imported `requests.utils` in a form that races with another thread's plain `import requests`. It now uses the plain form like every other part of the add-on. Reproduced with real threads: the old form failed in every one of 60 runs, the new form in none.

### Quieter Kodi log (7.0.73)

- **Deprecation warnings removed from the Kodi log** (7.0.73). Kodi 22's log filled with warnings that the add-on handed Kodi a resume time, a total time or an empty value through calls Kodi has deprecated, in a burst each time a cached widget loaded. A cached item no longer sets the resume and total time twice, empty cast fields are dropped, and the empty default unique id is passed the way Kodi expects. Nothing you see changes. In a measured startup the resume-time and total-time warnings went from about 150 each to none, and the empty-value warnings from 160 to 3.

### In Progress rows open the Seasons list (7.0.74–7.0.75)

- **A show on Trakt In Progress opens its Seasons list, and Hide watched works inside it** (7.0.74). Before, a show on the Trakt In Progress row opened the Up Next episode list; the MDBList and Simkl In Progress rows already opened the Seasons list. Trakt now does the same. With *Hide watched items* (Settings → Widgets) on, the seasons and episodes you have already watched are hidden inside that list, using the watched count of the service the row comes from (Trakt, MDBList or Simkl), so a whole-show mark on one service cannot empty a list from another. Only lists opened from an In Progress row are affected; Specials and the Up Next folder are never hidden, and the same show opened from anywhere else lists everything.
- **No empty list, and Simkl rows hide by the highest count** (7.0.75). If hiding watched items would leave nothing to show (a show a service lists as in progress but counts as fully watched), the whole list is shown instead of an empty one. A Simkl In Progress show used to hide nothing, because Simkl keeps no episode rows of its own; it now hides by the highest count of the three services. A show laid out as separate seasons follows the same rules.

### Unwatched seasons and Unwatched episodes (7.0.77–7.0.79)

- **New entries in the Trakt, MDBList and Simkl options of a TV show** (7.0.77). In a show's *Trakt options* and *MDBList options*, directly after the existing unwatch entries, there are **Unwatched seasons** and **Unwatched episodes**; *Simkl options* has **Unwatched seasons** (its Unwatched episodes came in 7.6.17, below). Each opens a list of what that service has recorded as watched for the show, for example `Season 2 (24 watched)` or `2x05`, with the episode title where the service has one. Tick what you want to unwatch: it is removed on that service and then on the other two, where those are signed in and Cross-Service Sync is on. A result dialog lists one line per service (`Trakt: 24 removed, MDBList: 24 removed, Simkl: 24 removed`). A season marked watched through its episodes, which the plain *Mark as unwatched* toggle did not offer to undo, can be removed this way.
- **MDBList shows a count in the result dialog** (7.0.78). The dialog said `MDBList: done` instead of a number, because MDBList reports removals under a different name than Trakt and Simkl. The removal itself had worked; the dialog now shows MDBList's episode count.
- **Safer unwatching** (7.0.79). The entries no longer need Cross-Service Sync switched on; they appear whenever the service is on and signed in, and only the mirroring to the other services needs Cross-Service Sync. If the service you picked fails, nothing is sent to the others. Simkl numbers some seasons differently from TMDb (Friends seasons 4, 5, 6 and 10 differ by one episode because Simkl splits a double episode), so before Simkl is used as a target or origin the season lengths are compared; if they disagree, or cannot be checked, Simkl is skipped and the dialog says so. A show a service holds as one whole-show mark gets a **Whole show (marked as one block)** row, removed on that service only. The list is built from a fresh sync of that show when you pick the entry, not when the menu opens, so it is current; when nothing is marked the dialog says `Nothing is marked as watched on <service> for this show.`
- **WeTrakr too** (7.6.6). The WeTrakr options of a show or a season have Unwatched seasons and Unwatched episodes, those of an episode have Unwatched episodes, directly after Set as unwatched. Only what you tick is removed, from WeTrakr first. The other services are changed too only when Watched marks with WeTrakr and WeTrakr menu actions are both On (both are Log only by default).
- **Simkl too** (7.6.17). Simkl options also has Unwatched episodes, on a show, season or episode. The list is what Simkl itself has as watched when you pick the entry. Specials are left out, and so are episodes that Simkl numbers differently or that could not be checked; the heading counts them as not listed. Ticked episodes are removed from Simkl first. With Cross-Service Sync on they are then removed from the other signed-in services (WeTrakr only when its menu settings allow it), and only when Simkl says it removed something. If Simkl removes only some of them, all the ticked ones are still removed from the others.

### Language, widgets and artwork source (7.0.80)

- **A language change reaches the widgets, also after a restart (GitHub issue #9)** (7.0.80). The background service read the language once when Kodi started. After you changed it, the service kept building widgets in the old language and stored them under the new language's name, and a restart loaded those stored widgets. The service now follows the language setting at once.
- **The skin reloads its widgets after a relevant setting change** (7.0.80). Changing the language, *Fallback to English*, *Prefer artwork from TMDb first*, the fanart.tv options or the TheTVDB option now makes the skin reload its widgets by itself. After any of these changes the service could also rebuild the same widgets again and again for a while; that is fixed.
- **TMDb artwork only when no fanart.tv option is on** (7.0.80). fanart.tv artwork stored earlier (for example while something played) was still shown with all three fanart.tv switches off. When none of *Use fanart.tv for plugin / widget / service monitor artwork* is on, only TMDb artwork is shown. *Prefer artwork from TMDb first* only matters when one of them is on and is greyed out otherwise. Artwork you picked by hand is kept. Widgets rebuild once after the update.
- **The Artwork Manager lists your language first** (7.0.80). By default the Artwork Manager lists artwork in your language, artwork without a language and, if *Fallback to English* is on, English; if there is none of those it shows every language so the list is never empty. Fanart backgrounds are not filtered.

### Artwork Manager: TheTVDB, sorting and every language (7.0.81)

- **TheTVDB rows in the Artwork Manager** (7.0.81). With *Fill missing clearlogos and fanart from TheTVDB* on, the Artwork Manager also lists TheTVDB posters, fanart, banners, clearart and clearlogos for movies and shows (not for seasons or landscape; a movie needs an IMDb id). TheTVDB is asked once per title and the answer is kept for 30 days; the first open takes a few seconds.
- **Every row shows where the picture comes from** (7.0.81). A row reads, for example, `TMDb | EN | 500x751 | 1.2 (4 votes)`: source, language, size and score — the size is what your Quality setting actually downloads, not TMDb's full resolution (7.0.82).
- **A Sort by row, remembered** (7.0.81). The list starts with a **Sort by** row. Choose *Source (TMDb, fanart.tv, TheTVDB), then language* or *Language, then source*, and switch between *Show only your language, English and no language* and *Show every language*. Your language comes first, then English, then no language, then the others by code. Inside each group larger images come first (fanart.tv gives no size, so those go last). Your last choice is kept, also after a restart.
- **The Artwork Manager can show every TMDb language** (7.0.81). Its TMDb request used to ask TMDb only for your language, so other languages could never appear. It now asks without that limit.

### Artwork Manager shows the size you'll actually get (7.0.82)

- **A row's size is what your Quality setting downloads, not TMDb's full resolution** (7.0.82). A TMDb row's size used to be the image's full, original resolution even though your Quality setting downloads a smaller version - on Medium a poster could read 4332x6064 when the file actually fetched is 500x751. The size shown is now the one your Quality setting really uses. fanart.tv rows still show `?`, since fanart.tv never reports a size; TheTVDB rows show TheTVDB's own full size, since Artwork Manager always uses TheTVDB's image at full size regardless of your Quality setting.

### Artwork Manager hides fanart.tv when no fanart.tv option is on (7.0.83)

- **fanart.tv is listed in the Artwork Manager only while a fanart.tv option is on** (7.0.83). The Artwork Manager no longer lists fanart.tv artwork, and no longer asks fanart.tv for it, while all three fanart.tv options (lists and library, widgets, service) are off - the same way TheTVDB needs its own setting (GitHub issue #9). Turn on any one of them and fanart.tv is listed again, between TMDb and TheTVDB. From 7.0.85 the artwork type picker also hides the types that no active source can supply (see below).

### English plot fallback (7.0.84)

- **English plot when your language has none** (7.0.84). Settings → General, right under *Language and country*: *English plot fallback* (**off by default**). When TMDb has no plot in your language, the English plot is shown instead of an empty space (GitHub issue #11). It only applies to a language other than English, and it only asks for the English plot for an item that has no plot in your language: one small extra request (no cast, images or other extras), kept like the rest of the TMDb data - about 0.1 seconds and 2 KB per item on a PC, once. Items that already have a plot cost nothing extra.
- **Where it works, and what changes** (7.0.84). In lists and widgets it works where TMDb Helper looks up the item's details, which needs *Get additional details and artwork from TMDb* (or a fanart.tv option) to be on; with those off, rows keep the plot the list gave them. Turning the setting on or off makes lists and widgets rebuild once; items already built keep their empty plot until then. An episode with no plot in your language used to show the show's plot in your language; with this setting on it shows the episode's own English plot, so a list can mix English episode plots into your language. Only the plot is replaced - titles, taglines and other details stay in your language.

### Artwork quality refresh and Artwork Manager type list (7.0.85)

- **Changing the artwork quality now refreshes everything** (7.0.85). Lists, widgets, the skin and the background service used to keep the old *TMDb artwork quality* until their saved data expired or Kodi restarted. They now follow the setting as soon as you change it: widgets reload by themselves and the image sizes switch (GitHub issue #9). Widgets rebuild once after this update, because the saved widget data is now keyed by the quality.
- **The Artwork Manager only offers artwork types a source can supply** (7.0.85). The type list in *Select artwork* shows only the types one of your active sources can give. TMDb always gives poster, fanart, landscape and clearlogo. fanart.tv adds its own types (for movies: banner, clearart, discart and keyart) only while one of its options is on. TheTVDB, when its setting is on, adds poster, fanart, banner, clearart and clearlogo for movies and shows (not seasons). So with the fanart.tv options off and TheTVDB on, a movie offers poster, fanart, landscape, banner, clearart and clearlogo; with fanart.tv on, the full list is offered as before.

### English plot fallback for seasons and people (7.0.86)

- **The English plot fallback now also covers the season list and a person's biography** (7.0.86). With *English plot fallback* on and a language other than English, a season in a show's season list that has no plot in your language shows its own English plot when TMDb has one (before, it showed the show's plot). A person with no biography in your language gets the English biography wherever TMDb Helper loads that person's details (GitHub issue #11). The season list costs one extra small request per show (the show's English data, which lists every season's plot), kept in the cache; a season that has no English plot either keeps showing the show's plot. Lists and widgets rebuild once after this update when the setting is on.
- **Cast lists and biographies** (7.0.86). A cast list shows a biography only for some of the people, even in English; that is unchanged. The fallback applies to the people whose details TMDb Helper loads, such as the person you open.

### Poster and fanart quality settings (7.0.87)

- **Two new settings: TMDb poster quality and TMDb fanart quality** (7.0.87). They sit directly below *TMDb artwork quality* (Settings, General, *TMDb detailed information*). Each can be Default, Original, High, Medium or Low. Default follows *TMDb artwork quality*, so nothing changes until you pick a level. Poster quality sets the size of posters (movie, show and season posters, and the actor portraits drawn with them); fanart quality sets the size of fanart (movie, show and season fanart). Landscape images, thumbnails and logos always follow *TMDb artwork quality*.
- **Image sizes** (7.0.87). Posters: Original is 780 px wide (TMDb Helper's largest poster size), High and Medium 500 px, Low 342 px. Fanart: Original is the full original image, High and Medium 1280 px, Low 780 px. For example poster Original with fanart Low gives large sharp posters and smaller, lighter fanart on a slow device.
- **Changing them refreshes lists and widgets** (7.0.87). Like *TMDb artwork quality*, changing either setting makes widgets reload and rebuild with the new sizes. Leaving both on Default rebuilds nothing, also right after this update. Artwork that is saved with an item once (actor portraits already stored, set posters and set fanart, extra fanart) can keep its old size until that item expires or is refreshed. Tested live on a PC Kodi 22 with poster Original and fanart Low: posters and actor portraits came in at 780 px, fanart at 780 px, logos unchanged. Ported from the upstream add-on.

### MDBList and Simkl now-watching start (7.0.88-7.0.89)

- **MDBList and Simkl get a start when playback begins and when it resumes** (7.0.89). TMDb Helper already told Trakt when a video started; MDBList and Simkl only heard about pauses and stops. They now also get a start, so each service knows what you are watching. A seek sends nothing, because both services' documentation forbids a start on a seek.
- **A start is only sent when it cannot cost you the resume point** (7.0.89). On MDBList and Simkl a start removes the item's saved resume point until the next pause or stop saves it again. So TMDb Helper sends the start only while *Scrobble* and *Get resume points* are both on for that service, only once a playing time has been measured, and only for playback TMDb Helper started itself (not a play another add-on started, which reports its own start and pause). If you stop before any playing time was measured, nothing is sent and your saved resume point stays. A start is sent once per start or resume and is not retried if it fails.
- **Quieter log** (7.0.88). The MDBList and Simkl sync databases no longer log 32 'duplicate column name' lines every time Kodi starts: the update step now checks which columns exist before adding them. Nothing you see or store changes.

### In-Progress Episodes, service switches and resume points (7.0.90–7.0.91)

- **MDBList and Simkl have an In-Progress Episodes list** (7.0.91). Like Trakt's, it shows the episodes you stopped part-way through, newest first. It sits right after In-Progress in each service's menu and in their Movies and TV Shows, Anime and Asian Progress menus. Simkl lists the episodes of regular shows only, and only those that TMDb's numbering has; an anime episode paused on Simkl is not listed (Simkl numbers anime its own way), so Simkl's Anime Progress menu has no such row.
- **Switching a watch service refreshes the widgets** (7.0.91). Turning Trakt, MDBList or Simkl on or off, or their watched or resume indicators, now refreshes the widgets at once. Before, the widget cache did not follow those switches and was reused for up to 6 hours, even after a restart, so the old service's marks stayed on the widgets until Rebuild Database was run. Every widget is rebuilt once after this update.
- **Trakt follows its switch without a restart** (7.0.91). Turning Trakt on while Kodi is running now authorizes it right away, and turning it off stops scrobbling to it right away; both only took effect at the next start before.
- **Set as watched clears the resume point on MDBList and Simkl** (7.0.90–7.0.91). A movie or episode marked watched on MDBList or Simkl, or mirrored there from another service, no longer keeps its playback percentage: the resume point is cleared on the service and in the local data.
- **Fewer wrong options in the item menus** (7.0.90). Episodes no longer offer Add to collection on Trakt and MDBList (movies and shows keep it), and Simkl no longer offers Add to hold for a movie, because this add-on's On Hold list shows TV shows only. A movie that is already on hold keeps Remove from hold.

### Fixes in 7.0.92–7.0.94

- **A list opened without a type no longer ends in an error** (7.0.92). A skin that builds a list such as Similar from the focused row can send a path with no movie or show type (the Next page row has none). The list now opens empty and the log gets one short line, instead of a TypeError traceback and a Kodi 'Error getting' line.
- **OMDb is paused for 30 minutes after a 401** (7.0.93). OMDb answers 401 for a wrong API key and for a used-up daily limit. TMDb Helper used to ask OMDb again for every item in a list (222 requests for 59 titles in one log). It now writes one line to the log, stops asking for 30 minutes, and the ratings and awards that come from OMDb are simply missing meanwhile. Entering a new key in the settings starts clean.
- **An empty Crew list opens as an empty list** (7.0.94). TMDb has no crew credits for many episodes, for example Chinese shows. Before, the list was never finished, so Kodi wrote a 'GetDirectory - Error getting' line to the log each time a skin asked for it, and a list opened by hand showed an 'empty list' popup.

### Fixes in 7.0.96–7.0.100

- **Menus are no longer shown from Kodi's saved copy** (7.0.96). Kodi kept a copy of the add-on's own menu pages and showed it again when you went Back, so a service or main-menu row you switched on or off stayed until Kodi was restarted. Menu pages are no longer saved, and a menu that is on screen when you close Settings refreshes at once.
- **Simkl In-Progress Episodes shows Simkl's own percentage** (7.0.96). An episode paused on simkl.com or in another app used to show no percentage or a wrong one. Other Simkl lists still show only the pauses made in TMDb Helper on that device.
- **Episode marks with Simkl only** (7.0.97, 7.0.99). With Simkl as the only service, the episodes of a show you are watching now show as watched, and a regular show Simkl lists as completed shows its aired episodes as watched. An anime gets its marks where the episode can be matched with certainty; an anime you completed in one go carries only a total on Simkl, so its episodes are not marked.
- **Set as watched / unwatched on an anime episode goes to the right Simkl entry** (7.0.99). Simkl keeps each cour of an anime as its own entry numbered from 1, so the TMDb numbers could land on another episode. A show that cannot be matched keeps the old behaviour; if the lookup cannot be done right now, nothing is sent and you are told.
- **A wrong Trakt watched count no longer sticks** (7.0.97). A show could stay in In Progress TV Shows for ever after one episode was missed in a Trakt sync. The count is now checked against the show's plays and the show is fetched again when they do not add up; the first sync after the update checks every show once.
- **Resume points pass between MDBList and Simkl** (7.0.98). A movie or episode you paused on one of them and that Trakt does not hold continues from the same place on the other. Only a missing or older, clearly different point is sent (more than 2 %), points under 4 % or over 96 %, items watched after the pause and anime are left alone, and a point you clear is not copied back. A resume point of 80 % or more is not sent to MDBList (from Trakt or Simkl), because MDBList would mark the title watched.
- **Widget badges follow your viewing** (7.0.100). The unwatched-episode badge on a widget row such as In Progress could stay too high, and never reach zero, when a viewing was recorded somewhere this add-on did not see (another device, another app, or Kodi closed): the rows were kept as built and a restart showed the same rows for up to 6 hours. At start and every 3 minutes the add-on now compares Trakt's newest watched time with its synced data and with the time each widget was built; if either is behind, the rows stay on screen and are rebuilt in the background, then the skin reloads. It needs Trakt signed in with watched indicators on and adds one small Trakt request every 3 minutes.

### Fixes in 7.0.101–7.0.110

- **Show info dialog: no wrong Resume on episode 1** (7.0.101–7.0.102). The dialog offered Resume S1: Ep. 1 for a show whose next episode had not aired yet, or for anyone using MDBList or Simkl without Trakt, because the Up Next list fell back to season 1 episode 1. It now starts at the show's own next episode, or, without Trakt, at the first episode your MDBList or Simkl data does not mark as watched. Only a show with no next episode at all falls back to season 1.
- **A caught-up show leaves the In Progress lists** (7.0.103–7.0.107). Trakt can count one episode too many as aired, so a show you had watched up to the latest aired episode stayed in TV Shows - In Progress; the episodes are now also counted by their air dates, and the show returns when the next one airs (7.0.103). On MDBList a pause left on an episode you had already watched no longer keeps the show listed, and neither does one on Simkl (7.0.104, 7.0.106). A Simkl anime whose next episode has not aired yet is left out, also for a multi-season show whose seasons have the same length (7.0.104, 7.0.106, 7.0.107). Where the dates cannot tell, the lists behave as before.
- **Next Up and calendars follow the real air date** (7.0.105–7.0.106). Trakt Next Up no longer offers an episode that airs later (an episode with no date is kept). Your own calendars (Today, This Week, …) ask Trakt for a wider span, because Trakt can file an episode a week away from its real air date, and keep only the episodes whose own air date is in the window. The unwatched-episode badge no longer counts an episode with a known future date. The Anime TV Calendar days that Simkl's file does not cover now also show the anime episodes of your own Trakt calendar (needs a Trakt login).
- **MDBList Next Up and In Progress no longer list an episode that does not exist** (7.0.106). TMDb numbers some seasons with a gap (Star Trek: Enterprise season 1 has no episode 2), so a started show could show "1x02" with no title. The next episode is now taken from the numbers TMDb really lists.
- **Episode numbers follow the season layout** (7.0.106). Next Up, In Progress and the calendars could show a show's real TMDb number (The Apothecary Diaries 1x55) instead of its season layout number (3x07), mostly right after Kodi started, because the saved list of layouts could lose entries. Only the label was affected, never playback.
- **MDBList with only its API key** (7.0.108). Tools → Sync Tools was missing, and Force a sync and Rebuild Database skipped MDBList, when MDBList was set up with just the API key. MDBList counts as connected with either the sign-in token or the API key (GitHub issue #13).
- **Simkl episode progress bars in every list** (7.0.109). An episode you stopped part-way on simkl.com or in another app now shows its bar in every list, not only in In Progress Episodes, and the bar goes when the pause is finished or removed there. A show is used only when its season numbering on Simkl matches TMDb's, so a bar never lands on the wrong episode; anime are left out because Simkl numbers every cour from 1. Every widget is rebuilt once after the update (GitHub issue #13).
- **The watch services decide the resume bar** (7.0.110). Kodi keeps its own resume point for every item it played and draws it on the list item, so a skin could show a 60% bar from Kodi next to an episode your service shows as watched. While a service with its playback progress indicator is on, connected and has synced, a movie or episode that no service holds a resume point for now has Kodi's own resume point cleared when the list is built (through Kodi's own file-details call; the same as *Reset resume position*). Nothing is sent to or changed on a service and no watched mark changes. A movie or episode that no service shows as watched keeps Kodi's bar for 24 hours after Kodi last played it, in case the service has not received that pause yet. Switch: Settings → Accounts → Kodi's own resume points → *Let the watch services decide the resume bar* (on by default). Limits: lists shown from a saved widget or row copy are checked only when they are rebuilt; the calendar and recommendation windows are not checked (GitHub issue #13).

### Fixes and speed-ups in 7.0.111–7.0.127

- **Simkl and MDBList scrobble right after a switch or sign-in** (7.0.111–7.0.112). Turning Simkl on, entering the MDBList API key, or signing in to MDBList without an API key while Kodi was running did nothing until Kodi was restarted, because the player part of TMDb Helper remembered "no Simkl" or "no MDBList" for the whole session. It now checks every time (GitHub issue #13).
- **Calendar Context Menu, dates and scrollbar** (7.0.113). In the Trakt TV calendars (Your Calendar and the All calendars) the Context Menu key on a show or episode opens the same options as the regular lists (Trakt, MDBList and Simkl Options: Watched, Unwatched, Drop and so on), and the page shows the new state when you come back. Dates follow your Kodi regional settings (date format, day and month names in your language); the Today, Tomorrow and Watched words and the Today and Close buttons follow your Kodi language (Aired, No air date, In n days and Back stay English until they are translated). Press Right on a long list to reach the scrollbar (on the All calendars Left and Right still change the day).
- **Calendars page faster** (7.0.114–7.0.116, 7.0.119–7.0.120). After you open a day of the All TV calendar, TMDb Helper builds the next day and then the previous day in the background, so Left and Right show a finished page at once; the movie calendars do the same for the next and previous month; Your TV Calendar (and Your TV Premieres and Your New TV Shows) keep their page, so Back from a show's unwatched list shows it at once. Pages are kept for up to 10 minutes while the window is open, and a stored page is thrown away and built again as soon as a Trakt, MDBList or Simkl sync has written new data, so a watched mark shows. Going Back to the page the window opened on no longer waits for it to be built again. Opening a menu that lists Your TV Calendar also asks TMDb Helper's background service to load that calendar's data (at most every 30 minutes, not while a video plays and only with the widget pre-warm setting on), so the first opening after its data expired (about 6 hours) took about 2.5 seconds instead of 4 to 6 in tests; a skin shortcut that opens the window directly does not ask.
- **Fewer failed TMDb requests** (7.0.116, 7.0.118). The calendars, the Unwatched lists and other lists built from Trakt's season and episode numbers no longer ask TMDb again and again for a season or episode TMDb answers "not found" for (a season numbered by year, an episode past the end of a season): it is left alone for an hour (only a real "not found" is remembered, shows and movies never, and a manual refresh asks TMDb again). A person list that names no person at all (Bingie's director list on an episode's information dialog) now finishes empty at once: no TMDb request for person/None, no error in the log and no "Nothing here yet" popup.
- **Calendar look** (7.0.117, 7.0.121, 7.0.123–7.0.124). The TV calendar list ends at the same right edge as the header buttons, leaving a gap before the scrollbar; the buttons no longer cut their text off in skins whose button style has a wide text margin (Close read "Cl..." in Bingie Mod and Titan based skins); in the Movie Calendar the frame around the highlighted poster goes around the poster only and is the same width on all four sides.
- **Busy dialog only when a page is slow** (7.0.122, 7.0.125–7.0.126). The busy dialog in the calendar windows appears when a page takes longer than half a second to load (a page that loads at once shows none, so opening a show's unwatched episodes no longer flashes it), and it is closed at once when the page is ready instead of staying on screen for about another second.
- **Your TV Calendar covers 14 days back to 30 days ahead, with the episode rating** (7.0.127). It was 14 days back to 18 days ahead (the guide said about 19); it is now built from as many Trakt requests as it takes. The rating of the selected episode is shown under its poster.

### Fixes and additions in 7.0.128–7.0.131

- **Calendar episode badges can be translated** (7.0.128). The six badges on the TV calendar episode rows (New show, Premiere, Mid premiere, Mid finale, Finale, Series finale) are translatable strings now. Only English text exists so far, so they still read in English until a translation file has them.
- **The calendar plot follows your language** (7.0.129). The plot of a TV or movie calendar row is the TMDb plot in the TMDb Helper language. Trakt's English overview is used only when TMDb has no plot in your language and your language is English, or when the English plot fallback setting is on.
- **Keep menu pages for a quick Back** (7.0.130). A new setting, on by default. Kodi may keep a copy of one of the add-on's own menu pages that it was slow to build and show it at once when you go Back, which removes the loading spinner on a slow device. When a menu switch (Trakt, MDBList, Simkl or a main-menu row) or a sign-in has changed since the page was built, the menu is refreshed once when you come back to it. The setting was removed in 7.5.121 and menu pages were always kept up to 7.5.124; since 7.5.129 they are not saved. On a fast device Kodi saves no menu it builds quickly, so nothing changes there.
- **Two TV calendar settings, both off by default** (7.0.131). "All TV Calendar: Right goes to the scrollbar": Left and Right on the list no longer change the day, Right moves to the scrollbar on a long list, and the < > buttons change the day. "TV calendars: landscape artwork and episode thumbnails": show rows use their landscape artwork (their fanart if there is none) and episode rows their own thumbnail, in the list and in the large image at the side, instead of posters. The calendar looks more crowded with it on. Neither applies to the Movie Calendar.

### Fixes and additions in 7.0.132–7.0.137

- **TV calendar dates and the Context Menu** (7.0.132). The date in the All TV Calendar header no longer shows "-d" on systems whose Kodi writes a day without a leading zero (the dates in the rows had the same problem); Windows was not affected. Backing out of the Trakt, MDBList or Simkl options window of the calendar Context Menu without choosing anything no longer rebuilds the page. With *TV calendars: landscape artwork and episode thumbnails* on, the episode thumbnails and their text are indented, so shows and episodes are easy to tell apart.
- **Anime episode plots keep your language** (7.0.133). The plot of *Anime episode enrichment* is English: in another language it no longer replaces a plot in your language, and it fills an empty plot only while *English plot fallback* is on.
- **The landscape TV calendar keeps its layout while the context menu is open** (7.0.134).
- **The calendar updates after a Trakt-only Mark as watched / unwatched** (7.0.135). The episode row now changes at once (it only changed when the calendar was opened again in 7.0.132–7.0.134).
- **Where the quick-Back setting is** (7.0.136). *Keep menu pages for a quick Back* sat under Settings → Navigation → Main menu until 7.5.121 removed it.
- **Faster menus** (7.0.137). The main menu and the sub menus no longer load the network library first (about 0.3–0.4 s each time); a menu that is not a list of movies or shows never needs it. Nothing changes in what the menus show.

### WeTrakr as a fourth service (7.5.0–7.5.13)

- **WeTrakr** (wetrakr.com) now sits next to Trakt, MDBList and Simkl: sign-in, scrobbling, watched marks, resume points, ratings, its own menu, context-menu options, a copy of your other services' watched marks and an Up Next source. It is a free account on wetrakr.com. **Enable WeTrakr** (Settings → Accounts → WeTrakr API; on by default up to 7.5.52, off on a new install since 7.5.53) switches the whole thing; with it off the WeTrakr row leaves the main menu, as for the other services.
- **Sign in with a QR code** (7.5.0, 7.5.2, 7.5.12). Settings → Accounts → WeTrakr API → *Authorize WeTrakr account…* opens a window with a QR code, the address (`wetrakr.com/activate`), a code and the time left. Scan the QR code with a phone and the activation page opens with the code filled in, or open the address on any device and type the code. Back cancels. There is no app key to enter: TMDb Helper uses its own built-in WeTrakr app key (the optional own-key setting was removed in 7.5.104; if you had entered your own key, sign in again), and no client secret is ever used. *Logout of WeTrakr account…* signs out. An *Account Info* button was added in 7.5.22 (below). If WeTrakr refuses the stored login you are told once to authorize again.
- **Scrobbling** (7.5.0). With *Scrobble items played via TMDbHelper* on (off by default), a movie or episode you play through TMDb Helper is reported to WeTrakr: now playing, pause, seek, and watched at 75 %. It stays silent while the WeTrakr Kodi add-on (`script.wetrakr`) already reports the same plays. Playback started by other add-ons is not reported to WeTrakr. Since 7.6.3 a play is reported once 1% of it has played, so one stopped at once leaves your earlier resume point alone.
- **Watched marks, resume points and ratings in the lists** (7.5.1, 7.5.7, 7.5.11). Two settings, both off by default: *Get watched indicators and episode counts (slower)* and *Get resume points (experimental) (slower)*. With the first on, movies, shows, seasons and episodes show what WeTrakr has watched, and your own WeTrakr ratings are read back so the context menu says *Change rating (8.5)* instead of *Add rating*; with the second on, an item you paused on WeTrakr gets its resume bar (4 to 96 per cent). The data is kept in a local copy (`WeTrakrSync.db`) and read again only when WeTrakr reports a change on your account (asked for at most every 10 minutes; a play made through TMDb Helper asks at once). An episode's own WeTrakr mark always counts, also while the Trakt or MDBList watched indicators are on; the lists show the highest count of all services.
- **The WeTrakr menu** (7.5.4, 7.5.8). A main-menu row with your WeTrakr lists: In-Progress, In-Progress Episodes, Next Up, Watching, Plan to Watch, Recently Watched, On Hold and Dropped (each starts with a Restore entry since 7.5.28), plus *Movies and TV Shows Progress*, *Anime Progress* and *Asian Progress*, which open the In-Progress, In-Progress Episodes and Next Up lists limited to one kind of title, as the Simkl, MDBList and Trakt menus do. The menu rows carry WeTrakr icons. A list that cannot be read completely stays empty instead of showing part of it.
- **WeTrakr options in the item context menu** (7.5.3, 7.5.7). *Set as watched* and *Set as unwatched* for movies, shows, seasons and episodes, *Reset resume position* for an item that holds a resume point, and *Add rating* / *Change rating* (0–10, 0 removes it). With *Get watched indicators* on, only the option that applies is offered. A switch, *WeTrakr options* (Settings → Context menu), hides the entry.
- **Hide watched** (7.5.8). With *Hide watched* on for widgets, a show opened from a WeTrakr In-Progress row lists its seasons and episodes without the ones WeTrakr has marked watched. It needs *Get watched indicators and episode counts* on for WeTrakr.
- **Up Next folder** (7.5.6). When Trakt has no next episode for a show, the Up Next folder asks MDBList, then Simkl, then WeTrakr, and opens at the first episode WeTrakr has not marked watched. A service that has not marked a single episode of the show no longer answers "from season 1 episode 1".
- **Copy your other services' watched marks to WeTrakr** (7.5.5). Settings → Sync → *Watched marks with WeTrakr*: Off, Log only (the default) or On. When on, the watched movies and episodes that Trakt, MDBList and Simkl hold are sent to your WeTrakr account with their own watch dates, up to 100 movies and 300 episodes a run, so a large library takes several runs. In 7.5.5–7.5.29 it went one way only (nothing was read back from WeTrakr, and nothing was removed from WeTrakr except, since 7.5.25, a title the bridge itself copied there that you had unwatched on every other service); since 7.5.30 it is a full two-way sync, see Section 12. Specials (season 0) are left out. Log only writes what would be sent to the Kodi log and changes nothing.

### Cross-service catch-up, WeTrakr journal sync and calendar refresh (7.5.14–7.5.21)

- **Cross-Service Sync runs with any two services** (7.5.14). Trakt is no longer required: with only MDBList and Simkl signed in, watched movies and episodes, the watchlist and resume points are kept in step between those two (the collection stays Trakt and MDBList only, because Simkl has none). A service that is switched off in Settings → Accounts, or that has no sign-in, is left out of the sync and never contacted; with Trakt on, nothing changes. A service whose switch is off is no longer used just because an old sign-in is still stored.
- **Nothing forgotten for WeTrakr while Trakt is off** (7.5.15). With Trakt switched off, the copy of watched marks to WeTrakr no longer forgets the titles that only Trakt held, so a title you unwatched on WeTrakr does not come back when Trakt is switched on again.
- **Catch-up for a service that was away** (7.5.16). What happened on the other services while Trakt, MDBList or Simkl was switched off, or not signed in, reaches it when it comes back: movies and episodes you watched, and titles you added to lists, are sent to it once, within the usual limits per run (Trakt history 50 titles a run, so a long absence takes a few runs). A service that never took part does not get your whole library this way, a gap from before 7.5.16 cannot be recovered, and a title you removed in the meantime is not sent. The copy to WeTrakr keeps the titles of a service that is away in the same way, now for MDBList and Simkl as well as Trakt.
- **Removals while a service was away** (7.5.17). A title you removed (took off a list, or marked unwatched) on one service while another one was away is also removed from that one when it comes back, after checking again that it is still gone everywhere else and has not been added back; at most 10 titles (40 episodes) a run, and only as far as your *Copy removals made elsewhere* setting allows. A watched title you played again on the returning service is kept and sent back to the others. Removals from before 7.5.17 are not recovered.
- **Limits and housekeeping** (7.5.18). A removal on a list (watchlist, collection) that has waited 90 days is dropped instead of carried out, so a title you added back directly on that service months later is not taken off again. If the service you removed the title on has been out of the sync for 14 days or more, another service that held the title and no longer lists it vouches for the removal. The waiting lists are tidied on every run, also while the service is still away.
- **A watchlist title put back** (7.5.19). A watchlist title you took off the service that was away, and put on it again while it was away, is no longer taken off again when that service comes back: TMDb Helper compares the date the title was put on that service's watchlist with the date it was removed elsewhere, using the dates Trakt, MDBList and Simkl keep. When a date is not available the 90-day limit still applies; the collection keeps the 90-day limit.
- **WeTrakr marks and ratings read from what changed** (7.5.20). A change on WeTrakr (a movie or episode watched or unwatched, a rating added or removed) reads only the changed titles. The full read is still used the first time after this update, after the Sync tools *Force sync*, *Rebuild Database* or *Clear last sync time*, and whenever the changes cannot be placed safely (WeTrakr's change log is older than 30 days, is very long, or a request failed). The resume points are still read in full.
- **TV Calendar after a WeTrakr option** (7.5.21). Your TV Calendar now rebuilds its page after a WeTrakr option from its context menu (Watched, Unwatched, Drop ...). A tick changed on WeTrakr no longer stays as it was until the page is opened again.

### Account Info, Movie Calendar and WeTrakr unwatch (7.5.22–7.5.25)

- **WeTrakr Account Info** (7.5.22). Settings → Accounts → WeTrakr API now has an *Account Info* button like Simkl's: it shows your WeTrakr username, account ID (not shown in 7.5.229–7.5.231), plan, join date and whether WeTrakr accepts the sign-in. The name comes from your WeTrakr profile, found through your sign-in.
- **Movie Calendar: Context Menu and badges** (7.5.23). A tile has the Context Menu key with the same options as the other lists (Trakt, MDBList, Simkl and WeTrakr options, Select player, Choose default player); when an option changed something the month reloads on the same tile, and backing out leaves the month alone. A watched movie is dimmed and has a red badge with an eye in the top-left corner of its poster; a movie you started but did not finish gets a dark layer growing from the bottom of the poster with how far you got (in 20 % steps) and the percent watched in the same badge.
- **Right goes to the scrollbar now covers the Movie Calendar** (7.5.23). With the setting on, Right off the right edge of the poster grid goes to the scrollbar of a month longer than one screen, a second Right goes to the next month, and Left off the first column goes back a month. The All TV Calendar works the same way with days: before, only the < > buttons changed the day with the setting on. With the setting off (the default) nothing changes: Left and Right off the edge still change the month or the day.
- **Movie Calendar information dialog** (7.5.24). A calendar that is already open is no longer opened a second time on top of itself after you mark a movie from its information dialog, and the tile shows its new watched state when the dialog closes (the month reloads on the same tile only when something changed).
- **Unwatching also takes a title off WeTrakr** (7.5.25). The bridge now takes a watched title off WeTrakr again when you unwatch it everywhere else. Only a title the bridge itself copied to WeTrakr is touched (never what WeTrakr already had or you marked on WeTrakr), and only after it has stayed unwatched on Trakt, MDBList and Simkl for two bridge runs and three minutes. It needs WeTrakr On and *Copy removals made elsewhere* set to also include watched history. Titles copied before 7.5.25 are not remembered and stay on WeTrakr.
- **WeTrakr sync notification** (7.5.25). WeTrakr shows the same background sync notification as Trakt, MDBList and Simkl while it syncs (setting *Sync notifications*; not shown during video playback).

### Calendar Play, drop clean-up, Sync Tools and WeTrakr On hold / Drop (7.5.26–7.5.29)

- **A video started from a calendar shows at once** (7.5.26, 7.5.29). Play in the information dialog of an episode or movie, or Play with ... in the Context Menu of the TV Calendar and the Movie Calendar, now closes the calendar when the video starts; before, the video played behind the window until you left the calendar. Backing out of the information dialog or of the player pick leaves the calendar open. When the video stops, the information dialog that comes back is closed too (7.5.29), so you land on Home instead of in a leftover dialog (seen on the Bingie skin).
- **Progress is saved while a calendar is open** (7.5.26, 7.5.27). A video that played while a window other than the fullscreen video was on top, as when it was started from a calendar, got no scrobble and no resume point; the playing time is now measured in any window. A video that started while the service was idle (for example on Estuary, which does not need the monitor) is followed at once instead of up to 30 seconds later.
- **A dropped show leaves the TV Calendar** (7.5.26). Trakt leaves a dropped show out of its calendar, but the calendar answers were kept for six hours, so the show stayed (or, after a restore, stayed missing). They are now cleared whenever the hidden and dropped shows are synced: a drop or restore from this add-on, Force a sync, Rebuild Database. A drop made on the Trakt website shows up within six hours.
- **Sync Tools only touch the services that are on** (7.5.26). Clear last sync time, Force a sync and Rebuild Database leave out a service you switched off in Settings → Accounts.
- **WeTrakr In-Progress lists the shows you are watching** (7.5.26). It now includes a show WeTrakr has as watching (a watched episode and more to watch), not only the shows with an episode paused part-way, like the website and the other services; the Anime, Asian and Movies and TV Shows Progress menus follow.
- **WeTrakr: Put on hold and Drop show** (7.5.28). The WeTrakr options on a show have *Put on hold* and *Drop show* (shows only). In these versions they were one way (since 7.5.105 the entry switches to *Remove from hold* / *Remove from dropped*, see below): the show moves to WeTrakr's On Hold or Dropped list and keeps its watch history, and the On Hold and Dropped lists start with *Restore Shows on Hold* / *Restore Dropped Shows*, which put the shows you pick back where their watch history places them.

### WeTrakr in both directions, more sync settings and a Simkl numbering check (7.5.30–7.5.63)

**Before you update, if** *Watched marks with WeTrakr* **is On:** in 7.5.29 it only copied watched marks to WeTrakr. From 7.5.30 WeTrakr is a full part of Cross-Service Sync, and two-way sync starts with the first sync after the update; you are not asked again. To see what would be copied first, set it to **Log only** before you update.

- **A mark you removed can come back (7.5.30, 7.5.37).** If you removed a watched mark on your other services but it is still on WeTrakr, the first two-way sync may copy it back to them. 7.5.37 stops that where the old sync's records still show it handled the title; it cannot catch every case. Titles marked only on WeTrakr are copied to the other services by design. Before updating, check WeTrakr's history for anything you do not want copied, and remove it there.
- **Unwatching on WeTrakr now has an effect elsewhere (7.5.30).** If *Copy removals made elsewhere* is set to also include watched history, unwatching a title on WeTrakr removes it from your other services too, including marks you made on WeTrakr yourself. 7.5.29 did not do this.
- **Two-way watched sync with WeTrakr (7.5.30).** With *Watched marks with WeTrakr* (called *Watched marks to WeTrakr* before; Off / Log only, the default / On) On, what you watch on WeTrakr is copied to the other services, the first run also copies what only WeTrakr has, and WeTrakr counts as one of the two services the sync needs.
- **WeTrakr watchlist and collection (7.5.33–7.5.35).** New setting (Off / Log only, the default / On; needs watched marks with WeTrakr On). On adds WeTrakr's planning list to the watchlist sync and its library to the collection sync. A title WeTrakr already has on another list is never moved to planning, and moving a title off planning is not treated as a removal. The sync only removes library copies it made itself. A library change made on WeTrakr can start a sync (7.5.34), and a title copied into a Trakt or MDBList collection keeps the date it was collected (7.5.35).
- **WeTrakr resume points (7.5.36).** New setting (Off / Log only, the default / On; needs watched marks with WeTrakr On and Trakt in the sync). On uploads the resume points Trakt holds to WeTrakr. No play is logged; WeTrakr keeps a position that is the same or newer and takes none for a title already watched. It goes one way only: WeTrakr resume points are not copied to the other services.
- **WeTrakr ratings (7.5.38).** New setting (Off / Log only, the default / On; needs watched marks with WeTrakr On). A rating you give or remove from the add-on menu on Trakt, MDBList or Simkl is also sent to WeTrakr, and one you give or remove on WeTrakr is sent to Trakt and MDBList (never to Simkl, and no season ratings). Ratings you already have are not copied, and ratings made on a website or in another app are not picked up.
- **WeTrakr menu actions (7.5.39).** New setting (Off / Log only, the default / On; needs watched marks with WeTrakr On). A change you make from the add-on's menu reaches the other services at once: Mark as watched or unwatched on Trakt, MDBList or Simkl (and watchlist and collection changes, with *WeTrakr watchlist and collection* On) go to WeTrakr, and Mark as watched or unwatched in the WeTrakr menu goes to Trakt, MDBList and Simkl (episodes not to Simkl). The Unwatched seasons / episodes lists include WeTrakr. A title already on a WeTrakr list is not moved to the watchlist, and a library copy you made on WeTrakr is never removed. Log only covers the menu itself; the background sync still copies new marks as its own settings say.
- **Simkl ratings (7.5.40).** New setting (Off / Log only, the default / On). A movie or show rating you give or remove from the add-on menu on Trakt, MDBList or WeTrakr is also sent to Simkl. Because a rating can mark a title watched on Simkl, it is sent only for a movie Simkl lists as completed or a show already on one of your Simkl lists (Simkl is asked right before sending); season and episode ratings are not sent. Ratings from WeTrakr also need *WeTrakr ratings* On.
- **Simkl numbering check (7.5.45–7.5.49).** Simkl numbers some shows' episodes differently (it can split a two-part episode, which shifts every later number). The sync now copies an episode to or from Simkl, carries an un-watch to or from Simkl, and copies a Simkl resume point only when the number is the same episode on both sides, judged by its title and air date. Specials and shows Simkl cannot match are not synced. When the check cannot be made the item waits for a later run, and after 7 days of failed checks it is given up. Where Simkl numbers an episode differently, an episode you unwatch elsewhere stays watched on Simkl (the other services still get the removal) and a watch made on Simkl stays on Simkl. All checks share a limit of 40 shows per run, so a large backlog takes several runs. Anime already converted to TMDb numbering is not affected. Removing a whole season on Simkl still compares episode counts, a whole season marked watched is compared the same way since 7.5.100, and marks or removals made by earlier versions are not changed or repaired. When an item is on more than one service, Simkl is used last as the source for watched episodes (7.5.47, 7.5.49).
- **Dates are kept (7.5.31).** Copies made by the sync keep the date you watched the title; before, MDBList recorded the time of the copy and that date could then be passed on to Trakt. Dates already written are not changed.
- **Menu fixes (7.5.41, 7.5.42, 7.5.44).** The Trakt and MDBList menus offer *Mark as unwatched* for a season with watched episodes (they never did), the WeTrakr menu offers the right option straight after a watched or unwatched mark, and the message after you add, change or remove a rating from the MDBList, Simkl or WeTrakr menu now names what you did.
- **Fewer WeTrakr requests (7.5.43).** WeTrakr's daily request limit is shared by all users of the add-on, so it is asked less often while nothing happens: the check for changes made elsewhere runs every 30 minutes instead of 15 (such a change can take longer to start a sync), a sync run reads the activity once instead of twice, and after a too-many-requests answer the add-on stays quiet until WeTrakr's limit resets.
- **MDBList and Simkl resume points (7.5.51) and new sync defaults (7.5.52).** New setting *MDBList and Simkl resume points* (Off / Log only / On). Since 7.5.52, for a new install and for any option you never changed, *Run when something changes* is Off, *Copy removals made elsewhere* is *Log only* and *MDBList and Simkl resume points* is *Log only*. Values you chose are kept.
- **Watch services start off on a new install (7.5.53).** On a new install Trakt, MDBList, Simkl and WeTrakr start switched off; switch one on to sign in. An upgraded install is not changed.
- **Sync Tools with WeTrakr only (7.5.54).** *Tools → Sync Tools* was hidden when WeTrakr was the only service switched on and signed in (GitHub issue #14). It now shows.
- **WeTrakr: Drop a movie (7.5.54).** The WeTrakr options on a movie have *Drop*. The movie goes to WeTrakr's Dropped list; if it was watched, its watch history stays. The *Dropped Movies* list starts with *Restore Dropped Movies*.
- **Requests paused (7.5.54).** When WeTrakr answers "too many requests", the WeTrakr account window says that requests are paused and until what time, instead of only Offline.
- **WeTrakr: Add to watchlist / Remove from watchlist (7.5.55).** The WeTrakr options on a movie or a show have *Add to watchlist* / *Remove from watchlist* for WeTrakr's Plan to Watch list; only the one that applies is shown (it needs *Get watched indicators*; with that off only *Add* is shown). Before a title is moved off another WeTrakr list the add-on asks. With the Cross-Service Sync WeTrakr menu and watchlist options On, the change is also sent to the Trakt and MDBList watchlists, and an add to Simkl Plan to Watch (GitHub issue #14).
- **Page 2 and later, and your own Trakt lists (7.5.56–7.5.58).** On page 2 and later of a Trakt list that is read again each time, a change made from the add-on's Trakt menu (such as removing a title) is no longer hidden by the saved copy of the list. Your own Trakt lists, with the default setting that keeps them saved, show the change the next time you open the list. A change made on trakt.tv or in another add-on now shows in your lists within about 10 minutes (the add-on asks Trakt when any list last changed); each list is read once more after Kodi starts and after any list changed, and offline the saved copy is used. The watchlist and favourites are not covered by this.
- **Clear progress on a Trakt entry (7.5.58).** It now says why when it fails (before it showed nothing), and when Trakt no longer has the entry the saved copy is reset and the list redrawn, as after a successful clear.
- **Hide watched in your own lists (7.5.59).** *Hide watched items* now also hides watched titles while you browse the Trakt and MDBList lists you made, the MDBList Watchlist and Collection, and Simkl and WeTrakr Plan to Watch, not only in widgets. The Trakt Watchlist and Collection and the Watched, Completed and Dropped lists still show them.
- **A failed Trakt action says so (7.5.59).** A Trakt action that fails (watchlist, collection, favourites, ratings, watched, lists) shows the HTTP number; before it showed nothing.
- **Mark as watched on a partly watched show (7.5.60).** A TV show you have only partly watched now offers *Mark as watched* next to *Mark as unwatched* on Trakt and on MDBList (it showed only *Mark as unwatched* once one episode was watched, so the whole show could not be marked watched in one step). It is hidden only when every aired episode is watched. MDBList has no episode total of its own: it takes the number of aired episodes from your Trakt data, so with Trakt off, or without that number, MDBList keeps hiding it for a started show. Trakt adds a second play to an episode you watched on another day when the whole show is marked watched.
- **Set as unwatched on a Simkl show (7.5.60).** *Set as unwatched* is now offered on a Simkl TV show you have watched. The menu looked for a last-watched date that Simkl never stores on a show, so it never appeared.
- **No Unwatched seasons on an episode (7.5.60).** On an episode, the Trakt and MDBList options offer only *Unwatched episodes*. A show and a season keep both *Unwatched seasons* and *Unwatched episodes*.
- **WeTrakr: Set as unwatched deletes the resume points (7.5.60–7.5.62).** WeTrakr takes the watched plays away but keeps the paused row (resume point) of an episode or movie, and the In Progress lists still show a show that has one. *Set as unwatched* on a WeTrakr movie or episode now deletes that resume point first (7.5.60); on a show or season it deletes the resume points of the episodes inside it (7.5.61); the same goes for the unwatched mark copied to WeTrakr from the Trakt, MDBList or Simkl options and from the *Unwatched seasons* / *Unwatched episodes* lists (7.5.61), and for removals the Cross-Service Sync copies into WeTrakr (7.5.62). It costs one extra read of WeTrakr's paused list, plus one delete per resume point.
- **Service menus follow the main-menu switches (7.5.63).** Switching *Show Movies*, *Show TV Shows*, *Show Anime* or *Show Asian Cinema & TV* off in Settings → Menus and lists → Main menu now also hides the matching rows in the Trakt, MDBList, Simkl and WeTrakr menus (GitHub issue #15). Only rows are hidden, not titles; the new setting *Follow the main-menu switches in the service menus* turns it off. Details under *Main menu switches* in Section 2.
- **Smaller fixes (7.5.58).** Kodi's add-on information screen showed the changelog only up to 7.5.29; it now shows every version. A failed write of the season layout file no longer leaves a temporary file behind.
- **Not included yet.** Existing ratings are not synced between services, and Put on hold, Drop show and Reset resume position in the WeTrakr menu are not carried to the other services.

### Sign-in, Simkl and failed-read changes (7.5.76 to 7.5.102)

- **A failing service is left alone for 60 seconds (7.5.76, 7.5.78).** While Trakt, MDBList, Simkl or WeTrakr was not answering or returned a server error, the background widget refresh asked it again every few seconds. After a failed read, only the address that failed is now left alone for 60 seconds (7.5.76 held the whole service), so one list that keeps failing does not stop the rest of that service being read. Marks, ratings and other changes are still sent, sign-in is not affected, and *Force a sync* tries at once.
- **Sign-in codes come with a QR code (7.5.83).** *Authenticate Trakt account…*, *Authorize MDBList account…* and *Authorize Simkl account…* now show a QR code like the WeTrakr one: scanning it opens the provider's page with the code already filled in, so nothing is typed. The address and the code stay on the screen, so typing them still works.
- **Simkl code sign-in, AUTH V2 (7.5.93–7.5.94).** Simkl is ending its old PIN sign-in (expected around April 2027). *Authorize Simkl account…* now shows a code and a QR code that opens simkl.com/pin with the code filled in, using the TMDb Helper app registered on Simkl. The old sign-in (AUTH V1) is gone since 7.5.94: an old Simkl login is erased on the first start, so Simkl shows signed out after the update and you authorize again (or use Account Manager → Manage Accounts → Simkl → Authorize V2, which hands TMDb Helper its own V2 login). The V2 access token lasts 7 days and TMDb Helper renews it by itself (about a day before it ends, or once after a refused request). A refused request no longer signs you out: only Simkl saying the refresh token is gone does, with a notice. The Simkl calendar download uses TMDb Helper's own Simkl app too.
- **Simkl numbering check uses the free redirect (7.5.96).** The check that Simkl numbers a show's seasons like TMDb, made before a season or episode change is copied to Simkl, now asks Simkl's free redirect for the show's id instead of its search. The search used one request of your daily Simkl allowance each time (500 a day on the free plan, shared by every app on the account) and was held while Simkl was paused.
- **Trakt Production app (7.5.97).** Trakt sign-in now uses the Production version of the *Seren for Kodi* Trakt app (the Development version allows only its owner and 16 invited people). A Trakt login saved by an earlier build (made with the Development app or the deleted one) cannot be renewed with the new app, so it is removed once on the first start and Trakt shows signed out: sign in again with *Authenticate Trakt account…*. Account Manager hands over a login made with the new app and it is kept. The add-on description carries the notice Trakt asks for: Seren for Kodi uses Trakt but is not endorsed or certified by Trakt.
- **Episodes are copied to Simkl, seasons are checked (7.5.99, 7.5.100).** With Cross-Service Sync on, marking one episode as watched (or unwatched) on Trakt or MDBList (or from WeTrakr) is now copied to Simkl too, when Simkl's number for that episode is the same episode as TMDb's (checked by title and air date); until now only movies, shows and seasons were copied to Simkl. A whole season marked watched is copied to Simkl only when Simkl has that season too, with about the same number of episodes as TMDb (the check that was already made when a season is unmarked); until now it was sent without a check, so on a show Simkl numbers differently it could mark the wrong episodes there. Anything Simkl numbers differently, Specials, and anything that cannot be checked is not sent to Simkl; the other services still get the mark. Because Simkl now also hears about single episodes, a show that sits on Plan to Watch, On Hold or Dropped there moves to Watching. Seren already worked this way.
- **Simkl's own menu is checked too (7.5.101, 7.5.102).** *Set as watched* and *Set as unwatched* in Simkl's own menu on a season or an episode now check first that Simkl numbers it like TMDb: a season must exist on both sides with about the same number of episodes, an episode must be the same episode by title and air date. Until now the TMDb numbers were sent as they were, so on a show Simkl numbers differently (Star Trek: Voyager's split pilot) another season or episode could be marked or removed there. A season or episode Simkl numbers differently, Specials, and one that cannot be checked are not sent, and the usual failure message is shown; an anime episode sent by its own Simkl entry is not affected. Since 7.5.102 the failure message is always shown and the item is never marked in the local list after such a refusal (before, if another change to Simkl had been saved for later in the last 30 seconds with the request-limit queue on and Simkl paused, the refusal showed no message and the mark could appear in the local list). Seren works the same way from 3.9.281.
- **Changelog list (7.5.98).** Tools → Changelog now lists version 7.5.95 (the Trakt sign-in change), which was missing; nothing else works differently.
- **TMDb user sign-in with a QR code (7.5.103).** The TMDb user sign-in now asks *Yes / No / Cancel*: *Yes* opens the browser on this device as before, *No* shows a QR code to scan with your phone (the link is also written to the Kodi log), and *Cancel* or Back closes the question without an error.
- **WeTrakr app key setting removed (7.5.104).** The add-on always uses its own built-in WeTrakr key, so you only need to authorize. If you had entered your own key, sign in to WeTrakr again.
- **Drop and Hold can be undone from the title menu (7.5.105).** For a title that is already on the list, the Drop and Hold entries switch to *Remove from dropped* / *Remove from hold*, on Trakt (dropped), MDBList (dropped) and WeTrakr (dropped and on hold); Simkl already did this. The add-on keeps its own copy of these lists and reads a list again when the service says it changed. Trakt's *Drop show* is offered only for a show with at least one watched episode, because Trakt accepts a drop of an unwatched show but never lists it. Seren works the same way from 3.9.284.
- **MDBList, sign-in and counts (7.5.106, 7.5.107).** The MDBList lists open with the sign-in alone; the sign-in countdown ticks every second; the sign-in window shows its QR code with the YouTube add-on disabled; Trakt Account Info counts from your lists when Trakt's statistics are all zero.
- **Sync button and MDBList buttons (7.5.108-7.5.110).** Skins can offer a *sync_services* button for every signed-in service; the MDBList watchlist and collection entries follow your account.
- **An emptied list stays open (7.5.111).** A watch-service or TMDb account list with nothing in it shows one *Nothing here yet* row instead of going back out of the add-on.
- **Fewer limit pop-ups (7.5.111).** Request-limit pop-ups stop after 3 per service until that service's limit resets.
- **Settings tidy-up (7.5.112, 7.5.113).** Settings -> Menus and lists has a switch for the *Restore Dropped* rows (off by default on a new install since 7.5.129; an install that already has it on keeps it on). The rows *Update players from URL*, *Clear cache*, *Backup* and *Restore* are no longer in the settings: use *Install players -> Install from URL* and the Tools menu.
- **Faster season switching (7.5.115).** Episode lists are kept for a short time and the neighbouring seasons are prepared in advance.
- **Next episode from another add-on (7.5.118).** An episode another add-on plays on its own after one TMDb Helper started is no longer reported as the one TMDb Helper started.
- **Bulk rows, quick Back, MDBList key (7.5.121).** The switch under Settings -> Menus and lists now hides every bulk row, including *Drop Shows from Watchlist* and *Restore Shows on Hold*. The quick Back setting is gone (menu pages are not saved since 7.5.129). The MDBList API key is under Settings -> Accounts -> API Keys and works for ratings with MDBList off.
- **Episodes left after Back (7.5.123).** TV show and season lists are read again when you go Back, so the episodes-left number is current. Search results, random lists and home-screen rows are not changed by this. Since 7.5.151 Kodi keeps these pages again and a changed watch state refreshes them once (see below).
- **Menus are built again (7.5.125).** Kodi no longer saves the add-on's menu pages, so switching a service no longer shows the old menu before the new one. If Kodi reopens on a page of a service you have since switched off, TMDb Helper opens its main menu.
- **Cross-Service Sync waits while Kodi is busy (7.5.126).** A sync run (at startup, timed or after a change) waits while Kodi is busy starting a video (scraping, choosing a source, resolving, buffering, the moment after a stop, the last 5 minutes of a video, and Seren's background searches), for at most 15 minutes. It still runs during normal playback, and a run already going pauses briefly between its steps while a video is being started. The startup run now waits 60 seconds instead of 10. A change found while a video was playing, or just after another run, is no longer forgotten when *Run when something changes* is on.
- **One refresh after a switch (7.5.127).** The menu on screen is refreshed once when you change a service or menu switch; an extra check that could refresh it again is no longer used. If Kodi reopens on a page of a service you have since switched off, TMDb Helper still opens its main menu.
- **Widget cache not saved while Kodi closes (7.5.128).** A widget list that was still being built while Kodi quit is no longer saved over the earlier one, so In Progress no longer comes back with one show after a quick exit (seen on Android).
- **Restore and Drop rows off by default (7.5.129).** The switch *Show Restore and Drop rows at the top of lists* (Settings -> Menus and lists) is off by default on a new install, so *Restore Dropped Shows / Movies*, *Restore Shows on Hold* and *Drop Shows from Watchlist* do not sit at the top of the lists until it is turned on. An install that already has it on keeps it on. A single title can still be dropped or restored from its own menu.
- **Sign-in notices, and settings read correctly during a sign-in (7.5.133).** A Trakt QR sign-in now ends with "Trakt authorized", like the other services. With Authorisation and sync notifications on startup on, MDBList, Simkl and WeTrakr are named in one notification at Kodi start when they are switched on and signed in (an MDBList API key counts); it reads the saved sign-in and does not contact the service. Saving a sign-in no longer makes the background service read default settings, reload widgets for no reason or fail with "Invalid setting type".
- **One startup notice (7.6.17).** At Kodi start one notification names every signed-in service, for example "Trakt, MDBList, Simkl and WeTrakr authorized". Trakt is named only when its sign-in check passed. The separate timed "Trakt authorized" pop-up (with the seconds) is gone, and switching Trakt on while Kodi runs shows no pop-up. It needs Authorisation and sync notifications on startup.
- **Randomised lists pick again on every reload (7.5.132).** Random Trending, Random Popular, and the other lists under Randomised used to freeze on their first pick as a widget or skin row — reopening or reloading them kept showing the same result, even across a Kodi restart. Each one now rebuilds and picks again on every reload, matching what already happened when the list was opened directly. This costs a little more on a Shield (a full rebuild each time instead of a cached one), but only for lists that are meant to be random.
- **Season list no longer waits for the cache after a long video (7.5.131).** Going back to a show's season list right after watching an episode used to load from the add-on's own cache and could show stale progress; it now does one rebuild after the watch is synced, then returns to the normal cache behaviour.
- **Cache cleanup left for the background service (7.5.130).** The add-on's cache databases clean themselves every few hours. That cleanup no longer runs inside the list you are opening: it is left for the background service, which does it a few minutes later when Kodi is idle. This removes a delay of 10 to 15 seconds seen on a Shield on the first list opened after a long video, for example the season list you land on when you press Back after watching.
- **The MDBList sign-in renews itself (7.5.114).** A sign-in made in TMDb Helper is renewed a few days before it expires, and when MDBList refuses it. Authorize once more to start this. Logging out no longer revokes a sign-in that Account Manager shares with other add-ons.
- **Quick Back to TV lists, Settings exit, no empty-list pop-up (7.5.151).** Kodi keeps a TV show or season list that was slow to build, so Back shows it at once; if something was watched or marked after the page was built, it refreshes once when you come back, so the episodes-left numbers stay right. A season list the add-on answers from its own cache is built quickly, so Kodi does not keep it and Back still runs the add-on once. The *Nothing here yet* pop-up for an empty list is gone (the row on an empty account list stays, and a pop-up that names a paused service stays). Leaving Settings from the main menu no longer reloads the menu.
- **Cross-Service Sync keeps more in step (7.5.155–7.5.157).** The background sync can now also copy ratings, Dropped and On Hold, favorites (Trakt and WeTrakr), your own custom lists that share a name, and resume points into Trakt, and it can carry Reset resume position to the other services. Each has its own setting, Log only by default, and only changes made after the first run are copied. Save changes while a service is paused is now On by default.
- **Watched episodes, several at once (7.5.189–7.5.190).** The context menu has "Watched episodes" below Mark as watched in the Trakt, MDBList, Simkl and WeTrakr menus. It opens a list of episodes: tick the ones you have watched and they are marked in one go. The Simkl list includes anime, marked by its Simkl entry.
- **Watched seasons (7.6.18).** "Watched seasons" sits directly above "Watched episodes", on a show or season, in the Trakt, MDBList, Simkl and WeTrakr menus. Tick one or more seasons: only their aired episodes that are not marked watched are marked, and each row says how many. On Simkl, episodes that Simkl numbers differently or that could not be checked are left out and the row says how many; Specials are never sent to Simkl, and the heading counts them as not listed.
- **Restore Dropped Shows for Simkl (7.5.189).** The Simkl Dropped Shows list has a Restore Dropped Shows row at the top, like the other services, when "Show Restore and Drop rows at the top of lists" is on (Settings -> Menus and lists, off by default). A show you pick that has watch history or a rating moves to Watching. A show with neither is removed from your Simkl lists, so check what you pick.
- **Rating popup after watching (7.5.196–7.5.202).** Settings → Playback → Ask for a rating after watching (off by default). After a movie or episode watched at least 80% (you can set 50–100), a popup with 10 hearts asks for a 1 to 10 rating and sends it to your watch services. It opens as soon as the video ends and stays for 15 seconds, also while the next one loads and starts; with no answer it stays queued and is asked again later. Turn on Hold rating questions until I stop watching to be asked only after you stop. Back or Backspace drops that video. It also covers videos played by Seren, and stays silent when the Trakt add-on's own rating popup will ask. Allow re-rating of media (off by default) asks again about a video you already rated, with your current rating selected; picking the same rating changes nothing, and with it off you only get an Already rated notice.
- **Scrobble notification (7.5.198–7.5.200).** Settings → Playback → Show a notification on scrobble (off by default). A short notice when a video starts, pauses, resumes and stops. With one watch service it is named; with several, only a service that failed is named. It covers videos played by Seren too. After 3 failure notices, no more are shown until Kodi restarts. 7.5.199 also stops a Seren play from being sent to Simkl by both add-ons.
- **Settings regrouped into nine pages (7.5.225–7.5.226).** General, Menus and lists, Context menu, Widgets and speed, Playback, Accounts (the API keys are at the bottom), Sync, Library and Expert; the old API Keys and Other pages are gone. No setting was added, removed or renamed, and your choices are kept.
- **Sort by and Genre on movie and TV lists (7.5.203–7.5.223).** Two context menu entries, both off until you turn them on in Settings → Context menu (Show Genre in the context menu, Show Sort by in the context menu). They work in opened lists and, since 7.5.227, on home screen rows with any skin (before that only with the Titan Bingie Mod and Bingie skins). The add-on has to be able to tell that a row is a home row, so on some skins the entries may be missing or do nothing, or a pick may show only after the row reloads. Genre sits above Sort by; anime lists have their own 62 choices and the Asian lists their own set. Your own lists (watchlist, history, collection, user lists) are sorted and filtered as a whole; on most other lists it is the titles of each page. When a genre leaves an opened list short, it is filled from the pages after it (up to 10 more pages or about 6 seconds), so a rare genre can still show only a few titles, or a message such as "No News titles found in the pages checked". A pick lasts until you leave the list unless Settings → Context menu → Remember sort and genre choice is on; widget rows always keep it. Choose All genres or Default order to clear a pick. Episode and season lists, search-as-you-type rows and most rows in the information dialog have neither entry.
- **Simkl list pages (7.5.213).** Going to the next page of a Simkl list reuses what Simkl sent for up to 10 minutes instead of asking again, because Simkl has a daily request limit. A change made on simkl.com or another device can take that long to show on later pages.
- **Saved lists open faster (7.5.165–7.5.192).** Saved season, episode and search lists are kept much longer and stored compressed (limit 50 MB). Watching or editing one show no longer discards the lists of other shows, and add-on updates and most setting changes keep them. After you watch or mark a title, the lists it ended are built again in the background, not while a video plays. Home rows stay saved across a Kodi restart. After Kodi starts, recently used items are loaded into memory in the background. A mark made on another device can take longer to show on a row you did not touch.
- **After a Cross-Service Sync run (7.5.161).** Widgets are no longer reloaded when a sync run ends, so their watched marks can stay old until the next play, mark or restart.
- **Playback starts sooner (7.5.174).** Players that open a direct address (Seren, POV and others) start about 2 seconds sooner. The next episode is prepared for Up Next only when Up Next is installed and enabled.
- **Play button and long anime seasons (7.5.186–7.5.188).** The Play button on a show's info page offers the next unwatched episode. Anime numbered as one long season (Jujutsu Kaisen episodes 25 to 47) is tracked on the right season and episode in Simkl, including by Cross-Service Sync.
- **Episode lists (7.5.194).** They show the rating followed by the duration on the right, in skins that have that column, such as Estuary.
- **Account windows and the invoker button (7.5.229–7.5.231).** The Account Info windows of Trakt, MDBList, Simkl and WeTrakr show the same rows in the same order, each where the service gives it: plan, join date, requests used today and when the limit resets, login expiry, and movie, show, episode, rating and collection numbers. After Authorize, Revoke or Account Info the settings open again on that button. "Toggle Re-Use Language Invoker" asks OK or Cancel first and says that a Kodi restart is needed.
- **Fixes (7.5.228–7.5.236).** Cross-Service Sync no longer stops part-way after sending a rating or a Dropped / On Hold change to Simkl. Settings and the MDBList sign-in are no longer read as defaults or lost while settings are being saved. Turning *Next page item* on or off rebuilds widgets that were already saved.
- **7.6.0.** A new version number for the many changes since 7.5.0; the code is the same as 7.5.236.
- **A notice when Trakt refuses the sign-in (7.6.11).** If Trakt refuses the saved sign-in, TMDb Helper shows *Trakt sign-in expired - authorize again in the settings* once per Kodi session and keeps the saved login. Authorize Trakt again to fix it.
- **Episode IMDb score and specials (7.6.14, 7.6.15).** An episode's IMDb score is the episode's own, from OMDb, or it is left blank; before, it could be the whole show's. A special (season 0) asks Trakt for its own score instead of using the show's.

## 3. First-Time Setup

The full procedure, with addresses, is in the install instructions. In short:

1. **Install the add-on from the repository.** Settings → File Manager → Add source → `https://minhgi.github.io/tmdbhelper-multiservice/` → install `repository.tmdbhelper-multiservice-1.0.0.zip` from it → Install from repository → TMDb Helper Multiservice → Video add-ons → TMDb Helper.
2. **Install players.** TMDb Helper → Settings → Playback → Install players → Install from URL → `https://raw.githubusercontent.com/minhgi/tmdbhelper-multiservice/main/players/tmdbhelper_players.zip`.
3. **Connect accounts** in Settings → Accounts: *Authenticate Trakt account…*, *Authorize MDBList account…*, *Authorize Simkl account…* and *Authorize WeTrakr account…* (each shows an on-screen code and a QR code that opens the service's page with the code filled in (since 7.5.83; Simkl uses its new code sign-in since 7.5.93); WeTrakr needs no app key). On a new install switch the service on first (**Enable Trakt**, **Enable MDBList**, **Enable Simkl** or **Enable WeTrakr**): its sign-in entry appears once it is on.
4. **Turn on what you want.** *Get watched indicators and episode counts* is **off** for all four services by default, and scrobbling is off for MDBList, Simkl and WeTrakr. Switch them on in each service's group.
5. **Optional:** Cross-Service Sync (off by default), API keys (OMDb, MDBList, fanart.tv).

---

## 4. Navigation & Menus

Open the add-on from **Add-ons → Video add-ons → TMDb Helper**, or put any menu row on your skin's home screen as a widget (section 10).

### Main Menu

| Row | What it holds |
|---|---|
| **Movies** | TMDb movie lists followed by the Trakt movie lists; with Trakt off, those of MDBList, else Simkl or WeTrakr (7.5.169) |
| **TV shows** | TMDb TV lists followed by the Trakt TV lists; with Trakt off, those of MDBList, else Simkl or WeTrakr (7.5.169) |
| **Anime** | Anime hub: Movies and TV Shows submenus, scoped search |
| **Asian Cinema & TV** | Asian hub: Movies and TV Shows submenus, scoped search |
| **People** | Lists of people (TMDb and Trakt lists applied to people) |
| **Search** | Search movies, TV shows and people |
| **Discover** | Build your own TMDb discover query (genre, year, rating and so on) |
| **Randomised** | Random picks, see below |
| **TheMovieDb** | The TMDb lists for movies and TV shows together |
| **TMDb User** | Your own TMDb recommendations, favourites, rated, watchlist and lists (asks you to sign in to TMDb) |
| **Trakt** | Trakt lists and your Trakt data |
| **TVDb** | TVDb awards and genres (no key needed) |
| **MDbList** | MDBList lists and your MDBList data |
| **Simkl** | Simkl lists and your Simkl data |
| **WeTrakr** | WeTrakr lists and your WeTrakr data (shown while *Enable WeTrakr* is on) |
| **Nodes** | Custom nodes, for example lists you saved with *Add/Remove as Custom Node* |
| **Settings** | Opens the add-on settings |
| **Tools** | Sync, cache, backup and changelog tools |

Every row shows a one-line description in Kodi's side panel when highlighted.

### Movies and TV shows menus

Both menus start with the **TMDb rows** and continue with the **Trakt rows**. Which rows appear depends on whether you are in Movies or TV shows.

**TMDb rows:** Popular, Top Rated, Upcoming, Trending Today, Trending This Week, In Theatres (movies), Airing Today / Currently Airing (TV), Next Aired Library, Airing Next Library, Genres, Providers (where to watch), Highest Revenue (movies), Most Voted, **Search** (sits just after Most Voted), and All.

**Trakt rows:** Collection, Favourites, Watchlist (plus Watchlist (Released) and Watchlist (Anticipated)), Your Recently Watched, Dropped Shows, Your Most Watched, Your In-Progress (and its Episodes, Unwatched, **Anime / Asian / Movies and TV Shows Progress** variants), Still to Watch, Your Next Episodes, Recommended For You, Based on Recently Watched, Based on Most Watched, Your Airing This Week, Your Episodes Airing Next, the **calendars** (section 6), Genres, Trending, Popular, Most Played, Most Watched, Anticipated, Top 10 Box Office, Trending Lists, Popular Lists, Liked Lists, Your Lists, Search Lists, **User Lists**.

### Item details submenu

Opening a movie, show, season, episode or person shows a menu of related lists. The rows depend on the item type:

Play · Collection · Seasons / Episodes · Cast · Recommended · Anime Recommendations · Similar · Crew · Posters · Fanart · Keywords · Reviews · Cast in Movies / TV Shows · Crew in Movies / TV Shows · Images · Thumbs · Videos · Episode groups · In Trakt Lists

**Anime Recommendations** appears only for Japanese-language animation and lists what AniList users recommend for that anime (section 5). In Trakt Lists appears only while Enable Trakt is on in Settings → Accounts (6.0.215).

### Randomised

Random picks generated from: random genre, random keyword, *Based on Recently Watched*, *Based on Most Watched*, random trending, popular, most played, most watched, anticipated, trending lists, popular lists, liked lists and your own lists.

### Trakt menu

The Trakt submenu (shown on its own from the main menu) holds the same Trakt rows listed above, for movies and TV shows together. The personal rows need a Trakt sign-in.

### MDbList menu

| Row | Notes |
|---|---|
| **All In-Progress …** (Movies / TV shows / Combined) | Everything in progress, unfiltered. **All In-Progress Episodes** lists the episodes you stopped part-way |
| **All Next Up** | Next episode for each show you are watching |
| **Movies and TV Shows Progress** | The same lists with anime and Asian titles left out |
| **Anime Progress** | The same lists, anime only |
| **Asian Progress** | The same lists, Asian only |
| **Watchlist** | Your MDBList watchlist |
| **Your Recently Watched** | Movies from the MDBList server, shows from the MDBList API |
| **Collection** | Your MDBList collection |
| **Dropped Shows** | Shows you dropped (they are hidden from progress) |
| **Your Lists / Liked Lists / Top Lists / Search Lists / User Lists** | MDBList lists |

### Simkl menu

All In-Progress (Movies / TV shows / Combined), All In-Progress Episodes, All Next Up, Movies and TV Shows Progress, Anime Progress, Asian Progress, Watching, Plan to Watch, Recently Watched, On Hold, Dropped.

### WeTrakr menu

All In-Progress (Movies / TV shows / Combined), All In-Progress Episodes, All Next Up, Movies and TV Shows Progress, Anime Progress, Asian Progress, Watching, Plan to Watch, Recently Watched, On Hold, Dropped. The progress rows and Watching read your WeTrakr account in one or two requests per list; In-Progress lists the shows WeTrakr has as watching, not only the shows with a paused episode (7.5.26).

### TVDb menu

Awards, and Genres.

### Tools menu

| Row | What it does |
|---|---|
| **Sync Tools** (shown only when Trakt, MDBList, Simkl or WeTrakr is signed in, and for WeTrakr alone since 7.5.54; they only act on the services switched on in Settings → Accounts, 7.5.26) | *Clear last sync time*, *Force a sync*, *Clean up MDBList In Progress* (7.6.3, shown when MDBList is connected: lists finished titles that MDBList still shows as in progress and removes the ones you tick; nothing is removed until you confirm), *Rebuild Database* |
| **Clear Cache Tool** | *Clear Cache* (pick one: TMDb, Trakt, fanart.tv, TheTVDB, OMDb or Item Details), *Clear All Cache*, *Clear Search History*, *Clear Anime and Asian Lists Cache* |
| **Open Settings Menu** | Opens the settings |
| **Backup and Reset** | *Backup Settings*, *Restore Settings* |
| **Changelog** | The version history |

---

## 5. Anime and Asian Cinema & TV

Both hubs have the same shape: **Movies**, **TV Shows** and **Search Movies & TV Shows** (a search limited to that hub's titles).

### Anime

*Anime* means Japanese-language animation. The lists come from AniList and are matched to TMDb, so every row opens a normal TMDb Helper item.

**How the matching works:** each AniList entry is looked up in a table saved on your device (ARM matches are kept up to 90 days, title-search matches 14 days), then in the offline Fribb anime-lists copy (7.0.24; kept up to date by the service, see section 2), then in the ARM id service for titles that copy does not know, whose answer is checked against TMDb (the id must exist there and be a Japanese-language title) before it is used, then by title search on TMDb (English, romaji, then the Japanese title). Entries nothing finds, mostly shorts and ONAs that TMDb does not list, are left out and tried again the next time. Several AniList entries of one series (its seasons or cours) show as one row, the series page. In a sample of 193 current-season entries about 94 % were matched.

**Anime TV Shows menu:** Airing Last Season · Airing This Season · Airing Next Season · **Calendar** · Trending · Popular · Top 100 · Genres & Tags · Search

**Anime Movies menu:** Last Season Releases · This Season Releases · Next Season Releases · **Calendar** · Trending · Popular · Top 100 · Genres & Tags · Search

- **Trending:** Trending Last Year, This Year, Last Season, This Season, All Time Trending.
- **Popular:** Popular Last Year, This Year, Last Season, This Season, All Time Popular.
- **Calendar:** the Anime TV Calendar reads Simkl's public anime calendar file (each episode placed in TMDb's numbering by air date, section 6), falls back to Trakt's anime tag for days the file does not cover, and opens the one-day show page. The Anime Movies Calendar covers Japanese anime films and ignores your region setting.
- **Anime Recommendations:** in the item details menu of a Japanese-language animation title, right after Recommended (section 4): what AniList users recommend for that anime, most voted first, matched to TMDb (6.0.212).

### Asian Cinema & TV

*Asian* means Chinese, Cantonese, Korean, Japanese or Thai language. Movies exclude animation and documentaries; TV shows must carry the Drama genre and exclude animation, reality and talk shows. Five countries are covered: **Chinese, Korean, Japanese, Thai, Taiwanese**.

**Asian Movies menu:** In Theaters · Coming Soon · Calendar · Trending · Most Watched This Week · Most Watched This Month · Popular · Top Rated · By Country · Genres · Search

**Asian Drama (TV) menu:** Airing Now · Airing Next · Calendar · Trending · Most Watched This Week · Most Watched This Month · Popular · Top Rated · By Country · Genres · Search

- **By Country** opens a list for each of the five countries with In Theaters / Airing Now, Calendar, Trending, Most Watched This Week / Month, Popular and Top Rated.
- **Trending** (all countries and per country) ranks recently released titles by the mean of their IMDb, TMDb and Trakt ratings. For movies, concert films are left out and a rating needs at least 50 votes to count (6.0.206).
- **Most Watched** uses Trakt's lists; Japan reads Trakt's list deeper because it is mostly anime and the live-action titles are kept. Asian movies read four pages of Trakt's list (6.0.206).
- **Movie genres:** Drama, Romance, Comedy, Action, Thriller, Crime, Mystery, Horror, Fantasy, Sci-Fi, History, War, Family. **Drama genres:** Romance, Historical, Melodrama, Comedy, Crime, Mystery, Action & Adventure, Sci-Fi & Fantasy, Family.

---

## 6. Calendars

### TV calendars — the one-day show page

These open a scrollable window instead of a list: a header row per show with its episodes under it, in the look of your skin's menus (poster and description of the selected row on the left, flat rows on the right).

| Calendar | Window |
|---|---|
| **Your Calendar** | Every show you follow on one page: 14 days back to 30 days ahead (7.0.127); watched episodes stay in the list, dimmed |
| **Your Calendar Premieres / New** | The same page, premieres only or new shows only |
| **All Calendar** | The page one day at a time for all shows airing that day |
| **All Calendar Premieres / New** | Premieres or new shows, one day at a time |
| **Asian Drama calendars** | All five countries together and one per country, same page; read from Simkl's public calendar file (6.0.209) |
| **Anime TV Calendar** | Same page, read from Simkl's anime calendar file (6.0.210); an episode TMDb cannot place shows as E3 |

- **Left / Right** (or the previous / next day buttons) change the day on a day page, **also when the day has no episodes**.
- Select a **show** for its unwatched episodes (Back returns to the page; for a show you do not follow, the season that is airing is listed); select an **episode** for its information, with Play and the other buttons.
- A video you start from here (Play in the information dialog, or Play with ... in the Context Menu) closes the page so the video shows (7.5.26); the information dialog that comes back when the video stops is closed as well (7.5.29). Backing out leaves the page open.
- Each episode shows its **air time** in your local time, in your region's time format.
- On the **one-day pages** (All Calendar, All Premieres / New, the Asian Drama calendars and the Anime TV Calendar) a **Today** button appears at the left whenever a day other than today is open and jumps back to today.
- A small **badge** beside an episode marks a **New show** (series premiere), **Premiere** (season premiere), **Finale** (season finale), and where Trakt gives them **Mid premiere**, **Mid finale** and **Series finale**. Normal episodes have none. Badges come from Trakt's calendar, so they appear on every calendar page but not in a show's Unwatched list. The Simkl-based pages mark a first episode and a season finale from Simkl's own data.
- A green **tick** and a dimmed row mark an episode you have already watched (on Trakt, MDBList, Simkl or WeTrakr). This needs **Get watched indicators and episode counts** switched on for that service. An episode with no air date reads **No air date**.
- Episode labels read `1x02. Title (Show)`; stacked episodes read `1x01-1x03. 3 Episodes (Show)`.
- The **Asian Drama and Anime TV pages** read Simkl's public calendar file, kept for 12 hours, for days from yesterday to about five weeks ahead; other days use Trakt. If Simkl cannot be reached they fall back to Trakt at once and try Simkl again after 15 minutes. The file's times are UTC and are shown in your local time. An anime episode TMDb cannot place reads `E3` (the number Simkl gives) with no season, and selecting it opens the show.
- The **Context Menu** key on a show or episode opens the same options as the regular lists (Trakt, MDBList, Simkl and WeTrakr options with Watched, Unwatched, Drop and so on) (7.0.113); the page shows the new state when you come back.
- The selected episode's **rating** is shown under its poster (7.0.127).
- **Dates and words follow Kodi:** dates use your regional date format and your language's day and month names; Today, Tomorrow, Watched and the Today and Close buttons follow your Kodi language (7.0.113). **Right** on a long list reaches the scrollbar (on the day pages Left and Right still change the day).
- **Quicker paging:** the All TV calendar builds the next and previous day in the background, Your TV Calendar keeps its page so Back from an unwatched list is instant, and a page is built again after a sync wrote new data (7.0.114–7.0.116, 7.0.120).
- The **busy dialog** appears only when a page takes longer than half a second to load (7.0.122, 7.0.125–7.0.126).
- **Right goes to the scrollbar** (setting, off by default, 7.0.131): on the All TV Calendar, Left and Right on the list no longer change the day; Right moves to the scrollbar on a long list and the < > buttons change the day. Since 7.5.23 the setting also covers the Movie Calendar, and on the All TV Calendar a second Right goes to the next day.
- **Landscape artwork and episode thumbnails** (setting, off by default, 7.0.131): show rows show their landscape artwork and episode rows their own thumbnail, in the list and in the large image at the side, instead of posters; the page looks more crowded with it on.
- The Kodi library **Next Aired** calendar (under TheMovieDb) is unchanged.

### Movie calendars — the month poster grid

Each poster shows the **title, release date, a countdown badge** (days until release, or a star once released) and the **rating**.

| Calendar | Shows |
|---|---|
| **Your Calendar** / **Your Calendar DVD** | Movies you follow / physical releases |
| **All Calendar** / **All Calendar DVD** | All movies / physical releases, not limited to your region |
| **Asian Movies Calendar** | All five countries, plus one per country; listed by TMDb release date, most popular first, up to 100 a month (6.0.207) |
| **Anime Movies Calendar** | Japanese anime films |

- **Left / Right at the edge of the grid**, or the previous / next month buttons, change the month. On an **empty month** Left / Right change the month from whichever button has focus.
- **Select** opens the movie's information.
- A video you start from the information dialog or the Context Menu closes the calendar so the video shows (7.5.26); the information dialog that comes back when the video stops is closed as well (7.5.29).
- **Context Menu** (7.5.23): on a tile the Context Menu key opens the same options as the other lists (Trakt, MDBList, Simkl and WeTrakr options, Select player, Choose default player). When an option changed something the month reloads on the same tile; backing out leaves the month alone.
- **Watched and progress on the tiles** (7.5.23): a watched movie is dimmed with a red badge with an eye in the top-left corner; a movie you started but did not finish gets a dark layer growing from the bottom of the poster (in 20 % steps) and the percent watched in the same badge.
- **Right goes to the scrollbar** (setting, 7.5.23): with it on, Right off the right edge of the grid goes to the scrollbar of a month longer than one screen, a second Right goes to the next month and Left off the first column goes back a month. Off (the default) keeps Left and Right at the edge changing the month.
- **Months load ahead:** after you open a month, the next and then the previous month are built in the background, so Left and Right show a finished page at once; months you have seen are kept for a few minutes (7.0.115).
- The frame around the highlighted poster goes around the poster only, the same width on all four sides (7.0.123–7.0.124).
- The *All Calendar* rows show releases whatever country the film was made in; your region setting no longer narrows them.
- A calendar can be put on a skin as a widget path; old saved day-by-day paths still open the list view.

---

## 7. Progress Menus (Trakt, MDBList, Simkl, WeTrakr)

Each service has the same family of rows so the same question — *what am I in the middle of?* — has the same answer in each of them (the WeTrakr menu has the same rows too, section 4):

| Row | Lists |
|---|---|
| **All In-Progress …** | Everything, unfiltered (Trakt: *All In-Progress Movies / TV shows / Episodes / Movies (Unwatched) / Episodes (Unwatched)* and *All Next Episodes*) |
| **All Next Up** | Next episode per show |
| **Movies and TV Shows Progress** | The same lists, anime and Asian titles left out |
| **Anime Progress** | The same lists, anime only |
| **Asian Progress** | The same lists, Asian only |

Inside **Anime Progress** and **Asian Progress** the rows keep the plain names (In-Progress Movies, In-Progress TV shows, In-Progress Combined, Next Up; Trakt adds Episodes, the Unwatched lists and Your Next Episodes).

How the split is decided: each title is classified from its TMDb details. **Anime** = Japanese-language animation. **Asian** = the language and genre rules in section 5, except that a TV show does not need the Drama genre here (6.0.208). **Movies and TV Shows** = everything that is neither.

### Simkl Next Up and anime

Simkl writes an anime's next episode as a bare "E12" counted inside its cour (a cour is a Simkl "season 1"), while TMDb files a franchise under one show with its own seasons, and Simkl's own TMDb id for an anime is sometimes missing or wrong. For each anime row TMDb Helper therefore:

1. takes the TMDb show from Simkl, or from the saved AniList table (section 5) when Simkl has none; when the two differ, the one whose TMDb episodes start on the cour's AniList start date is used;
2. uses the one TMDb season whose episode count equals the cour's length, if there is exactly one;
3. otherwise finds the TMDb episode that aired within 10 days of the cour's AniList start date and counts forward from it, accepting the result only if that episode has aired and airs roughly when a weekly show would.

A row that cannot be placed safely, such as a batch release or an irregular show, is left out as before. If AniList cannot be reached, only steps 1 (Simkl's id) and 2 are used. **All Next Up** and **Anime Progress → Next Up** include anime; **Movies and TV Shows Progress → Next Up** leaves them out. An episode you already watched on Trakt or MDBList is hidden by the *Unwatched* view even if Simkl still lists it as next.

### MDBList Next Up and whole-show marks

MDBList Next Up (and Anime Progress → Next Up) picks each show's next episode from the episodes MDBList says you watched. MDBList can also hold a mark for a whole show or a whole season, and the cross-service bridge writes both for every show you have started. Since 7.0.1 and 7.0.2:

- A **whole-show mark is ignored** for any show that has individually watched episodes, because a started show is marked as a whole without being finished.
- A **whole-season mark counts only for a season in which no episode is individually marked watched.**
- A show for which MDBList lists every watched episode one by one, with none left, still reads as finished and is left out of Next Up. That is MDBList's own data, not a filter.
- **Dropped shows are left out** (7.0.10). A show on your MDBList dropped list is not offered, even when it still has an aired episode you have not watched.
- **Next Up is not capped at 20** (7.0.16). It lists the next episode of each show you follow, from your 200 most recently watched shows, 20 to a page.

The watched badges apply the same rule to show and season marks.

---

## 8. Playing Things — Players

A **player** is a small `.json` file describing how to open a movie or episode in another add-on. TMDb Helper reads every file in its players folder. **A player only works if its add-on is installed.**

### Installing players

**Settings → Playback → Install players → Install from URL**, then enter `https://raw.githubusercontent.com/minhgi/tmdbhelper-multiservice/main/players/tmdbhelper_players.zip`. Kodi reports how many files were extracted (91 on the test install). Kodi first asks whether to **clear existing players**: Yes deletes the files already in the players folder, No keeps them (same-named files are overwritten either way). The pack includes the open-players set and players for Seren, Prism, Red Light, Otaku Testing and others. **Install from zip file** installs the same pack from a local file; **Update players from URL** repeats the download from the remembered address.

### What happens when you select a title

- *Default select action in addon* (Settings → Menus and lists) decides whether selecting a movie or episode **plays** it (default) or **browses** its related items.
- With **Default player for movies / episodes** set, that player is used. With none set, you are asked.
- **Play automatically using available providers** (on by default) skips the provider question.
- **Play local Kodi library files:** *Never* offer the local file, *Automatic* (default), or *Manual* (ask).
- **Combine all players for plugin into single entry** (on) lists each add-on's players as one entry; **Use bundled players** (on) also uses the players that ship with TMDb Helper.
- **Configure players** (Settings → Playback) opens the player configuration for each installed player.

### Choosing a player for one title

From an item's context menu you can set a **chosen player** for a single movie, show, season or episode; it overrides the default for just that item.

---

## 9. Item Context Menu

Right-click (or long-press) an item to see these TMDb Helper entries. Each can be hidden in **Settings → Context menu**. Since 7.5.160, turning any of these switches on or off takes effect without restarting Kodi.

| Entry | What it does |
|---|---|
| **Select player** | Pick the player to use for this play (switch added in 7.5.159) |
| **Choose default player** | Set the player this title always uses (switch added in 7.5.159) |
| **Browse lists** | Opens related lists for the item |
| **Trakt options** | Watched / unwatched, unwatched seasons and episodes (shows, 7.0.77), watchlist, collection, rating, lists, drop show / remove from dropped and more |
| **MDBList options** | Watched / unwatched, unwatched seasons and episodes (shows, 7.0.77), watchlist, collection, rating, add or remove from a list, drop show or remove from dropped (7.5.105), reset resume position |
| **Simkl options** | Mark watched / unwatched, unwatched seasons (shows, 7.0.77), unwatched episodes (7.6.17), plan to watch, hold, drop, set as watching, rating |
| **TMDb user options** | Your TMDb favourites, watchlist, rating and lists |
| **WeTrakr options** | Set as watched / unwatched, unwatched seasons and episodes (7.6.6), reset resume position, add or change rating (needs *Enable WeTrakr* and a sign-in) |
| **Genre** | Movies and TV shows: show one genre of the list (off until turned on, section 2) |
| **Sort by** | Reorder the list (off until turned on, section 2) |
| **Manage artwork** | Choose artwork for the item from TMDb, fanart.tv (listed only while a fanart.tv option is on, 7.0.83) and TheTVDB, sorted by source or language, with an option to show every language (7.0.81) |
| **Refresh details** | Reload the item's details |
| **Add to library** | Save the item to your Kodi library (section 13) |
| **Add/Remove as Custom Node** | Save a list as a *Nodes* entry |

State-dependent actions show only the option that applies (for example *Mark watched* or *Mark unwatched*, never both), decided from local data without a live API call.

---

## 10. Widgets & Skins

Any menu row can be used as a widget in a skin. TMDb Helper is built to work with skins such as **Titan Bingie Mod** without editing the skin.

- **Instant refresh:** after any Trakt / MDBList / Simkl change (mark watched, rate, scrobble), and after a change made from the WeTrakr menu, TMDb Helper sets the reload properties skins already read (`TMDbHelper.Widgets.Reload`, `widgetreload`, `widgetreload2`, `widgetreload-movies`, `widgetreload-tvshows`).
- **Disk widget cache:** a widget that is re-opened (for example after a trailer) is served from disk without refetching.
- **Background rebuild** (Settings → Widgets and speed → *Rebuild widgets in the background*, on by default): widgets you opened in the last 24 hours are rebuilt while idle, so opening one is a cache hit. Right after a restart a widget may briefly show its previous contents and then refresh. A widget that keeps failing is left alone for 30 minutes. The same setting also covers saved season and episode lists (7.5.184): after you watch or mark an episode, the lists this ended are built again while idle, so they open at once. From 7.5.185, lists you used in the last 7 days are also built again after a settings change, a watch service switched on or off, a sign-in or sign-out, or when they run out.
- **Skin rows and banners** (7.0.4): *Settings → Widgets and speed → Cache the rows and banners of the skin* (on) keeps the active skin's hub rows and banners on disk like widgets, and *Build every page of the skin in the background* (on) builds pages that have no cache yet once Kodi has been idle for 30 seconds. Turn either off if you prefer live lists or want less background work.
- **Next page / hide watched:** *Next page item* adds a Next Page row to long widget lists; *Hide watched items* hides watched titles. Since 7.5.59 it also hides them while you browse your own Trakt and MDBList lists, the MDBList Watchlist and Collection, and Simkl and WeTrakr Plan to Watch.
- **List sort order** (7.0.17): Settings → Context menu → List sort order sorts the Trakt, MDBList, Simkl and WeTrakr lists a widget shows. The setting is part of the widget cache key, so changing it gives a widget a freshly sorted list at once; while it stays on Service order, widgets cached earlier are used as before.
- **Hub widgets (Titan Bingie Mod):** hub widget paths that contain a `reload=` token are refreshed in place through `Skin.SetString()`, so watched badges update when you return from the context menu.
- **Anime rating properties** (6.0.211): for Japanese and Chinese titles `myanimelist_rating`, `myanimelist_votes`, `myanimelist_rank`, `myanimelist_popularity`, `anilist_rating`, `anilist_rank` and `anilist_popularity` are set next to the other rating properties (as `ListItem.Property(...)` on the item and as `TMDbHelper.ListItem.<name>` window properties). A skin has to draw them: the stock Titan Bingie Mod does not.
- **Asian drama rating properties** (7.6.8): for Korean, Chinese and Japanese live-action shows and movies `mydramalist_rating`, `mydramalist_rank`, `viki_rating`, `douban_rating` and `douban_votes` are set next to the other rating properties. MyDramaList is read through Kuryana, Viki through the search its website uses and Douban through its mobile address (the title is found by its TMDb id on Wikidata, else by search). These are unofficial routes, so any of them may stop working. Only the title, year and TMDb / IMDb id are sent. A score shows only where the site has the title, and Douban can take a second visit. Anime, and season 2 and later, get none. A skin has to draw them: the stock Titan Bingie Mod does not.
- **Studio and network icons** (7.6.10): for a skin that turns on `Skin.SetBool(TMDbHelper.EnableStudioIcons)` and uses `TMDbHelper.MonitorContainer`, the monitored item gets `studio.1.tileicon` and `studio.2.tileicon` for a movie, or `network.1.tileicon` and `network.2.tileicon` for a show. The value is the icon from `resource.images.studios.coloured`, found whatever the capitals of its file name. Where that pack has none, an icon in the same style is made once from TMDb's logo and kept in the add-on's data folder (`studios_v1`); black parts of a logo may be drawn white. Nothing is set without the pack. A skin has to draw them: the stock Titan Bingie Mod does not.
- **Average rating property** (7.6.13): `average_rating` is the plain average of the site scores the title has, out of 10 with one decimal, and needs at least two of them. MDBList's own score is left out, and a season or an episode counts only its own TMDb, Trakt and IMDb scores. Since 7.6.15 it is also set for the playing title as `TMDbHelper.Player.average_rating`. A skin has to draw it: the stock Titan Bingie Mod does not.
- **Hide watched needs `widget=true`.** *Hide watched items* only applies to a path that carries `widget=true`. Titan Bingie Mod's default widgets have it; a widget path built with the skin's own picker does not, so watched titles stay visible with a watched badge until `&widget=true` is added to the path (for example `…&tmdb_type=tv&anime_only=true&widget=true`).
- **Arctic Fuse 3** (3.4.0 or newer): works with this fork from 7.0.0, which satisfies the skin's requirement of TMDb Helper 6.17.9 or newer. The Cast and Crew rows work from 6.0.216. The watch-history stats widgets stay blank because that route is an empty placeholder. See section 2.

---

## 11. Trakt, MDBList, Simkl and WeTrakr Integration

### What each service gives you

| Feature | Trakt | MDBList | Simkl |
|---|:---:|:---:|:---:|
| Sign-in | on-screen code and QR code | on-screen code and QR code | code and QR code at simkl.com/pin |
| Watched marks on items | ✅ | ✅ | ✅ |
| Scrobbling (record what you play) | ✅ | ✅ | ✅ |
| Resume points | ✅ (experimental) | ✅ (experimental) | ✅ (experimental) |
| Watchlist / collection | ✅ | ✅ | plan to watch only |
| Ratings | ✅ | ✅ | ✅ |
| Dropped shows | ✅ | ✅ | ✅ (dropped, on hold) |
| Your lists, liked lists, user lists | ✅ | ✅ | — |
| Next Up | ✅ (Your Next Episodes) | ✅ | ✅ |
| Account Info | ✅ | ✅ (quota) | ✅ |

### Settings to switch on

In **Settings → Accounts**, per service (defaults in the Settings Reference):

- **Enable Trakt / MDBList / Simkl / WeTrakr** — master switch for the service. Off on a new install since 7.5.53; an upgrade keeps what you had.
- **Scrobble items played via TMDbHelper** — playback is recorded. For MDBList and Simkl this sends the watched mark; the position of a paused or stopped play is sent only while *Get resume points* is on too.
- **Get watched indicators and episode counts (slower)** — watched marks and counts.
- **Get resume points (experimental) (slower)** — resume bars on items.
- **Scrobble items played by other add-ons** (on by default since 7.0.57; Settings → Playback, group Playback started by other add-ons) — also records what other add-ons such as Elementum or Seren play; Include Trakt adds Trakt. See section 2.

Trakt only: **Get episode types (slower)** (premiere / finale labels), **Ignore articles when sorting alphabetically**, **Cache items in custom lists you own for 24 hours**, **Random seed pool for recommendations** (how many recently watched items feed *Because You Watched* lists).

### Service notes

- **MDBList:** watched marks are the local `MDbListSync.db` combined with Trakt. A show's whole-series or whole-season mark only fills in shows and seasons that have no individual episodes.
- **Simkl:** movies paused on another device show a resume bar (read from the Simkl server). Simkl **episode** resume is recorded by TMDb Helper's own scrobbler. Simkl status changes are exclusive: Plan to Watch, On Hold, Dropped and Watching replace one another.
- **Simkl anime:** Simkl's anime records often have no TMDb id, or a wrong one; see "Simkl Next Up and anime" in section 7 for how the id and the episode are found.
- **Dropped shows** are hidden from the Progress and Next Up lists. On Simkl the drop word differs between apps; TMDb Helper handles both names.
- **Logging out** of MDBList or Simkl clears its local sync data.
- **Resetting resume position** (MDBList, Simkl) clears the server resume point as well as the local one.
- **WeTrakr** is the fourth service and is not in the table above. It has sign-in with a QR code, watched marks, scrobbling, resume points, ratings, Next Up, Plan to Watch, On Hold and Dropped lists, context-menu actions and Account Info (section 2, *WeTrakr as a fourth service*, and the WeTrakr menu in section 4).

---

### Daily Request Limits and Saved Changes (7.5.64 to 7.5.92)

MDBList, Simkl and WeTrakr limit how many requests can be made in a day. When one of them (or Trakt) asks TMDb Helper to wait, TMDb Helper stops sending that service requests until the wait is over.

**Notices**

- One pop-up gives the time the service should work again, and a second one says when it is working again.
- MDBList and WeTrakr also warn you once, before the limit is reached, when 10% or less of the daily allowance is left.
- Account windows show "Paused until" and the time. The Trakt and Simkl windows also keep the rows they showed the last time they could be read (for the account signed in now) and say when that was.
- A list that comes up empty while a service is paused says so in its "Nothing here yet" notice, naming the service and the time it should work again, because it may only be a list that could not be read.
- These notices appear even if connection notifications are turned off. A short wait causes no pop-up.

**Save changes while a service is paused**

This setting is On by default since 7.5.157 (a setting you changed yourself stays as you set it). Find it in the add-on settings under Other, in the Notifications group. When it is On, changes for MDBList, Simkl and WeTrakr made during a pause are kept on this device and sent once the service answers again. Trakt changes are not saved.

**What is saved**

- A movie or episode you mark as watched or finish playing, and a movie or episode you mark as unwatched (MDBList and WeTrakr; on Simkl a movie, or one episode or anime episode).
- One whole show or season marked watched or unwatched.
- Up to 50 watched or unwatched marks at once from the Unwatched seasons and episodes lists. They are saved all together or not at all.
- A rating, or removing one.
- The resume point of one movie or episode (at most 50 per service).
- Adding or removing one movie or show on the MDBList watchlist or collection, on Plan to Watch (Simkl, WeTrakr), or on one of your own static MDBList lists. During a pause the list picker offers the list names it read before.
- Putting one title on Hold, Dropped or Watching (Drop show on MDBList). On Simkl you can also take one title off Hold or Dropped (a show with watch history moves to Watching, as it does from the menu).

**What is not saved**

- Changes to Trakt.
- List or rating changes to several titles at once, and more than 50 watched marks at once.
- Taking a title off Hold or Dropped on WeTrakr or MDBList, from their Restore lists, and removals not named above. Since 7.5.105, taking one title off with *Remove from dropped* (MDBList) or *Remove from hold* / *Remove from dropped* (WeTrakr) is saved and sent later.
- Creating, renaming or deleting a list.
- Anything made while TMDb Helper cannot tell which account is signed in.

A pop-up tells you when a change is saved, or when it is not. Each appears only once per pause for each service, so later changes in the same pause can be silent.

**Sending**

- TMDb Helper checks every 3 minutes. After a refusal that asks for only a few seconds, requests to that service wait just that long.
- A watched mark keeps the date you made it. A whole show or season is dated when it is sent, so a watched mark also covers episodes that aired in between.
- A pop-up sums up what was sent and what was not.
- A saved change is dropped after 7 days, if another account was signed in meanwhile, or if it keeps failing for more than a day.
- Some changes are checked first and are not sent if the service shows a newer change. These include unwatched marks, resume points, additions to Plan to Watch on Simkl and WeTrakr, removals from the MDBList watchlist, collection or your own lists, removals from Simkl Plan to Watch, Simkl list changes, and a whole show marked watched on Simkl.
- Removing a rating, WeTrakr Hold or Dropped, WeTrakr Plan to Watch removals and Drop show on MDBList are sent without that check.

**Good to know**

- A saved whole show or season does not change what your lists show until it is sent.
- If you add something to a list or rate it and undo that before it is sent, a removal is still sent.
- A rating you give after saving a Simkl unwatch can be lost. Unwatching a whole show on Simkl also removes its list status and rating there.
- A saved resume point is dropped if the service shows that anything else was paused or watched since, even another title.
- A saved removal is not copied to your other services.
- In the Unwatched seasons and episodes lists, the result box says the changes were saved.
- TMDb Helper and Seren keep separate saved changes, so each one shows its own notices.

## 12. Cross-Service Sync

Two cooperating mechanisms keep your services in step. **Both are off until you turn on** *Mirror actions across enabled services* (Settings → Sync), and the bridge needs **any two of Trakt, MDBList, Simkl and WeTrakr** (WeTrakr counts only while *Watched marks with WeTrakr* is On).

### On-action mirror

A context-menu action on one service is mirrored silently to every other enabled service. Mirror functions call the other service's API directly and never trigger that service's own sync classes, so actions cannot echo back.

### Bridge sync

A full reconciliation (Trakt, MDBList, Simkl and, since 7.5.30, WeTrakr) that catches changes made on a website or in another app. It runs about **60 seconds after Kodi starts** (10 seconds before 7.5.126) and then every **Sync Interval** minutes (default **180**), in a background thread. Since 7.5.126 a run waits while Kodi is busy starting a video (scraping, choosing a source, resolving, buffering, the moment after a stop, the last 5 minutes of a video, and Seren's background searches), for at most 15 minutes; it still runs during normal playback, and a run already going pauses briefly between its steps while a video is being started. It follows Seren's snapshot-delta design:

- shows are never pushed, season 0 is left out, Trakt is refreshed first;
- a pushed-ledger and a per-cycle cap avoid re-pushing and large bursts;
- real watch dates are used;
- a notification shows the step it is on and a short message afterwards when items were copied (not shown while a video plays).

| Action | Trakt↔MDBList | Trakt↔Simkl | MDBList↔Simkl |
|---|:---:|:---:|:---:|
| Watched / Unwatched | ✅ | ✅ | ✅ |
| Watchlist | ✅ | ✅ | ✅ |
| Rating | ✅ on-action; in the background with *Sync ratings in the background* On | ✅ on-action; into Simkl only with *Simkl ratings* On (Log only by default) | ✅ on-action; into Simkl only with *Simkl ratings* On (Log only by default) |
| Collection | ✅ | — | — |
| Progress (resume) | Trakt→MDBList | Trakt→Simkl | both ways, for points Trakt does not hold (Log only by default) |

| Action | WeTrakr |
|---|---|
| Watched / Unwatched | both ways |
| Rating | both ways (season ratings stay on WeTrakr only); off by default, each direction its own setting |
| Watchlist | both ways (removal doesn't reach Simkl) |
| Collection | into WeTrakr only |
| Progress (resume) | Trakt → WeTrakr only; off by default |

Use **Tools → Sync Tools → Force a sync** to run it now. **Clear last sync time** forgets when each service was last synced but keeps the "data is complete" markers, so the next sync only re-checks. **Rebuild Database** removes all synced data and rebuilds it from scratch. Before 7.0.19, Force a sync stopped at 60% and marked Trakt as failed, because Trakt now answers its watched-episodes list without the show each episode belongs to; that step is now skipped (episodes are stored by the show sync) and the rest of the Trakt sync runs.

### More things kept in step (7.5.155)

Six settings under Settings → Sync, each Off, Log only (the default) or On. Each first run only records what the services already hold, so differences that exist today stay as they are.

- **Sync ratings in the background.** Ratings given, changed or removed on a website or in an app are copied to the others, the newest winning. Simkl gets a rating only as the Simkl ratings setting allows.
- **Sync Dropped and On Hold.** Dropped on all services, On Hold on Simkl and WeTrakr (shows only). A title is never removed from any history.
- **Sync favorites (Trakt and WeTrakr).** MDBList and Simkl have no favorites here.
- **Sync custom lists with the same name.** For your own lists with the same name on two or more of Trakt, MDBList and WeTrakr. A list is never created, renamed or deleted, and Simkl has no custom lists.
- **Send resume points to Trakt.** Points made on MDBList, Simkl or WeTrakr, between 5 and 75 percent, for unwatched titles only. Trakt does not say that it keeps a point sent this way, so try Log only first.
- **Copy cleared resume points.** Reset resume position in Kodi removes the point from the other services too. A point cleared on a website is not copied.

### Removals and resume points (7.0.31–7.0.32)

Removals made elsewhere. With *Copy removals made elsewhere* on *Watchlist and collection* (the default until 7.5.51; since 7.5.52 the default is *Log only*, which only writes to the log what it would remove), taking an item off a watchlist or collection on a service's website or app takes it off the other enabled services at the next sync; unwatching is copied only on the highest setting. An item must be missing on two runs in a row, a large drop (more than 10 items, or 5% of the synced list) is treated as an incomplete read and nothing is removed, and every removal is first written to *bridge_removals.jsonl*. *Log only* shows what would be removed.

Resume points. Trakt's resume points are copied to MDBList and Simkl only when the other service has none for the item or Trakt's is newer, never for an item already watched there, and nothing is sent when the other service's points cannot be read.

*MDBList and Simkl resume points* (7.5.51; Off / Log only / On; Log only is the default since 7.5.52) controls only the copying of resume points between MDBList and Simkl that Trakt does not hold. Off also stops a point you deleted on one service from being copied back from the other at the next start. Log only writes what would be copied to the log and sends nothing. Seren has the same setting.

### Run when something changes (7.0.42–7.0.46)

With *Run when something changes* on (it was the default until 7.5.51; since 7.5.52 it is Off for a new install and for any option you never changed; Settings → Sync), the bridge does not wait for *Sync Interval*. It starts about 20 seconds after you mark something watched, change a list in Kodi or finish a video, and when Trakt, MDBList, Simkl or (with *Watched marks with WeTrakr* On) WeTrakr report new activity. WeTrakr is checked every 30 minutes and the others every 2 to 5 minutes, so changes made on a website or in an app are found too. Marks made close together share one run. The interval stays as a safety net. A removal made elsewhere must have been missing for 3 minutes (as well as on two runs in a row) before it is copied, and a run that leaves a removal waiting is followed by another about 3 minutes later.

### Anime episodes (7.0.48–7.0.55)

Simkl keeps every season (cour) of an anime as its own entry and counts its episodes from 1, so they do not line up with the TMDb season and episode numbers Trakt and MDBList use. Three settings, all *Off / Log only / On* and all *Log only* by default, handle anime separately from the normal watched sync. Each Simkl entry is matched to TMDb with the offline Fribb anime list; an entry that needs an episode offset, or shares its TMDb season with another entry, is only used for episodes whose air dates AniZip and TMDb agree on. An episode that cannot be matched with confidence is left out, never guessed.

- *Anime episodes from Simkl*: episodes watched on Simkl are copied to Trakt and MDBList with the date Simkl recorded.
- *Anime episodes to Simkl*: episodes watched on Trakt are sent to Simkl with Trakt's date, at most once per episode; everything sent is written to *bridge_anime_simkl.jsonl*.
- *Anime un-watches*: an un-watch on one service is carried to the others by entry and number. It needs *Copy removals made elsewhere* on *Also watched history* and follows the same guards as other removals (missing on two runs in a row and for 3 minutes, nothing removed when many items vanish at once, an episode played again is kept).

*Log only* writes what each setting would do to the Kodi log and changes nothing. Read the log for a while before switching a setting to *On*. Seren has the same three anime settings: use them in only one of the two add-ons for the same accounts.

---

### Watched marks with WeTrakr (7.5.5, two-way since 7.5.30)

*Watched marks with WeTrakr* (Settings → Sync → WeTrakr; Off, **Log only** or On; called *Watched marks to WeTrakr* before 7.5.30) makes WeTrakr a full part of the watched movie and episode sync. What Trakt, MDBList and Simkl hold is sent to your WeTrakr account with its own watch dates (up to 100 movies and 300 episodes a run), and what you watch on WeTrakr is copied to the other services; WeTrakr counts as one of the two services the sync needs. Unwatching works both ways when *Copy removals made elsewhere* includes watched history, also for marks you made on WeTrakr yourself; a title the bridge copied to WeTrakr is taken off again once you have unwatched it on the other services (two bridge runs and three minutes later). Specials (season 0) are left out. It needs WeTrakr signed in and at least one of the other services. *Log only* writes what would be copied to the Kodi log and changes nothing. If the setting is already On, read *WeTrakr in both directions, more sync settings and a Simkl numbering check (7.5.30–7.5.63)* in Section 2 before you update.

### More WeTrakr and Simkl settings (7.5.33–7.5.40)

Five more settings sit next to it in Settings → Sync, each Off / **Log only** (the default) / On: *WeTrakr watchlist and collection*, *WeTrakr resume points*, *WeTrakr ratings* and *WeTrakr menu actions* work only while *Watched marks with WeTrakr* is On; *Simkl ratings* is separate. What each one does is described in Section 2, *WeTrakr in both directions, more sync settings and a Simkl numbering check (7.5.30–7.5.63)*.

### Services that were away (7.5.14–7.5.19)

With only two services connected, or one of them switched off for a while, the bridge keeps what that service missed and carries it out when the service is back: watched titles and list additions it did not see, and removals you made elsewhere in the meantime (at most 10 titles or 40 episodes a run, and within your *Copy removals made elsewhere* setting). A list removal that has waited 90 days is dropped, a removal is vouched for by another service after 14 days away, and a watchlist title put back on the service that was away is kept. The details are in Section 2, *Cross-service catch-up, WeTrakr journal sync and calendar refresh (7.5.14–7.5.21)*.

## 13. Kodi Library Integration

Select **Add to library** in an item's context menu to save a movie or show as library files (`.strm` and `.nfo`).

Settings → Library:

- **Movies / TV folders** (default under the add-on's data folder).
- **Update library after adding items** (on): runs a Kodi library update straight away.
- **Auto-update library and add new/missing episodes** (off) with **Auto-update library at time**: a daily update that adds new or missing episodes of shows you added.
- **Auto-update library from Trakt list(s):** items from the Trakt lists you choose are added during the automatic update.
- **Update library now** runs the update immediately.
- **Ignore folder creation checks** and **Use alternative .nfo filename** are compatibility options.
- **MDBList lists are read in full** (7.0.9). Adding an MDBList list reads every page of it; if a page cannot be read, nothing is added.
- **Movies with the same title and year** (7.0.11) each get their own folder; the later one carries its TMDb ID in the folder name.
- **Trakt lists are read in full** (7.0.16). Adding a Trakt list or your watchlist reads every page of it before the size limits are checked; if a page cannot be read, nothing is added.

---

## 14. Tools & Maintenance

All under **TMDb Helper → Tools** (rows described in section 4) or in Settings → Expert.

| Task | Where |
|---|---|
| Back up settings, Trakt sync data, awards cache, widget cache and player configs to a zip | Tools → Backup and Reset → **Backup Settings**, or Settings → Expert → *Backup Settings & Data* |
| Restore from a backup (restart Kodi afterwards) | Tools → Backup and Reset → **Restore Settings**, or *Restore Settings & Data* |
| Clear cached TMDb, Trakt, fanart.tv, TheTVDB, OMDb and item data, and the saved lists (7.5.172) | Tools → Clear Cache Tool → **Clear All Cache** (all six at once, after one question), or **Clear Cache** (pick one, same picker as Settings → Expert → *Delete cache*) |
| Clear saved search history | Tools → Clear Cache Tool → **Clear Search History** |
| Clear the saved results of the Anime and Asian lists, the saved AniList to TMDb matches, the saved Simkl calendar files and the anime scores | Tools → Clear Cache Tool → **Clear Anime and Asian Lists Cache** |
| Rebuild TMDb Helper's copy of your Kodi library details | Settings → Expert → **Refresh Cached Kodi Library details** |
| Read the version history | Tools → **Changelog** |
| Debug a problem | Settings → Expert → **Debug logging**, **Log timer reports for directories**, **Log output of TMDb / Trakt request** |

---

## 15. Settings Reference (Plain Language)

Settings are visible at the **Standard** level. Defaults below are the shipped defaults. Since 7.5.225 there are nine pages.

### General

| Setting | Default | What it does |
|---|---|---|
| MPAA rating prefix | `Rated` | Text added before the rating (PG → "Rated PG"); cached items need a refresh |
| Language and country | English (US) | Language and country used for TMDb and Trakt lookups |
| English plot fallback | off | When TMDb has no plot in your language, shows the English plot instead (7.0.84; also for the seasons in a season list and for a person's biography, 7.0.86); in lists and widgets it needs *Get additional details and artwork from TMDb* on |
| Ignore region release filter | off | Lists are not limited to releases in your country |
| Get additional details from the local Kodi library database | off | Adds watched state and local files for items also in your library |
| Get additional details and artwork from TMDb | off | Extra details and artwork; off is faster but shows less |
| TMDb artwork quality | Original | Size of artwork downloaded from TMDb (Original, High, Medium, Low); changing it refreshes lists, widgets and the skin (7.0.85) |
| TMDb poster quality | Default | Size of posters and actor portraits downloaded from TMDb (Default, Original, High, Medium, Low); Default follows TMDb artwork quality; changing it refreshes lists, widgets and the skin (7.0.87) |
| TMDb fanart quality | Default | Size of fanart downloaded from TMDb (Default, Original, High, Medium, Low); Default follows TMDb artwork quality; changing it refreshes lists, widgets and the skin (7.0.87) |
| Anime episode enrichment | on | Anime-specific episode titles, plots and thumbnails from AniZip (any anime in the Fribb list) or, for other shows, from Seren's anime cache |
| Use fanart.tv for plugin / widget / service monitor artwork | off | Artwork from fanart.tv (slower); the client key is under Accounts → API Keys |
| Prefer artwork from TMDb first | off | Used only when one of the fanart.tv switches is on (7.0.80) |
| Fallback to English | on | Uses English artwork when there is none in your language |
| Fill missing clearlogos and fanart from TheTVDB | off | Only fills gaps (7.0.67) |

### Menus and lists

| Setting | Default | What it does |
|---|---|---|
| Show Movies / TV Shows / Anime / Asian Cinema & TV | on | Main menu rows |
| Follow the main-menu switches in the service menus | on | The Trakt, MDBList, Simkl and WeTrakr menus leave out what you switched off (7.5.63) |
| Hide unaired movies / episodes | off | Hide titles not yet released or aired |
| Hide items without airdates | on | Treat undated items as unaired |
| Special season folders | Show All | Show all, or hide Specials, Up Next and / or Episode Groups |
| Flatten seasons | off | List all seasons' episodes together |
| Show long seasons as separate seasons | on | A show TMDb lists as one very long season is shown as the seasons it aired in (section 2; not used with Flatten seasons) |
| Show "Restore" and "Drop" rows at the top of lists | off | Rows such as *Restore Dropped Shows* (7.5.129) |
| Hide watched items | off | Hide watched titles in widgets and in your own lists |
| Flatten tvshows with multiple episodes airing same day | on | Show them as one item |
| Next aired library calendar links to local tvshow | on | Opens the show in your library |
| Preferred artwork for thumbs | thumbs | Thumbs, fanart or landscape for calendar and Next Episodes thumbnails |
| Next episodes sort method | air date | Air date, recently watched, today's or last week's |
| Next episodes checks calendar | off | More accurate, slower |
| Calendars: Right goes to the scrollbar | off | Right moves to the scrollbar of a long calendar page (section 6) |
| TV calendars: landscape artwork and episode thumbnails | off | Show rows use landscape artwork and episode rows their own thumbnail (section 6) |
| Page multiplier: Library windows / TMDb basic / Trakt basic / Trakt sync lists | 2 / 1 / 1 / 1 | How many pages load at once (higher is slower). Trakt basic lists also sets the page size (20 times the number) of MDBList and Simkl lists, Next Up included |
| Default select action in addon | Play | Play, or Browse (open related items) |

### Context menu

| Group | Settings |
|---|---|
| **Context menu** | Show or hide each entry from section 9 (all on) |
| **Sort by and Genre** | Show Genre in the context menu (off) · Show Sort by in the context menu (off) · Remember sort and genre choice (off; when on, each list opens with what you last picked for it with Sort by or Genre, section 2) · List sort order (service order): Sorts Trakt, MDBList, Simkl and WeTrakr lists by release date, date added or title; service order leaves them as the service gives them (7.0.17) |

### Widgets and speed

| Setting | Default | What it does |
|---|---|---|
| Next page item | off | Next Page row on long widget lists |
| Rebuild widgets in the background | on | Background rebuild of widgets used in the last 24 hours |
| Cache the rows and banners of the skin | on | Hub rows and banners of the active skin are cached on disk and refreshed in the background (7.0.4) |
| Build every page of the skin in the background | on | While Kodi is idle, builds the pages of your skin that have no cache yet (7.0.4) |
| Keep recent searches ready | on | Rebuilds your last few searches (per type) in the background while Kodi is idle, so searching them again or backspacing back to one is instant; cleared by Clear Cache. Only takes effect on a skin's search that opts in to instant results (this fork's own skin does) (7.5.140–7.5.142) |
| Search ahead from recent searches | off | Builds an earlier recent search ahead of time if what you are typing now matches its start; uses extra processor time while typing, so leave it off on a slow device (7.5.142) |

### Playback

| Group | Settings |
|---|---|
| **Players** | Default player for movies / episodes (none) · Play automatically using available providers (on) · Play local Kodi library files (Automatic; options Never / Automatic / Manual) · Combine all players for plugin into single entry (on) · Use bundled players (on) · Install players · Update players from URL · Configure players. |
| **Playback started by other add-ons** | Scrobble items played by other add-ons (**on**) · Include Trakt (**off**; needs the first switch and Trakt enabled) |
| **Ask for a rating after watching** | Ask for a rating after watching (off) · Ask after watching at least (80%) · Allow re-rating of media · Hold rating questions until I stop watching (see section 2) |
| **Show a notification on scrobble** | Show a notification on scrobble (off) |
| **Kodi's own resume points** | Let the watch services decide the resume bar (**on**; clears Kodi's own resume point for items no service holds progress for, 7.0.110) |

### Accounts

| Group | Settings |
|---|---|
| **Trakt API** | Enable Trakt (off on a new install since 7.5.53) · Authenticate · Account Info · Logout · Scrobble (**on**) · Get episode types (on) · Get watched indicators (**off**) · Get resume points (**off**) · Random seed pool (5) · Ignore articles (off) · Cache own lists 24 h (on) |
| **MDbList API** | Enable MDBList (off on a new install since 7.5.53) · Authorize · Account Info · Logout · Scrobble (**off**) · Get watched indicators (**off**) · Get resume points (**off**) |
| **Simkl API** | Enable Simkl (off on a new install since 7.5.53) · Authorize · Account Info · Logout · Scrobble (**off**) · Get watched indicators (**off**) · Get resume points (**off**) |
| **WeTrakr API** | Enable WeTrakr (off on a new install since 7.5.53) · Authorize (QR code) · Account Info · Logout · Scrobble (**off**) · Get watched indicators (**off**) · Get resume points (**off**) |
| **API Keys** | OMDb API key · MDbList API key · Fanart.tv client key (at the bottom of the page) |

### Sync

| Group | Settings |
|---|---|
| **Basics** | Mirror actions across enabled services (**off**) · Run when something changes (**off**) · Sync Interval (Minutes) (**180**) · Copy removals made elsewhere (Log only) |
| **Watched marks** | Anime episodes to Simkl · Anime un-watches · Anime episodes from Simkl (each Log only) |
| **Ratings** | Simkl ratings · Sync ratings in the background (each Log only) |
| **Lists and status** | Sync Dropped and On Hold · Sync favorites (Trakt and WeTrakr) · Sync custom lists with the same name (each Log only) |
| **Resume points** | MDBList and Simkl resume points · Send resume points to Trakt · Copy cleared resume points (each Log only) |
| **WeTrakr** | Watched marks with WeTrakr · WeTrakr menu actions · WeTrakr ratings · WeTrakr watchlist and collection · WeTrakr resume points (each Log only) |
| **Notifications** | Authorisation and sync notifications on startup (on; the sign-in notice at Kodi start) · Trakt / MDBList / Simkl / WeTrakr sync progress notifications (on) · Connection error notifications (on) · Save changes while a service is paused (on; see Daily Request Limits and Saved Changes) |

While *Mirror actions across enabled services* is off, the page shows only that row and the Notifications group.

### Library

See section 13. Defaults: update after adding **on**, daily auto-update **off**.

### Expert

| Group | Settings |
|---|---|
| **Dummy ResolvedURL** | Dummy video duration (1.0 s) · Delay after resolving (1.0 s) · Stop before attempting playback (on) · Restrict to library strm (off) |
| **Player** | Reroute PlayMedia to xbmc.Player() (on) · Recache Kodi Library details when building players (off) |
| **Other** | Re-Use Language Invoker status and toggle button (off; the button asks OK or Cancel first; restart Kodi to apply) · Use alternative TMDb API url (off; uses api.tmdb.org) · Max concurrent threads (0 = unlimited) · Cache database location · Cache image location · Delete cache · Backup Settings & Data · Restore Settings & Data |
| **Debug** | Log timer reports for directories (off) · Debug logging (off) · Log output of TMDb / Trakt request |
| **Details** | Configure provider data allowlist · Container content fallback for service listitems without mediatypes (off) · Readahead caching of service listitems (off) · Refresh cached Kodi Library details |
| **Artwork** | Genre icons folder (TMDb) · Genre icon folder (Trakt) · Provider icons folder (TMDb) |

---

## 16. Known Limitations

| Limitation | Detail |
|---|---|
| **Bridge removes** | Removals made directly on trakt.tv, mdblist.com or simkl.com are copied only while *Copy removals made elsewhere* is on (7.0.32; the default since 7.5.52 is *Log only*, which removes nothing; *Watchlist and collection* copies those removals, and unwatching needs *Also watched history*) and only after an item is missing on two runs in a row (and for 3 minutes). Unwatching on wetrakr.com is copied the same way, with *Watched marks with WeTrakr* On and *Also watched history*. Context-menu unwatches are mirrored at once; anime un-watches have their own setting (section 12). |
| **Anime in Bridge Sync** | Anime episodes are matched with the offline Fribb list and the AniZip air date, so a series the list files without a TMDb season, or one whose episodes TMDb numbers differently, can stay unsynced until the list or TMDb is corrected. An entry that loses every episode at once on Simkl looks like a status change and nothing is removed. All three anime settings default to *Log only*, and they have been tested on one set of accounts only. |
| **Season layout** | Applies only to a show whose single long TMDb season is split exactly by a season-style episode group. Other add-ons keep TMDb's numbers, and a fully watched laid-out season is hidden from Kodi's season list like a fully watched real season. Select artwork on a laid-out season changes that season only; its episodes and *Refresh all artwork* still use real season 1's artwork. |
| **Progress sync direction** | Trakt → MDBList / Simkl, and between MDBList and Simkl for the resume points only those two hold (7.0.98); Trakt → WeTrakr too with *Watched marks with WeTrakr* and *WeTrakr resume points* both On; Trakt's `/sync/playback` is read-only. MDBList and Simkl **movie** progress is read from the server; Simkl **episode** progress is read from the server for regular shows whose season numbering matches TMDb's (7.0.109), never for anime. |
| **Kodi's own resume bars** | With a service's playback progress indicator on, Kodi's own resume point is cleared for a movie or episode no service holds progress for (7.0.110). It does not run for lists shown from a saved widget or row copy until they are rebuilt, nor in the calendar and recommendation windows, and only covers items Kodi stored under TMDb Helper's own play address. An item no service shows as watched keeps Kodi's bar for 24 hours after Kodi last played it. Without a service nothing is cleared. The switch is in Settings → Accounts → Kodi's own resume points. |
| **Ratings** | No MDBList endpoint to read ratings back; they sync only through the on-action mirror. |
| **Simkl episode numbering** | TMDb episode numbers are used. Other shows whose TVDB and TMDb numbering differ can land on the wrong episode. Anime cours are placed by season length or by start date (section 7); batch releases and irregular anime stay out of Next Up. |
| **Anime matching** | Titles TMDb does not list (mostly shorts and ONAs) do not appear in the Anime lists, and a rare entry can still be matched to the wrong show. Clear Anime and Asian Lists Cache resets the saved matches. |
| **Static hub widget paths** | Hub slot refresh needs a `reload=` token in the path; fully static paths update on the next navigation. |
| **Anime / Asian scoping** | Decided client-side from TMDb language and genres; an unusually tagged title can land in the wrong menu. |
| **Anime calendars** | The TV calendar reads Simkl's anime file, so it lists only anime Simkl has a TMDb id for and TMDb files as Japanese or Chinese animation; about a third of the future episodes show as E3 because TMDb has not listed them yet; days outside the file use Trakt's anime tag. The movie calendar is Japan only and ignores the region setting. |
| **Anime Recommendations** | Offered only for Japanese-language animation; a title that neither the offline Fribb copy nor the ARM id service knows gives an empty list. AniList allows about 30 requests a minute, shared with the Anime lists. |
| **Players need their add-ons** | A listed player does nothing if its add-on is not installed. |
| **Arctic Fuse 3** | The watch-history stats route (`trakt_history_stats`) is an empty placeholder, so skin widgets that read it stay blank. The Cast row fix was tested on the 6.0.216 build and the stats route on 7.0.0; 7.0.2 itself was not run under the skin, and the TV-episode Cast case is untested. |
| **MDBList Next Up and marks** | A show whose watched episodes MDBList lists one by one, with none left, reads as finished and is not in Next Up. Whole-show marks are ignored and whole-season marks count only for seasons with no individually watched episode (section 7). |
| **Simkl anime In-Progress** | The Simkl anime In-Progress list was empty in a 2026-10-19 check of the author's account and has not been investigated. |
| **Playback from other add-ons** | On by default since 7.0.57; a Kodi library item that no add-on plays is not reported. Only an item whose TMDb ID is in Kodi's info for the playing video is reported, and an add-on that plays a bare stream URL is recognised only if it says so: Seren 3.9.58 or later does. Trakt is sent only with Include Trakt. Tested with Seren, a stand-in player and a real Elementum episode (7.0.18). |
| **Trakt playing time after a skip** | A skip updates Trakt a few seconds after the last skip (7.0.56). Fast-forward and rewind (the speed buttons) do not. |
| **Artwork of items already built** | An item keeps its logo until it expires (14 days) or is refreshed (7.0.59). Whether a fanart.tv logo replaces a TMDb one depends on *Prefer artwork from TMDb first* (off by default). The same holds for artwork from TheTVDB (7.0.67–7.0.70): items already built keep what they have until rebuilt, refreshed or cleared with Clear All Cache. |
| **TheTVDB artwork** | Optional and off by default; it only fills a missing clearlogo or fanart, using the add-on's own TheTVDB login. At fanart quality High or Medium, and at Original, the full 1920 px TheTVDB image is used, so on a slow device keep the setting off or choose Low quality. Where the fanart.tv lookups are off it reads only answers already stored. The widget, row and item caches were tested live on a PC Kodi 22 only; the Shield/Android was not tested with it. |
| **Artwork Manager** | Lists TMDb, fanart.tv and TheTVDB artwork (7.0.81); TheTVDB rows need the TheTVDB setting on and exist for movies and shows only, not seasons or landscape, and a movie needs an IMDb id. Tested live on a PC Kodi 22 for opening the list, both sort orders, every language and the remembered choice; saving a picked image reuses the older, unchanged code, season pages were not opened, and Android was not tested. In Titan Bingie Mod the long *Sort by* row scrolls instead of fitting. |
| **Unwatched seasons / episodes** | The lists come from each service's locally stored sync data refreshed when you pick the entry, so a season marked a moment ago can be missing once. An episodes-only removal picked in the Trakt or MDBList list is not copied to Simkl (Simkl options has its own list, 7.6.17); MDBList episodes have no titles; the entries show even when nothing is watched. Kodi's own *Show: Unwatched* filter hides watched seasons and episodes of any add-on list. Tested live on a PC Kodi 22 with one show (the WeTrakr lists and the Simkl episodes list were only opened, with nothing removed); not tested on Android. |
| **Re-Use Language Invoker** | Off by default. With it on, Kodi 22 RC1 crashed in some of the author's test runs on a PC and in none with it off; the numbers are small and the cause is not known (it may be Kodi's own). In October 2026 tests on Kodi 22, playback that stopped crashed Kodi in 2 of 2 runs with TMDb Helper's switch on and in 0 of 2 with it off; the log pattern looks like Kodi's open reusable-invoker race (xbmc/xbmc#30038), but that is not proven. Switch it off again if Kodi starts crashing. |

---

## 17. Power User Appendix

### Where things live

| Item | Location |
|---|---|
| Add-on data | `special://profile/addon_data/plugin.video.themoviedb.helper/` |
| Players | `…/addon_data/plugin.video.themoviedb.helper/players/` (install extracts the pack's `.json` files here) |
| Default library folders | `…/addon_data/plugin.video.themoviedb.helper/movies/` and `…/tvshows/` |
| Sync databases | `MDbListSync.db`, `SimklSync.db`, `WeTrakrSync.db` (local sync data), plus the Trakt sync data |
| Repository source | `https://github.com/minhgi/tmdbhelper-multiservice` (add-on source in `repo/plugin.video.themoviedb.helper/`, generated zips in `repo/zips/`) |

### Plugin routes (for widgets and skin shortcuts)

Menu rows are plugin paths of the form `plugin://plugin.video.themoviedb.helper/?info=<route>&…`. Useful routes: `dir_movie`, `dir_tv`, `dir_anime_hub`, `dir_asian_hub`, `dir_trakt`, `dir_mdblist`, `dir_simkl`, `dir_mdblist_progress` / `dir_simkl_progress` / `dir_trakt_progress` (with `progress_filter=anime|asian|other`), `dir_calendar_window` (movie month grid), `dir_calendar_shows_window` (TV show page), `scoped_search` (with `search_scope=anime|asian`), `trakt_history_stats` (an empty placeholder that newer skins request; it returns no items and raises no error).

Calendar windows are opened with `RunPlugin(...)`, not as a folder, because the plugin opens its own window. Parameters such as `countries=cn,kr,jp,th,tw` must be written with the commas encoded as `%2C` in a plugin URL, because Kodi splits the URL parameter string on literal commas:

`RunPlugin("plugin://plugin.video.themoviedb.helper/?info=dir_calendar_window&user=false&genres=anime&countries=jp&window_title=Anime%20Movies%20Calendar")`

### Dependency note

If a Kodi build resolves TMDb Helper's modules from another repository, the newest version found wins. `script.module.jurialmunkey` 1.0.4 (a fork) and `script.module.infotagger` 0.0.8 are the versions this repository carries; the add-on asks for 1.0.4 and 0.0.5 or newer.

### Reporting a problem

Turn on **Debug logging** (Settings → Expert), repeat the problem, then attach `kodi.log`. **Log output of TMDb request** and **Log output of Trakt request** write the raw response to the log for a chosen item.

---

*2026-12-29: brought up to 7.6.0 from the changelog (not re-tested in Kodi for this update). On 2026-11-28 the statements corrected that day were checked against the 7.5.52 source and `settings.xml` (not re-tested in Kodi). Earlier checks: source-verified against the 6.0.215 add-on source (`basedir.py`, `settings.xml`, `strings.po`, `router.py`, `players.py`, `downloader.py`, `bridge_sync.py`, `cronjob.py`, `context.py`, `changelog.txt`). Live-confirmed: the players install through Install players → Install from URL; the Left / Right keys page empty days and months in the calendar windows; the Anime and Asian calendar windows open from the shortcut links above; the calendar air time, Today button, badges and watched tick; the anime list matching (first build and saved-table build) and Simkl Next Up for anime (All Next Up, Anime Progress and Movies and TV Shows Progress) on one account. The Simkl-based Asian Drama and Anime TV calendars, the anime score properties (with the Titan Bingie Mod footer labels) and the Anime Recommendations list were live-checked on that account too. The 6.0.216–7.0.2 changes (the monitor properties, the placeholder route and the MDBList Next Up rules) were checked against the add-on source (`listitemtools.py`, `consts.py`, `container.py`, `mdblist/lists.py`); the Cast row in Arctic Fuse 3 was live-tested on 6.0.216, the stats route on 7.0.0, a 229-list sweep of the MDBList, Simkl, Anime and Asian lists on 7.0.0, and MDBList Next Up on the author's account with 7.0.1 and 7.0.2. The 7.0.3–7.0.6 changes (the Re-Use Language Invoker switch, the row cache and the background page build) were live-tested on the author's PC Kodi 22 test install, and the speed figures were read from the kodi.log of an Nvidia Shield running 7.0.4 and timing builds of 7.0.5 and 7.0.6; the new switches were not exercised on the Shield's screen. The 7.0.7 thread-leak fix was measured on the author's Windows PC (Kodi 21.3) by counting the kodi.exe handles over repeated idle and browsing runs; it was copied to the Shield but not tested there. The rest is source-verified only and was not each exercised on a live account.*
