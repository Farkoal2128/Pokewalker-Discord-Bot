# Plan: gym-feeding-setting — per-server gym berry feeding switch (D78)

**Status:** approved 2026-11-26 (owner, G-A: plan as written, D1 reading, D5a/D5b wording, §3.3 test_cmd; Home feat/d78-gym-feeding-toggle; delivery local commits only, no push/merge/deploy/sync)
**Review:** 2026-11-26 ponytail-review round 1 (Opus, independent of the Fable 5.2 author): must=0 should=1 nit=3; all four applied (D5b into GF-2, GF-1 tests trimmed, D3 flag read only for the holder)
**Home:** feat/d78-gym-feeding-toggle · none
**Inputs:** requirement `docs/features/pokewalker-bot/README.md:715-727` (D78, owner request 2026-11-26) · contracts `contracts/discord-commands.md:1246-1254` and `contracts/persisted-state.md:899-904` (all three uncommitted on Home: `git diff main --stat`) · [PIPELINE.md](../../../PIPELINE.md) · `AGENTS.md` · `rules/*.md` · sibling D63 (`tests/test_gym_legendary_setting.py`)

## 1. Outcome and non-goals

**Outcome.** Members with Manage Server run `/walker-admin gyms feeding on|off reason`. A guild row created after migration 0036 starts with feeding off; every guild row present when 0036 runs stays on. While off, the holder's gym view has no **Feed Razz Berry** button, and a `gym_feed` press re-renders the view with "Gym feeding is turned off in this server." and spends nothing. `gyms list` and the help admin page name the setting, and the player help says feeding depends on the server's admins.

**Non-goals.**
- D62b numbers and stored `heal_x10` / `last_fed_at`; the feed cooldown reset (`services/cooldowns.py:26-28`); the D63 setting; any other guild column.
- A shared helper for the on/off admin commands; replacing the literal schema-version pins with a computed count.
- Push, main integration, host deploy, command sync and live Discord acceptance (owner effects, §3.4).

## 2. Verified code map (at 406beaf = `main`, plus the three uncommitted D78 docs)

| Anchor | Fact |
|---|---|
| `pokewalker/db/__init__.py:38-50` | migration numbers must be contiguous; each file runs as `BEGIN IMMEDIATE; <file> PRAGMA user_version=N; COMMIT;`. Latest: `0035_encounter_form.sql` |
| `pokewalker/db/migrations/0023_gym_legendary_setting.sql:2-3` | the D63 column: the DDL shape to mirror |
| `pokewalker/services/gyms.py:27-31` | `legendary_defenders_allowed(conn, guild_id)`: one `SELECT`, false for a missing guild |
| `pokewalker/services/gyms.py:208-250` | `feed`: session/profile :212-214, exclusion :215-216, receipt replay :218-223, deployment lookup :224-229, then cooldown, full, missing, spend |
| `pokewalker/bot/gyms.py:41-60` | `render_view`; Feed button at :53-54 when `state['mine']` |
| `pokewalker/bot/gyms.py:193-203` | `gym_state` builds the view state (the I/O side) |
| `pokewalker/bot/gyms.py:329-330`, `:385-386` | `holder()` refuses a non-holder with `CHANGED` before the service runs |
| `pokewalker/bot/gyms.py:395-412` | `gym_feed` press: status-to-notice map :398-402; an unknown status raises `_Refused(CHANGED)` :403-404; re-render :409-412 |
| `pokewalker/bot/admin_channels.py:519-551`, `:489-494` | `legendary_defenders`, the command to copy; the `gym_command` list branch that appends the Legendary line |
| `content/help.md:43`, `:109` | :43 player sentence "Feed Razz Berry restores 0.5×, up to 2.0×, once every 10 minutes." with no condition; :109 admin bullet `gyms create\|remove\|list\|legendary`. The admin page uses 2,120 of 4,096 UTF-16 units, 2,218 with D5a; the player page holding :43 uses 1,769 with D5b (measured with `.venv/bin/python`, 2026-11-26) |
| `contracts/discord-commands.md:59-60` | existing contract: the last help page names every `/walker-admin` subcommand |

