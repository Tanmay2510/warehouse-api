# How I used AI on this project

> Copy of [AI_USAGE.md in the UI repository](https://github.com/Tanmay2510/warehouse-ui/blob/master/AI_USAGE.md), which is the primary version.

I built both the UI and the API with **Claude Code** (Anthropic's coding agent, model Claude
Opus 5.5), in two separate sessions, one per repository. I didn't use any other AI tool, and I
didn't write application code by hand. My job was to set the rules, decide what to build next,
review what came back, handle accounts and deployment, and make sure every piece was actually
checked before moving on.

Below is how that worked in practice, what got checked, what the checks caught, and what I'm
still not fully sure about.

## How the work was organised

Both repositories followed the same pattern.

1. **Rules before code.** First I had Claude read the brief and write two files: `CLAUDE.md`
   (the rules it must follow) and `context.md` (the goal, every decision with its reason, and a
   Done / In progress / Todo list). The rules I gave included:
   - the API decides permissions; the UI only hides buttons;
   - the map polls every 3 seconds;
   - it has to work on phones;
   - no passwords or secrets in the repo;
   - the API address comes from the environment;
   - commit after every working piece.
2. **Small, complete slices.** Instead of asking for everything at once, I asked for one piece at
   a time and only moved on when that piece worked end to end. Each slice ended with a commit and
   an updated `context.md`, so the history is easy to follow in `git log`.
3. **Decisions written down.** Whenever there was a real choice to make, it went into
   `context.md` with the reason. `DESIGN.md` summarises them. That's what I use to explain the
   system without the tool.

### The API (warehouse-api)

The API came first, in seven slices:
1. settings and error handling;
2. login and user admin;
3. the warehouse data model;
4. load and unload;
5. the dashboard and history;
6. repeatable demo seeding;
7. documentation and Render deployment.

Its `CLAUDE.md` set rules such as:
- roles are checked in one place, against the database, never trusted from the token;
- every change runs in a database transaction;
- every error comes back in the same JSON shape.

The checking there was mostly automated:
- **Tests:** the pytest suite grew with each slice (19 → 54 → 72 → 107 → 124 → 139) and passed
  before every commit.
- **Concurrency:** includes race tests where two threads try to load into the same location, or
  unload the same pallet, at the same moment; exactly one must win.
- **Live checks:** after each slice the API was also run locally and called over HTTP.
- **Evaluator-style run:** a fresh database, migrate, seed twice, start the server, health check,
  sign in as all three demo users, check CORS, and confirm no password appears in the logs.

A few things those checks turned up and changed:
- **Slow logins:** Django's default password hashing took about 2.4 seconds per hash on my
  machine, so every login took around 3 seconds. It was switched to scrypt (about 0.4 s), and old
  hashes still work.
- **Seeding:** made safe to run any number of times. It never duplicates the demo accounts and
  never overwrites real stock.
- **Reset:** the destructive reset was split into its own command that refuses to run unless the
  database path matches exactly.
- **Hosting:** production settings were checked with Django's `check --deploy` and a local
  "hosted mode" dry run before deploying.

### The UI (warehouse-ui)

Before writing any UI code, Claude read the API's source (serializers, views, error handler) and
wrote the exact contract into [docs/API.md](https://github.com/Tanmay2510/warehouse-ui/blob/master/docs/API.md), so the UI wasn't guessing at
responses. Then came the slices:
1. config, login and the app shell;
2. the warehouse map;
3. load and unload;
4. shuttle and dashboard;
5. user management;
6. Playwright tests;
7. a responsive pass;
8. documentation;
9. deployment.

## How I made sure it actually worked

I didn't accept "it compiles" as done. For each UI slice:

- **Build and lint:** `npm run build` (which type-checks both the app and the tests) and
  `npm run lint` had to be clean.
- **Real browser, real API:** the API was run locally with throwaway passwords (kept outside the
  repo), and every flow was clicked through in Chromium as the right role. Results were read back
  from the page, the network log and the console, not assumed.
- **Two users at once:** to test the 5-second rule and conflicts, a separate API session acted as
  "someone else":
  - a change made there showed up on the map 2.2 seconds later;
  - an unload is refused if someone else emptied the location first;
  - the load form notices when another user fills the chosen location.
- **Permissions on the server, not just the screen:** the tests call the API directly as the
  auditor and the technician and expect a 403, because hiding a button proves nothing on its own.
- **Phone, tablet and desktop:** a small script checked every page at 320, 768, 740×360 and
  1440 px for sideways scrolling, clipped text and buttons too small to tap.
- **Chart colours:** run through a colour-blindness checker rather than judged by eye.
- **Playwright:** 21 end-to-end tests. They passed on a freshly migrated and seeded database (the
  same situation the evaluator starts from) and again on a re-used one. Details:
  [e2e/README.md](https://github.com/Tanmay2510/warehouse-ui/blob/master/e2e/README.md).
- **Hosted demo:** I signed in on the live site myself as each role, admin, technician and
  auditor, in my own Chrome, and had Claude go through that role's features:
  - the map;
  - a test load and unload (cleaned up afterwards);
  - form errors;
  - the shuttle page;
  - the dashboard and pallet search;
  - user management;
  - the pages each role should be blocked from.

  Claude never typed a password; I did the sign-ins.

## Things the checks caught (and what changed)

These were real mistakes in the first version, found only because something was checked:

- **Map labels clipped on phones:** at 360px "Occupied" spilled out of the map cells, and at
  320px it was cut off in every occupied cell. The text now scales with the cell.
- **A 2000px-wide page:** a hidden table header was given `width: 1`, which the UI library treats
  as 100%, not 1 pixel. Fixed to `'1px'`.
- **Screen readers:** the destination dropdown in the load form had no readable name. It now has
  one.
- **Invalid HTML:** on the phone layout, a small badge was nested inside a paragraph, which isn't
  allowed. Fixed.
- **Colour-blind safety:** the map's red and green were almost the same colour for colour-blind
  readers when reused in the chart. The chart now uses a darker red and lighter green, plus a
  legend, tooltip and table view.
- **Error messages:** error messages never went away by themselves and ended up sitting under
  unrelated dialogs. They now close after 10 seconds.
- **Wording:** one message said "their *other* sessions" about someone else's account, which was
  wrong. Reworded.
- **Tablets:** the details panel covered half the map. Tablets now get a side panel.
- **Tests:** two Playwright tests failed because the test looked for the label "Password" when
  the field is actually named "Password \*". The test was wrong, not the app.
- **Configuration:** the order in which the API address is read from environment variables was
  checked in real builds, not just in the code.

Two things looked like bugs but weren't: a click that got lost while a dropdown was still closing
(a timing quirk of automated clicking), and Vite refusing to start a second dev server in the same
folder (that's by design).

## What I'm still not fully sure about

- **Real devices:** phone and tablet layouts were checked in browser emulation, not on actual
  phones.
- **Node 20:** it's the stated minimum, and Render builds the UI with Node 20.19 successfully, but
  local development and tests ran on Node 26.
- **PostgreSQL:** the API's race tests ran on SQLite. The hosted Postgres database hasn't had the
  same race tests run against it.
- **Token storage:** the login refresh token is kept in the browser's `localStorage` so a reload
  doesn't sign you out. That's a deliberate trade-off (explained in DESIGN.md), but a cookie the
  page can't read would be safer.
- **Gaps in the automated tests:** the automatic token refresh (checked by hand), the
  "shuttle unavailable" message in the UI (the API side was checked directly), and editing a
  user's name aren't covered.

## Ownership

All code, tests and documentation in both repositories were generated by Claude Code under my
direction, and I take responsibility for all of it.

**What I did:**
- set the rules and the order of the work;
- asked for the responsive pass;
- created the GitHub repositories;
- deployed both services on Render and set the CORS origin and demo passwords there;
- signed in on the hosted demo as each role for the final checks;
- reviewed each slice's result before moving on.

**What Claude did:** the code, the tests, the documentation and the step-by-step verification
described above.

The reasoning behind the code is written down in [context.md](context.md) (a numbered list of
decisions with reasons) and [DESIGN.md](DESIGN.md), and that's what I rely on to explain the
system.
