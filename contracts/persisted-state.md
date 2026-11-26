# Contract: persisted state (C3)

ARENA-14: guild-target `mod_audit` actions `arena_on` / `arena_off` commit
atomically with `guilds.arena_enabled`, recording the actor, guild target,
stripped nonempty reason and Walker.clock time; no schema change.

## M4.4 share reservation (additive)
Migration 0010 adds nullable profiles.last_share_at REAL, preserving existing rows.
It stores the UTC epoch time of the latest committed share reservation, not proof
of Discord delivery. A reservation requires an owned Pokemon of the session profile,
current sharing enabled, no share ban, channel permissions, and at least 60 seconds
since the prior reservation. It updates the timestamp under the owner-bearing
share:<session_id>:<revision> receipt (action share), atomically with session revision.
Refusal/rollback spends nothing. Failed, interrupted or indeterminate delivery after
commit spends the minute; receipt replay never retries the public send. No outbox or
delivery guarantee is introduced. Older binaries refuse the newer schema; rollback
requires a compatible backup. Producer: share handler/migration; consumers: sharing
screens and rate limiting. Tests: tests/test_share.py.

## M4.3 guild sharing and reset (additive)
Migration 0009 adds guilds.sharing INTEGER NOT NULL DEFAULT 1, constrained to 0/1,
and rebuilds mod_audit to admit user/channel/guild targets, preserving every
existing column value and audit_id. Sharing updates and guild-target audits commit
together. Reset uses the existing marker/receipt schema; run_marker now resolves
the current profile for reset as well as delete/opt_out after its authorization
callback inside the writer job. Existing explicitly supplied profile IDs retain
their meaning. Target lookups are scoped by guild and user; deletion cascades
profile-owned state, retaining restrictions, opt-outs and prior audit.
This is an additive schema migration with unchanged marker format;
older applications cannot open the newer schema version. Producers: WalkerAdmin,
deletion and migration 0009; consumers: sharing screens and startup replay.
Tests: test_admin_reset_sharing.py and deletion/replay/storage regressions.

## M4.2 member restrictions (additive)
Member moderation upserts the existing `(guild_id,user_id)` restriction row and
inserts its user-targeted audit in one writer transaction, including without a
profile. Pause sets paused=1 and a UTC epoch deadline or NULL; resume sets paused=0
and clears the deadline. Exclude/include and share-ban/share-unban change only
their independent flag. Audit stores guild, actor, target, action (the subcommand
name), stripped reason and UTC epoch time. Failure rolls back both effects.
Status/log use writer-serialized reads to avoid exposing uncommitted changes.
The owner-approved status correction sums `step_events.discarded_words` for the
current profile within inclusive `[now-3600, now]` only when reason is `minimum`,
`cooldown`, `minute_cap`, `duplicate` or `credited`. `credited` can include partial
repeat/message-cap discards. Paused and missing-timestamp discards do not count.
Each discarded word counts as one discarded base step without a multiplier;
persisted events and credited-step calculations are unchanged.
No inventory, Candy, Pokémon or Stardust mutation or migration is introduced;
existing deletion retention and timed-pause expiry rules remain unchanged.
Producers: bot/mod.py; consumers: existing restriction checks and moderators.
Tests: tests/test_mod.py. Compatibility is additive; rollback removes commands.

## Purpose
Own the SQLite boundary required by D10, D20, D28 and ADR 0001 item 4.
This is a new boundary with no existing persisted application databases to migrate.

## Producers
- `pokewalker/db`: startup, ordered migrations, one transaction-owning writer, receipts.

## Consumers
- Profile, counting, encounter, catching and UI services; the bot lifecycle.