**Greps (2026-11-26).**
- `grep -rn "gym_feed\|\.feed(\|Feed Razz" pokewalker --include=*.py`: `services/gyms.py:218-250`, `bot/gyms.py:53, :329, :395-396, :416`, and `services/cooldowns.py:10, :26` (clears `last_fed_at`; unaffected). The same over `tests`: `test_gym_feed.py`, `test_cooldown_reset.py:105-116`, `test_gym_screens.py:103`, `test_cleanup.py:223` (a receipt key string only).
- `grep -rn "INTO guilds" pokewalker`: 12 sites, all `INSERT OR IGNORE INTO guilds(guild_id,created_at)`, so new rows take the column default. `grep -rn "DELETE FROM guilds" pokewalker`: no hit.
- `grep -rn "gym_legendary_defenders" --include=*.py --include=*.sql .` (every site the D63 column needed): `0023:2-3`, `services/gyms.py:29`, `admin_channels.py:538`, `tests/test_gym_legendary_setting.py`, `tests/test_trading_schema.py:87`, `tests/test_receipt_owner.py:94`.
- `grep -rn "user_version" tests | grep -w 35`: the nine literals in §2.1.

### 2.1 Existing tests that must change

Found by running, not only by reading; the repository itself was not edited. A copy of the tree in the session scratchpad got a 0036 file and a `disabled` check in `feed`: the full unit suite there (2026-11-26) ran 2,492 tests with 22 failing, all in the GF-1 files below. A second copy also got the subcommand, the view change and the D5a bullet: the 25 test modules that load the command tree, the gym screens or the help text failed only in the GF-2 files below.

| Test file | Change | Row |
|---|---|---|
| `test_arena_schema.py:79, :138, :170, :240` | `35` becomes `36`; before each `after == before` (:78, :137, :187, :239) pop `gym_feeding` from the guild row and assert it is 1 | GF-1 |
| `test_cleanup.py:579, :590, :604, :622`; `test_ex_gift_schema.py:67` | `35` becomes `36` | GF-1 |
| `test_trading_schema.py:87-88` | add a pop of `gym_feeding` asserting 1, beside the D63 line | GF-1 |
| `test_receipt_owner.py:94` | `legacy_schema` also drops `guilds.gym_feeding`; otherwise 0036 re-runs into "duplicate column name" (3 tests) | GF-1 |
| `test_gym_feed.py:26-31` | `GymFeedTests.asyncSetUp` sets `gym_feeding=1` for guild `g`. `test_cooldown_reset.py:105-116` shares this setup and needs no edit | GF-1 |
| `test_gym_screens.py:100-103` | set `gym_feeding=1` before the holder-view assertion; the expected set stays | GF-2 |
| `test_admin_channels.py:147-148` | add `"feeding"` to the set; assert its required parameters `{on, reason}` | GF-2 |
| `test_readme.py:43-44, :179` | new sha256 pin (D5a and D5b together); 27 becomes 28 | GF-2 |

**Do-not-touch.** Everything outside the files named in §5; in particular `pokewalker/bot/walker.py`, `services/cooldowns.py`, `content/balance/*`, migrations 0001-0035, `docs/features/pokewalker-bot/PLAN.md` and the wording of the three D78 docs.

## 3. Decisions

### 3.1 Design

- **D1 Migration.** New `pokewalker/db/migrations/0036_gym_feeding.sql`, LF and no BOM (`open_db` prefixes the file with `BEGIN IMMEDIATE;`): `ALTER TABLE guilds ADD COLUMN gym_feeding INTEGER NOT NULL DEFAULT 0 CHECK(gym_feeding IN (0,1));` then `UPDATE guilds SET gym_feeding=1;`. Keep the CHECK on the column, as 0023 does: `test_receipt_owner.py` rebuilds an old schema with `DROP COLUMN`. **Reading:** "existing server" means a `guilds` row present when 0036 runs (`persisted-state.md:900-901`). A server the bot has joined that has no row yet has no gyms (`gyms.guild_id REFERENCES guilds`, `0014_gyms.sql:3`), so nothing it can do today changes; its row is created later with 0.
- **D2 Service.** `feeding_allowed(conn, guild_id)` sits beside `legendary_defenders_allowed`, same shape. `feed` returns `{'status': 'disabled'}` after the receipt-replay block and before the deployment lookup (the contract's order). So a repeated press of a feed that succeeded before the switch replays its stored result, and a non-holder gets `disabled` rather than `stale` at the service (the screen's `holder()` refuses them first).
- **D3 Screen.** `gym_state` reads `feeding_allowed` and puts the flag in the state only when `state['mine']` is true. `gym_state` runs once per gym in the list view (`bot/gyms.py:336`), so the list adds at most one primary-key read per gym the viewer holds; a missing flag counts as off. `render_view` stays free of I/O (`tests/test_gym_screens.py:394-411` forbids renderer SQL) and offers Feed only when `mine` and the flag. The notice map gains `disabled`; the existing re-render then shows the view without the button.
- **D4 Admin.** `feeding` is a written-out copy of `legendary_defenders` (the house style: sharing :325, arena :356 and legendary :519 are each written out), with audit action `gym_feeding_on|off` and both replies verbatim from the contract. The list branch appends `Berry feeding: on|off` as the new last line.
- **D5 Help** (`content/help.md`, LF only; counts as docs, not production, precedent `docs/features/arena/PLAN.md:49`). D5a and D5b land together in GF-2, with one recomputed sha256 pin.
  - **D5a, required** by `discord-commands.md:59-60` and `tests/test_readme.py:157-182`. Line 109 becomes: ``- `gyms create|remove|list|legendary|feeding`: manage this server's gyms; legendary on or off allows or blocks Legendary and Mythical defenders (blocked by default); feeding on or off allows or blocks Razz Berry feeding of defenders (off for new servers).``
  - **D5b, required** because new servers start off. Line 43 describes Feed unconditionally; append after "once every 10 minutes.": "Feeding works only where the server's admins have turned it on." The owner confirms this wording at G-A. It must not name `/walker-admin` (`test_readme.py:113-115`).
