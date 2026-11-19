# Windstock knowledge for WindBot
(Built by build_knowledge.py from the repo's docs. Don't edit by hand.)

## 1. What the project is (AI-GUIDE.md)
A private (not Niantic's) server for Pokémon GO clients, plus the apps that run it for players.
It has four parts:

1. **The server** (Python). It answers every request the game client makes: login, map, catching,
   PokéStops, Gyms, items, shop, and so on. It keeps each trainer's save on disk.
2. **Launchers** (apps that run the server on the phone):
   - **iPhone launcher**: a SwiftUI app with CPython 3.13 built in. It runs the server in-process and
     starts the game from the same process.
   - **Android launcher**: a Kotlin/Compose app with CPython 3.11 (Chaquopy). It runs the server and
     installs the game as a separate app, "Windstock GO" (`com.windstock.pokemongo`).
3. **Mods**: a tweak (iOS) or an agent (Android) that changes the game at runtime. Features include
   Settings rows, night music, sound packs, mass transfer, IVs in Appraise, Keep Ball, a GPS panel,
   a Gym screen, and 60 fps.
   Players connect to it through their launcher, which shows the site **windstock.org**. Players
   never type an IP or port. Do not tell them to.

There are also a public website (windstock.org: profiles, leaderboard, admin page, news, reports,
and gyms, running events, and checking the server).

---

## 2. Versions and what is live (AI-GUIDE.md)
| Item | Status |
|---|---|
| Game 0.35 + Windstock launchers (iPhone, Android) + Windstock Online | **Current, live** |
| Launcher version 1.5, `LAUNCHER_BUILD = 4` (the tunnel's build number; the server can require a newer one) | Current |
| Game 0.29 (July 2016) PC server, DNS-redirect setup | Original project, kept as history |
| Game 0.71 (2017) | Login bring-up only. Not playable. |
| Game 0.63 | Experimental |
| Virtual Pokémon GO Plus | **Shelved** (2026-10-04). Not in any build. |
| Quick Catch overlay | **Shelved** (2026-10-09). Not in any build. |
| 8-bit sprites | Held out of builds |
| Raids for 0.71 | **Scrapped** (2026-10-18). Code is history only. |
| Trading (Discord `/trade`) | **Paused** (2026-10-13) for a rework |

If a user asks about a shelved or paused feature, say it is not in the current build and do not
describe it as working.

---

## 4.1 Windstock Online (the normal way for players) (AI-GUIDE.md)
Install the launcher. Its default mode is **Windstock Online**. The launcher starts the local server
for the game, but the connection goes to the public server through an encrypted tunnel:

- The public server's certificate is pinned in `online_pins.py` (shipped with the launcher). Any other
  server: the first certificate seen is saved, and a different one later is refused until the player
  chooses "Forget saved certificate".
- Each phone sends a random `X-WS-Device` header and the launcher's build number as `X-WS-Launcher`.
  A server can refuse old launchers (`launcher.min_build`); the game then says "This Windstock is out
  of date", and Play becomes "Update Windstock" (opens windstock.org/downloads).
- There is no certificate to install for Online.

## 5.1 iPhone launcher (`ios-launcher/`) (AI-GUIDE.md)
- Requires iOS 16 or later. Sideloaded with a free Apple ID (Sideloadly or AltStore). No jailbreak.
  then the game opens.
- **Game inside the launcher**: the game's binary is converted to a dylib at runtime and re-signed on
  certificate (exported from AltStore or SideStore) in Settings.
- **Free certificates expire after 7 days.** Re-sideload keeps `Documents/` (saves, settings,
- Networking: `WSNetRedirect` rewrites hostnames and ports for the game process. Choosing "On my Mac"
  in the simulator disables it.
- Notifications are local (lure about to expire, egg hatched, server start/stop/failure).
- Profiles switch on the next cold start. Safe mode: create `Documents/Windstock/safe-mode` if a
  container redirect ever wedges the launcher.
  `WSLink.dylib` to connect to Windstock Online. The launcher itself still needs iOS 16.
- The simulator runs the launcher UI and server but not the game (the game is arm64 iOS).

## 5.2 Android launcher (`android-launcher/`) (AI-GUIDE.md)
- Requires Android 7.0 or later and 32-bit ARM support for the game. Pokémon GO 0.35 is armeabi-v7a
  only, so phones and emulators without 32-bit support cannot run the game. The launcher says so.
- The game is a separate patched APK installed through `PackageInstaller` (Play tab > Game). It is
  signed with the key the released Windstock APKs use, so it updates an existing install.
  Galaxy S9 at startup).
- The launcher hands its certificate to the agent; no separate install is needed when the server is
  on the phone.
- Verified: the launcher UI, server start, the TLS and HTTP ports, and the login test on an Android 11
  arm64 emulator. **Not verified:** the game with the agent on a real 32-bit phone.

## 5.3 Shared behavior (AI-GUIDE.md)
- Both launchers have the same tabs: Play, Mods, Server, Tutorial, Settings.
- The Play screen shows the news card, the "Invite friends" card (Windstock Online, once the account has
  a website profile), and "Report a problem".
- "Send the log" and "Report a problem" redact locations (rounded to about 10 km) and passwords.

---

## 7. Events, referrals and the weekly calendar (AI-GUIDE.md)
- **Weekly calendar** (public server only; each player's own clock):
  - Tuesday 18:00–19:00: Spotlight Hour (rotating species, 2x candy).
  - Wednesday 18:00–19:00: Swarm Hour.
  - Thursday 18:00–19:00: Shiny Hour (3x).
  - Saturday and Sunday: Weekend Bonus (1.5x XP).
  - Third Sunday 14:00–17:00: Community Day (rotating, 3x candy, 4x shiny, 2x XP).
  - Halloween events take priority. `events.json` `"weekly": false` turns the calendar off.
- **Halloween**: a two-part online-only event: 1.5x at the start and 2x for the finale (30 Oct–1 Nov),
  with the night look.
- **Referrals**: each profile has an invite link (`register?ref=CODE`). A friend who registers and
  reaches level 5 gives the inviter **500 PokéCoins**; the friend's 5th level also gives a Master Ball.
  The reward is never granted for a sign-up from the inviter's own address.
- **Coins**: earned from gym wins, daily rewards, and community goals.
- The **Shiny Charm** was removed. Saves that had one were refunded 1000 coins once.

---

## 8. Website and accounts (windstock.org) (AI-GUIDE.md)
- Registering on the website creates the **same login** the game uses on Windstock Online. Email logins
  are on.
- Leaderboard: built only from stats the game server reports.
- Account page: profile, invite link, radar card, reset and delete.
  marks, and bag and Pokémon edits (give and take items).
- Launcher news and problem reports go through `/api/news` and `/api/report` on the site.
- PokéStop nominations: a player nominates a stop on the website, an admin approves it, and it appears
  in the game with a default picture.
  `/link`, and `/trade` (paused). Self-updating cards.

---

## 9. Mods (client-side features) (AI-GUIDE.md)
- **iOS tweak**: `work/mods/ios-tweak-035/` (Theos). Version numbers appear in the names of builds
  (for example v199). Settings toggles in the game include Keep Ball and Back to Launcher. The mods menu
  is written by the launcher to `windstock-mods.json` in the game's container. The tweak reads it once
  at startup. A feature `#define`d to 0 is shown as compiled out.
  by the agent project `work/mods/agent/` (`npm run build`). It reads its config from the launcher's
  `ConfigProvider`.
- Feature list (both platforms unless noted): night music (launcher hours), sound packs (downloaded
  from the server), mass transfer (long-press in storage), IVs in Appraise, colored names, Keep Ball,
  Back to Launcher, map heartbeat (Incense and Lures reach a trainer standing still), "Catch it!" for
  research rewards, GPS joystick, GPS panel, 60 fps, always-on Run.
- Still iOS-only: water and park colours on the map.
- Mods not implemented on Android are left out of its Mods tab rather than shown as dead switches.
- The **GPS panel** (iOS `windstockgps.dylib`, Android `gps.js`) reports spoofing to the server.

---

## 10. Debugging: what to check first (AI-GUIDE.md)
| Symptom | Likely cause | What to do |
|---|---|---|
| Phone cannot reach server (PC setup) | Wrong IP (Tailscale CGNAT address picked) | Pass the right IP to `run.py`; check the DNS 1 setting |
| Login fails right after DNS is set | DNS 2 is filled in | Clear DNS 2 |
| "Update Windstock" appears | The launcher is older than `launcher.min_build` | Update the launcher |
| Server silently stops | Check `[exit]` and `[life]` lines in logs | Look at the latest log entries first |
| Game will not start on the phone (Android) | No 32-bit ARM support | Use a 32-bit-capable device |

When a user reports a problem, ask for: the version and platform, the launcher version, the exact
error text, and the matching section of the log (use the Report a problem feature to send it).

---

## 14. Glossary (AI-GUIDE.md)
- **Windstock**: the project and its public server, website, and launchers.
  through a pinned tunnel. Default for new installs.
- **Launcher**: the iPhone or Android app that runs the server and the game.
- **Trainer**: a player account. Saves are per trainer.
- **Spoofer**: a player whose GPS panel reports spoofing. Marked, not locked.
- **Gym v2 (`gyms.v2`)**: the 0.71-style gym system, off by default.
- **PTC**: Pokémon Trainer Club, the login the game expects. The server fakes it.
- **Online pins**: certificates shipped with the launcher, so the first connection is trusted.

## Windstock 1.5 (2026-10-15, iPhone + Android) (CHANGELOG-1.5.md)
Launcher 1.5 (build 4), game tweak v199. This release adds Friends, a new loading screen, a
cleaner map and a round of fixes, and brings Android up to feature parity with iPhone.

## New (CHANGELOG-1.5.md)
- **Friends.** Open your profile, tap the menu (☰), then **Friends**. Add trainers by their
  12-digit Trainer Code, accept or decline requests, and see how long you've been friends.
  - **Gifts:** send one gift per friend per day. Opening a gift gives you items and raises
    your friendship level.
  - **Trade rooms:** start a trade with a friend, each of you picks one of your own Pokémon, and
    the swap happens once both of you confirm. Each room has a chat, and normal trading rules apply.
  - **Report:** a REPORT button next to CANCEL TRADE sends the chat to the Windstock team. Chat
    is filtered for offensive language.
  - Friends show each trainer's real avatar, with the sounds and trade music from the newer game.
- **New loading screen** with Gengar artwork and an orange progress bar.
- **Custom dylibs (iPhone):** Mods > Custom dylibs lets you import your own `.dylib` tweaks.
  They're re-signed on the phone and loaded with the game.

## Improved (CHANGELOG-1.5.md)
- **The map no longer shows cities as parks.** Built-up areas that the map used to paint solid
  green now look normal. Real parks are still green.
- **Android has caught up with iPhone:** night music, sound packs, mass transfer
  (long-press in storage), IVs in Appraise, colored names, Keep Ball, Back to Launcher, Incense
  and Lures while standing still, "Catch it!" for research rewards, and a GPS joystick that
  turns with the camera. All of them can be switched on or off in the Mods tab.
- **Android runs at 60 FPS.** It used to be held at 30.
- **Better crash reports on Android 11 and up.** If the game closes on launch, the launcher log
  now records the reason.

## Fixed (CHANGELOG-1.5.md)
- **Tutorial:** Quick Catch could make you catch your starter several times. The Run button is
  now locked until trainer level 2.
- **Tutorial:** catching your starter showed +1200 Stardust and +200 Candy you never received.
  It now shows and gives the actual reward (100 Stardust, 3 Candy).
- **iPhone:** tapping a shiny Pokémon sometimes left its details screen white.
- **Game-only IPA (iOS 9+):** now marked as 1.5 and can log in to the public server again.

## Notes (CHANGELOG-1.5.md)
- 1.4 keeps working for now. We'll ask everyone to update once 1.5 has been on the downloads page
  for a while.
- Discord trading (`/trade`) is paused while it's reworked. Trading with friends in the game
  works as usual.

Download: https://windstock.org/downloads

## Launcher 1.4 announcements (drafts, 2026-10-10) (ANNOUNCEMENTS-1.4.md)
Not posted anywhere yet. Post once the 1.4 IPA / APK are on windstock.org/downloads.

## Launcher news (admin.html > News; title max 80, body max 1000) (ANNOUNCEMENTS-1.4.md)
**Title:** Launcher 1.4 is out

**Body:**
Launcher 1.4 starts on Windstock Online, so you're on the public server right away with nothing to set up. The game also starts faster: the auto-start wait can go as low as half a second (Settings > Launching). Location spoofing has moved to the Mods tab, next to the other game mods. Invite links and the leaderboard now always use windstock.org. Get it from windstock.org/downloads.

## Discord (#announcements) (ANNOUNCEMENTS-1.4.md)
**Windstock Launcher 1.4 is out (iPhone + Android)** 🎉

What's new:
• **Windstock Online by default.** New installs connect to the public server straight away. Already set up? Nothing changes for you.
• **Faster auto-start.** The wait before the game starts can now go down to 0.5 seconds (Settings › Launching). It still defaults to 2.
• **Location spoofing moved to Mods.** Same switch, now on the Mods tab next to the other mods.
• **windstock.org everywhere.** Invite links, the leaderboard and the "Test connection" check say windstock.org instead of the server's IP. Opening the old IP address in a browser now sends you to windstock.org.
• **Tidier screens.** Removed the old "Get the app" card from How to use it, and the global position line from Settings › Leaderboard (the full board is still one tap away).

Download: https://windstock.org/downloads

## Weather colours the ground, sky and catch screen (2026-10-25, iOS tweak v200 + server) (WHATS-NEW.md)
- **v207**: weather particles pause only when the app is in the background (WX_HOLD =
  g_inactive || g_in_launcher), not on MusicService.Pause -- the game pauses its music for the
  ball shakes, which hid the particles for the ball animation (v206 alone didn't fix it). IPA 20261026.0638.

- **v206**: particles keep going through the ball animation -- with the Pokemon in the ball
  (EncounterPokemon switched off, FindObjectOfType misses it) the rain stays on its last Transform
  while the catch camera is within 15 units of it. IPA 20261026.0633.

- **v205** (user, 2026-10-26): on the MAP snow gets rain's old pale ground and rain a darker
  one (#4D666B x0.85, light 0.5); the catch screen keeps the v200 colours via its own "catch"
  tint. settings weather.tint has "version": 2 -- older saved copies are replaced by the defaults.
  IPA 20261026.0616.

- **v204**: leaving a catch no longer leaves a clump of slow catch-sized flakes/drops falling on
  the map -- a new rain anchor or a 2x jump in camera distance respawns every particle. IPA 20261025.2046.

- **v203**: weather ready before the map shows -- the last known /weather reply is kept
  (NSUserDefaults windstock.weather.last, used if < 6 h old), the server is asked at load and
  every 5 s until it knows the trainer's location; early "unknown" replies don't drop the kept
  weather. Day/night is read before the first paint; the ground material is searched for every
  0.2 s until found. IPA 20261025.2041.

- **v202**: rain / snow / wind PARTICLES back on (WEATHER_PARTICLES 1, from the tint's /weather
  copy); weather fog, shade, icon and catch mist stay shelved. Catch backdrop streaks fixed: our
  copies now use the game textures' own wrap modes (catch atlas repeats, day sky clamps).
  IPA 20261025.2029.

- **v201 darker nights**: after dark every tint is stronger (x night_amount 1.3) and darker
  (light x night_light 0.72), and the game's night light dims per weather (weather.tint.night_dark,
  rain 0.68). The ground is repainted when the map switches day/night. IPA 20261025.2018.
- The first phone test ran the OLD app (1.5 build 20261015.1755, tweak v199): the sideload didn't
  replace it. Check the build in the launcher log before reading the tint lines.

- **Tweak v200**: the map ground (materials Ground + Park: grass texture x near-to-far colour
  ramp), the sky dome (day and night, via TimeOfDay's sky fields) and the catch backdrop
  (M_ParkScene atlas -- sky band gets the sky tint, trees/grass the ground's) are repainted per
  weather from the game's own pictures (`windstock_tint_*.png`, made by
  Snow = white ground, rain = dark blue-grey, cloudy/fog = muted, sunny = a little warmer.
- Weather rain/fog/shade/icon stay shelved (WEATHER_FX 0): the tint reads its own copy of /weather.
  Mod key `weather_tint` (default on, no launcher switch). The Halloween sky fog is painted over
  the tinted night sky. X-WS-Tweak now ends `tint=<condition>`.
  light]), sent as "tint" with /weather. Needs `weather.enabled` true; test with `weather.force`.
- Launcher IPA 2026-10-25 14:21 (server restaged from work/server). Not run on a phone yet;
  first check = log lines "tint: materials ...", "tint: painted ...", "tint: map ground on".

## Android catches up with iOS (2026-10-11, Android agent + launcher) (WHATS-NEW.md)
- **Android agent** (`work/mods/android-035`) now has the iOS game mods it was missing:
  night music (night map + night catch themes, launcher hours), **sound packs** (effects and
  music; Settings > About picks a pack or downloads them from the server), **mass transfer**
  (long-press in storage), **IVs in Appraise**, **colored names**, **Keep Ball** and
  **Back to Launcher** rows in the game's Settings, the **map heartbeat** (Incense/Lures reach a
  trainer standing still) and **"Catch it!"** for research reward Pokemon, and a GPS joystick that
  turns with the map camera.
- **Android launcher** Mods: Mass Transfer, IVs in Appraise, Back to Launcher, Night Music,
  Sound Packs switches + night music hours, like iOS. The game APK now carries the night tracks.
- Still iOS-only: water and park colours on the map.
- Not yet run on a phone; agent bundle rebuilt, game/launcher APKs not rebuilt.

## Launcher 1.4 (2026-10-10, iPhone + Android + website) (WHATS-NEW.md)
Android versionName); `tunnel.py` LAUNCHER_BUILD 2 -> 3 (launcher.min_build still 0).
- **Windstock Online is the default server mode** for fresh installs; saved prefs keep theirs.
- **Auto-start wait**: default 2 s, minimum 0.5 s (slider 0.5-10; saved values below are raised).
- **Location spoofing** toggle moved from Settings > Launching to Mods > Location (iOS; Android
  already had it in Mods).
- Removed: "Get the app" card (How to use it) with Distribution.ipaURL / siteURL, Android's
  unused apkURL / siteURL, and the Global position row in Settings > Leaderboard.
- **windstock.org instead of the IP**: Test connection says "Connected to windstock.org"; a saved
  the site's account page invite link is always https://windstock.org/register?ref=...
  windstock.org while /api/* is still proxied for old launchers.
- Player-facing announcement drafts: `ANNOUNCEMENTS-1.4.md`.

## Game-only iPhone IPA for iOS 9+ (2026-10-09) (WHATS-NEW.md)
Pokemon GO 0.35 + the windstock tweak + a link to the public server, and nothing else
  (no launcher, no embedded Python). Runs on **iOS 9 and up**, 64-bit iPhones (5s and newer).
  The launcher itself still needs iOS 16.
- **`work/mods/ios-link/WSLink.dylib`** replaces what the launcher does for the connection:
  `online_pins.py`), with `X-WS-Device` / `X-WS-Launcher: 2` like `tunnel.py`. A loopback relay on
  `Documents/Windstock/link.log` (Files app).
- **Tweak**: new `Compat.inc.h` wraps the 60-odd calls newer than iOS 9 (block timers, UIAction,
  image renderer, safe area, haptics, rounded fonts...). On iOS 10+ they call the real API, so the
  launcher build behaves exactly as before. The game-only build compiles the tweak for iOS 9 with
  `-Wunguarded-availability`, so a new unwrapped call fails the build.
  both answered, and a wrong certificate is refused).

## Invite friends in the launchers (2026-10-07, both launchers + website) (WHATS-NEW.md)
- **Play screen > Invite friends** (iPhone and Android): the trainer's own invite link
  (`windstock.org/register.html?ref=CODE`) with a **Share my invite** button (share sheet),
  the reward (500 PokeCoins per friend at level 5, Master Ball with the 5th) and how many
  joined / reached level 5.
- Shown only on Windstock Online, once the server knows who plays on the phone and that
  trainer has a website (email) profile. Name logins have no invite, so no card.
- How: the website's standing (`standingOf`) now carries `referral` -- only the trainer's own,
  never for a trainer a phone is merely shown. It reaches the launcher through the existing
  `/windstock/standing`; iOS keeps it out of the game's leaderboard file.

## Keep Ball setting (2026-10-06, tweak v166) (WHATS-NEW.md)
- **Settings > Keep Ball: ON/OFF** (new row above Back to Launcher; tap to switch, saved on the
  phone, off by default). When ON, the ball you were throwing -- e.g. an Ultra Ball -- is still
  selected when the next encounter starts, instead of the game going back to a Poke Ball. Run
  out of it and the game falls back to the lowest ball you have, as usual.
- How: the game keeps the chosen ball in `PlayerService.currentPokeball` (0.35 @0x64) and
  resets it to 1 in `EncounterInteractionState.EnterState`; the tweak remembers the ball in use
  and writes it back when a new encounter starts (no hooks). Mods-menu key `keep_ball` hides it.

## What's new + Report a problem in the launchers (2026-10-04, both launchers + website) (WHATS-NEW.md)
- **What's new card** on the Play screen (iPhone and Android): the newest two news items
  from windstock.org, with NEW on ones you haven't seen; "All news" opens the rest. News is
  first post the site serves three built-in items (Halloween, Discord trading, gym fixes).
- **Report a problem** in Settings > Help (and on the Play screen when a launch fails): say
  what went wrong, optionally a Discord name or email, and the logs go along -- redacted on
  the phone exactly like "Send the log" (locations rounded to ~10 km, no passwords). iPhone
  sends the launcher log and the game tweak's own log; Android's launcher log already holds
  mark done, delete). Set `REPORT_WEBHOOK_URL` (a Discord webhook) in the site's `.env` to
  get pinged for each new one.

Website: `feedback.js` (`GET /api/news`, `POST /api/report`, admin routes), reports in
`data/reports/` (one file each, the newest 500 kept), news in `data/news.json`; 6 reports
an hour per address.

## Research and Hub buttons sit under the Poké Ball menu (2026-10-04, tweak v164) (WHATS-NEW.md)
The binoculars and calendar buttons used to guess when the Poké Ball menu was open by
watching for taps near the ball. A tap *beside* the ball counted too, so the buttons
vanished with no menu up and stayed gone until the next tap there.

- The tweak now asks the game itself: the menu's X button (`MapRadialMenu/ButtonClose`) is
  switched on exactly while the green backdrop is on screen, so that is what hides the
  buttons. Taps around the ball do nothing.
- They fade out as the green fades in and come back as it clears, so they look covered by
  the menu the way the Nearby box is. (They are drawn over the game's picture, so they
  can't literally be placed under the backdrop; this is the same result.)
- The GO Plus uses the same check to know it's on the plain map.
- If a build's menu can't be read, the old tap watch still runs as a fallback.

Source only so far: `Research.inc.mm`, `GoPlus.inc.mm`, `Tweak.mm` (version 164). It needs
a build before it reaches a phone. Android is unchanged.

## Halloween on Android (2026-10-03, Android launcher) (WHATS-NEW.md)
Android players now get the same Halloween as iPhone players, on the online server:

- **The finale (Oct 30 - Nov 1):** night all day, the orange fog over the map and in
  catches, the violet-tinted night light, and the haze rising into the sky and fading out.
- **Halloween music:** the game's own Halloween map theme replaces the normal one at night
  during the first part (Oct 20 - 29), and all day in the finale. It follows the game's
  Settings > Music switch and pauses when you leave the game.
- **The Halloween banner** at the top of All Events, with the event's real bonuses (1.5x in
  the first part, 2x in the finale).

Nothing changes on the server: the Android agent reads the same `theme` and `look` from
`/shiny/state` as the iOS tweak. The track and the night-sky picture ship inside the game
APK (`assets/windstock/`). Android requests now send `X-WS-Tweak: android sky=...`, so
the server log shows how the sky fog fared on each phone. The fog needs the Weather mod on,
as on iOS.

## Trade Pokémon on Discord (2026-10-03, server + website + Windbot) (WHATS-NEW.md)
The 0.35 game has no trade screen, so trades happen in the Windstock Discord:

1. On your profile page (windstock.org/account.html), **Trade on Discord → Get a link code**.
2. In Discord, type `/link CODE`. You're linked (`/unlink` undoes it).
3. `/trade trainer:@friend give:<your Pokémon> get:<theirs>`. Both lists fill in as you type.
   Your friend gets pinged with **Accept** / **Decline** buttons (the offer lasts 30 minutes).
4. Accepted: the two Pokémon swap boxes, keeping their IVs, moves, size and shine. They show
   up in each game on its next refresh.

Rules (`trading` settings): 100 stardust each, 20,000 if either Pokémon is shiny or
legendary; 10 trades a day each (UTC); level 5+; each trainer gets 3 candy for the species
they sent. Favourites, gym defenders and Pokémon that were already traded once can't be traded.
Trades are logged in `data/trades.json`.

## Turning Quick Catch off no longer crashes the game (2026-10-02, tweak v161) (WHATS-NEW.md)
With Quick Catch switched off in the launcher's mods menu the game died about a second
after it opened. The switch was also turning off a table of game functions that the
weather and Halloween code use no matter what, so their first tick called into nothing.

The table is now always set up; the switch only decides whether the Run button stays on
screen during a throw. Shinies, Research, IVs in Appraise and Back to Launcher no longer
need Quick Catch on -- only Mass Transfer.

## Halloween fog rises into the sky and fades out (2026-10-01, tweak v160) (WHATS-NEW.md)
The orange haze used to stop at the horizon in a solid band with a hard top edge against
the night sky: the game's sky is a dome that ignores fog. While the look is on, the dome
now wears a copy of the night sky with the haze painted in -- solid at the horizon,
thinning to nothing higher up, stars showing through.

`halloween` settings: `fog_sky` (on/off) and `fog_sky_height` (degrees above the horizon it
reaches, 20; 25 at most). It follows `fog_color`. iOS only. The tweak now also reports its
version and how the sky fog fared on every state poll (`[tweak] name: v160 sky=on(20deg)`
in the server log).

## Halloween in two parts: the start and the finale (2026-10-01, server only) (WHATS-NEW.md)
"Dark&Shadow" (Gastly, Zubat, Drowzee, Cubone and their evolutions everywhere) runs for
the whole event.

- **The start, Oct 20 - 29:** 1.5x XP and 1.5x candy. The Hub shows the Halloween banner;
  the map keeps its normal day and night, with the Halloween music at night.
- **The finale, Oct 30 - Nov 1 (Halloween weekend):** 2x XP, 2x candy, 2x shiny, twice as
  many Pokemon around you, night all day and the Halloween music, with the orange fog and
  tinted map.

Bonuses can now be fractions (`xp_bonus` / `candy_bonus` 1.5): XP rounds half up, a catch's
3 candy becomes 5, a transfer's 1 candy is 1 or 2 on a coin flip. `"theme_look": false` on
an event keeps its banner and night music but leaves the map's look alone. Presets: "Halloween" (the
start) and "Halloween Finale"; dates are in `SEASONAL` in `events.py`. An old saved
"Halloween" row for Oct 20 - Nov 1 is passed over so it cannot mask the finale.

Halloween is for the online server only: the server built into a phone launcher skips the
built-in seasonal events (`"seasonal_on_phone": true` in its `events.json` turns them on).

The finale's music is the game's own Halloween map theme, built into the IPA
(`work/mods/ios-tweak-035/night/windstock_walk_halloween.mp3`); a sound pack's
`walk_halloween` wins over it.

## Events run on each player's own clock (2026-10-01, tweak v158) (WHATS-NEW.md)
Scheduled and seasonal events used the SERVER's clock -- on the public server that is UTC,
so Halloween began at 6 pm the evening before for someone in Denver. They now follow the
player's clock: "11:00-14:00" is 11 to 2 wherever they are, and Halloween (Oct 20 - Nov 1)
starts and ends at their own midnight. The Hub's event list and the buff rings use the
same times.

Both phones report their timezone, daylight saving included (iOS tweak v158 and the Android
agent, `X-WS-TZ` on `/shiny/state`); an older client gets the hour from where its trainer
stands. `"local_time": false` in
`events.json` puts everyone back on the server's clock. Events set by hand in the World
Manager, and a hand-set XP bonus's end time, are unchanged.

## Halloween look: night all day, orange fog, tinted map (2026-10-01, tweak v157) (WHATS-NEW.md)
While an event with the theme "halloween" runs (the Halloween preset, Oct 20 - Nov 1, or

- **Night all day** -- the game's own night map, sky and catch screen at any hour, and
  the night music (or a sound pack's `walk_halloween`) plays all day too.
- **Orange fog** over the map and in catches. Weather that is foggier keeps its distance
  but turns orange.
- **Tinted map** -- the night light is shifted towards violet at the game's own brightness.

Everything is in the new `halloween` settings section and applies within seconds, no
restart: `night_all_day`, `fog`, `fog_color`, `fog_start`, `fog_end`, `tint`, `tint_color`,
`tint_amount`. The server sends it as `look` in `/shiny/state`; outside a Halloween event
it sends nothing and the map is as before. Not on Android yet.

## Launcher closing by itself: one cause fixed, the rest now traced (2026-10-01) (WHATS-NEW.md)
The launcher could close with no crash report at all. One cause is fixed: before the game
starts, coming back to the app after it had been in the background could end it silently
(iOS closes a sleeping app's connections; the next write to one raised SIGPIPE, which the
built-in server did not ignore). SIGPIPE is now ignored from the first line of `main()`.

Closes while the game is running are not explained yet, so the log now records them:
`[life]` lines for going to the background / coming back / memory warnings (with memory
used and left), `[exit]` lines when something calls `exit()` or an uncaught signal ends
the app, and at the next start a line saying how the last run ended. After the next
close, "Send the log" has the answer.

## One login: register on the website (2026-10-01, not on the VPS yet) (WHATS-NEW.md)
Players register on the website (`register.html`, email + password). The same email and
password sign in to the game on the public server, and the server sends that trainer's
stats to the leaderboard by itself. Someone who hasn't registered is told to sign up.
Trainers made before this keep signing in with their name and password.

Turned on per server with three environment variables (see `work/server/siteaccounts.py`):
Without them nothing changes, so the phones' own server is as before.

Tweak v156: the date-of-birth screen is skipped and the Google button is gone from the
login (mod key `plain_login`). The Android agent does the same (`android-035/lib/login.js`).

## 1. Daily catch / spin streaks  (`daily` section) (WHATS-NEW.md)
First catch of the day: +500 XP, +500 stardust. First spin: the same.
Every 7th day in a row: 2000 XP + 2000 stardust + items (5 Great Balls;
spins also give 3 Potions). Catch and spin streaks are separate, later
catches the same day pay nothing, and missing a day resets the streak.

## 2. Scheduled events  (World Manager -> "Scheduled events") (WHATS-NEW.md)
Add rows with a name, a preset, a time window and optional weekdays
(Mon=0 ... Sun=6). While a row's window is on, its event is live; afterwards
everything returns to normal. Nobody has to be at the keyboard.

## 3. Rare spawn pockets  (`spawns.rare_pocket_chance`, `rare_pocket_boost`) (WHATS-NEW.md)
About 7% of regions are "good spots" where rare and very rare Pokemon are 5x
likelier. Fixed per region, so a pocket stays where it is.

## 4. Gym economy  (`gyms`) (WHATS-NEW.md)
`prestige_gain_mult`, `prestige_loss_mult` scale how fast training raises a gym
and attacking drains it. `battle_win_coins` pays coins for winning a gym battle.

## 5. Lure parties  (`boosts.lure_stacks`, `lure_max_minutes`) (WHATS-NEW.md)
Luring an already-lured stop now ADDS its time (up to 180 minutes) instead of
being refused, so a group can keep one stop lit.

## 6. Eggs  (`eggs`) (WHATS-NEW.md)
`tier_weights` sets how often 2/5/10 km eggs drop. `species_2km`, `species_5km`,
`species_10km` set what can hatch from each tier (empty = built-in pool).

## 7. Item balance (WHATS-NEW.md)
`catching.ball_mult` sets how much each ball helps (1 Poke, 2 Great, 3 Ultra).
`shop.price_multiplier` scales every price in the in-game shop.

## 2016-accurate spawns (added 2026-09-16, needs a server restart) (WHATS-NEW.md)
`spawns.realistic_2016` (on):
- Real per-species spawn rates from the 2016 datamine (`work/server/spawn_rates_2016.json`)
- No wild Ditto, legendary birds, Mewtwo or Mew
- Regionals only on their continent: Tauros (North America), Mr. Mime (Europe),
  Farfetch'd (Asia), Kangaskhan (Australia)
- Wild level random from 1 to your trainer level (max 30), CP from the real formula

`spawns.hourly_spawn_points` (on):
- Each spawn point appears at its own fixed minute every hour and lasts 15 minutes
- Same Pokemon for the whole 15 minutes; despawn timer matches
- Spawn spots stay in the same place across restarts
- Crowded areas are thinned so what's up fits the map cap, oldest spawns shown first,
  so nothing blinks in and out

## Leaderboard and Windstock profiles (added 2026-09-26, launcher IPA + website) (WHATS-NEW.md)
- Website (projectwindstock.site.je): make a profile on /account.html, see the
  ranking on /leaderboard.html (most caught, most spun, highest level).
- App: Settings -> Windstock profile -> sign in with the same username and
  password, then turn on "Report my stats" (OFF by default). Every 5 minutes the
  app sends one trainer's name, team, level, catches and spins, picked in the
  same section (default: whoever played last).
- Signing out, or signing a phone out from the website, stops reporting.
- Tweak v126: the events hub (calendar button) is now the WINDSTOCK HUB, with tabs
  EVENTS | RADAR | LEADERBOARD. Leaderboard = your global position on the most-caught
  board and the top 50. A toast, "Global position moved up! #5 -> #3" or "moved down",
  shows whenever your rank changes (held until an encounter ends). Stats and standing
  update every 15 seconds.
- App: Settings -> Windstock profile -> "Website address" points the app at a test copy
  of the site (e.g. 172.20.10.2:8787); leave it empty for projectwindstock.site.je.
- Community goals (tweak v127): admins (ADMIN_USERS in the site's .env)
  start one from their profile page, e.g. "Catch 10,000 Pokemon this weekend", with a
  target, a duration and a reward (stardust, XP, an item). Everyone's catches or spins
  while it runs add up; the leaderboard page and the top of the Hub's EVENTS tab show
  the shared progress bar, time left and your share. Toasts: "New community goal: ...",
  "Community goal complete! Claim your reward in the Hub". Trainers who helped tap
  Claim; the phone's server (research.py goal_claim) pays it once per goal.
- Research / Hub buttons (tweak v127): layered like the Nearby box they sit on -- under
  the research toast, rewards card, weather and sparkles instead of on top of them --
  and they glide after Nearby when it moves instead of jumping every 0.1 s. They still
  show and take taps only while Nearby is up and the map is clear.
- Research Pokemon rewards go straight into storage (tweak v132): the rewards card says
  "Pikachu  CP 372 -- Added to your Pokemon", and it shows up in storage on the game's next
  inventory sync, counted in the Pokedex and type medals like a catch (no XP). Only when
  storage is full does it wait at your feet on the map instead, where the v128-v131
  "Catch it!" path (map refresh + the tweak's own encounter call) still applies.
- Lucky Egg: the XP it doubled was saved, but every screen showed the base amount (catch
  lines, spin bubble, evolve, hatch, gym battles), so it looked like it did nothing.
  Those figures now show doubled while an egg burns.
- Incense: one Pokemon every 30 s within 5 m of you (`boosts.incense_spawn_distance_m`,
  was 12-40 m, lost among normal spawns). The newest one is also answered through the
  game's own GET_INCENSE_POKEMON, so it appears as a real incense Pokemon
  (INCENSE_ENCOUNTER). A glitched (0,0) GPS fix no longer strands one in the sea.
- Lures: a lured stop now carries its ActivePokemon, the Pokemon the game draws ON the
  stop and opens with DISK_ENCOUNTER; a new one every `boosts.lure_pokemon_seconds`
  (90). The extra wild spawns around the stop stay.
- Egg screen: an incubator's egg id went out as fixed64 where the client reads a varint,
  so every incubator looked empty to it (wrong pairing until reopened, "incubator
  already in use" retries). Hatched eggs are now deleted from the client's egg list.

## Nests and nest migration (added 2026-09-28, tweak v135 + server restart) (WHATS-NEW.md)
- Hub -> EVENTS tab now ends with **Nests near you**: the nesting parks within
  `spawns.nest_list_radius_m` (3 km), nearest first: Pokemon, park name, distance
  (up to 8), plus a countdown, "Nests migrate in 9 days and 23 hours".
- Migrations land on Thursdays at 00:00 UTC (every `nest_rotation_days`, 14),
  like the real game. The first ping after one shows the toast "Nest migration!
  Parks have new nests. See what's near you in the Hub".
- `spawns.nest_species`: the Pokedex numbers nests pick from ([] = the 2016 list).
- Fix: a park's spawns scatter up to 120 m and could fall into the next map cell,
  so one park was split between two nest species. The nest now follows the stop.
- Fix: names like "Tavern at the Park" no longer count as parks.
- Server: /research/nests (nests.py); /research/ping carries nest_period.

## Halloween event + event buffs (added 2026-09-29, tweak v146 + server restart) (WHATS-NEW.md)
- **Halloween runs by itself every year, Oct 26 00:00 - Nov 2 00:00** (events.py SEASONAL;
  events.json `"seasonal": false` turns it off, and a row you schedule by hand wins over it).
  - 2x Candy: catches (the catch screen shows it too), hatches and transfers.
  - 2x XP, 2x shiny chance (stacks with the Shiny Charm and Shiny Incense).
  - Gastly, Zubat, Drowzee and Cubone lines are 4x as common in the wild (`boost_mult`).
- New event settings (events.json and any preset/scheduled row): `candy_bonus`,
  `shiny_bonus`, `boost_species` + `boost_mult` + `boost_label` + `boost_icon`, `theme`, each
  with an optional `*_label`.
- **One buff per bonus** beside the Lucky Egg's (tweak v146), all in the game's own art: the XP glyph "2x XP", a Gastly-coloured candy
  "2x Candy", the shiny sparkle (Star02) "2x Shiny", the Ghost-type backdrop "Dark&Shadow". Rings run down over the whole
  event week. New icons in work/server/shopicons (candybonus, shinybonus, ghostbonus), added
  to the game by patch_badges.py.
- Hub: a Halloween banner (purple card, the four Pokemon, time left) on top of EVENTS while it
  runs; event cards show their bonus chips two a row, now including XP / Candy / Shiny.
- Halloween nights (7 PM - 6 AM) haze the map and catches violet, even with weather off
  (needs the launcher's Weather switch on).
  for today.
- Tweak v147 / kept secret in the iPhone app: the app's built-in server hides the Halloween
  preset (like the XP editor) and shows no "Coming Up" card for Halloween; it appears in the
  Buffs appear on screen as usual once it runs.
- Halloween night music (7 PM - 6 AM during the event): the pack's `walk_halloween` (map) or
  `<clip>_halloween`, else `windstock_walk_halloween.<ext>` / `windstock_<clip>_halloween.<ext>`
  shipped in the IPA (drop them in work/mods/ios-tweak-035/night/; embed_guest.sh copies them),
  else the normal night music.

## Weather: darker days, fog that stays (tweak v148, Android agent, 2026-09-29) (WHATS-NEW.md)
- **Daytime shade:** bad weather now dims the 3D scene (map and catch screen; the HUD stays
  bright). Rain dims the most, then cloud, fog, snow and wind. At night the game's own
  dark map takes over and the shade drops to a quarter. Tune it with `weather.rainfx.shade_*`.
- **Fog no longer disappears when the weather turns:** rain, snow and cloud used to put the haze
  80–120 units away, past most of the map, so it vanished once rain started. It now starts close
  in, like fog does. `weather.rainfx.fog_distance` scales it (0.5 = twice as close).
- Tweak v149 -- map fog fixed: a 0.35 map method re-wrote the fog distances every map frame (the
  game's own zoom haze), so on the map only the colour (the darkening) survived and the haze
  showed only in catches and while spinning a stop. It is hooked now: the game's runs, then ours
  goes back on top in the same frame. Fog also eases in and out (0.8 s) instead of stepping when
  the camera distance is re-measured, and Halloween's violet night haze starts close in (22-260).
- Tweak v150 -- weather SHELVED again, code kept: WEATHER_FX 0 (tweak) + weather.enabled false
  (server). No rain/snow/wind, weather fog, shade, icon or boosts; the launcher's two weather
  switches are gone. The scene fog stays live only for the Halloween night haze.
  Turn back on: WEATHER_FX 1, weather.enabled true, restore the ModsCatalog entries.
- Tweak v151: the Halloween violet night haze is gone (weather-only fog again, and weather is
  shelved). Halloween keeps its buffs, Hub banner and night music.

## Windstock Online is encrypted (launcher IPA + APK + server, 2026-09-30) (WHATS-NEW.md)
- **Online mode goes through a tunnel.** The launcher runs `tunnel.py` on the phone, on the same
  there, and the tunnel carries everything to the server over TLS 1.2+. Nothing leaves the phone
  in the clear any more -- the game's plain-HTTP login (your password) included. No tweak or
  agent change: to the game, Online is now the same as "On this phone".
- **The server's certificate is pinned.** The official server's CA is built into the launcher
  (`online_pins.py`). For any other address the launcher keeps the CA it sees the first time and
  refuses a different one later; Server > Online > "Forget saved certificate" is the way out when
  an owner really did re-make it. The server prints its fingerprint at start.
  key ships inside every launcher). Its CA key stays on the Mac.
- **Two phones behind one router are two trainers.** The tunnel adds a random per-phone id
  (`X-WS-Device`, inside TLS); a verified login ties it to a trainer.
- **No plain HTTP at all on the online port.** It is TLS 1.2+ only; anything speaking plain HTTP
  from the network gets "426 update your launcher". Launchers from before the tunnel can no longer
  connect. Nobody is identified by IP address over the internet. The launcher's "Test connection"
  goes through the tunnel (so a pass means encrypted, with the pinned certificate), and a new
  server's certificate is learned over TLS too.
- New limits: `server.max_accounts` (5000), `server.photos_max_mb` (300),
  `server.nominations_per_trainer` (100).
  `SSO_BRIDGE_PORT=0`).
- Live on the public server since 2026-10-01 02:11 (server time). Players need the new launcher
  builds, and sign in once more.

## Incense works standing still (server only, 2026-10-02) (WHATS-NEW.md)
- **An Incense lit at home brought nothing.** Its Pokemon only came after walking 25 m since the
  last one (`boosts.incense_walk_m`), so standing still it burned 30 minutes empty -- the public
  server's log shows exactly that (lit 02:13, same spot, no incense Pokemon), while one lit on
  the move worked within 21 s. Standing still now brings one every
  `boosts.incense_still_seconds` (new, default 60; 0 = walking only, as before). Walking is
  still faster: one per `incense_spawn_seconds` (30).

## Incense and Lures work while you stand still (2026-10-02, tweak v162 + server) (WHATS-NEW.md)
- **The real cause: a trainer standing still sent the server nothing.** The 0.35 game only asks
  for the map when the visible cells change, i.e. when you walk. Public server log: Incense lit
  19:02, then not one request for six minutes; while driving, a request every 10 s. So nothing an
  Incense or a Lure made could ever arrive. **Tweak v162: a map heartbeat** -- when the plain map
  is showing and the game hasn't fetched for 15 s, the tweak sends the game's own map request.
  Spawns also change on time now without walking. (Part of the `research` mod, like the refresh
  it reuses.) **Needs the new launcher build.**
- **Lures:** the game often asks for ONE cell, and not the lured stop's, so the Lure's Pokemon
  were left out. Within 500 m they now ride on the trainer's cell (as Incense ones do). The stop's
  position is saved with the lure (`lures.json`), so this survives a restart.
- **Incense:** the first Pokemon comes with the first request after lighting it, instead of
  after a walk/wait. The server log now says when one arrives (`GET_INCENSE_POKEMON -> #...`).

## Requirements on the phone (README.md)
* Android 7.0+ for the launcher (32-bit ARM, arm64; x86_64 for emulators). CPython is
  3.11 on Android because Chaquopy has no 32-bit build of anything newer.
* **32-bit ARM support for the game.** Pokémon GO 0.35 is armeabi-v7a only. Phones
  that dropped 32-bit apps (and every emulator on Apple Silicon) cannot install it;
  the launcher says so instead of failing silently.
* Nothing for the certificate when the server runs on the phone: the launcher hands its CA
  to the agent (`net.ca`), and `lib/trust.js` adds it to the game's own trust managers.
  For a server on a PC, install that server's CA as a user CA (Settings › Server certificate).
* The game installs as `com.windstock.pokemongo` ("Windstock GO"), next to the Play Store's