## Invariants
- `await open_db(path, allow_unpatched=False)` returns an aiosqlite write connection
  in autocommit mode, with row-name access. It refuses unpatched SQLite before opening
  a file; an explicit development override logs a WARNING. Patched versions are
  >= 3.51.3, 3.50.7 through 3.50.x, or 3.44.6 through 3.44.x.
  These ranges were checked against SQLite's [WAL-reset notes](https://www.sqlite.org/wal.html#walresetbug)
  and [3.51.3 release](https://www.sqlite.org/releaselog/3_51_3.html) on 2026-11-04.
- Write connections use WAL, FULL synchronous, secure deletion, foreign keys and
  a 5000 ms busy timeout. D74: `open_db` sets `auto_vacuum=INCREMENTAL` before WAL, so a
  new database file is created in incremental auto-vacuum mode (an existing file keeps its
  mode until `python -m pokewalker migrate` converts it), and sets `journal_size_limit` to
  64 MiB so the WAL file shrinks after checkpoints. `await open_reader(path)` opens a separate `mode=ro`
  connection for screens; it never runs migrations or changes persistent settings.
- Numbered SQL migrations and their `user_version` advance atomically, once, in order.
  A database newer than this application or a gap in migration numbering is refused.
- `Writer(conn)` exclusively owns that write connection. `await writer.run(fn)` queues
  an async `fn(conn)` inside BEGIN IMMEDIATE / COMMIT. A failure rolls back before
  the next job. `await writer.close()` stops admission and drains admitted jobs;
  the lifecycle then closes the connections. Cancelling a waiting caller does not
  cancel an admitted transaction. Jobs must not commit/rollback or recursively queue
  another job; compose helpers on the supplied connection instead.
- If rollback itself fails, the writer stops admission, attempts to close the
  compromised connection and fails the current and all queued jobs with that rollback error,
  chained to the original job error. Later admissions are refused with the stored
  failure as their cause. `close()` still terminates; that connection is never reused.
- `await writer.abort()` stops admission, cancels the worker, rolls back an active
  transaction, and fails queued callers without running them. It is idempotent;
  a deadline-aborted drain is a failure, not successful write completion. This
  additive lifecycle API is reserved for shutdown failure recovery (M1.2).
- `await with_receipt(conn, key, action, compute)` requires an active writer transaction.
  `await compute(conn)` returns `(result, ledger_lines)`. The result is a JSON value;
  each line has `profile_id`, `resource`, `delta`, `reason` and optional `resource_id`.
  The helper stores the result and ordered ledger lines atomically with the mutation.
  Replaying a key returns its saved JSON result without invoking compute. Reusing a
  key for a different action is refused. Receipt errors roll back the enclosing job.
- Profile IDs are random UUID4 strings generated by enrollment, never reused. Profile
  deletion and restore replay use the external D28 deletion marker log; SQL alone
  cannot prove historical non-reuse. `(guild_id,user_id)` is unique. Discord IDs are
  decimal text; timestamps are UTC epoch seconds. No content or interaction tokens.
- Server/user restrictions survive profile deletion and are keyed by `(guild_id,user_id)`.
  Pause, exclusion and share ban are independent. Audit targets are users or channels.
- Encounter, find and companion meters are nonnegative integer hundredths (`*_meter_c`).
  Balances and quantities are nonnegative integers. Unresolved encounters are exactly
  `queued` and `revealed`, with at most three per profile, enforced on insert and update.
  Frozen rolls and content versions are retained for Pokemon, and for encounters only
  while the encounter row exists (D74 cleanup deletes finished encounters).
- Catch attempt `(encounter_id,ordinal)` and Pokemon `source_encounter_id` are unique.
  Terminal encounters retain nullable `acknowledged_at` for M1.9 recovery until D74
  cleanup deletes them.
- Receipt keys are unique; ledger `(receipt_key,line_key)` is unique and stores signed
  integer deltas. Ledger lines reference a profile and disappear with its deletion.
  D74: throw, Run, auto-research and gym battle receipts, and a pruned Arena run's
  fight/use/heal receipts, also disappear through cleanup, with their ledger lines.
  The account-deletion service must also remove receipts holding that profile's data.
- Sessions belong to a server/user and may have no profile during onboarding.

## Schema v1
The authoritative column definitions, defaults, foreign keys, CHECK constraints and
indexes are in `pokewalker/db/migrations/0001_core.sql`. Tables: guilds, guild_channels,
profiles, restrictions, mod_audit, step_events, encounters, catch_attempts, pokemon,
inventory, candy, pokedex, reactions, action_receipts, resource_ledger and sessions.
Profile-owned records cascade on deletion; restrictions and moderation audit do not.
Deleting a companion Pokemon clears the companion reference.

## Compatibility
New additive boundary. Later schema changes use a new numbered migration; deployed
migrations are immutable. Backward schema downgrades are refused. Restore a compatible
backup for rollback; never decrement user_version on a live database.

## M1.4 profile service (additive)
`services.profiles` produces detached profile/channel dicts (or None), immutable
`Restrictions`, and integer queue sizes for later commands/counting/catching.
`get_profile(conn,guild_id,user_id)` is guild-scoped. `channel_policy` uses the
parent channel whenever supplied, including when the parent has no policy.
`restrictions` reads independent flags on every call: indefinite pause has no end;
a timed pause is inactive at/after its UTC expiry. The returned expiry is an aware
UTC datetime or None; expiry reads do not mutate stored flags. Missing rows mean
all restrictions false. `queue_size` counts only queued and revealed encounters.

`enroll(conn,guild_id,user_id,starter_species_id,content,rng,now)` runs inside the
caller's writer transaction. `now` must be timezone-aware; `content` is the verified
artifact dict with 27 starters. Exclusion is checked before receipt replay. Receipt
`enroll:<guild>:<user>` atomically creates a UUID4 profile, default route, non-shiny
favorited level-10 starter with independently rolled 10–15 IVs and species gender,
companion assignment, 30 Poké Balls, 5 Razz Berries, seen/caught dex entry, and the
first generated queued encounter. The kit produces two item ledger entries.
It rejects a non-starter or an existing profile without that receipt. Replays return
the saved profile without new grants or rolls. Frozen content versions are SHA256
of UTF-8 JSON with sorted keys and compact separators (the loaded artifact's
semantic content, distinct from the manifest's raw-byte artifact hash).
Account deletion must remove its enrollment receipt as already required above;
otherwise replay returns the original saved result. Re-enrollment after account
deletion generates fresh UUID4 identifiers; restrictions remain keyed by user.
No schema change or migration is introduced. Tests in `tests/test_profiles.py`
cover these service contracts and enrollment rollback when generation fails.

## M1.4b reaction reconciliation (additive)
Migration `0002_reaction_encounter.sql` adds nullable, unique `encounter_id`, a
foreign key to encounters with cascade deletion. New producers supply it; existing
rows retain NULL rather than guessing an encounter association. A NULL
`encounter_id` is not legacy-only: D74 cleanup detaches a row (sets it NULL) when it
deletes the row's encounter. Pending legacy and detached rows remain reconcilable by
their saved message ID. Migration 0001 is unchanged.

`ReactionService(bot).reconcile_reaction(encounter_id)` reads the row's stored text
message ID and delegates to `reconcile_message(message_id)` (D74). Each reaction is
serialized through an in-process lock keyed by that message ID and re-read after
acquiring it. Database reads and
compare-and-set writes use the single writer; Discord I/O happens outside its
transactions. Calling the reconciler from a writer job is rejected. Adds require
the guild/channel react policy (thread parent policy applies), desired add and
actual none. Actual becomes added only if desired and revision still match.
Desired remove always deletes the bot's own reaction, including when actual is
none; success or HTTP 404 retires the reaction row. Other Discord errors preserve
the row and encounter; permission errors warn once per channel per service. D74
cleanup never deletes a reaction row: when it deletes the encounter it detaches the row
instead, which stays pending until the row is retired.
`startup_sweep()` reconciles pending removes and incomplete adds, including legacy
rows. Completed removals produce no further Discord calls. This boundary changes
no encounter state and never stores message content or credentials.
M1.6 adds `reconcile_message(message_id)` for saved legacy rows without an encounter
coordinate. It shares the same writer guard, locks and reconciliation logic. D74: every
caller holding a stored row's message ID (`/walker` open, `startup_sweep`) calls
`reconcile_message`; the message handler keeps calling `reconcile_reaction`; D28
`remove_own` locks by the stored message ID too, so add/remove always share one lock,
the message lock, whether or not cleanup has detached the row.

## Verification
M1.5 adds no migration: the existing `(profile_id,created_at)` step-event index
supports accepted rolling history. Step events, all meter changes, frozen encounter
rolls and their optional pending reaction row commit in one writer job per message.
The M1.5 producer supplies the M1.4b `encounter_id` foreign key; reaction I/O follows
commit. C2 documents its additive credit and Gateway interfaces.

`python -m unittest discover -s tests -p "test_db.py"` exercises version boundaries,
pragmas, migration atomicity/idempotence, serialized transactions across awaits,
rollback, read-only screens, receipt replay/rollback, uniqueness, queue constraints,
integer meters, deletion scope and absence of deleted fixture bytes after checkpoint
and a fresh SQLite backup. This does not qualify host encryption or backup retention.

## M1.7 reveal and Run (additive)
M1.7 uses the existing `pokedex.pokemon_id` column as the species key required by
D15: regional forms and gender varieties map through C1's `species_id` before the
seen upsert. Its legacy column name does not mean an encounter variety ID. Existing
starter enrollment selects only base starters, whose Pokemon and species IDs agree;
later catch/evolution producers must apply the same species mapping. Reveal inserts
`seen_at` only when absent and never removes or replaces existing seen/caught dates.
Run's failed owner/exclusion/state/revision guards write no encounter or receipt;
success and its receipt commit together in the caller's writer transaction. Terminal
state reads include the Pokemon linked by `source_encounter_id` when caught.
This adds no migration and preserves all existing rows and receipt compatibility.

## M1.8 catching (additive)
`services.catching.throw(conn, encounter_id, session, expected_revision, rng, now,
content=verified_artifact, guaranteed=False)` composes inside the caller's active
writer transaction. `now` is UTC epoch seconds. Content supplies the frozen variety's
species/family and authored catch rewards; no upstream I/O occurs. It returns an
immutable detached `CatchResult(status, encounter, pokemon, candy, stardust)`.
The encounter and optional Pokemon snapshots are read-only mappings.
`CatchResult.pokemon` is None for a new catch.
`current_result(conn, encounter)` provides an authorized caller with a detached
persisted outcome dictionary, including the original caught rewards for render reuse.
Callers must validate encounter ownership before using this internal service seam.
Unauthorized ownership raises ValueError without disclosing another profile's encounter. Exclusion,
stale revision, non-revealed state, full storage without a confirmed storage warning
and missing selected items spend nothing; terminal state returns its persisted result and catch rewards. A stale
revealed result describes current state without repeating an attempt.

Each accepted throw consumes one selected ball and at most one selected berry,
clears berry selection, and increments attempt ordinal and encounter revision once.
`throw:<encounter_id>:<ordinal>` identifies its receipt. The unique attempt, signed
item ledger deltas, outcome, species caught date, family Candy
and Stardust reward deltas commit together. Rewards use C1's catch_candy/stardust;
Pinap doubles Candy and Silver Pinap floors 7b/3. A successful catch is pending (Q22);
its one row (frozen rolls, content version, not favorited, `caught_at=resolved_at`)
is written later, manually by Done/Upgrade (owned) or Send (`sent`), or by the
M6.8x sweep (`sent`). Capacity counts only owned Pokemon.
Guaranteed throws require the selected Master Ball, store probability 1 and success,
and draw neither capture nor flee RNG. Ordinary throws cannot spend a Master Ball.
No schema change or migration is required; pre-M6.8u receipts and stored results
stay valid, never pending.
`tests/test_catching.py` exercises guards, races, uniqueness, rollback and rewards.

## M1.9 terminal acknowledgment (additive)
M1.9 uses the existing nullable `encounters.acknowledged_at`: caught/fled/ran
transitions leave it NULL. An authorized `ack` (Done, post-send Done, Upgrade) or
`research.auto_send` — which sends and acknowledges in the sweep's transaction,
no session — sets it once. Recovery shows the linked Pokémon row, or the pending
encounter when no row exists, and joins the successful `catch_attempts.receipt_key` to
`resource_ledger` catch_reward lines for Candy/Stardust, scoped to the same profile.
Pre-M6.8u throw receipts keep the Pokémon UID; later ones hold none. No receipt/schema
migration is needed. D74: recovery of an unacknowledged result lasts one day for
fled/ran and for catches already stored or sent (cleanup then deletes the encounter);
a catch waiting for storage (no Pokemon row) stays recoverable until handled. `ack` on a
selected encounter that no longer exists is treated as already acknowledged and
returns home. Done stores a pending catch with `caught_at=resolved_at`,
acknowledges and saves session selection/revision in one writer transaction.
Upgrade includes its capacity expansion in that same transaction.
Send on a pending catch writes its `sent` row, Candy, ledger line and receipt in
one transaction (M6.8r); its Done (`ack`) then acknowledges.

## Change policy
Requirements D10/D20/D28 and ADR 0001 govern changes. Alter schema only through an
intentional contract revision, contract tests and a migration; preserve saved rolls.

## M2.2a receipt ownership (additive)
`with_receipt(conn, key, action, compute, *, profile_id=None)` stores the supplied
owner on insertion; replay still returns the saved result without computing or
changing ownership. Every receipt for a profile action carries that profile's ID
and cascades when the profile is deleted, including enrollment, Throw and Run.
Enrollment attaches ownership after its compute creates the profile, in the same
writer transaction. Process receipts (`reset:<marker_id>` audit dedupe and
`restart:*`) carry NULL and hold no player data beyond marker-log IDs.

Migration `0003_receipt_owner.sql` adds the nullable foreign key and owner index,
then backfills legacy receipts by ledger, encounter key, or enrollment key, in that
order. Unattributable legacy enroll/throw/run receipts are deleted; any other
unattributable action aborts the entire migration. Receipt keys and saved results
are unchanged. Older application versions refuse this newer schema; rollback
requires a compatible backup, never decrementing the live schema version.

## M2.2 research send (additive)
M6.8k adds migration `0017_storage_overflow.sql`: nullable `profiles.overflow_uid`
references `pokemon(pokemon_uid)` with `ON DELETE SET NULL`. The column is unused
since Q22 and always NULL. Pending means a caught, unacknowledged encounter with
no Pokémon row linked by `source_encounter_id`; existing stored catches are not pending.

`services.research.protected_reason(identity,pokemon,profile)` returns the first
applicable deployed, favorite, companion, shiny or legendary_or_mythical protection, else
None. `candidates(conn,profile_id,content,offset)` returns five owned rows with
their identities and protection reasons, plus the owned total. `send(conn,session,
picks,preview,now,content)` requires an active writer transaction; picks are UID /
revision pairs bound at display/selection and checked at review, with a UUID
preview ID and 120-second expiry in session selection. Review never silently
refreshes a selected revision. The send service returns a detached JSON result
with status sent or changed.
Owner/guild and exclusion are checked before receipt replay. Missing/changed rows,
revisions, expired reviews, empty/duplicate/over-20 batches or protected picks
return changed without any mutation or receipt. Only a single reviewed pick with
the explicit unlock flag may bypass shiny/Legendary/Mythical protection; deployed
Pokemon, favorites and the companion cannot be bypassed. Every candidate is checked before writing.
Success atomically marks each pick sent, increments its revision, adds one Candy
to its artifact family and a research_send ledger line, and stores owner-bearing
receipt research:<preview UUID> with action research. `send_pending` uses the same
owner-bearing receipt and inserts its row as sent, never owned. Stardust and the Pokédex
remain unchanged. Authorized receipt replay returns the original outcome even
after expiry or restart. Existing owned-only storage/capacity queries exclude sent
rows. No schema, content format or prior receipt changes are required.

M6.8r pending send: `send_pending(conn,profile_id,encounter,key,content)` requires
an active writer transaction. It copies the caught encounter into a new UUID Pokemon
row with state sent, revision 1 and caught_at equal to resolved_at, grants one family
Candy and writes one research_send ledger line atomically with the research receipt.
It returns `{status: sent, count: 1, candy: {<family ID string>: 1}, stardust: 0}`;
the same key replays that result without another row or credit.
`send_pending_reviewed(conn,session,picks,preview,now,content)` checks the current
profile owner, exclusion and saved preview/picks exactly as send, then replays an
owner-matching research receipt before expiry or pending checks. For a new send,
picks must equal `[["pending:<encounter_id>", encounters.revision]]` for that
profile's caught, unacknowledged encounter with no source Pokemon row. Shiny or
Legendary/Mythical encounters require saved single and preview unlocked. A refused
guard returns changed without writes. Success delegates to send_pending with key
research:<preview UUID>. This additive service has no caller until M6.8t/M6.8x;
existing send, receipts, rows and owned-only queries are unchanged. Tests: test_research.

M6.8x auto-send: `research.auto_send(conn,now,content)` scans caught encounters with
NULL acknowledged_at, no Pokemon row with the same source_encounter_id, shiny=0
and resolved_at+900<=now. It joins profiles for the guild/user owner, skips excluded
profiles (retrying next tick) and exempts Legendary/Mythical species forever.
Each eligible catch delegates to send_pending with receipt
research:auto:<encounter_id>, action research and the profile owner; its encounter
is acknowledged at now in the same writer transaction. It returns the sent count,
reads no clock, needs no session and sends no notice. A failed tick rolls back and
retries next tick; the first tick after restart catches up. Tests: test_research,
test_raids. Existing stored or acknowledged catches are never swept.

M7.7a adds `deployed` when `pokemon.gym_deployment_id` is non-null, ahead of all
other protections. A deployed pick returns changed for the entire send, including
an explicitly unlocked single; no Pokemon, Candy, ledger or receipt is changed.
Recall clears this protection; other protections and revision checks still apply.

## M2.3 power-up (additive)
`services.powerup.balances(conn, profile_id)` returns Stardust and Candy keyed by
integer family ID. `quote(conn, profile_id, pokemon_uid, content, multipliers)`
returns current hidden `level_x2`, canonical `cp_before`/`cp_after`, family ID,
costs and available balances, `at_cap` and `affordable`; absent owned rows return
None. Prices use the current hidden level in C4's lower-inclusive,
upper-exclusive bands. At 80, CP after and both costs are None and affordable is
false. No level is displayed to users.
`power_up(conn, session, pokemon_uid, expected_revision, content, multipliers)`
requires the caller's writer transaction. It rechecks guild/user/profile ownership,
exclusion, owned state, revision, cap and affordability. Refusals return status
stale, excluded, at_cap or insufficient with current owned Pokemon (or None),
without writes or receipts. Authorized duplicates return the owner-bearing
`powerup:<uid>:<expected_revision>` receipt (action powerup). Success returns
powered_up and the updated Pokemon, increments hidden level and revision by one,
debits family Candy and universal Stardust, and writes two negative powerup ledger
lines atomically. IVs, shiny, gender and other instance fields remain unchanged.
No schema or prior receipt formats change; C3 receipts remain compatible.

## M2.6 milestone inbox (additive)
D59 is produced by the catch job and consumed by private Walker rewards screens.
`services.milestones.due(caught_species_ids, earned_ids, content)` is pure and
returns `(milestone_id, lines)` pairs with resource/resource_id/quantity lines.
IDs are category:key: percent for pokedex, generation for starter_trios/regions/
mythical_sets, authored id for legendary_groups/extra_bundle_lines, species_id
for ultra_beast_first_catches, family_id for evolution_lines, and `all` for
all_starters/all_legendaries/all_mythicals or `first` for first flags.
Only caught installed species count; percentage thresholds round up using the
installed species total. Existing earned IDs remain earned across content changes.
`check_and_award(conn, profile_id, content, now)` requires the catch writer's
transaction: unique `(profile_id,milestone_id)` awards and all corresponding inbox
lines commit together. Enrollment does not trigger an award. Evolution-line
rewards and extra difficulty bundles are independent one-time milestones.
`claim(conn, session, now)` checks persisted session/profile/guild/user ownership
and exclusion inside the writer transaction before replay. Refusals return stale
or excluded without mutation. Success returns claimed with moved quantities by
resource and writes owner-bearing `claim:<session_id>:<revision>` receipts and
positive milestone_claim ledger lines. Inbox resources are item, stardust, candy,
or arena_ticket. Arena Tickets credit arena_tickets in full using resource_id as
the tier, without a storage cap or bag/pocket checks, and record arena_ticket /
<tier> / +quantity / milestone_claim ledger lines. Ordinary claims retain exactly
the item, stardust, candy moved keys; arena_ticket is added only for ticket rows.
Stardust and family Candy move fully;
ordinary items fill the shared 250-unit bag excluding master_ball/shiny_lure.
Each rare pocket holds one; blocked quantities stay in the inbox unchanged.
Remaining rows decrement by exactly the credited amount and delete only at zero.
`waiting(conn, profile_id)` totals remaining quantities by resource for rendering.
`pending_count(conn, profile_id)` counts distinct milestones with any remaining
reward; Home labels this unit as milestones, so a partial claim still counts one.
Owner-approved screen amendment (2026-11-04): the private reward inbox lists each
milestone with remaining rewards by readable name, bundle tier when present, and
exact remaining item, Stardust, or family-Candy quantities. After Claim, the result
lists milestones and quantities moved during that invocation and milestones still
waiting, including partial movement when the bag or a rare pocket is full. The
screen derives movement from the before/after inbox rows around the existing claim
operation; claim mutation, owner-bearing receipts, and replay semantics do not change.
Both lists are capped at 15 milestone lines with a remaining-count indicator, within
Discord embed limits. Producers: milestone screen and content artifact; consumer:
private Walker reward inbox. Tests: tests/test_milestones.py.
Migration 0004 adds profile-cascading milestone_awards and inbox_items, preserving
existing data/receipts. Older binaries refuse the newer schema; rollback requires
a compatible backup, never a live schema-version decrement.

## M3.1 finds and bag grants (additive)
Migration 0005 adds `finds`: integer primary key find_id, profile_id referencing
profiles with cascade deletion, message_id, item_id, positive integer quantity,
outcome in granted/overflow/duplicate_rare/stardust, and UTC created_at. Index
`(profile_id,created_at)` supports the rolling hour. Existing rows and receipts
are preserved; older binaries refuse the new schema. Rollback restores a backup.

`services.items.bag_units(conn, profile_id)` sums ordinary inventory quantities,
excluding master_ball/shiny_lure. `grant(conn, profile_id, item_id, quantity)`
requires a writer transaction and returns `(outcome, stardust_delta)`. Quantity
must be a positive integer, and rare packs must contain exactly one. Rare items
fill a separate max-one pocket regardless of the 250-unit ordinary bag; a held
duplicate grants 500 Stardust instead. An ordinary pack fits wholly or grants
10 Stardust without any items. A stardust row grants its quantity without bag
units. These conversions are only for finds and check-in; milestone Claim keeps
its lossless inbox behavior and never calls grant. `roll_find(rng)` selects one
whole authored `find_table.json` row using its 9,750 relative weights, no rerolls.
Each find stores its selected item/quantity and actual outcome with an owner-
bearing `find:<message_id>` receipt (action find). Its positive item or Stardust
ledger line uses reason find, find_overflow or find_duplicate_rare respectively.
`recent_finds(conn, profile_id)` returns the last three detached rows ordered by
created_at descending, then find_id descending, only for that profile.

## M3.3 item conversion (additive)
D61's `services.items.convert(conn, session, item_id, quantity)` requires the writer
transaction and verifies persisted session ownership, profile and current exclusion
before replay or mutation. Only positive integer quantities of held inventory items
in C4's v1 conversion_rates table may convert; inbox rows are never debited.
Invalid/foreign/excluded requests return refused/stale/excluded status; insufficient
held quantity returns changed. These refusals write no receipt or resource change.
Success atomically debits inventory, credits rate times quantity Stardust, and writes
negative item and positive Stardust ledger lines with reason convert, using the
owner-bearing `convert:<session_id>:<revision>` receipt (action convert). It returns
`{item, quantity, stardust}`; authorized receipt replay returns that saved result even
after inventory changes or a restart. Existing schema and receipt formats remain
compatible. Producers are the conversion service; consumers are C5 bag handlers.

## M3.4 Shiny Lure (owner amendment 2026-11-04)
Migration 0006 is immutable historical time-window storage. Migration 0007 rebuilds
active_effects preserving every effect ID, profile, kind, starts_at, expires_at and
receipt_key, adds integer remaining_encounters constrained to 0..10, and indexes
(profile_id,remaining_encounters), with a partial unique index allowing at most one
positive counter per profile. New effects have NULL expires_at and ten charges.
Only the latest legacy activation per profile may retain charges, and only when
unexpired at migration time: max(0,10 - count of persisted encounters with that
lure_id). Latest means descending starts_at, then insertion order for ties. All
earlier effects and all expired effects receive zero, so a backward wall-clock
change cannot revive earlier activations alongside the latest. Encounters were retained
for the profile lifetime when this migration was written (D74 cleanup now deletes
finished encounters), so this uses durable consumption evidence without inventing
historical counts. Exhausted/expired effects never revive. Old receipts, inventory
and frozen encounters are unchanged; legacy receipt replay still returns its original
historical result. This intentionally breaks time-window behavior and the activation
result shape for new receipts. Rollback restores a compatible backup; older binaries
refuse the newer schema. Producers are migrations, item activation and stepping;
consumers are Bag, receipt readers and encounter generation.

`services.items.active_lure(conn, profile_id)` returns the effect ID or None
using remaining_encounters > 0, independent of wall-clock or message time.
`activate_lure(conn, session, now)` requires a
writer transaction and rechecks durable profile/session/guild/user ownership and
exclusion before receipt replay. Invalid ownership returns stale; exclusion returns
excluded. Inside the owner-bearing lure:<session_id>:<revision> receipt (action
lure), an existing effect with remaining_encounters > 0 returns already_active, otherwise
an empty pocket returns missing. Neither refusal consumes an item. Success returns
the effect dict and atomically consumes one shiny_lure, inserts ten remaining encounters, and
records one item delta -1 with reason lure_activate. Replays return the same result
without resetting its current counter. Each minted encounter decrements once inside
the stepping transaction; rollback and message deduplication preserve charges.
One held plus one active is permitted; duplicate finds still convert
to 500 Stardust. Producers are the item service and stepping; consumers are Bag and
encounter storage. Tests: tests/test_lure.py and tests/test_stepping.py.

## M4.1a write-ahead marker log (additive)
`services.marker_log` produces the external D28 JSON-lines log; deletion, startup
replay and restore consume it. No SQLite schema or existing caller changes.
`append_marker(path,kind,guild_id,user_id,now,*,profile_id=None,actor_id=None,
reason=None,marker_id=None)` returns its UUID4-bearing dict; kinds are delete/opt_out/opt_in/reset.
An optional pre-generated UUID4 lets the deletion job retain its identity even if
the append writes a full record but fsync fails. Omitted IDs are generated as before.
`append_void(path,marker_id,now)` invalidates that marker regardless of log position.
Both synchronous operations flush and fsync before returning, and first repair an
unterminated tail by truncating after the last newline, fsyncing and logging its
dropped byte count. They require an existing log; `create_empty(path)` exclusively
creates and fsyncs it (and the directory on POSIX), never truncating an existing log.
Guild/user/actor IDs are decimal text, optional profile IDs/reasons are text, and `at` is finite UTC
epoch seconds. Every unterminated final tail is uncommitted, even if valid JSON:
`fold` logs and ignores it, and the next append truncates it as described above.
For newline-terminated records, malformed/unknown records raise ValueError naming
their line; only an unparseable final line is logged and ignored. Filesystem failures
propagate. This corrects replay compatibility to match the owner-approved record
boundary: neither an unterminated marker nor an unterminated void has any effect.
`fold(path)` returns `(guild_id,user_id)` keys and `State` values: `delete_ids` is a
set of every non-null profile from valid delete/reset/opt_out markers; `opted_out`
is the last valid opt_out/opt_in boolean or None; `resets` is an ordered list of
dicts with marker_id/profile_id/actor_id/reason/at. Voids are collected before
folding, deletions accumulate, and receipts never determine replay validity.
This new file format is additive; no rotation, retention or old-format conversion
is introduced. Tests: tests/test_marker_log.py. Final feature qualification remains
separate from these focused file-format and durability checks.

## M4.1b deletion service (additive)
`services.deletion.run_marker(writer,path,authorize=None,**fields)` accepts the
`append_marker` fields except marker_id (generated by the job), and returns the
appended marker dict after commit. One writer
job awaits `authorize(conn)` when supplied; authorization refuses by raising, before
any marker or mutation. Before attempting append, the job retains a UUID4 identity;
it appends/fsyncs its marker, then applies its singleton state. Any BaseException
from append or application synchronously appends/fsyncs a void for that identity
before re-raising for rollback. A cancelled waiter never writes a void or cancels its job.
Writer abort during the job delivers cancellation into this handler. Commit failures
after the job returns leave a valid marker, the deletion-safe crash case for replay.
If void durability also fails, the job logs a critical recovery-required error,
stops writer admission, resolves queued callers without running them and terminates
with CancelledError chained to the void failure. This is an unresolved log failure,
not a durable cancellation: restart/replay may still apply the unvoided marker.
Operator recovery is required; the service never claims the log is safe to reuse.

M4.1 adds atomic current-profile selection: when `profile_id` is omitted for
`delete` or `opt_out`, `run_marker` looks up the current `(guild_id,user_id)` profile
inside that same writer job after authorization and before append. No profile
resolves to null. Explicit profile IDs, including explicit null, retain their
existing meaning; opt-in and reset are unchanged. Account commands consume this
additive behavior so queued enrollment cannot escape their deletion marker.

`apply(conn,states,*,replay=False)` requires an active writer transaction and accepts the
`{(guild_id,user_id): State}` mapping returned by `marker_log.fold`. It deletes exact
profile IDs with cascading rows/receipts, leaving restrictions and moderation audit.
D28 also redacts the deleted defender from other players' gym battle receipts and
session selections in that guild, including nested research `resume` selections.
Matching results retain their receipt key/owner, battle ID, terminal outcome,
attacker snapshots, survivors and claim, but set deployment_id and snapshot
deployment/defender/hours_held/defender_battle_hp to null and clear mixed-player
events (including gym_battles.events). Result/log renderers accept that redaction.
Stale view/party selections referencing the deleted deployment are invalidated.
Redaction and deletion share the transaction for delete, reset, opt-out and marker
replay, even when the marked profile is already absent. Other guilds, unrelated
results, later profile IDs and the D28/D60 raid participation exception are preserved.
This intentionally narrows immutable replay snapshots for privacy; replay of the
retained terminal receipt cannot simulate or reward another battle. No migration.
D74: that retained battle receipt exists for at most 2 days after the battle, and the
`gym_battles` row for at most 1 hour; redacting an already pruned row is a no-op.
EXG-20 adds weak in-memory deletion listeners, keyed by object identity (dict
subclasses need no hash). After each profile delete, inside the writer job,
`apply` notifies a snapshot of live listeners with `(guild_id, user_id)`.
The EX-Gift draft registry discards matching one-user drafts; queued sending
drafts become discard-pending and cannot send to a re-enrolled profile.
Rollback may discard a draft early; replay is harmless with no live drafts.
No persisted format, marker or caller change. Producers: deletion and replay;
consumer: the EX-Gift manager. Tests: test_deletion and test_admin_gift.

For each member, opted_out True inserts the minimal membership row if absent, False
removes it, and None preserves it. `opted_out(conn,guild_id,user_id)` returns a bool.
Each reset writes a user-targeted reset audit with its saved actor/reason/time under
NULL-owned `reset:<marker_id>` receipt, action reset. Only audit insertion is deduped;
deletion and participation always apply even if that receipt exists. Live audit
constraint failures propagate, so run_marker voids and rolls back the whole reset.
Only explicit `replay=True` tolerates an audit insert refused by a SQLite integrity
constraint: it logs and skips without losing deletion or blocking replay, and the
receipt records that audit attempt.

Migration 0008 adds `opt_outs(guild_id,user_id,created_at)` with a composite primary
key and no profile foreign key, plus `marker_log_init(id,at)` constrained to id=1
for M4.1c. Existing data is preserved; older binaries refuse the newer schema and
rollback requires a compatible backup. Opt-out insertion time is UTC epoch seconds;
an existing row's timestamp is retained. `Settings.marker_log_path` reads
POKEWALKER_MARKER_LOG, defaulting to the database's filename plus `.markers.jsonl`
beside it. It rejects the database path and its WAL/SHM/journal paths, including
existing file aliases. Producers are the deletion service/configuration; consumers
are account and moderator commands and startup replay. Tests: tests/test_deletion.py.

## M4.1c startup replay (additive)
`await services.deletion.replay_markers(writer,path)` runs on every bot startup,
after writer acquisition and before admission. In a writer job, a missing log with
no `marker_log_init` row is created and synced before recording id=1 and UTC epoch
time. A present log without that row records it (including restored older DBs);
an initialized DB with a missing log refuses startup with instructions to restore
the newest copy (D28). Initialization and filesystem failures propagate.
The existing `fold` corruption/tail rules apply. Each folded member gets one job
for exact-profile deletions and final participation, then one job per reset audit,
all through `apply(..., replay=True)`. Receipts only deduplicate audit insertion.
Audit constraint failures are logged and skipped; other failures refuse startup.
Interrupted replay is repeatable. Startup failure/cancellation drains the writer
and closes its connection without admitting events. Failed void durability still
requires operator recovery; automatic restart does not establish a safe log.
No schema or marker format changes. Producers: startup lifecycle and deletion;
consumers: account/moderation services and restored databases. Existing live-reset
audit strictness is unchanged. Tests: tests/test_replay.py and lifecycle regressions.

## M4.5a post-commit process observation (additive)
`Writer.run(fn, *, after_commit=None)` accepts an optional synchronous observer
of the detached job result. The writer calls it exactly once after COMMIT succeeds
and before resolving the waiter, including if that waiter has been cancelled.
It never calls the observer after a job/commit failure or rollback. Observers
perform bounded synchronous process-only bookkeeping; they cannot await or queue
writer jobs. Async observers are rejected before admission. Observer failures are
isolated from transaction outcome, emit only fixed privacy-safe diagnostic text,
and do not roll back committed work, fail its waiter or stop the writer.
Existing callers omit the argument and retain their previous behavior. Producers:
Writer; consumer: message aggregate counters. No schema/receipt format change.
Tests: test_db.py and message cancellation/commit/duplicate regressions.

## M6.8b persisted Pokemon forms (additive)
PLAN Q15 adds migration 0016: `pokemon.form_id` is nullable INTEGER, constrained
to NULL or a positive integer. NULL means the default form of `pokemon_id`;
all existing rows retain NULL and every other column value. Existing catch and
enrollment inserts leave it NULL. Evolution writes the target form from M6.8c.
`services.storage.identify(content,pokemon)` accepts dicts and SQLite rows,
including encounter rows without a form column. Missing/NULL forms retain the
existing first matching `pokemon_id` result (identities before evolution targets).
A non-NULL form matches both `pokemon_id` and `form_id`, including sprite selection.
Owned-Pokemon dicts include the nullable field; existing receipts are not rewritten.
Delete/reset cascades, receipt keys/replay and caller signatures are unchanged. Producers:
migration 0016 and, from M6.8c, evolution; consumers: storage, encounter/companion
screens and existing identity callers. Older binaries refuse the newer schema;
rollback requires a compatible backup. Tests: test_pokemon_forms.py and migration,
storage, evolution and walker regressions.

## M6.3a evolution transition (additive)
`services.evolution.options(content,pokemon)` returns unique source-identity recipes
whose gender is null or matches the stored gender. `quote(conn,profile_id,uid,edge_id,
content,multipliers)` returns edge_id, target identity, cp_before/cp_after, candy_cost,
candy_have, item, item_have and affordable, or None for an unavailable owned recipe.
Target gender variety, source IVs and level determine preview CP; no writes occur.
`target(content,pokemon,edge)` resolves both ids in `to_identity_id`, then the
stored gender's target variety. Quotes and recipe labels share this resolver;
preview sprites use the resolved target's own pokemon_id and form_id.
`evolve(conn,session,uid,edge_id,expected_revision,content,multipliers,now)` requires
an active writer transaction. Owner and exclusion checks precede authorized replay of
`evolve:<uid>:<revision>` (action `evolve`); owned state, revision, recipe and costs
are then checked. Refusals return stale, excluded, invalid or insufficient without
writes. Success returns status evolved and the updated Pokemon, changes only its
pokemon_id, form_id (the target record's form) and revision, spends Candy and exactly
the selected recipe item, writes evolve ledger debits, upserts target species caught
and checks milestone awards.
All changes and the receipt commit or roll back together. Companion identity and
catch provenance remain unchanged; no Stardust charge, Candy refund or XP is granted.
Producer: evolution service; consumers: evolution screens and owned-Pokemon callers.
No migration or existing receipt changes. Tests: tests/test_evolution.py.


## M6.4a evolution-item grants, purchases and conversion (additive)
D21/D55/D61 and PLAN Q2 extend the item service without a schema change.
`resolve_item(rng, item_id, quantity, content)` resolves `evolution_item` uniformly
among distinct `content["evolution_items"]` ids, preserving quantity; with no kinds
it returns `("stardust", 100)`. Other items pass through. Finds use the resolver
before grant and persist the concrete kind in the find, receipt and item ledger.
`rate_for(item_id, content)` returns the authored conversion rate, or the generic
`evolution_item` rate for a retained kind, or None. `convert(..., content=None)`
retains existing callers; absent content adds no named kinds. Star Piece converts
for 50 and named evolution items for 100; the World Legendary Ticket is refused.
`buy_evolution_item(conn, session, kind, now, content)` requires the writer and
persisted session/profile ownership; stale or excluded requests cannot replay.
An authorized `buy:<session_id>:<revision>` receipt (action buy) returns its saved
`{item, quantity: 1, stardust}` result before kind, balance or capacity checks.
Only retained kinds may be purchased (`refused` otherwise), at evolution.json's
500-Stardust price (`insufficient` if short). Full ordinary bags return `bag_full`;
refusals spend nothing, grant nothing, write no receipt and never convert overflow.
Success debits the price, adds one ordinary unit and writes negative Stardust and
positive item ledger lines with reason buy atomically with its owner-bearing receipt.
Producers: item service; consumers: stepping and the subsequent bag/gym handlers.
Compatibility: the new apply_finds argument is wired to both existing callers;
no persisted data migration or receipt-format change. Tests: test_evolution_items,
test_conversion, test_finds and test_stepping. UI purchase wiring is M6.4b.

## M6.5a Star Piece count model (additive)
D35 and the owner-decided PLAN Q3 replace the research time window with ten
Stardust rewards. Migration 0011 rebuilds active_effects, preserving all existing
columns, rows and both lure indexes; kind admits shiny_lure and star_piece.
remaining_rewards is an integer NOT NULL DEFAULT 0 constrained to 0..10.
Lures require remaining_rewards=0; Star Pieces require remaining_encounters=0.
The partial unique active_effects_one_star_piece index permits at most one positive
reward counter per profile. The independent counters let both kinds coexist.
New Star Pieces have NULL expires_at and never expire by time. Older binaries
refuse the newer schema; rollback requires a compatible backup.

`services.items.active_star_piece(conn, profile_id)` returns the active effect ID
or None, filtering kind=star_piece and remaining_rewards>0.
`activate_star_piece(conn, session, now)` requires the caller's writer transaction,
checks durable session/profile/guild/user ownership and exclusion before replay,
and returns stale/excluded without mutation when invalid. Its owner-bearing
star_piece:<session_id>:<revision> receipt (action star_piece) returns the saved
result before active-effect or held-item checks. Inside compute, an active Star
Piece returns already_active; an empty inventory returns missing. These saved
refusals consume nothing. Success returns the effect dict, consumes one item,
inserts ten remaining_rewards and zero remaining_encounters, and records an item
delta -1 with reason star_piece_activate, atomically. New lure result dictionaries
also include remaining_rewards=0; historical receipts retain their original shape.

`boost(conn, profile_id, amount)` requires the granting writer transaction. When
active it decrements once and returns amount*3//2; otherwise it returns amount.
Only catch Stardust and find stardust bundles qualify. apply_finds boosts such a
bundle before grant, persisting the boosted quantity in find history and its
ledger; item bundles, overflow and duplicate conversions never spend a reward.
Grant rollback restores the counter, and receipt replay never invokes boost again.
At zero the effect ends and another activation may consume a held Star Piece.
Producer: migration/item service; consumers: finds and the subsequent catch/Bag
row M6.5b. Profile scope preserves guild isolation. Tests: test_star_piece,
test_lure, test_finds, test_db and test_receipt_owner.

## M6.6a profile capacity expansion (additive)
D44 and PLAN Q4 add migration 0012: profiles.storage_limit and bag_limit are
INTEGER NOT NULL DEFAULT 250, with integer-type CHECKs and inclusive bounds
250..1000. Existing profiles receive 250 for both; other state is preserved.
Older binaries refuse this schema; rollback requires a compatible backup.

`services.capacity.limits_for(conn, profile_id)` returns storage, bag_units and
the authored rare_pockets, scoped to that profile. Missing profiles raise ValueError.
`quote(conn, profile_id, kind)` accepts storage or bag and returns current, next,
price, max, at_cap and affordable. Next is capped at max; price is the flat authored
5000/2500 Stardust for +50, and affordable is false at cap. Invalid kinds raise
ValueError for quotes; expansion returns refused without mutation.
`expand(conn, session, kind, expected_limit, now)` requires an active writer
transaction and verifies durable session/profile/guild/user ownership and exclusion
before replay (stale/excluded return without mutation). The owner-bearing receipt
expand:<session_id>:<revision>, action expand, returns its saved result before
current-limit, cap or balance checks. Inside compute, stale (current differs from
the previewed expected_limit), at_cap, or insufficient are saved without charging.
Success atomically debits Stardust, adds 50 to the selected limit, and returns
limits_for's new limits. Ledger lines record stardust -price and capacity +50
(resource_id storage or bag), both with reason expand_storage or expand_bag.
Failure rolls back limits, currency, receipt and ledger together. Rare pockets and
the other guild's profile are unchanged. Producers: migration/capacity service;
consumers: subsequent M6.6b-e callers/screens. Existing receipts stay compatible.
Tests: test_capacity.py, test_db.py and test_receipt_owner.py.

## M6.6b catch and grant capacity (compatible correction)
Storage and bag capacity are `profiles.storage_limit` / `bag_limit`. Catching
refuses only when the owned count is at least that profile's storage limit without
a confirmed storage warning (`selection.storage_confirm` equals the encounter revision),
before spending a ball or berry. Exclusion, terminal/stale and raid expiry checks stay
first. A confirmed catch stays pending without a Pokemon row or any storage overflow.
Ordinary find/check-in packs use that profile's bag limit;
overflow still converts the whole pack to 10 Stardust, and rare pockets are unchanged.
Evolution-item purchases use the same profile bag limit and refuse full bags without
spending or conversion. Producers: catching and item services; consumers: catch,
passive finds, check-in and evolution-item purchases. Existing receipts and persisted
formats remain compatible; capacities are isolated by guild profile.
Tests: test_capacity.py and catching/finds/checkin/evolution_items/storage regressions.

## M6.6c Claim profile capacity (compatible correction)
Claim uses `services.items.bag_units(conn, profile_id)` for ordinary units and
`services.capacity.limits_for(conn, profile_id)['bag_units']` for the profile's
`bag_limit`. It moves only the quantity that fits, leaving the remainder in the
inbox without conversion or loss. Master Ball and Shiny Lure retain their authored
rare-pocket limits. Ownership, exclusion, receipt replay and atomic ledger behavior
are unchanged; another guild's profile is unaffected. Producer: milestone service;
consumer: the existing private Claim handler. No schema, receipt format or caller
signature changes. Tests: test_capacity.py and test_milestones.py.


## M6.7b route-unlock backfill (intentional v1.1 data migration)
D45 and owner-approved PLAN Q5 add immutable migration 0013. On the first open
of a pre-0013 database, each profile whose current route requires more than its
own lifetime `coalesce(sum(step_events.awarded_c),0)` is moved to Refreshing Field.
(This one-time backfill runs before migration 0034; afterwards the lifetime total is
`profiles.steps_total_c`, D74.)
Awards are integer hundredths, scoped by profile and therefore server (D10).
Refreshing Field and Noisy Forest are free; Rugged Road, Beautiful Beach,
Suburban Area, Dim Cave, Blue Lake and Volcano Path require 100000, 250000,
500000, 800000, 1200000 and 1800000 hundredths respectively. These ship-time
thresholds are copied deliberately into the migration and pinned to routes.json
by tests. At the exact threshold the current route is retained.

Only `profiles.route_id` changes: queued and revealed encounters keep every
frozen field, including their original route. Meters, items, receipts and all
other persisted values and schema remain unchanged. Running the SQL again
changes nothing; the ordered loader advances user_version to 13 atomically
and does not reapply it on reopen. No player notification is introduced.
Producer: migration 0013 through db.open_db; consumers: profile route selection
and future encounter minting. This deliberately changes locked existing route
choices without adding a schema or receipt format. Older binaries refuse the
newer version; rollback requires a compatible backup, never a version decrement.
Tests: test_route_unlocks.py, test_db.py, test_route.py and test_receipt_owner.py.


## M7.3 table-driven rare pockets (additive correction)
Rare kinds are the keys of `limits.rare_pockets` in `capacities.json`, captured
by `services.items.RARE` at import. These trusted release inputs include Master
Ball, Shiny Lure and World Legendary Ticket. All rare kinds are excluded from
ordinary bag units; their pockets remain separate from the profile bag limit.
Claim uses each rare kind's authored pocket cap, moving only what fits and
leaving the rest in the inbox without conversion or loss. A held World Legendary
Ticket blocks another ticket; two waiting tickets move one into an empty pocket.
Generic grants retain the one-per-rare-pack rule and duplicate-rare 500 Stardust
behavior; D60 ticket rewards use Claim, never the generic duplicate conversion.
The ticket has no conversion rate and cannot be converted. The bag renderer
consumes `items.RARE` and shows all three pockets. Producers: item and milestone
services; consumers: Claim and bag/conversion screens. Existing Master Ball and
Shiny Lure behavior, ownership, receipts and atomic ledger writes are unchanged.
No schema, signature or receipt format changes; existing rows remain readable.
Rollback to the old service would count tickets as ordinary inventory and must
therefore retain compatible rare-pocket handling. Tests: test_finds.py,
test_milestones.py and existing conversion/lure/capacity regressions.

## M7.4a gym schema and lifecycle (additive)
Requirements D10/D23/D24/D28/D30/D41 and approved PLAN Q7/Q10/Q13 add migration
0014, preserving existing rows. Gyms have a guild, unique guild-local name of
1..32 characters, UTC creation and optional retirement time. The authored
capacities.gyms.per_guild limit is 10 active gyms. Retired names remain reserved.
Deployments persist their original deployed_at and ends_at; tenure comes from
gym_income_table.tenure_seconds (28,800), never from process uptime. Composite
foreign keys bind each deployment and battle to the gym and profile in the same
guild. Partial unique indexes permit one active deployment per gym, profile and
Pokemon. Deleting a profile cascades its deployments, Pokemon and action receipts,
paying nothing. Battle defender references become NULL on deployment deletion.
Profiles gain nullable last_battle_at; Pokemon gain nullable gym_deployment_id.
SQL triggers abort state/level/species updates to deployed Pokemon and companion
assignment to any deployed Pokemon, including direct SQL bypasses of UI guards.

Producer: migration 0014 and services.gyms; consumers: future gym UI, admin,
income and battle services. Mutations require the caller's active writer
transaction. get_gym(conn,guild_id,gym_id) returns a detached row or None;
list_gyms(conn,guild_id) lists active gyms. create(conn,guild_id,name,now) returns
the created row or status invalid/duplicate/full. retire(conn,guild_id,gym_id,
now,rng,content) retires the gym and ends its active deployment as retired.
All UTC times are epoch seconds. No admin authorization or audit is introduced
here; the future admin caller supplies those checks in the same writer job.

Owner decision on 2026-11-05 deliberately extends the ticket signature to
`deploy(conn,session,gym_id,pokemon_uid,rev,now,content)`, following research.send's
explicit-content pattern. M7.5a passes walker.bot.content, respecting the configured
artifact instead of loading a hardcoded path. Exclusion and current profile owner
are checked before authorized `deploy:<session_id>:<gym_id>:<pokemon_uid>:<rev>`
receipt replay. The key identifies the target gym and Pokemon at its expected
Pokemon revision, so selecting another revision-0 Pokemon in the same session is
a new intent; incidental session revisions do not change replay identity. New deploys
require a current nonretired guild gym, owned Pokemon at revision rev, neither
companion nor Legendary/Mythical (unless D63 allows), and no active deployment for gym/profile/Pokemon.
Success returns status deployed and its deployment snapshot; failures write no
receipt or state. Deploy refusals are stale, excluded, companion,
legendary_or_mythical or occupied. Replay returns the saved result even after
retirement or return, without rerunning guards for a new deployment.

end_deployment(conn,guild_id,deployment_id,reason,now,rng,content) stamps the first
end, clears the Pokemon deployment reference and increments its revision; repeated
ends are no-ops. settle(conn,now,rng,content) ends expired deployments using their
stored deadlines. Callers settle before gym reads/mutations; the future sweep
runs it through the writer. Income and survivor rolls remain assigned to M7.4b.
Older binaries refuse schema 14; rollback requires a compatible backup, never
lowering user_version. Tests: test_gyms.py plus the database, catching, storage,
walker-encounter, receipt-owner and capacity migration regressions.

Owner decision on 2026-11-05 overrides the foreign-invalid ticket wording: a
missing or foreign gym/deployment returns stale, with no writes. No cross-guild
existence lookup distinguishes them. All target lookups and mutations use the
supplied guild; the process-wide settle scan dispatches each expiry with its
persisted guild. The caller therefore learns no foreign gym existence.


## M7.4b gym income and survivor inbox (additive)
Requirements D13/D23/D24/D59/D60 and approved PLAN Q2/Q8/Q9/Q13 extend
services.gyms without a migration. Producers are pay_hours and end_deployment;
consumers are the existing lossless milestones.claim and future gym handlers.
All mutations require the caller's active writer transaction and guild-scoped
lookups. Missing or foreign deployment IDs return stale without writes.

pay_hours(conn,guild_id,deployment_id,now,rng,content) pays active deployments
only, returning status paid and paid_hours. Completed hours are capped at 8 and
at ends_at. Each hour n has one owner-bearing gym_hour:<deployment_id>:<n>
receipt with action gym_hour. Its computation rolls gym_income_table, uses
items.resolve_item, inserts exactly one inbox_items row under
milestone_id gym_income:<deployment_id>:<n>, and updates paid_hours atomically.
Resource is item (named resource_id) or stardust (NULL resource_id), with remaining
set to the resolved quantity. It never calls items.grant or credits a resource
ledger; Claim records the move with milestone_claim. Full bags and held rare
pockets leave rewards waiting, never converted. Each hour adds one pending entry.
Ended deployments return status ended and cannot receive further income.

end_deployment pays completed hours before the first return except for excluded,
which permanently forfeits unpaid hours. Retired, recalled, mod_recall and defeated
ends pay hours but earn no survivor. Only expired at or after ends_at earns one
survivor_table roll plus its flat 500 Stardust, as two inbox rows sharing
survivor:<deployment_id>. survivor_rolled, both rows, completed hourly receipts,
ended_at/end_reason and the Pokemon return commit or roll back together. Retrying
a committed return (including after restart or a lost response) performs no roll,
award or second revision increment. Profile deletion cascades deployments, receipts
and inbox rows, crediting nothing. No existing schema or Claim semantics change.
Tests: test_gyms, test_milestones and test_screens. Full G-F2 and live gates remain.

## D64 Shiny Charm (migration 0024)
`profiles` gains `shiny_charm_off INTEGER NOT NULL DEFAULT 0` (0 or 1). A profile owns the
charm exactly when `milestone_awards` holds its `pokedex:100` row; nothing is added to
inventory. services.items `shiny_charm(conn, profile_id)` returns `on`, `off` or None (not
owned). Encounter generation (stepping, Companion Mirror and raid join) passes
`charm=True` to `roll_shiny` only when it returns `on`. Tests: tests/test_shiny_charm.py.

## D63 legendary gym defenders setting (migration 0023)
`guilds` gains `gym_legendary_defenders INTEGER NOT NULL DEFAULT 0` (0 or 1). services.gyms
`deploy` refuses `legendary_or_mythical` and `battle` refuses such a nominee as `invalid` only
while it is 0. Existing deployments are never ended by a change.

## D78 gym feeding setting (migration 0036)
`guilds` gains `gym_feeding INTEGER NOT NULL DEFAULT 0` (0 or 1); the migration sets it to 1
on every guild row that already exists, so only servers added later start off.
services.gyms `feeding_allowed(conn, guild_id)` reads it (false for a missing guild). `feed`
returns `disabled`, changing nothing, while it is 0; it checks after session ownership,
exclusion and receipt replay. Stored `heal_x10` is never changed by the setting.
Tests: tests/test_gym_feeding_setting.py and the schema regressions (test_arena_schema, test_trading_schema). There is no down-migration; rollback needs the pre-deploy backup.

## D62b gym defender feeding (migration 0021)
`gym_deployments` gains `heal_x10 INTEGER NOT NULL DEFAULT 0` (0..7, tenths of the battle-HP factor)
and nullable `last_fed_at`. `feed(conn,session,gym_id,expected_deployment_id,now,rules)` in
services.gyms runs in the caller's writer transaction under the owner-bearing
`gym_feed:<session_id>:<revision>` receipt. Session ownership and exclusion come first. The
exact active expected deployment held by the session's profile is required (else stale);
`now < last_fed_at + rules.defender_feed.cooldown_seconds` returns cooldown with remaining
seconds; a factor already at `base_factor_x10` returns full; no `rules.defender_feed.item`
returns missing. Otherwise one berry is spent with a `gym_feed` ledger line, `heal_x10`
becomes `min(heal_x10 + rules.defender_feed.heal_x10, min(7, full hours held))`,
`last_fed_at=now`, and the result is fed with the new factor. Refusals change nothing.

## M7.6a gym battle settlement (additive)
D10/D23/D30/D32/D40b/D41 and PLAN Q6/Q7 add
`battle(conn,session,gym_id,expected_deployment_id,party,nominee_uid,now,rng,content,
multipliers,rules,chart)` in services.gyms; settlement and defeat payouts roll with rng. The caller owns the active writer
transaction; party is an ordered list of `(pokemon_uid,revision)` pairs. The
session's Start revision (`_original_revision` when the router has incremented
`revision`, otherwise `revision`) identifies the logical intention in the
owner-bearing `battle:<session_id>:<Start revision>` receipt, action battle.
Different Start revisions are different intentions, never Pokemon revisions.
Current guild/user/profile ownership and exclusion precede receipt replay;
authorized replay returns the saved result before settlement or any new guard,
including after defeat, replacement, cooldown, changed Pokemon or restart.

For a new intention, settle expired deployments, then require a nonretired gym
in the session guild, the exact active expected deployment, another holder,
and at least `rules.cooldown_seconds` (300, D40b) since the challenger's last completed battle. Missing
and foreign gym IDs are indistinguishable (status invalid), with no cross-guild
existence lookup. A replaced/ended/absent deployment or changed Pokemon revision
returns stale; own gym, invalid party or nominee returns invalid; cooldown and
exclusion return cooldown and excluded. Profile mismatch returns stale. Every
refusal leaves all state unchanged, including settlement, receipts and cooldown.
Party has 1..`rules.party_max` (1, D62a) distinct owned Pokemon, none companion or deployed. Legendary and
Mythical Pokemon may attack but cannot be nominees unless D63 allows them; a nominee must be in party.

Combatant snapshots use C7 combat_stats, first-type fast and charged templates,
canonical CP/HP and frozen full hours held and feed total (heal_x10, D62b) at Start for defender_hp. The receipt
retains ordered Pokemon IDs/form_id/revisions/content versions, combatants, deployment,
nominee, frozen HP and hashes of configured content, multipliers, rules and chart.
D66: each snapshot combatant also stores `transforms` (true for Ditto). It is JSON
inside existing receipt/run columns, so no migration. Arena fights derive it from the
snapshot's pokemon_id, so runs saved before D66 transform too.
PLAN Q15 snapshots carry nullable form_id for each attacker and defender so result
names and sprites resolve the exact form. Legacy snapshots without form_id keep
the default form; receipt replay retains the saved snapshot after Pokemon changes.
Simulation runs synchronously inside the writer job. gym_battles stores its UUID,
guild/gym/deployment/challenger, outcome, reason, ticks, ordered events and engine.
Result status completed includes these fields, survivors, snapshot and claimed.
Every completed outcome sets last_battle_at=now. Win returns the defender as
defeated, pays completed hours with no survivor reward, and deploys the preselected
nominee even if it fainted, provided the challenger holds no other gym. Otherwise
claimed=false means cleared; loss/draw retain the defender and party unchanged.
Settlement, history, cooldown, return/income, optional claim and receipt commit
or roll back together. No new schema or existing API change; producer is the
service, consumer is the future M7.6b handler. Tests: test_gym_battle.py,
test_gyms.py and test_battle.py; final G-F2 and live acceptance remain separate.

## M7.7b deployed progression protection (additive)
D30 and discord-gym-design section 1 protect deployed Pokemon from power-up and
evolution. Both services check current ownership and exclusion, then return any
authorized saved receipt before checking gym_deployment_id. For a new operation,
a non-null deployment reference returns stale with the current Pokemon, before
revision, recipe, cap, affordability or mutation; no resources, ledger or receipt
change, and the SQL protection trigger is not reached. Receipt replay after a
later deployment returns the original saved success without spending again.
Evolution options remain unchanged while deployed. After recall clears the
reference, power-up and evolution work at the current revision. The direct SQL
state/level/species protection remains in force throughout deployment.
Producers: powerup and evolution services; consumers: their existing private
confirmation handlers, which already handle stale. No schema, signature or receipt
format changes; existing receipts remain compatible. Tests: test_powerup,
test_evolution and test_gyms. Full G-F2 and live acceptance remain separate.

## M8.1a raid schema and queue isolation (additive)
D28/D60 and Q11/Q12 add migration 0015. Guilds default raids_enabled to 0
(constrained to 0/1), with nullable raid_channel_id. world_spawns stores spawn_id,
guild_id (guild deletion cascades), the checked channel_id, pokemon_id, identity_id,
spawned_at/expires_at UTC epoch times, content_version, nullable message_id,
post_state (pending/attempted/sent), and ended (0/1, default 0). A partial unique
index permits only one ended=0 spawn per guild and kind (world or ex; see 0031).
spawned_by_profile_id references
profiles ON DELETE SET NULL: deleting its creator preserves the complete spawn,
including its destination, expiry and announcement state; it never cancels/refunds it.

raid_participation has primary key (guild_id,user_id,spawn_id), joined_at and nullable
encounter_id. It has no profile FK; deleting a profile retains participation while
its encounter FK becomes NULL. Re-enrollment cannot acquire another participation
for the same user/server/spawn. Participation is retained only until spawn expiry;
the later expiry service removes it. Deleting a spawn cascades participation and
the encounters referencing it through nullable encounters.raid_spawn_id.

Both queue triggers count only queued/revealed encounters whose raid_spawn_id IS
NULL, and guard only incoming ordinary rows. Insert and updates to state,
profile_id or raid_spawn_id preserve the three-ordinary-encounter limit, including
conversion of a raid row to ordinary. queue_size uses the same predicate. Existing
ordinary rows and their rolls are unchanged; raid rows are outside this queue.
Producers: migration 0015 and profiles.queue_size; consumers: stepping, home and
moderation queue counts, and later raid services. No cross-guild lookup is added.
Older binaries refuse schema 15; rollback requires a compatible backup, never
lowering user_version. Tests: test_raids and database/profile/stepping/fixture
migration regressions. G-F2 and live Discord acceptance remain separate.

## M8.2a spawn and expiry service (additive)
D60/Q11 adds `raids.spawn(conn,session,now,rng,content,checked_channel_id)` within
an active writer transaction. Durable session/profile/guild/user ownership and
current exclusion authorize the owner-bearing `wlt:<session_id>:<revision>` receipt
(action wlt_use). Authorized replay returns the saved `{status: spawned, spawn}`
before expiry, configuration, active-spawn or inventory guards. Missing and foreign
session/profile requests both return stale. No cross-guild existence lookup occurs.
New attempts first expire their guild's overdue spawn, then refuse raids_off,
no_channel, no_permission, channel_changed, active, or missing in that order. Each
refusal keeps the ticket. The active refusal means a live World Legendary
(kind='world') in this server; a live EX-Raid does not block a ticket.
Success uniformly selects one Legendary identity,
excluding Mythicals and ignoring routes, consumes one world_legendary_ticket and
inserts a pending spawn with checked channel, content version and now+3600 expiry,
plus one item -1 ledger line with reason wlt_use. Rollback restores every effect.
`expire(conn,now,guild_id=None)` is the sole settlement helper: at expires_at<=now
it deletes queued/revealed raid encounters and participation, retaining terminal
encounters and ordinary encounters, and marks the spawn ended. It returns counts
under spawns, encounters and participation; repeated calls return zero counts.
Producers: raids service; consumers: later ticket UI, raid command and sweep.
Existing schema and ordinary encounter rules are unchanged. Tests: test_raids.

## M8.3a raid join and catch deadline (additive)
EXR-2 replaces the single-spawn lookup with `raids.live_spawns(conn,guild_id,now)`,
returning all this server's rows with ended=0 and expires_at>now as dicts, World
Legendary (kind='world') before EX-Raid (kind='ex'), or [] when none.
`raids.join(conn,guild_id,user_id,spawn_id,now,rng,content)` requires an active
writer transaction. It reads only the named spawn in this server while ended=0
and expires_at>now. Unknown, foreign-server, ended or expired IDs return status
none before any other check, with nothing written and no foreign-server existence
lookup. For a valid spawn it returns
not_enrolled without a server/user profile, or excluded for an excluded member.
These checks precede participation/replay. Existing participation returns joined
and its encounter_id, including NULL after profile deletion/re-enrollment, with
no new rolls or writes. New participation uses the owner-bearing
`raid:<spawn_id>:<user_id>` receipt (action raid_join), returning new and encounter_id.
D75 (2026-11-17), migration 0035: `encounters` gains nullable `form_id` (CHECK NULL or a
positive integer). `raids.boss(content, identity_id)` resolves a spawn's identity ID among
identities, non-fusion form changes and `look:<look_id>` looks (a look resolves to its base
identity with the look's name and sprites). Raid joins write the boss's `form_id` and, for a
look, its `look_id` into the encounter; storing or auto-researching a catch copies `form_id`
(and `look_id`) into the Pokémon, and catching identifies the encounter with
`storage.identify` so a form-change boss uses its own form. It rolls the spawn's exact identity in a fixed sequence: roll_gender, roll_shiny,
then one roll_level_ivs using raid_level_range [20, 25]. EXR-3 left-joins ex_raids
by ex_raid_id; each non-NULL shiny, level, iv_attack, iv_defense or iv_stamina lock
then replaces only its field (level_x2 = 2 * level). Shiny 0 and IV 0 are locks;
gender always rolls. World spawns have no locks. With shiny locked, active_lure
is neither read nor consumed and lure_id is NULL. With shiny open, the existing
Lure and Shiny Charm rules apply and one remaining active Lure encounter is consumed.
Rolls are made once at join and frozen in the revealed Legendary/Mythical encounter,
with raid_spawn_id, the profile's route and the loaded content version. Species
seen_at is inserted only when absent. Encounter, Lure, Pokédex, participation and
receipt commit or roll back together; ordinary queue capacity does not apply.
Producers: raids service and EX send locks; consumers: private raid command, normal
catching and storage CP. This is additive; World Legendary rolls and existing
encounters are unchanged. No migration or existing receipt-format change is required.
`catching.throw` returns expired for an owned, currently revealed raid encounter
whose spawn expires_at<=now, before item checks or spending, even before cleanup.
Terminal outcomes take precedence, so a catch committed before expiry remains
readable after expiry settlement. Ordinary catching is unchanged.
Tests: test_ex_raid, test_raids, test_catching and test_lure. G-F2/live acceptance remain separate.


## M8.4 raid expiry sweep and retention (additive)
D28/D60 and Q10/Q12 schedule `raids.expire(conn,now)` after `gyms.settle`,
then `research.auto_send`, in the same writer transaction on each existing
60-second sweep. All receive
one UTC epoch `now` from `walker.clock`; the bot monotonic clock is not used.
Expiry deletes queued/revealed raid encounters and participation, including the
server/user/spawn record retained after delete-data, opt-out or reset until
that spawn's own `expires_at`: at most 60 minutes for a World Legendary and
at most 24 hours for an EX-Raid. `ex_raids` holds aggregate counts and the
sending owner's ID, never a participant's ID. A deleted spender leaves
NULL attribution on the preserved spawn history; species, times, channel and
announcement state remain. Ended history no longer blocks a new spawn.
Deleting unfinished encounters cascades catch attempts, but preserves previously
spent items and their action receipts/resource ledger. An expired panel cannot
spend before cleanup; Run and shiny Confirm Run refuse it, leaving it eligible
for cleanup with no terminal recovery result. Ordinary queue entries are unchanged.
A catch committed before expiry keeps its Pokemon, rewards, terminal encounter
and recovery/acknowledgement path. No schema or receipt format changes.
Producer: client sweep and raids.expire; consumers: catching, walker recovery,
queue and deletion. Tests: test_raids and test_ex_raid plus walker acknowledgement,
deletion and gym regressions. The repository disclosure is
`docs/features/pokewalker-bot/privacy.md`; the configured runtime file and the
running bot's reply are checked separately at delivery (EX-Raid G-V).
This contract is not runtime privacy text or live evidence.

## Trading schema (0018, additive)
The owner's trading requirement (R0-R5, docs/features/pokemon-trading/PLAN.md
P1/P4/P6/P7/P11) adds migration 0018, preserving existing rows. trades has
trade_id, guild_id (guild deletion cascades), initiator_profile_id and
partner_profile_id, state open/completed/cancelled/expired (default open),
revision (default 0), created_at, expires_at (must exceed created_at) and
nullable ended_at, all UTC epoch seconds. Composite foreign keys bind both
profiles to the trade's guild through profiles(profile_id,guild_id); deleting
either profile deletes the trade and its sides.

trade_sides has primary key (trade_id,side), side 0 or 1, the side's profile_id,
nullable joined_at, pokemon_uid, pokemon_revision and confirmed_revision, and
open 0/1 (default 0). open=1 requires joined_at. (trade_id,profile_id) is unique,
so one profile never fills both sides. Composite foreign keys bind each side to
its trade and to a profile in the same guild, cascading deletes. pokemon_uid has
no foreign key: a Pokemon is deleted only with its profile, which cascades the
trade. The partial unique index trade_sides_one_open allows at most one open=1
side per profile; unjoined sides (open=0) are unlimited, so an invitee is never
blocked. The trade_close_sides trigger sets open=0 on both sides whenever a
trade's state is updated to anything other than open.

trade_channels has guild_id (guild deletion cascades) and channel_id, primary key
(guild_id,channel_id); no channel is enabled by default. Profiles gain nullable
last_trade_at and last_trade_ping_at REAL.

The pokemon_trade_guard trigger aborts with "Pokemon is not tradable" any update
that changes pokemon.profile_id while the Pokemon is not owned (sent), is
favorited, is gym-deployed, is any profile's companion_uid, or would move to a
profile in another guild, including direct SQL bypasses of service checks.
Updates leaving profile_id unchanged are unaffected.

Producer: migration 0018; consumers: the later trading service, trade-channel
admin commands, sweep and deletion. No existing writer changes pokemon.profile_id.
Older binaries refuse schema 18; rollback requires a compatible backup, never
lowering user_version. Tests: test_trading_schema plus the receipt-owner,
companion, capacity, database, form, route-unlock, gym and deletion regressions.

## Trading service (additive)
docs/features/pokemon-trading/PLAN.md OD4/OD9 and P2/P5-P7/P11/P13 add
pokewalker/services/trading.py. Every mutator requires the caller's writer
transaction, checks the Walker session owner (session_owner: stale/excluded)
before any other guard, and takes one UTC epoch `now` from Walker.clock.
Constants: TRADE_SECONDS=900, CAP_SECONDS=86400, PING_SECONDS=600. Activity is
`expires_at=MAX(expires_at,now+900)` (15 minutes idle); join and offer run it.
Expiry is lazy on touch: an open trade with expires_at<=now becomes expired
with ended_at=now, and the trade_close_sides trigger frees both members.

tradable_reason(identity,pokemon,profile) returns not_owned for a missing,
sent or foreign Pokemon, else deployed/favorite/companion from
research.protected_reason, else None; Shiny and Legendary/Mythical stay
tradable. eligible_page(conn,profile_id,offset) returns ten tradable owned
Pokemon ordered caught_at DESC,pokemon_uid (filtered in SQL) with the eligible
and owned totals. cap_left(profile,now) is the whole seconds left until
last_trade_at+86400, else 0; cancelled and expired trades never set
last_trade_at.

open_or_join(conn,session,partner_user_id,now,can_ping) refuses, in order:
stale/excluded; partner_not_enrolled (no profile in this guild); self;
partner_unavailable (partner excluded). It then expires either member's due
trades. If an open trade between the pair exists: a caller already joined gets
reopened; an invited caller gets capped (with seconds_left), partner_capped,
busy (joined elsewhere) or joined (joined_at=now, open=1, activity). Otherwise a
new trade refuses busy (the caller's own trade partner as partner_user_id),
capped, partner_capped or partner_busy (no partner identity or time revealed),
and else inserts the trade (expires_at=now+900) with exactly two sides: side 0
the caller (joined, open=1) and side 1 the named partner (joined_at NULL,
open=0, so an invitee is never blocked); you can never open a trade with
yourself. Only opened carries ping: reserved when can_ping and the opener's
last_trade_ping_at is NULL or <=now-600 (then set to now), else no_permission
or rate_limited. Joined and reopened never ping.

current(conn,session,now) returns the caller's joined open trade with its
sides, expiring it first when due, or None. offer(conn,session,trade_id,
pokemon_uid,now) refuses a non-participant or unjoined caller as stale, an
expired trade as expired and a completed/cancelled one as ended; a Pokemon
failing storage.detail or tradable_reason at offer time returns ineligible with
its reason and writes nothing; otherwise it pins the caller's
(pokemon_uid,pokemon_revision), clears both confirmed_revision values, bumps
the trade revision, runs activity and returns offered. cancel(conn,session,
trade_id,now) lets a joined participant move an open trade to cancelled with
ended_at=now. No receipts, items or resources are written. Producers: trading
service; consumers: later trade execution, screens and /trade (T4-T7). No
schema change. Tests: test_trading and test_trading_schema.

## Trade execution, cap and deletion (additive)
docs/features/pokemon-trading/PLAN.md OD4/OD9 and P3-P5/P7/P9/P10/P14 add
confirm(conn,session,trade_id,seen_revision,now,content) to
pokewalker/services/trading.py, run as one writer job. It refuses, in order: a
non-participant or unjoined caller as stale (after session_owner
stale/excluded); a completed trade as {status: completed, trade_id} (so a
double accept is idempotent), a cancelled one as ended and an expired one as
expired; a trade revision other than seen_revision as changed; a side not yet
joined or without an offer as incomplete; capped (with seconds_left) or
partner_capped under the 24 h cap; and partner_unavailable when the partner is
excluded, which also clears the caller's confirmation. Apart from lazy expiry
and that cleared confirmation, these refusals write nothing.

Otherwise it sets the caller's confirmed_revision to the trade revision and
runs activity (expires_at=MAX(expires_at,now+900)). If the partner has not
confirmed this revision it returns waiting with the trade_id. When both have,
it re-checks each side in side order: the pinned Pokemon must still pass
storage.detail for its owner, tradable_reason with its storage.identify
identity, and the pinned revision (a revision change reports changed, a sent
or moved Pokemon not_owned). Set companion bumps no revision, so the companion
check is explicit. The first failing side gets
{status: offer_invalid, side, reason}: that offer is cleared, both
confirmations are cleared and the trade revision is bumped, and only that
cleanup, together with the confirm's activity extension, commits; nothing
moves.

The swap then, in the same job: sets last_trade_at=now on both profiles where
it is NULL or <=now-86400 and requires exactly two rows; moves each offered
Pokemon to the other member with revision+1, restating owner, pinned revision,
owned, not favorite and not deployed, and requires exactly one row each;
acknowledges each moved Pokemon's unacknowledged source encounter (none when
NULL) so the giver's catch recovery never resurfaces it; and marks the trade
completed with ended_at=now and revision+1, which closes both sides. A guard
miss raises and the writer rolls back the whole job, including the
confirmation and activity; pokemon_trade_guard is the second backstop. A
completed trade caps both members until last_trade_at+86400; exactly 86400 s
later they may trade again. No receipt is written, and no Candy, Stardust or
items move. A 1-for-1 swap leaves each owned count unchanged, so a full Storage
does not block it. A traded Pokemon is no longer the old owner's, so their
later actions on it find nothing (stale).

Deleting either profile cascades its trades and sides, so the partner is free
to trade again. A received Pokemon stays with its receiver after the giver's
deletion, with source_encounter_id set to NULL, and the receiver's
last_trade_at survives. Producers: trading service; consumers: trade screens
and /trade (T6-T7). No schema change. Tests: test_trading, test_deletion,
test_trading_schema.

## Trade Pokédex credit, view and prune (additive)
docs/features/pokemon-trading/PLAN.md OD5/OD6 and P6/P8 (D15 amended by owner
decision 2026-11-12: receiving a Pokemon in a trade counts as seen and caught)
extend pokewalker/services/trading.py. Inside confirm's swap job, after both
owner UPDATEs, each receiver gets the received Pokemon's species from
storage.identify (regional and other forms fold to their species) through the
catch upsert: INSERT INTO pokedex(profile_id,pokemon_id,seen_at,caught_at)
VALUES (receiver,species,now,now) ON CONFLICT(profile_id,pokemon_id) DO UPDATE
SET caught_at=COALESCE(caught_at,excluded.caught_at), which keeps seen_at and
any earlier caught_at. check_and_award then runs for both receivers in the same
job, so newly completed milestones are awarded to milestone_awards and the
inbox in the trade's commit, or not at all when the job rolls back. The giver's
Pokedex entries are never touched. Milestones pay once per profile, so one
Pokemon passed around pays each profile at most once (owner-accepted). A
refused confirm (waiting, offer_invalid, any refusal or a rolled-back swap)
writes no Pokedex entry and no award.

view(conn,session,trade_id,now,content,multipliers) is read-only and
participant-only: after session_owner, a caller who is not a joined side of the
trade in the session's guild gets None. Otherwise it returns a detached dict
(plain values, no rows): trade_id, state (an open trade with expires_at<=now
reads expired; view itself writes nothing), revision, expires_at, my_side,
partner_user_id, partner_joined, mine and theirs (each None without an offer,
else storage.stats of the pinned Pokemon plus special flags shiny, legendary,
mythical and starter for origin starter, OD6), my_confirmed and
partner_confirmed (confirmed_revision equals the trade revision), and received
({name, cp} of the partner's Pokemon once completed, else None).

prune(conn,now) runs in the writer: it marks every open trade with
expires_at<=now expired with ended_at=now, then deletes every trade that is
not open and ended at or before now-86400 (sides cascade). Ended trades are
thus deleted a day after they end; profiles.last_trade_at is untouched, so the
24 h cap survives pruning. The 60 s sweep calls it (T7).

Return shapes clarified for the trading service above: both busy outcomes of
open_or_join (new trade, or an invited caller joined elsewhere) carry the
caller's own current trade partner as partner_user_id; offer returns
{status: offered, trade_id, revision} with the new trade revision; current
returns None on a session refusal (stale or excluded) as well as when there is
no joined open trade. Producers: trading service; consumers: trade screens,
/trade and the sweep (T6-T7). No schema change. Tests: test_trading,
test_milestones, test_pokedex.

## Owner amendment: Rare Candy power-up (2026-11-12)
The owner directed that one Rare Candy powers up a Pokemon one step. `quote` also
returns `rare_candy_have` (the profile's `rare_candy` inventory quantity) and
`rare_affordable` (not at cap and at least one held). `power_up(...,
use_rare_candy=False)` keeps every existing guard; with `use_rare_candy=True` the
affordability check is `rare_affordable` instead of Candy and Stardust, and refusals
are the same statuses (`insufficient` when none is held). Success increments hidden
level and revision by one exactly like an ordinary step, removes one `rare_candy`
inventory unit, leaves family Candy and Stardust unchanged and writes one
`item`/`rare_candy` ledger line of -1 with reason powerup. It shares the
`powerup:<uid>:<expected_revision>` receipt, so one Pokemon revision can be powered
up once by either method. No schema change. Tests: tests/test_powerup.py.

## Owner amendment: Companion Mirror (2026-11-12)
The owner added a Companion Mirror to the gym survivor roll (C4). `companion_mirror`
is an ordinary stackable Bag item, not a rare pocket, and converts at 500 Stardust.
Migration 0019 rebuilds active_effects, preserving every column, row and effect ID
and recreating the active_effects_profile_remaining, active_effects_one_active and
active_effects_one_star_piece indexes. kind also admits `companion_mirror`, which,
like shiny_lure, requires remaining_rewards=0; remaining_encounters stays 0..10.
Lures and Mirrors are both encounter effects under active_effects_one_active, so a
profile has at most one positive remaining_encounters counter. Older binaries
refuse schema 19; rollback requires a compatible backup.

`services.items.active_mirror(conn, profile_id)` returns the effect ID or None,
filtering kind=companion_mirror and remaining_encounters>0.
`activate_mirror(conn, session, now)` follows activate_lure: it requires a writer
transaction and rechecks durable ownership (stale) and exclusion (excluded) before
receipt replay. Inside the owner-bearing `mirror:<session_id>:<revision>` receipt
(action mirror), any effect with remaining_encounters>0 (Lure or Mirror) returns
already_active; otherwise an empty pocket returns missing. Neither refusal consumes
an item. Success returns the effect dict (kind companion_mirror, NULL expires_at,
remaining_encounters = catch rules `mirror_encounters` (10), remaining_rewards 0),
atomically consumes one companion_mirror and records one item delta -1 with reason
mirror_activate. Replays return the saved result. activate_lure is unchanged and so
returns already_active while a Mirror is active.

`stepping.spawn_encounter` (message steps and /checkin) decrements an active
Mirror's remaining_encounters once for every generated encounter, in the generating
transaction, so the effect ends after ten encounters; a full queue generates none
and spends nothing. For each generated encounter `encounters.mirror_hit` draws
`rng.random() < mirror_probability` (0.2). On a hit the profile's companion_uid is
read at generation time; its family (via storage.identify) selects
`encounters.mirror_pools(content identities, family_id)`: identities of that family
whose tier is Common, Uncommon or Evolved and that are neither Legendary nor
Mythical, so the Legendary/Mythical and Rare (for example Ultra Beast) tiers never
qualify. Non-empty pools go to `encounters.generate_mirror`, which picks the tier
with roll_tier over the candidate tiers with the Legendary draw set to zero, then
an identity uniformly within that tier. Route weights are ignored. Gender, shiny
(ordinary odds), level and IVs roll as for any encounter. A miss, no companion or
empty pools generate the ordinary route encounter. The encounter keeps the
profile's route_id and a NULL lure_id; queued encounters never change. Producers:
migration, item service and stepping; consumers: Bag, receipt readers and
encounter generation. Tests: tests/test_companion_mirror.py, tests/test_lure.py,
tests/test_star_piece.py.

## Owner amendment: admin force raid (2026-11-12)
`raids.force_spawn(conn,guild_id,actor_user_id,reason,now,rng,content,
checked_channel_id)` runs within an active writer transaction and shares `spawn`'s
guards and insert. It first applies the per-server cooldown: it reads the newest
mod_audit row with this guild_id and action force_raid; while now is less than that
row's created_at+86400 it returns `{status: cooldown, remaining}` (seconds until the
next allowed force) before any other read or write. Exactly 86400 seconds later is
allowed. The cooldown is shared by every administrator of the server, is independent
per server and starts only at a successful force. Then, like `spawn`, it expires the
guild's overdue spawn and refuses raids_off (also when the guild has no row),
no_channel, no_permission, channel_changed and active in that order. The active
refusal means a live World Legendary (kind='world') in this server; a live
EX-Raid does not block a force-raid. A refusal
inserts no spawn and no audit. Success selects one Legendary identity, excluding
Mythicals and ignoring routes, exactly as `spawn` does, inserts one pending
world_spawns row with the checked channel, content version, now+3600 expiry and
spawned_by_profile_id NULL, and in the same transaction one mod_audit row (target_kind
guild, target_id the guild ID, actor_id, action force_raid, the caller's stripped
reason, created_at now). It consumes no item and writes no ledger line or action
receipt, returning `{status: spawned, spawn}`. Rollback removes both rows. The ticket
path's receipt, guards, order and effects are unchanged. No schema change: mod_audit
already admits target_kind guild and has no action constraint. mod_audit rows survive
member reset, account deletion and opt-out; only deleting the guilds row cascades
them, and no application path deletes it, so those paths cannot bypass the cooldown.
Producers: raids service and WalkerAdmin; consumers: `/walker-mod log`, announce and
resume_pending, raid join. Tests: tests/test_admin_force_raid.py and test_raids.

## Owner amendment: raid boss minimum level (2026-11-12)
The owner found sub-100 CP World Legendaries underwhelming and set a hidden minimum
of level 20 (half the level-40 cap, roughly half of maximum CP). `raids.join` rolls
each participant's level from catch rule `raid_level_range` [20, 25] (whole levels,
stored as `level_x2` 40-50) instead of `wild_level_range`; IVs, gender and shiny roll
as before, and no level is displayed. Existing raid encounters keep their rolls.
EXR-3 allows an EX-Raid level lock of 1-40 (level_x2 2-80); open EX levels
and World Legendary levels still roll 20-25. Ordinary wild encounters are unchanged.
Tests: tests/test_ex_raid.py, tests/test_raids.py, tests/test_encounters.py.

## Owner amendment D74: data cleanup (2026-11-17), migration 0034
Migration 0034 adds `profiles.catch_total` and `profiles.steps_total_c` (INTEGER NOT NULL
DEFAULT 0, integer >= 0). `catch_total` is backfilled with the profile's successful
`catch_attempts` joined to its encounters; a successful throw increments it by one in its
own transaction (a replayed or refused throw does not). `steps_total_c` is backfilled
with `sum(step_events.awarded_c)`; `stepping.credit_message` adds the message's
`awarded_c` in the transaction of the award UPDATE. `profiles.lifetime_steps_c` (route
unlocks) and the mod lookup's "Steps total" read `steps_total_c`; "Catches" reads
`catch_total`. 0034 also adds the indexes `encounters(resolved_at)`,
`gym_battles(created_at)`, `step_events(created_at)` and the partial
`encounters_unclaimed ON encounters(resolved_at) WHERE state='caught' AND
acknowledged_at IS NULL`; `research.auto_send` compares `resolved_at<=now-900`.

Producer: `services/cleanup.py`. Consumer: the minute sweep, which runs
`cleanup.sweep(conn, now, resume, batch=1000)` then `cleanup.reclaim(conn)` in one
writer job after the other sweep steps, in its own try/except. `sweep` returns the
leftover-receipt cursor (in memory; a restart starts over). Each run deletes:
- encounters not tied to a live raid (`raid_spawn_id` naming a `world_spawns` row with
  `ended=0`) that are acknowledged caught/fled/ran with `resolved_at <= now-3600`, or
  unacknowledged with `resolved_at <= now-86400` and either fled/ran or caught with a
  Pokemon row made from them; at most `batch` per run. Unacknowledged catches without a
  Pokemon row and queued/revealed encounters are never deleted. For the batch it first
  detaches reaction rows (`encounter_id` NULL), deletes the throw receipts (keys read from
  `catch_attempts.receipt_key`), `run:<id>:*` receipts and `research:auto:<id>`, then the
  encounters (throws cascade; `pokemon.source_encounter_id` and
  `raid_participation.encounter_id` become NULL);
- leftover `throw:<uuid>:*`, `run:<uuid>:*` and `research:auto:<uuid>` receipts whose
  encounter no longer exists, examining at most 1,000 keys per kind per run in key order
  from the cursor; keys of any other shape are never touched;
- `step_events` with `created_at <= now-86400`, `gym_battles` with
  `created_at <= now-3600`, and `battle:*` receipts with `created_at <= now-172800`,
  at most `batch` each;
- ended Arena runs that are not their profile's latest (`started_at`, then `run_id`),
  at most 100 per run, with their `arena_fight`/`arena_use`/`arena_heal` receipts.
Ledger lines cascade from their receipts. `reclaim` runs `PRAGMA incremental_vacuum(N)`,
N = min(1000, freelist_count), stepped to completion; on a database not in incremental
mode it frees nothing. Message ID deduplication (C2) therefore holds for 24 hours.
Rollback: older code ignores the new columns and indexes (lifetime totals then read the
pruned `step_events`). Tests: tests/test_cleanup.py, tests/test_mod.py,
tests/test_deploy_script.py.

## Owner amendment D73: looks and the Eternal tier (2026-11-17), migration 0033
The artifact gains `looks`: 119 records {look_id (= form_id), species_id, pokemon_id,
base_identity_id, form_id, form_key, name_en, sprites}. Eternal Floette joins `identities`
(kind form, `eternal: true`, tier "Eternal", Legendary catch values); content_facts pools it
with Legendary/Mythical and its encounters keep tier Eternal.

Migration 0033 adds nullable `look_id` to encounters and pokemon and
`look_unlocks(profile_id REFERENCES profiles ON DELETE CASCADE, look_id, unlocked_at,
PRIMARY KEY(profile_id, look_id))`. A wild encounter whose identity has looks draws
`roll_look` (10%, then even choice; no draw without looks). Storing a catch or an
auto-research copies look_id and unlocks it; a trade unlocks the received look for the
receiver. `storage.identify` returns the look's name_en and sprite. Evolution sets look_id
to the target's look with the same form_key, else NULL. `forms.set_look(conn, session, uid,
expected_revision, look_id, content)` (receipt `look:<uid>:<revision>`, action look) sets
None or an unlocked look of the same identity and bumps revision; anything else is refused.

## Owner amendment D71/D72: form changes and fusions (2026-11-17), migration 0032
The content artifact gains `form_changes`: 66 identities (kind form, plus `form_key`, the
PokéAPI form identifier) for Deoxys, Rotom, Arceus, Zygarde, Silvally, Ogerpon, Necrozma,
Kyurem, Calyrex, Meloetta, Shaymin, Tornadus, Thundurus, Landorus, Enamorus, Giratina,
Dialga, Palkia, Hoopa, Zacian and Zamazenta (Crowned). Oricorio switches among its four
catchable style identities. They are excluded from encounters (manifest reason "D71 form change; no
separate encounter"); `storage.identify` resolves them. Zygarde power-construct duplicates,
Mega Zygarde and Arceus Unknown stay excluded.

Migration 0032 adds `fusions(pokemon_uid TEXT PRIMARY KEY REFERENCES pokemon ON DELETE
CASCADE, partner_uid TEXT NOT NULL UNIQUE, partner TEXT NOT NULL CHECK(json_valid(partner)),
fused_at REAL NOT NULL)`. `services.forms`:
- `change(conn, session, uid, expected_revision, identity_id, content, multipliers)`,
  receipt `form:<uid>:<revision>` action form_change.
- `fuse(conn, session, uid, expected_revision, partner_uid, partner_revision, content,
  multipliers, now)`, receipt `fuse:<uid>:<revision>` action fuse.
- `unfuse(conn, session, uid, expected_revision, content, now)`, receipt
  `unfuse:<uid>:<revision>` action unfuse.
Each requires a writer transaction and returns {status, pokemon}. Refusals write nothing:
stale session or Pokemon, excluded, deployed, a revision other than expected, a target not
offered or a partner not eligible (refused or stale), insufficient Stardust, full storage
(unfuse). Cost is max(0, CP after − CP before) × 10 Stardust, one `stardust` ledger line of
−cost with reason form_change or fuse when above 0. Success sets pokemon_id and form_id and
bumps revision. Fuse stores the partner row as JSON and deletes it from pokemon; unfuse
reinserts it under the same uid for the fused Pokemon's owner, revision + 1, with
source_encounter_id cleared when that encounter is gone, and restores the default form.
Trading treats a fused Pokemon as untradable, and research refuses to send one. Deleting the
partner row cascades its ended `gym_deployments` rows (gym battles keep NULL links); this is
accepted: no currency or Pokemon is lost, only older reward labels name "a gym".

## Owner amendment D70: chosen IV for Bottlecap and Vitamin (2026-11-16)
`apply(item, ivs, index=None)` changes the IV at index, defaulting to `lowest(ivs)`.
`quote(..., multipliers, stat=None)` and `use(..., multipliers, stat=None)` take an
optional stat in IVS (`iv_attack`, `iv_defense`, `iv_stamina`); None means the lowest IV.
`use` refuses an unknown stat as refused, and after the perfect check refuses a chosen IV
already at 15 as maxed; both write nothing. The receipt key stays
`<item>:<uid>:<expected_revision>`. No schema change.

## Owner amendment: Bottlecap and Vitamin (2026-11-12), Shiny Patch (EXG-12)
`bottlecap` and `vitamin` are ordinary stackable Bag items, not rare pockets. They convert
at 2,500 and 500 Stardust and come from the survivor roll (Bottlecap), the hourly gym
income and check-in rolls (Vitamin) and the Vitamin purchase below (C4). No schema change:
the pokemon IV CHECKs (0..15) hold, and neither pokemon_deployed_guard (state, level_x2,
pokemon_id) nor pokemon_trade_guard (profile_id) fires on an IV update.

`services.iv_items.lowest(ivs)` returns the index of the lowest of (attack, defense,
stamina); ties go to Attack, then Defense, then Stamina. `apply(item, ivs)` sets that IV
to 15 for bottlecap and adds 1, never past 15, for vitamin. `held(conn, profile_id)` maps
both items to their inventory counts. `quote(conn, profile_id, uid, item, content,
multipliers)` returns None for a Pokemon the profile does not own, else cp_before,
cp_after, stars_before and stars_after (domain.cp cp and appraisal), have, perfect (all
three IVs are 15) and deployed. `use(conn, session, uid, expected_revision, item, content,
multipliers)` requires a writer transaction and returns {status, pokemon}. In order: an
unknown item is refused; a session whose profile is no longer the member's is stale; an
excluded member is excluded; a Pokemon the profile does not own (missing, sent, traded
away or foreign) is stale. An existing `<item>:<uid>:<expected_revision>` receipt (action
bottlecap or vitamin) is replayed when this profile owns it, otherwise stale. Then a
gym-deployed Pokemon is deployed, a revision other than expected_revision is stale, three
15 IVs are perfect and an empty pocket is missing. These refusals write nothing. Success,
inside that receipt, sets the changed IV, bumps pokemon.revision by one, consumes one item
and writes one `item`/<item> ledger line of -1 with reason bottlecap or vitamin, and
returns status used with the updated Pokemon. The revision bump makes an offered trade
Pokemon `changed` at trade execution. Appraisal stars, CP and HP are derived from the
stored IVs on every screen, so all of them reflect the change.

`items.buy_vitamin(conn, session, now)` shares buy_evolution_item's purchase helper and
its `buy:<session_id>:<revision>` receipt (action buy). The price is conversion_rates
`purchase_stardust.vitamin` (5,000). Before replay, session_owner refusals (stale,
excluded), insufficient (Stardust below the price) and bag_full (one more unit would exceed
bag_limit) return without mutation. Success debits the price, adds one vitamin and records
the ledger lines stardust -5000 and item vitamin +1, both with reason buy. buy_evolution_item
keeps its behavior. Producers: item services; consumers: Pokemon details, Bag and receipt
readers. Tests: tests/test_iv_items.py, tests/test_evolution_items.py.

Shiny Patch is an additive EX inventory effect in services.iv_items, consumed by the
EX-Gift picker and the shared preview/confirm handlers. quote for shiny_patch returns
have (ex_gift.held) and shiny, or None when not owned. use accepts shiny_patch in
addition to the ordinary ITEMS; Bottlecap and Vitamin retain the order above. For
Shiny Patch, session_owner runs first, then ex_gift.recorded checks the profile-owned
shiny_patch:<uid>:<pokemon revision> receipt before any mutable refusal, including
storage.detail. Replay returns the saved result even after stock, revision or ownership
changes; another profile's or action's receipt is stale. Without a receipt, missing or
non-owned Pokemon and revision changes are stale, already shiny is shiny, and no stock
is missing. Refusals write nothing. Gym-deployed Pokemon are allowed; no combat stat
changes and live Arena snapshots stay unchanged. Inside the writer transaction and
receipt, UPDATE pokemon SET shiny=1,revision=revision+1 checks uid, profile, revision
and state='owned', ex_gift.take consumes one patch, and a single ex_item/shiny_patch
ledger line records -1 with reason shiny_patch. Success returns used and the updated
Pokemon. Trade, research and evolution continue to reject stale revisions. No schema
or rollback migration is needed. Tests: tests/test_ex_items.py, tests/test_iv_items.py.

## Owner amendment: ball trade-up (2026-11-12)
`items.trade_up(conn, session, item_id, outputs)` requires a writer transaction and returns
session_owner refusals (stale, excluded) first. item_id must be a `from` in conversion_rates
`trade_up` and outputs a positive integer, else refused. Under the `tradeup:<session_id>:
<revision>` receipt (action trade_up), checked before replay, a held quantity of item_id
below input_per_output × outputs returns insufficient without mutation. Success atomically
removes input_per_output × outputs of item_id, adds outputs of the rule's `to` item
(inserting the inventory row when absent) and records two item ledger lines, the input's
negative and the output's positive delta, both with reason trade_up. It returns {from, to,
consumed, produced}; replays return the saved result. Bag units only fall, so the bag limit
never refuses a trade-up, and no Master Ball is involved. No schema change. Tests:
tests/test_ball_trade_up.py.

## Arena schema (0025)

Requirements AR-1..AR-4b, AR-6a, AR-25, AR-33 and AR-35 add migration
0025 without changing existing rows. Guilds gain arena_enabled (0/1, NOT NULL,
default 1). Profiles gain arena_best_floor (nonnegative integer, NOT NULL,
default 0).

arena_runs stores run_id (primary key), profile_id, started_at, nullable
ended_at and end_reason, revision (default 0), floor (integer >= 1), slot
(0/1/2), team and enemy. Times are UTC epoch seconds. end_reason is loss,
draw or expired, and is set exactly when ended_at is set. team and enemy
are NOT NULL, valid JSON. The partial unique index arena_runs_live permits
one unended row per profile; arena_runs_profile indexes (profile_id,started_at)
for cooldown lookup and cascade deletion.

team is an array in party order of {uid, family_id, special, full_hp, hp,
snapshot}. Each snapshot is the dictionary produced by gyms._battle_snapshot,
including the Pokemon identity, revision, content version, level, IVs, gender,
shiny flag, combatant and CP. full_hp preserves full battle HP; hp carries the
remaining battle HP. enemy is {snapshot, battle_hp, special}, with the same
snapshot format. These frozen snapshots survive restarts and content changes.
The Arena start and enemy-generation services produce these JSON shapes.

arena_tickets stores profile_id, tier (bronze/silver/gold/platinum/diamond)
and quantity (nonnegative integer), with primary key (profile_id,tier).
Both tables reference profiles(profile_id) ON DELETE CASCADE, so profile
deletion and reset remove runs, snapshots and ticket balances. Arena writes
must also pass profile_id to with_receipt so their receipts are deleted.

profiles.arena_team(conn, profile_id, now) is a read-only query returning a
frozenset of team uid values when ended_at IS NULL and
started_at > now - load_table('arena')['rules']['run_seconds'], otherwise an
empty frozenset. Thus the live-team block lifts at exactly hour 18 without a
write or timer, even while an unended row still occupies the unique index.
Gym, trading and research consumers use this shared profile-scoped check.

Older binaries refuse schema 25 through open_db's newer-schema check;
rollback requires a compatible backup, never lowering user_version.
Verification: test_arena_schema and the ticket-named migration regressions.

## Arena gym restrictions (AR-6a, AR-6b)

For a new gym deploy, services.gyms.deploy checks the owned Pokemon and its
revision, then uses profiles.arena_team(conn, profile_id, now) before checking
companion status. Membership returns {'status': 'in_arena'} without a receipt
or any state write. A companion on the live team reports in_arena; a companion
off it still reports companion. Saved successful receipts retain their replay
semantics.

services.gyms.battle refuses any live-team attacker with in_arena after its
ownership/revision checks and before companion/deployment checks or simulation.
The nominee must be an attacker, so the same check protects gym claims. The
existing battle savepoint rolls back settlement on this refusal: no defender
change, payout, battle row, receipt or cooldown is committed. The shared check
is scoped to the caller's profile and stops blocking at exactly run_seconds
without ending the Arena row or opening the Arena. Ended runs never block.
Producer: services.gyms; consumers: private gym screens. No schema or trigger
change. Tests: test_arena_gym_block and the four existing gym regression modules.

## Arena research protection (AR-7a)

research.protected_reason(identity,pokemon,profile,arena_team=frozenset())
returns in_arena before deployed, favorite, companion, shiny and
legendary_or_mythical when the Pokemon UID is in the supplied live team. The
empty default preserves callers that do not supply a team (including storage
and the trading adapter). Research candidates(conn,profile_id,content,offset,now)
loads profiles.arena_team once for its profile and injected epoch clock, and
returns this protection with each owned row.

Research send loads the same live team with its now before validating all picks.
Any in_arena pick returns changed for the entire batch with no Pokemon, Candy,
ledger or receipt write. It cannot be bypassed by a single reviewed pick's
Shiny/Legendary unlock. Authorized receipt replay keeps its existing semantics.
The block lifts at run_seconds or when ended_at is set, without a run-state write.
Pending catches cannot be Arena members: send_pending, send_pending_reviewed and
auto_send retain their existing behavior. No schema change. Tests: test_research,
test_storage and test_trading.


## Arena trade protection (ARENA-7, AR-7a)
tradable_reason(identity,pokemon,profile,arena_team=frozenset()) includes in_arena
from research.protected_reason ahead of deployed/favorite/companion for an owned
Pokemon on that profile's live Arena team. offer loads that team with its now
and refuses with {status: ineligible, reason: in_arena}, without writes.
eligible_page(conn,profile_id,offset,now) loads the team once and excludes its
UIDs from both the SQL eligible count and page; the total-owned count is unchanged.
At acceptance, _recheck(conn,sides,owners,content,now) loads each owner's team
and reports {side, reason: in_arena}; confirm clears that side's offer and both
confirmations, bumps the trade revision and extends activity as for other invalid
offers. An offer made before a run started cannot complete during that run.
Protection ends at hour 18 without a write, or when the run ends, and another
profile's team never blocks the owner. The swap and pokemon_trade_guard trigger
are unchanged: the acceptance recheck uses the injected clock in the same writer
transaction. Producers: trading; consumers: trade picker, offer and acceptance.
Tests: test_trading, test_trade_screens; unchanged test_trading_schema and
test_trade_command. Native/live acceptance remains separate.


## Arena lifecycle service (ARENA-8)
services.arena mutators, including lazy-expiring state, require the caller's
writer transaction and validate session_owner (stale/excluded). state returns
{status: none|live|ended, run, cooldown_left, enabled, best_floor, tickets}; run
is the latest profile-owned row with decoded team and enemy JSON, or None, and
tickets maps held tiers to quantities. Authorized access ends a run at or after
started_at + run_seconds with ended_at=now, end_reason=expired and revision+1,
without rewards or a receipt. This happens before other action refusals, including
paused start. cooldown_left is nonnegative whole seconds, rounded up, from the
latest started_at + cooldown_seconds, regardless of when that run ended.

start(conn,session,team,now,rng,content,multipliers) first calls state, then refuses
paused (until in the check-in ISO format), off, live, cooldown (seconds_left),
invalid team shape/distinctness, stale ownership/revision, or deployed. Otherwise
exactly three owned members, including companions and specials, are snapshotted
through gyms._battle_snapshot with uid, family_id, special, full_hp and hp.
The stored floor-1 entry enemy comes from domain.roll_enemy through the real
Pokemon/form row builder and the same snapshot helper. It stores snapshot,
battle_hp (domain.enemy_hp) and special. Run starts at floor=1, slot=0, revision=0.
The arena_start:<session_id>:<_original_revision> receipt (session revision fallback)
returns started with run; repeat presses cannot create another run or reroll one.

EX-Voucher start (EX-16, EX-20, EX-26, R7, R12) extends start with
skip=0, voucher=False. After state authorizes the session (stale/excluded), a
voucher request looks up the profile-owned arena_start receipt before mutable
refusals, returning its recorded result with the latest run attached. Thus a
voucher replay returns started even with a live run or no voucher remaining;
normal-start replays retain their existing live response. Paused, off, live and
new-run cooldown refusals remain in their existing order. Then voucher starts
refuse nonzero skip with invalid, absent EX inventory with no_voucher, and use
the existing team validation. Refusals spend no voucher or tickets.

In the same start receipt and writer transaction, the voucher rolls the entry
enemy at rules.ex_items.voucher_floor + 1 (81) and creates the full-HP run there.
Every scheduled ticket floor in 1..voucher_floor grants one copy plus
first_clear_bonus(floor, old best_floor, rules); additive arena_tickets upserts
and arena_ticket / tier / +copies / arena_voucher ledger lines record the total
per tier. It raises arena_best_floor to MAX(old best_floor, voucher_floor),
unlocking the floor-40 skip, takes one arena_ex_voucher through ex_gift.take and
records ex_item / arena_ex_voucher / -1 / arena_voucher. Armed EX flags transfer
as on any new run. The stored result is {status: started, voucher: True,
tickets: {tier: copies}}, with run attached outside the receipt. No monthly
score or Candy is granted at start: monthly scores begin with the floor-81 boss
win. Normal skip limits and payouts remain unchanged. This additive service
boundary uses the existing schema; producers: services.arena and ex_gift;
consumers: Arena screens and fights. Tests: test_arena.

set_order(conn,session,run_id,revision,order,now) takes a permutation of (0,1,2),
saves that team order, increments revision and returns ordered with run, without
a receipt or resource cost. heal(conn,session,run_id,revision,positions,berry,now)
takes nonempty distinct valid positions and a heal_items berry, else invalid.
Both call state first; no live run or a mismatching ID/revision returns stale
with the current run, spending nothing. Paused members and members in a server
where Arena was switched off may still order and heal live runs; excluded
members cannot continue. Each selected heal position must be below full_hp
(else full). Insufficient selected berries returns missing with short, with no
debit. arena_heal:<run_id>:<revision> restores each selected hp to full_hp, debits
one berry per position and increments revision, returning healed with run. Its
ledger line is item / berry / -n / arena_heal. Every Arena receipt supplies
profile_id to with_receipt. Snapshot identity, stats, enemy and current HP persist
across restarts and do not change with a storage power-up or evolution.
Producers: services.arena; consumers: later Arena screens and fight actions.
No schema or gym snapshot changes. Tests: test_arena. Full M1 and native/live
acceptance remain separate.


## Arena fight and rewards (ARENA-9)
fight(conn,session,run_id,revision,now,rng,content,multipliers,battle_rules,chart)
uses the ARENA-8 writer/session/expiry and stale-run guards before any battle.
Paused members and live runs in a server now switched off may continue; excluded
members cannot. Its profile-owned receipt is arena_fight:<run_id>:<floor>:<slot>.
D74: Arena receipts are not kept forever: when cleanup prunes a run that is not its
profile's latest, its `arena_fight:<run>:…`, `arena_use:<run>:…` and
`arena_heal:<run>:…` receipts and their ledger lines go with it.
It builds Combatants from the stored snapshots, replacing each party member's
starting HP with current hp in party order. The stored enemy and battle_hp feed
battle.simulate with the injected gym rules and type chart; party_max does not
restrict the Arena's three members. No current-storage stats or event text are
used to derive carried HP. On loss/draw, store exact Result.party_hp, end the run
at now with that reason and revision+1, and pay nothing (earlier tickets stay).
On win, store domain.revive(Result.party_hp), keeping order and reviving zeros
at 1 HP. The snapshot finisher's family earns domain.candy_for(special,slot)
Candy through the normal additive upsert and candy / family / +n / arena_candy
ledger line. No current-storage identity is consulted for that reward.

Entry and middle wins advance slot; every boss win advances floor and sets
slot=0, and updates best_floor=max(best_floor,floor), even with no ticket due.
Only scheduled boss floors grant arena_tickets: one, plus one on a first clear
above the prior best for silver or better, never bronze. Their additive upsert
and arena_ticket / tier / +copies / arena_floor ledger line share the fight
transaction. Wins roll and store the next enemy once and increment revision.
The compact result contains status (won|defeated), outcome, reason, ticks, engine,
the fought floor and slot, enemy {name,cp,types}, party_hp before revival, revived
(zero-based positions), finisher, candy ({family_id,quantity} or None), and tickets
({tier,copies,first_clear} or None). It contains neither events nor full snapshots.
A repeated stale press spends nothing and never resolves or rewards a fight twice.

heal_all_and_fight(conn,session,run_id,revision,berry,now,rng,content,multipliers,
battle_rules,chart) uses those same guards. Berry must be in heal_items. It calls
heal for all positions below full HP, then fight at the healed revision in the
same transaction. When all are full it skips heal. A short stock returns missing
with short, without spending anything or fighting. Any exception rolls back the
heal, fight, receipts and rewards together. Every receipt supplies profile_id.
No engine, gym, stepping or schema changes. Tests: test_arena and test_battle;
full M1 and native/live acceptance remain separate.

AR-12a (2026-11-14): heal and heal_all_and_fight also accept a party_heal_items
berry (arena.py heals_party). Positions must still be valid, but the berry heals
every member below full HP to full HP for one berry: full when nobody is hurt,
missing with short 1 when none is held, and one ledger line of delta -1, reason
arena_heal. heal_items berries are unchanged. No schema or receipt changes.

## Arena tickets and redemption (ARENA-10)

AR-25..AR-30 and AR-35a add redemption without a schema change. Ticket quantities
have no storage cap. services.arena produces encounters and inbox rewards;
Arena confirmation screens consume quotes, and milestones.claim delivers rewards.
Existing gym payouts and Claim semantics remain compatible.

redeem_quote(conn,profile_id,tier) is read-only and returns {held,free,add}.
free is limits().encounter_queue minus profiles.queue_size; add is min(free,
the tier's encounters), with fill meaning the queue capacity. Missing ticket
rows mean held=0. Only the named profile's ordinary queued/revealed encounters
count, using the existing raid isolation.

redeem(conn,session,tier,expected_free,expected_add,now,rng,content) requires
the caller's writer transaction and the usual session_owner/expiry guard.
Paused members and members of servers with Arena off may redeem; stale sessions
and excluded members cannot. An unknown tier is invalid. For a valid tier,
held<1 returns none, free<1 returns queue_full, then a differing free or add
returns {status:quote_changed,free,add}. These refusals spend no ticket or
Lure/Mirror charge and create no receipt/reward (usual lazy expiry may persist).

Success uses arena_redeem:<session_id>:<_original_revision> (session revision
fallback), action arena_redeem, and profile_id. Inside the receipt, generate a
UUID redeem_id, debit one ticket, record arena_ticket / tier / -1 / arena_redeem,
and call stepping.spawn_encounter add times on the profile's current route.
Walking's Lure, Mirror and Shiny Charm behavior applies unchanged. Add one flat
Stardust row under arena:<redeem_id>:stardust, then the tier's income_rolls
under arena:<redeem_id>:income:<n> and survivor_rolls under
arena:<redeem_id>:survivor:<n> (zero-based n). Return redeemed with redeem_id,
encounters, stardust, income_rolls and survivor_rolls counts. Repeated presses
cannot spend twice: changed preconditions refuse; matching ones replay the
receipt. Every receipt and debit ledger line carries profile_id. Encounter,
effect, ticket, inbox, receipt and ledger writes commit or roll back together.

gyms.income_roll(conn,profile_id,key,now,rng,content) rolls the live
gym_income_table once, resolves evolution items through items.resolve_item,
inserts one inbox row under key and returns {item,quantity}.
gyms.survivor_roll(conn,profile_id,key,now,rng) rolls the live survivor_table
once and inserts its item and stardust_flat as two rows sharing key. Both
require a writer transaction. pay_hours and end_deployment reuse them with
their existing payout keys and unchanged RNG call order. Reward resources are
item/named resource_id or stardust/NULL; remaining holds the rolled quantity.
No resource is directly granted or converted. Full bags and occupied rare
pockets leave items waiting in the existing lossless inbox until Claim has
room. Tests: test_arena, unchanged test_gyms, test_gym_mod, test_gym_screens,
test_milestones. Full M1 and native/live acceptance remain separate.

## Arena settings (0026)
AR-10b/AR-10d add two per-profile columns: arena_stop_pct INTEGER NOT NULL
DEFAULT 50 CHECK(arena_stop_pct IN (10,20,30,40,50,60,70,80,90)) and
arena_auto_order INTEGER NOT NULL DEFAULT 0 CHECK(arena_auto_order IN (0,1)).
Migration 0026 preserves existing rows; older binaries refuse schema 26 through
open_db's newer-schema check. Settings survive run endings and later starts.

services.arena.state adds stop_pct and auto_order (a bool) from the profile.
STOP_PCTS = range(10,100,10) is the shared Python range for consumers.
set_stop_pct(conn,session,run_id,revision,pct,now) and
set_auto_order(conn,session,run_id,revision,on,now) call state then _live_run:
no live run or a mismatching ID/revision returns {status: stale, run}, with no
settings write (state still lazily expires overdue runs). Session ownership
refusals remain stale/excluded. Paused members may change settings.
pct must be an int (not bool) in STOP_PCTS; on must be bool; otherwise invalid.
Success updates the profile column and increments the live run revision in the
same caller-owned writer transaction, returning {status: set, run} with the new
revision, even when setting the current value again. Other screens and chains
must then redraw under AR-4a. No resource moves, receipt or ledger line occurs.
Producers: migration 0026 and services.arena; consumers: Arena state/screens and
fight actions. This is additive for current callers; schema rollback requires
restoring a pre-migration backup. Tests: test_arena_schema and test_arena.


## Arena skip and chain step (ARENA-17)
AR-34 extends services.arena.start with optional skip=0. An int (not bool)
from zero through min(best_floor // rules.skip.divisor, rules.skip.max) is
required alongside team validation after start guards; otherwise invalid, no writes.
The existing profile-owned arena_start receipt creates a full-HP team at floor
skip+1, slot zero, with that floor's stored entry enemy. Skipped floors pay
only their scheduled tickets, through additive arena_tickets upserts and
arena_ticket / tier / +copies / arena_skip ledger lines in the same receipt.
No Candy, first-clear bonus or best_floor change. The result remains started
with run; replay never pays twice. Default zero preserves the prior RNG calls.

Pure domain helpers max_skip and skip_tickets consume the injected rules and
reuse ticket_for. hurt returns the first position strictly below the supplied
percentage, or None; hp_order sorts descending exact Fraction(hp,full_hp),
keeping the current order for ties.

chain_step takes fight's arguments and resolves at most one fight inside the
caller-owned writer transaction. State/ownership/expiry and live-run revision
checks precede HP checks or reordering. A member already below stop_pct returns
hurt with position and run, without fighting. If auto_order is enabled, reuse
set_order only when hp_order differs, then fight at its new revision. Paused
members and disabled-Arena live runs may continue; excluded members cannot.
Return the fight result with the saved run. A win also has stop: hurt with
position after a revive or below-threshold HP, otherwise ticket when tickets
were earned, otherwise None. A defeat needs no stop. These fields are outside
the unchanged compact fight receipt. No berries are spent. Producers: Arena
domain/service; consumers: later Arena screens and chain coordinator. Additive
API with no schema change; tests: test_arena_domain and test_arena. Full G-F
and live-platform acceptance remain separate.
D69 (owner request 2026-11-15) supersedes the HP checks above: chain_step checks only
the lead, position 0, or hp_order(health)[0] when auto_order is on. It returns hurt
without fighting only when the lead is below stop_pct, and a win stops with hurt only
when the next lead (by the same rule) is below stop_pct; a revived member at 1 HP
stops only as that lead. Bench HP never stops the chain. domain.lead(health,
auto_order) returns that position. Tests: test_arena_domain, test_arena.


## Arena monthly leaderboard schema (0027)
AR-36, AR-37, AR-39 and AR-40 add three tables without changing existing rows.
Older binaries refuse schema 27 through open_db's existing newer-schema guard;
rollback requires restoring a pre-migration backup.

arena_month_scores(guild_id,month,profile_id,floor,reached_at) has primary key
(profile_id,month), a (guild_id,month) index, and a composite foreign key
(profile_id,guild_id) to profiles with ON DELETE CASCADE.
arena_months(guild_id,month,settled_at) has primary key (guild_id,month) and a
guild foreign key with ON DELETE CASCADE. It has no player reference: a settled
month survives player deletion/reset and disappears only with its guild.
arena_month_places(guild_id,month,place,profile_id,floor) has primary key
(guild_id,month,place), UNIQUE(profile_id,month) (also its profile cascade index),
and the same composite profile foreign key with ON DELETE CASCADE.
All months are NOT NULL UTC YYYY-MM text, GLOB-checked with months 01 through 12;
floors and places are NOT NULL integers at least 1. Times are NOT NULL epoch seconds.

services.arena.month_key(now) returns the UTC YYYY-MM of epoch now. Only fight's
boss-win compute writes a monthly score, in the same caller-owned transaction
and existing profile-owned arena_fight receipt as Candy, tickets and best floor.
The upsert inserts the cleared floor and reached_at=now, or replaces both only
for a strictly higher floor; an equal/lower floor preserves the original time.
The guild comes from the session. Skipped floors never score: after skip 40,
the first possible score is floor 41. chain_step and heal_all_and_fight use
fight and score normally. Boss wins across UTC month boundaries score in their
respective months. Replayed fights write nothing. Fight results, compact receipt
fields, resource ledger and state output stay unchanged.

Producers: migration 0027 and services.arena; consumers: monthly ranking and
settlement (subsequent rows), profile deletion/reset and guild deletion.
Compatibility: additive schema and service helper; existing callers keep their
results. Tests: test_arena_schema, test_arena, test_deletion and
test_admin_reset_sharing, with db/forms/route migration regressions.


## Arena monthly settlement (ARENA-22)
AR-37 through AR-41 add settle(conn,guild_id,now) and the read-only
leaderboard(conn,guild_id,profile_id,now) in services.arena. No schema or fight
receipt changes. Settlement requires an active caller-owned writer transaction,
otherwise RuntimeError. It reads no session or arena_enabled flag.

One private ranking read joins this guild/month's score rows to profiles and
orders floor descending, then reached_at, profiles.created_at and profile_id
ascending. Excluded profiles (restrictions by guild/user) are omitted; paused
profiles remain. Settlement and the current-month board share this ordering.

settle processes scored months strictly before UTC month_key(now), oldest first,
when no arena_months guard exists. It returns those month keys in that order.
Place n is rank n up to len(rules.leaderboard.rewards); only scores at least
min_floor pay. Unpaid places stay empty. Each paid place gets one profile-owned
arena_month_places row and one inbox_items row per configured item, remaining=1,
resource=item, created_at=now, milestone_id=arena_month:<YYYY-MM>:<place>.
The settled-month guard is inserted even when nobody qualifies. All these writes
commit or roll back together. Repeated settlement writes nothing. There is no
settlement receipt or ledger entry; existing claim receipts/ledger and rare-pocket
limits apply when claiming, retaining rewards until their pockets have room.

leaderboard returns exactly month, rows, viewer, reset_at, last_month and last.
rows is the current UTC month's top shown entries as place/user_id/floor.
viewer is place/floor only when this profile ranks below shown, otherwise None.
reset_at is the next month's 00:00 UTC epoch; last_month is the previous UTC month.
last reads that month's stored paid places in place order with user_id and floor,
excluding now-excluded profiles. Profile deletion cascades scores/paid places;
after payout it leaves a gap and nobody is promoted. The guild-owned month guard
survives, preventing repayment. Before payout, deletion/exclusion removes a
competitor from ranking and the next rank moves up. Reads never write or settle.

Producers: services.arena and Walker.home; consumers: the later leaderboard and
inbox screens, existing claim and deletion. Additive boundaries; older receipt
and result shapes stay compatible. Tests: test_arena and test_arena_screens;
regressions: test_walker_router, test_milestones and test_deletion.


## Arena X items (0028)
AR-43 through AR-45 add arena_runs.x_attack_left and x_defense_left, each
INTEGER NOT NULL DEFAULT 0 CHECK(typeof(column)='integer' AND column>=0).
Migration 0028 preserves existing rows with both counters zero. Older binaries
refuse schema 28; rollback requires a pre-migration backup. New runs start at 0.
No table or deletion boundary changes; effects belong to their run.

services.arena.state adds stardust from the profile and x_items, mapping every
rules.x_items.items id to its inventory quantity (0 when absent).
buy_x(conn,session,item) returns invalid for an unknown id; otherwise it calls
items._buy unchanged with the configured Stardust price. It uses the router's
already-bumped session.revision in buy:<session_id>:<revision>, never
_original_revision. Ownership refusals stale/excluded pass through; insufficient
precedes bag_full and neither spends anything. Success returns exactly
{status: bought, item, stardust}, with stardust the price paid. It requires no run,
ignores Arena off, cooldown and pause, and never changes a run revision.

use_x(conn,session,run_id,revision,item,now) calls state then _live_run, retaining
lazy expiry and stale/excluded refusals. Unknown ids return invalid; an active
same-kind counter returns {status: active, left}; no held item returns missing.
Those refusals spend nothing. Paused members may use; excluded members may not.
Success returns {status: used, run}: inside the caller-owned writer transaction,
inventory decreases by 1, that counter becomes rules.x_items.fights and the run
revision increases by 1. The other counter stays unchanged. Receipt
arena_use:<run_id>:<revision>, action arena_use, carries profile_id; its ledger
line is item / <item> / -1 / arena_use with the same profile_id. Buying retains
the existing buy receipt and Stardust/item ledger lines. Fights ignore counters
until ARENA-27.

Producers: migration 0028, services.arena and items._buy; consumers: Arena
state/screens and later fight countdowns. Additive service/state boundaries;
existing snapshots and receipt formats stay unchanged. Tests: test_arena_schema
and test_arena; regressions cover screens/admin, receipt ownership and deletion.


## Arena boosted fights (ARENA-27)
AR-42, AR-44 and AR-45 extend services.arena.fight: each active X-item counter
multiplies its configured party Combatant stat (attack or defense) by
rules.x_items.multiplier. Both active kinds combine. Starting HP still comes
from the run; the enemy Combatant, battle_hp, rules and chart are unchanged.
Stored party/enemy snapshots, C7 and ENGINE_VERSION remain unchanged.

The same UPDATE that stores each fought win, loss or draw decrements both
x_attack_left and x_defense_left by one, clamped at zero. Three charges boost
three fought fights; the fourth is unboosted. Defeat ends the effect with its
run and refunds nothing. Expiry does not decrement or refund either counter.
chain_step and heal_all_and_fight share fight; an exhausted boost adds no chain
stop reason. Replayed/stale fights do not simulate or decrement again.

Counters, carried HP, progression, rewards, receipts and ledger writes commit
or roll back together, including on a ledger failure. A restart retains the
last committed count. Fight result/receipt keys and fields and ledger formats
stay unchanged. Producers: services.arena.fight; consumers: Arena screens and
chain/heal callers. Tests: test_arena; regressions: test_arena_screens,
test_battle, test_gym_battle, test_deletion and test_receipt_owner.
## Owner amendment: member prune (2026-11-14)
No schema or marker-format change. `/walker-admin prune` writes `delete` markers that carry
`actor_id` and `reason` (already valid fields; `fold` ignores them for delete), so each
deletion and its startup replay follow the existing D28 path. One `mod_audit` row per
confirmed run (target_kind guild, target the guild, action `prune`) commits in its own
writer job before the run's first marker, so a deletion replayed after a crash always has
its audit; the row may exist for a run whose first deletion never committed. Restrictions,
opt-outs and prior audit of pruned users remain. Producer: WalkerAdmin. Consumers:
`/walker-mod log`, startup replay. Tests: tests/test_admin_prune.py.

## EX-Gift schema (0030)
Migration 0030 adds `ex_gifts`, `ex_gift_recipients` and `ex_items` (EX-4, EX-6,
R4, R8, R9, R13, R20). Producers are migrations and the EX-Gift writer services;
consumers are EX-Gift send/history/claim, EX inventory and Arena services.

`ex_gifts` is the aggregate send receipt: non-null send ID primary key, sending
owner ID, scope (`all`, `server`, `user`), guild ID (NULL exactly for `all`, with
no guild foreign key), valid JSON package of 1-10 slots, nonnegative integer
`servers` and `servers_with_recipients`, positive integer `recipients`, and
`created_at`. An index on `created_at` supports history. It never stores a user
or recipient ID; the sending owner's ID remains for accountability.
`ex_gift_recipients` uniquely keys `(gift_id, profile_id)`, cascades on gift or
profile deletion, and has nullable `claimed_at` plus a `(profile_id, claimed_at)`
index. `ex_items` uniquely keys `(profile_id, item_id)`, cascades with the profile,
and stores uncapped nonnegative integer quantities of `time_gear_fragment`,
`shiny_patch`, `golden_bottlecap`, `ex_attack`, `ex_defense`, `arena_ex_voucher`.

`profiles.ex_attack_armed`, `profiles.ex_defense_armed`, `arena_runs.ex_attack`
and `arena_runs.ex_defense` are non-null integer flags constrained to 0 or 1;
existing and new rows default to 0. The `inbox_items` rebuild preserves every
existing row and `inbox_id`, widens resource to `item`, `stardust`, `candy`,
`arena_ticket`, and retains its profile index and deletion cascade.
Deleting a profile removes its recipients, EX inventory and inbox rows while
keeping aggregate `ex_gifts` receipts without recipient identifiers.

This is additive. Older code refuses schema 30 through the existing newer-schema
guard. Rollback requires a compatible backup, never lowering `user_version`.
Verification: `tests/test_ex_gift_schema.py` and the ticket-named schema/deletion
regressions; no EX-Gift service behavior is introduced by this migration alone.

## EX-Gift claim and EX inventory

`services.ex_gift` exclusively writes `ex_items`; gameplay never grants EX-items
and trading never reads or writes that table (EX-2, EX-22). This additive boundary
uses schema 0030. Producers are player claim/use writer jobs; consumers are the
EX-Gift screens and item services. Existing receipts and inbox behavior remain.
`held(profile_id)` returns all six EX IDs with zero for missing rows. `take`
atomically decrements a positive quantity and returns whether it changed a row;
quantities never fall below zero and have no storage cap.

`unclaimed(profile_id, offset)` returns ten `{gift_id, created_at, items}` rows
and the total, oldest first (gift ID breaks timestamp ties). `has_unclaimed`
uses the profile/claimed index. Unclaimed gifts never expire. `recorded(key,
action, profile_id)` returns the saved result, None for an absent key, or
`{status: stale}` for a different action or profile; callers authorize first.

`claim(conn, session, now)` requires the caller's active writer transaction.
Session ownership and exclusion precede replay (`stale` or `excluded` changes
nothing). The profile-owned receipt is `ex_claim:<session_id>:<rev>`, action
`ex_claim`, with `rev = session.get('_original_revision', session['revision'])`.
An authorized retry returns its recorded result before reading mutable state.
One `claimed_at IS NULL` update claims every unclaimed recipient row; gifts
are routed oldest first and slots retain package order. Each ordinary slot
inserts one unit into the reward inbox under `ex_gift:<gift_id>`, resource
`item`; `arena_ticket:<tier>` inserts resource `arena_ticket`, ID `<tier>`.
EX slots increment uncapped `ex_items`. One ledger line per credited EX ID is
`ex_item / <id> / +n / ex_claim`. The result is `{status: claimed, gifts, inbox,
ex: {id: n}}`, counting gifts and inserted inbox slots. With no gifts those
counts are zero and `ex` is empty. Separate sessions cannot credit a gift twice.

Recipient transitions, inbox/EX credits, ledger and receipt commit or roll back
together. Profile deletion (including prune), restored-backup marker replay
and repeated replay remove recipients, EX inventory, gift inbox rows and owned
receipts. Re-enrollment gains no old gifts; aggregate `ex_gifts` survives with
the sending owner's ID and no recipient ID. No migration or rollback change.
Verification: `test_ex_gift`, `test_deletion`, and the ticket's regressions.

## EX-Gift send

`services.ex_gift.send` runs inside the caller's active writer transaction. Its
producers are owner-confirmed gift drafts; consumers are history and subsequent
player claims. This additive service uses schema 0030 without changing it.
Checks run in order: sending owner's exclusion in the admin guild, send-ID
lookup, package validation, target resolution, then the zero-recipient refusal.
An excluded owner gets `excluded` even for a replay. A committed send ID returns
its stored package, target, timestamp and counts with `status: sent` and
`replayed: true`, before checking mutable inputs; another owner's ID is `invalid`.

Packages contain 1-10 known ordinary, Arena-ticket or EX keys, one unit per slot;
duplicates remain separate slots. Invalid packages or scope/ID combinations are
`invalid`. Unknown guilds are `unknown_server`; a user without a profile in that
guild is `no_profile`; an empty valid population is `no_recipients`. Refusals
write nothing. Draft identity, authorization and deadline checks belong to the
caller in the same writer job.

`target` reports `servers`, `servers_with_recipients` and `recipients`: `all`
counts every persisted guild (including empty ones) and every profile; `server`
counts that guild and its profiles; `user` counts that guild and its one matching
profile. Restrictions and opt-out do not filter the snapshot, and an owner may
receive their own send. Success inserts one aggregate `ex_gifts` receipt and one
set-based `INSERT INTO ex_gift_recipients ... SELECT ... FROM profiles` in the
same transaction, returning `status: sent`, `replayed: false` and stored fields.
No action receipt, moderation audit, recipient ID in the send receipt, or ID log
is created. Later enrollment (including deletion/re-enrollment) gains no old gift.

`lookup(send_id)` returns the stored row (decoded package) or None. `history`
returns ten newest rows and total count, across sending owners, using a row
offset; equal timestamps sort by descending gift ID. Rollback of the caller's
job rolls back the aggregate and snapshot together. Verification:
`tests/test_ex_gift.py` on real SQLite via `Writer.run`.

## D67 cooldown resets (migration 0029)
Migration 0029 adds nullable REAL `profiles.arena_cooldown_reset_at` and
`guilds.force_raid_reset_at`; existing rows read NULL, so nothing changes until an owner
resets. Resets clear the stored timestamp to NULL for checkin (`last_checkin_at`), gym
battle (`last_battle_at`), daily trade (`last_trade_at`), trade ping
(`last_trade_ping_at`) and feeding (`gym_deployments.last_fed_at` on the player's live
deployments). Arena run history (pruned by D74 to each profile's latest run, which is
all the cooldown reads) and the force-raid audit rows are never rewritten:
the Arena cooldown is zero when `arena_cooldown_reset_at >= ` the latest run's
`started_at`, and the force-raid cooldown ignores a last force raid at or before
`force_raid_reset_at`. Rollback: older code ignores both columns.

## Time Gear Fragment (EXG-11, additive)
Producer: services.cooldowns.time_gear; consumers: the private EX-Gift screen and
the existing D67 cooldown readers. In a writer transaction, session_owner refuses
stale or excluded members before looking up a profile-owned ex_time_gear receipt.
The key is ex_time_gear:<session_id>:<rev>, where rev is _original_revision when
present, otherwise revision. A matching receipt returns its stored result before
inventory checks; a receipt owned by another profile or action returns stale.
Without a receipt, no Time Gear Fragment returns missing and writes nothing.
Otherwise ex_gift.take spends one, and the shared D67 clear helper resets only the
current server profile's check-in, gym battle, live gym feeding, Arena new run,
daily trade and trade invite ping cooldowns. It returns status used with the six
PLAYER keys in order. The effect, profile-owned receipt and one ledger line
(resource ex_item, resource_id time_gear_fragment, delta -1, reason ex_time_gear)
commit atomically. No mod_audit row is written. Force-raid, last_share_at and
message step-credit limits stay intact. Paused members may use it. Admin reset
continues using the same updates and writing its moderation audit row unchanged.
No migration is needed. Tests: test_ex_items.py and unchanged test_cooldown_reset.py.

## Golden Bottlecap (EXG-13, additive C3)
services.iv_items.quote for golden_bottlecap returns the same CP, appraisal,
perfect and deployed fields as Bottlecap, but computes after values from
(15, 15, 15) and reads have from ex_gift.held. use checks session_owner, then
the profile-owned golden_bottlecap:<uid>:<pokemon revision> receipt before
storage.detail and every mutable refusal. Refusals are deployed, stale (not
owned or revision mismatch), perfect (all IVs 15), then missing, spending nothing.
In one writer transaction it sets all three IVs to 15 and increments revision
where UID, profile, revision and owned state match, consumes one through
ex_gift.take and records ex_item / golden_bottlecap / -1 / golden_bottlecap.
Replay returns the recorded used result even after IVs, ownership, state or
stock change. Authorization still precedes replay; foreign receipts are stale.
Ordinary Bottlecap and Vitamin retain their lowest-IV effect and existing order.
Producers: services.iv_items; consumers: EX-Gift previews and confirmations.
Tests: tests/test_ex_items.py; tests/test_iv_items.py unchanged.

## Arena EX boosts

`services.arena.arm(conn, session, item, now)` accepts only the EX boost IDs in
`rules.ex_items.items`. Invalid IDs return `invalid`. Session ownership and
exclusion are checked before the profile-owned `ex_arm:<session_id>:<rev>`
receipt, action `ex_arm`; rev is `_original_revision` when present, otherwise
`revision`. Replay returns the recorded result before inspecting mutable flags
or stock; mismatched receipt ownership/action returns `stale`. Already armed
returns `armed_already`, absent stock returns `missing`, and neither writes.
Paused members, a live run and Arena off may arm. Success takes one EX-item,
sets its profile armed flag and records `ex_item / <item> / -1 / ex_arm` with
`{status: armed, item}` in one writer transaction.

A successful new run reads both profile armed flags inside its receipt compute,
stores them as `arena_runs.ex_attack` and `ex_defense`, then clears both profile
flags atomically. Refused starts leave them armed; resuming a live run never
reads them. Armed flags survive restart. Start result and receipt shapes stay
unchanged. Ended runs never refund their flags or inventory.

Every fight (including chain steps and heal-and-fight) uses the union of active
X-counter stats and the EX run flags' `rules.ex_items.items` stats. Each stat is
multiplied once by `rules.x_items.multiplier`, for the whole run regardless of
floor changes. Stored snapshots and enemies stay unboosted. X counters, fight
results and receipts keep their existing behavior. After stale/invalid checks,
`use_x` returns `{status: ex_active}` without writes when an active run EX flag
names that X-item in its `x_item` rule; the other X kind and `buy_x` remain allowed.

This additive service contract consumes schema 0030's existing columns and
the EX inventory helpers; no migration or domain/engine change is needed.
Producers: services.arena and services.ex_gift; consumers: Arena combat and later
EX-Gift/Arena screens. Tests: tests/test_ex_items.py and tests/test_arena.py.

## EX-Raid schema (0031)
Migration 0031 implements EX-Raid R4/R10 and PLAN D2. Producers are migrations and
later owner-send writer jobs; consumers are raid spawning, join, expiry and owner
history. Existing spawn rows become kind='world', with ex_raid_id NULL, preserving
their other columns. world_spawns gains kind TEXT NOT NULL DEFAULT 'world', checked
to world/ex, and nullable ex_raid_id referencing ex_raids. The old active-guild
index is replaced by world_spawns_active_guild_kind on (guild_id,kind) WHERE
ended=0: one live spawn of each kind per server. Ended rows release that slot.
raid_participation, encounters.raid_spawn_id and both queue triggers are unchanged.

ex_raids stores ex_raid_id TEXT PRIMARY KEY NOT NULL (send ID), owner_id and
identity_id TEXT NOT NULL; nullable integer shiny (0/1), level (1-40), iv_attack,
iv_defense and iv_stamina (0-15); hours integer NOT NULL (1-24); nullable guild_id
TEXT (NULL means all servers, no FK); servers and spawned integers NOT NULL >=1;
skipped TEXT NOT NULL checked with json_valid (reason-to-count object); and
created_at REAL NOT NULL, indexed by ex_raids_created_at. NULL locks mean rolled;
zero shiny and IV locks are valid. Numeric checks require stored integer types.
The sender's ID and aggregate counts are retained, never a player, profile or
participant column. Deleting a guild cascades its spawns and preserves send history.

This is additive. Older code refuses schema 31 through open_db's newer-schema
guard. Rollback needs a compatible backup, never a live user_version decrement.
Verification: test_ex_raid_schema and the ticket-named schema/raid/deletion regressions.


## EX-Raid send
`services.raids.ex_commit` is an additive schema-0031 service inside the caller's
active writer transaction. Producers are owner-confirmed EX-Raid drafts; consumers
are raid joins, announcements and owner history. It checks the owner's exclusion
in the admin guild first, then the send ID: its owner gets the stored row with
status sent and replayed true, without validation, targeting or another spawn;
another owner gets invalid. Unknown identities, invalid locks and non-integer or
out-of-range hours return invalid without writes. Locks are nullable: shiny accepts
bool or integer 0/1, level requires integer 1-40, IVs integer 0-15; other booleans
are invalid. Hours require an integer 1-24, excluding bool.

`ex_target(conn, guild_id, now, checked)` and commit share one read of target guild
settings with a live-EX flag (kind ex, ended=0, expires_at>now). NULL guild_id means
all persisted guilds. Unknown one-server targets return unknown_server. In order,
guards count raids_off, no_channel, no_permission (including bot absent),
channel_changed and active (live EX only). The synchronous checked(guild_id,
raid_channel_id) callback resolves cached permissions inside the transaction;
no Discord I/O occurs. Preview returns status ok, servers, spawning and skipped
(reason-to-count dict), writing nothing. Commit re-evaluates the same guards.

With no eligible server, commit returns status nothing, servers and skipped,
without settlement or any other writes. Otherwise three set-based statements
settle all targeted overdue spawns with expire's effects: delete their queued and
revealed encounters and participation, and mark the spawns ended. Other encounter
states and live spawns, including World Legendaries, survive. Commit inserts one
ex_raids aggregate send record and one batched insertion of EX spawns, each with
its checked channel, ex_raid_id, pending post state, NULL spawned_by_profile_id,
and the same expires_at = now + hours*3600. It returns status sent, replayed false
and the stored row. A raised failure rolls the caller's whole transaction back.
There is no cooldown read, mod_audit or action_receipts write.

`ex_lookup(conn, send_id)` returns the stored dict or None. `ex_history(conn,
offset)` returns (up to ten newest rows, total), ordered by created_at descending
then ex_raid_id descending. Both decode skipped JSON. Verification: test_ex_raid,
test_raids, test_admin_force_raid and test_ex_raid_schema; writer hold evidence
and the live-count deployment gate are recorded separately (EXR-4, G-B).