- **D6 Existing tests keep their assertions.** Where a test relied on feeding being on for a fresh test guild, the precondition is made explicit (`gym_feeding=1`, with a D78 comment). No expected value is weakened; the new default is asserted in the new test file.
- **D7 Line endings.** Keep each touched file's EOL and BOM: `services/gyms.py` is CRLF with a BOM; `admin_channels.py:464-555`, `test_gym_feed.py`, `test_admin_channels.py`, `test_trading_schema.py` and `test_receipt_owner.py` are CRLF; the rest are LF. New files are LF. Plain `git diff --check` reports every added CRLF line as trailing whitespace (today it exits 2 on the contract lines already written), so rows use `git -c core.whitespace=cr-at-eol diff --check HEAD`.

### 3.2 Contracts and requirement

Already written and approved; this plan changes no wording. They land before code: the coordinator commits them with this plan after G-A (PIPELINE.md asks for a clean tree during execution). Compatibility: an additive column and an additive subcommand; the one behaviour change (new servers start off) is the requirement itself.

### 3.3 Verification decision (Decide before dispatch)

- **Conflict.** The coordinator's brief for this plan gave a full command that starts with a separate `python -m unittest discover -s tests -p "test_*.py"` leg. PIPELINE.md:10 sets `test_cmd` to `python scripts/guard.py && python scripts/verify.py`: the owner dropped that leg on 2026-11-14 (PIPELINE.md:38-40, commit 3ab843a) because `scripts/verify.py:30-41` already runs the `unit` check from `.project/commands.json`. **Resolved:** the final checkpoint runs `test_cmd`. The three-leg form is a superset that runs the unit suite twice; use it only if the owner asks for it.
- **Rows:** focused. Each row runs the modules its brief names, in the PIPELINE.md:11 form, plus the D7 whitespace check. No full suite per row. Worker line: `Verification: phase=implementation; scope=focused; coverage=<the brief's modules>; receipt=Tests-Focused on the row's staged tree; boundary=feature`.
- **Final (G-F), once, on the staged final candidate:**
  `PATH=$PWD/.venv/bin:$PATH bash -c 'python scripts/guard.py && python scripts/verify.py'`
  Receipt: `Tests: tree <git rev-parse <candidate>^{tree}> test_cmd PASS`. One pass of the unit suite took 1,066 s in the planning probe, with other test runs on the machine.
- **Source increments:** none. The feature is one boundary; rows are not increments.
- Passing `test_cmd` does not prove live Discord behaviour (PIPELINE.md:42-44).

### 3.4 Delivery

| Field | Decision |
|---|---|
| Cadence | `end` (PIPELINE.md:15); no feature exception |
| Candidate | the final accepted candidate on Home |
| Action scope and targets | Repo `Farkoal2128/Pokewalker-Discord-Bot`, remote `origin` (`git remote -v`), main branch `main`. Separate owner effects: main integration and push; host deploy, which applies 0036 through `python -m pokewalker migrate` (`deploy/deploy.sh:191`; `deploy.*: none`, so by the owner's hand); the global command sync that `deploy/deploy.sh:215-223` prints when the manifest hash changes (`WalkerAdmin` is in the global tree, `bot/client.py:111-113`); live smoke |
| Predicates and workflow | independent integration GO and one exact-tree full `test_cmd` PASS on the delivered candidate |
| Owner authority | unresolved. The coordinator's brief limits the author to no commit and no push; nothing is inferred from this plan |

**G-P.** Allowlist: this `PLAN.md` only (no ticket files; the author commits nothing). A push to `main` or a pull request runs `.github/workflows/verify.yml` (PIPELINE.md:26). Proposed default: no publication to main before the build; the coordinator commits the plan and the three D78 docs on Home after G-A. Local-only makes G-P inapplicable.

### 3.5 Gate record

| Gate | Decision maker | Scope and predicates | Evidence |
|---|---|---|---|
| G-A · G-P | owner | plan approval, which accepts the D1 reading, the D5a and D5b wording and the §3.3 command; Home (named in the coordinator's brief; `branch_policy: feature-branch`); delivery scope | an owner message naming G-A |
| G-F | coordinator for the technical predicates; owner for each delivery effect in §3.4 | integration GO; the final `Tests:` receipt | review record; receipt line; one owner message per effect |

## 4. Step table

Build rows are `seam` (PIPELINE.md:13: persisted state and migrations; slash commands and interaction responses): at most 2 production files and 300 production lines each; tests, contracts and docs do not count. That file limit is why there are two rows; the whole change is about 60 production lines. Rows run serially.

| Step | Ticket(s) | Kind | Tier | Effort | Status |
|---|---|---|---|---|---|
| 1 | G-A · G-P plan approval, Home, delivery scope | 🚦 | — | — | ✅ owner approved 2026-11-26; local-only, G-P inapplicable |
| 2 | GF-1 migration 0036 and the service refusal (§5) | build | seam | S | ✅ done · 1860d36 · GO review r1 |
| 3 | GF-2 admin command, gym view, help (§5) | build | seam | M | ✅ done · 17e9dd8 · GO review r1 |
| 4 | G-F final: integration GO, one exact-tree full `test_cmd`, then the owner's delivery choices | 🚦 | — | — | ✅ integration GO review r1 on 47a523e; Tests: tree 423ebddf170070c859672f2bb92f3d6a6ec8a5f2 test_cmd PASS; delivery: local-only per G-A (push, main merge, deploy, command sync, smoke held for owner) |

## 5. Briefs

RED first for every numbered test: write it, run its module, record the failing assertion in the commit body, then make the production change. A setup error such as "no such column" is not RED (`rules/testing.md`); an order pin that passes before the change is recorded as such. New tests go in `tests/test_gym_feeding_setting.py` (new, LF), borrowing helpers as `tests/test_gym_legendary_setting.py:15-28` does.

### GF-1 (seam; sibling: D63 `0023` and `legendary_defenders_allowed`)

- **Goal.** The column, the backfill, `feeding_allowed`, and `feed` returning `disabled` (D1, D2).
- **Files.** Production: `pokewalker/db/migrations/0036_gym_feeding.sql` (new), `pokewalker/services/gyms.py`. Tests: the new file and the GF-1 lines of §2.1.
- **Tests, in order.**
  1. `FeedingMigrationTests.test_0036_keeps_existing_servers_on_and_starts_new_ones_off` (model: `tests/test_arena_admin.py:67-85`). Build a version-35 file; insert two guild rows with non-default values in the other eight columns; snapshot them. Open with every migration: each old row has `gym_feeding` 1 and, without that key, equals its snapshot; a guild inserted now has 0; `user_version` is 36 and `PRAGMA foreign_key_check` is empty; setting the value to 2 raises `sqlite3.IntegrityError`. Read the value with `dict(row).get('gym_feeding')` so RED is "None != 1".
  2. `FeedingServiceTests.test_feed_while_off_is_disabled_and_spends_nothing`: `feeding_allowed` is false for a guild with no row and for 0, true for 1; while off, `feed` returns `{'status': 'disabled'}`, and `snapshot()` (`tests/test_gyms.py:50-53`) is unchanged: no berry, receipt, ledger row or `heal_x10` change.
  3. `FeedingServiceTests.test_turning_off_keeps_healed_hp_and_replays_the_same_press`: feed at revision 5 while on; turn off; `heal_x10` is unchanged; revision 5 again returns the first result; a new revision returns `disabled`; one berry spent in all.
  4. `FeedingServiceTests.test_stale_and_excluded_come_before_disabled` (order pin): while off, a session whose profile does not match gets `stale` and an excluded holder gets `excluded`.
- **Accept.** The four tests exist and pass; the GF-1 lines of §2.1 are done; `git diff --name-only` lists only this brief's files; the Verify command exits 0.
- **Verify.** `PATH=$PWD/.venv/bin:$PATH bash -c 'for m in gym_feeding_setting gym_feed cooldown_reset gyms gym_screens arena_schema cleanup ex_gift_schema trading_schema receipt_owner db; do python -m unittest discover -s tests -p "test_$m.py" || exit 1; done' && git -c core.whitespace=cr-at-eol diff --check HEAD`
- **Stop if.** A guild column other than `gym_feeding` differs after the upgrade; a test outside §2.1 fails (report it, do not edit it); a third production file is needed.
- **Known interim state.** After GF-1 the screen still shows the button and answers a refused press with `CHANGED`. Nothing ships between rows (cadence `end`).

### GF-2 (seam; sibling: D63 `legendary_defenders` and `LegendaryScreenTests`)

- **Goal.** The `feeding` subcommand, the list line, the hidden button, the notice, the help bullet and the player help sentence (D3, D4, D5a, D5b).
- **Files.** Production: `pokewalker/bot/gyms.py`, `pokewalker/bot/admin_channels.py`. Docs (outside the seam's 2-file production limit, per D5): `content/help.md` (lines 43 and 109). Tests: the new file and the GF-2 lines of §2.1.
- **Tests, in order.**
  1. `FeedingScreenTests.test_holder_view_shows_feed_only_while_on`: off gives exactly `{'Recall', 'Rewards', 'Back'}`; on adds `Feed Razz Berry`.
  2. `FeedingScreenTests.test_feed_press_while_off_shows_notice_and_spends_nothing`: open the view while on, turn off, click `gym_feed`: the description contains "Gym feeding is turned off in this server.", there is no Feed button and `snapshot()` is unchanged.
  3. `FeedingAdminTests.test_feeding_command_sets_audits_and_lists`: list says `Berry feeding: off` on a fresh guild; `on` replies "Gym berry feeding is now on in this server." and stores 1; list says `Berry feeding: on`; `off` replies "Gym berry feeding is now off in this server." and stores 0; `mod_audit` holds `gym_feeding_on` then `gym_feeding_off` with the stripped reasons; `gym_legendary_defenders` is untouched.
  4. `FeedingAdminTests.test_feeding_command_refusals_change_nothing`: first assert the subcommand exists; a blank reason replies "A reason is required."; without Manage Server the reply names Manage Server; `guilds` and `mod_audit` are unchanged.
  5. `FeedingAdminTests.test_feeding_command_creates_a_missing_guild_row`: on a guild with no row, `on` leaves a row with 1 and one audit row; other guilds keep their values.
- **Accept.** The five tests exist and pass; the GF-2 lines of §2.1 are done; `sha256sum content/help.md` equals the new pin (`951dadc85afd46c85f79d702d243c80ee50757160d8845512528590066290612` with D5a and D5b applied verbatim to the file at 406beaf, computed in the session scratchpad 2026-11-26; if the owner changes the D5b wording at G-A, recompute once); `grep -c $'\r' content/help.md` prints 0; `git diff --name-only` lists only this brief's files; the Verify command exits 0.
- **Verify.** `PATH=$PWD/.venv/bin:$PATH bash -c 'for m in gym_feeding_setting gym_screens gym_feed gym_legendary_setting gyms admin_channels readme client_lifecycle; do python -m unittest discover -s tests -p "test_$m.py" || exit 1; done' && git -c core.whitespace=cr-at-eol diff --check HEAD`
- **Stop if.** A help page passes 4,096 units; a third production file is needed; a test outside §2.1 fails.

### G-F (coordinator, then owner)

- **Coordinator.** Independent integration review GO over `git diff main..<candidate>`, then the §3.3 final command once on the staged candidate; record the `Tests:` line in the Status cell. `Verification: phase=final; scope=full; coverage=test_cmd (guard, unit, contract); receipt=Tests: tree <tree> test_cmd PASS; boundary=feature`.
- **Owner.** Each §3.4 effect separately. Suggested smoke after deploy and sync: `gyms list` says on in an old server and off in a newly added one, where the holder sees no Feed button; `feeding on` brings it back.

## 6. Risks and rollback

- **An existing server silently loses feeding.** The main failure mode; GF-1 test 1 pins it.
- **Schema rollback.** After 0036 the deploy script cannot restart the previous release (`deploy/deploy.sh:136-146` exits 50 when `user_version` exceeds that release's migration count); recovery is the pre-deploy snapshot. This holds for every migration here; there are no down-migrations.
