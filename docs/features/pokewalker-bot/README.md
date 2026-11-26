# Pokewalker Discord bot: requirements draft

Source: owner chat "Discord Pokewalker bot design" (claude.ai, 2026-11-04).
Status: Planned. This file contains requirements only. It is not a plan. The plan
loop writes the canonical `PLAN.md` here after [research](../../research/README.md) is done.

## Outcome

A Discord bot inspired by the HG/SS Pokéwalker. It counts a user's chat activity
as "steps" instead of physical steps. Steps can trigger encounters, and the user
reviews those encounters privately.

## Decided

| ID | Decision | Why |
|---|---|---|
| D1 | Steps come from the user's own messages in channels where counting is enabled. | This is the core idea. |
| D2 | The bot never announces an encounter publicly. It queues the encounter, and `/walker` shows it in an ephemeral reply with Catch/Run buttons. Each button press edits that same private message. The only public output is the opt-in share in D19. | Discord allows ephemeral messages only as replies to interactions, so the bot can't push a private notice when an encounter happens. |
| D3 | A passive ❗ reaction goes on every message that queues one or more encounters. A full queue produces no encounter or reaction. Opening `/walker` removes all of the profile's pending reactions. | Tells the user which messages queued encounters. |
| D4 | No DMs or public pings for encounters. | Many users block DMs, and pings add chat noise. |
| D5 | At most ~3 queued encounters per user. Steps still count when the queue is full, but no new encounters are created. | Matches the device's small storage and stops hoarding. |
| D6 | A per-server setting picks which channels count steps or get reactions. | Some servers won't want bot reactions everywhere. |
| D7 | Anti-farming rules are required (for example per-minute caps, ignoring repeated or very short messages, diminishing returns). | Both word counts and character counts can be spammed. |
| D8 | Mechanics are rewritten in our own words. No ROM dumps, extracted sprites/audio or copied code are committed. | Pokémon IP and reverse-engineering sources (see [PIPELINE.md](../../../PIPELINE.md)). |

### Owner decisions after the research review (2026-11-04)

These settle the conflicts in [the research synthesis](../../research/synthesis.md#2-conflicts-that-must-be-resolved).

| ID | Decision |
|---|---|
| D9 | **No daily limits anywhere. Only hourly limits.** Every cap, budget and diminishing-returns curve uses a rolling hour or a per-minute window. No UTC-day budgets or daily resets. |
| D10 | **Everything is isolated per server.** A player is `(guild_id, user_id)`. Steps, encounter queue, collection, storage, inventory, rare-item caps, currencies, Candy, active effects, companion, Pokédex, gyms and all limits belong to one server. Nothing carries over or is shared between servers. |
| D11 | **Passive item finds** are the walking item source. Dowsing is not a separate supply budget. |
| D12 | **`/checkin`**: once per hour (see D22), grants 1 Poké Ball plus one random common item, and queues one wild encounter unless the encounter queue is full. |
| D13 | **Gym control income**: while a player controls a gym, it grants one random item per hour held. The chance of a rare item (Master Ball, Shiny Lure) is double the passive-find chance of the full v1.1 table (exact values in D23). |
| D14 | **Walking companion**: the player picks one Pokémon from their collection. It earns Candy for its own Candy family as the player earns steps. |
| D15 | **Pokédex tracker**: species seen and caught, per player per server. Tracking is per species: regional and other forms count toward their species. A species becomes **seen** when an encounter is revealed (not when it is queued, so hidden encounters leak nothing). It becomes **seen and caught** on a successful catch, the starter grant, evolving into it, or receiving it in a trade (owner decision 2026-11-12). Running, fleeing, or sending a Pokémon for research never removes an entry. |
| D16 | **Onboarding**: a player's first `/walker` in a server explains the loop and grants starter items. |
| D17 | **Moderation tools** for server moderators. |
| D18 | Step unit: **words**, defined in D33 (originally characters; changed by the owner). Queued encounters do not expire. |
| D19 | **Opt-in sharing**: after a catch, a "Share this catch" button posts a public embed of the catch in the channel where `/walker` was used. Viewing a Pokémon in storage offers the same "Share this Pokémon" option. |

### Approved settings (owner, 2026-11-04)

These are playtest values. Changing one later is a deliberate requirements change.

| ID | Setting |
|---|---|
| D20 | **Steps and encounters (D9):** the first **300 accepted words (base steps) per rolling hour** each award a full step, and every later word in that hour awards **0.25** of a step. The per-message cap, 15-second cooldown and 30-per-minute cap stay; the minute cap counts accepted words (base steps) before the 0.25 reduction. One encounter per **100 awarded steps**. **There is no hourly encounter cap.** Encounters are limited only by the step curve and the 3-encounter queue (D5). **Counting:** steps are stored in hundredths. For each accepted word, look at the base steps (words) credited to the player in this server during the previous 60 minutes, by message time. If fewer than 300, the word awards 1.00 step; otherwise 0.25. The threshold counts accepted words, never awarded steps. A message that crosses 300 is split word by word. Fractions are never rounded away: the encounter, find and companion meters (D20, D21, D25) all accumulate hundredths and keep the remainder after each trigger. |
| D21 | **Passive finds (D11):** one find per 100 awarded steps, at most **3 per rolling hour**. While 3 finds have been granted in the last 60 minutes, the find meter is **frozen**: new steps add nothing to it, and no backlog builds up (as with the full queue, D5). The freeze starts **immediately** when the third find is granted. Steps from the rest of that same message are discarded for the find meter; for example, with 99 on the meter and a message awarding 20, the find triggers and the other 19 are dropped. Whatever remains on the meter at that moment is kept. Use the weight table in [items-and-catching](../../research/go-systems/items-and-catching.md#v1-item-scope-and-walking-drops). **In v1** the Star Piece (50) and Evolution item (200) rows are removed, because those items arrive in v1.1. The remaining weights total 9,750 and are used as they are; for example, the Master Ball is 10/9,750 ≈ 0.10%. **From v1.1** the full 10,000-weight table applies. |
| D22 | **Check-in (D12):** available again **60 minutes after the last successful check-in**, not on the clock hour. |
| D23 | **Gym income (D13):** one item for each full hour held. Each completed hour gets exactly one reward receipt. `/gym rewards` pays the completed hours that have no receipt yet, and ending the deployment pays any remaining ones, so no hour is paid twice. **Exception:** when a moderator excludes the holder (D31), unpaid hours are forfeited. Uses the full passive table (D21, v1.1 form) with the Master Ball raised to **20** and the Shiny Lure to **100**, and the Poké Ball row lowered from 5,000 to **4,940**, so the total stays 10,000: exactly **0.2%** and **1%**. By owner decision 2026-11-12 the table also has a **Vitamin ×1: 100** row (1%), paid for by lowering the Poké Ball row to **4,840**; the total stays 10,000. At most one held gym per player per server. |
| D24 | **Gym tenure:** a defender goes home **8 real hours** after deployment. This replaces the researched activity-day fatigue and 7-day backstop, so one deployment earns at most 8 gym items. |
| D25 | **Companion (D14):** 1 Candy for the companion's **own evolution family** per **150 awarded steps**. The companion can be changed at any time, and progress toward the next Candy is kept. The meter belongs to the player's server profile, not to a Pokémon. Each Candy goes to the family of whichever Pokémon is the companion at the moment the meter reaches 150. Restrictions are in D30. |
| D26 | **Onboarding (D16):** the player picks a starter (D34), then gets 30 Poké Balls, 5 Razz Berries, and the first encounter queued immediately. |
| D27 | **Sharing (D19):** the server can turn sharing off. At most one share per player per minute. The bot needs `EMBED_LINKS` plus `SEND_MESSAGES` in a normal channel, or `SEND_MESSAGES_IN_THREADS` in a thread; if they are missing, the button explains why rather than failing silently. |
| D48 | **Shares show a picture (D19).** Share embeds include the Pokémon's sprite as the embed image, hotlinked from the PokéAPI sprites repository at a **pinned commit**. Discord fetches it; the bot hosts and renders nothing. Use the exact form, gender and shiny state: the front sprite (shiny or not) of that form, and the female sprite where the species has gender differences (D53). If no matching sprite exists, send the share without an image and never substitute a non-shiny or base-form picture. The embed text (name, CP, shiny, catcher) stays complete without the image. |
| D49 | **Pictures everywhere a Pokémon appears.** Every screen showing **one** Pokémon includes its picture, using the same exact-form, exact-shiny sprite rule and no-substitute fallback as D48. **v1** hotlinks sprites: the encounter reveal and catch result show the wild Pokémon as the embed image; `/walker` shows the companion as the embed thumbnail; the storage details view and Pokédex entries show the selected Pokémon. **No version renders images (owner decision 2026-11-04):** every picture, in v1, v1.1 and v2, is the hotlinked sprite, which Discord fetches. **Lists of many Pokémon (storage pages, the Pokédex list) are text only**; opening one entry shows its picture. **v2** gym screens (matchup, battle result, defender) show the relevant sprites as embed images or thumbnails. Text always carries the full information. |
| D28 | **Data deletion:** `/walker-account delete-data` wipes the player's data in the **current server only**. Profile IDs are random UUIDs, never reused, even after a restore. **Deletion markers:** before deleting, the bot appends a minimal marker (the deleted **profile ID**, server ID, time) to a small marker log outside the game database, and syncs it to disk. Then it deletes the profile. On every startup, any marked profile that still exists is deleted again, which also finishes a deletion interrupted by a crash. The marker log is copied off-machine with every hourly backup, and a restore always uses the **newest** marker log available, deleting only those exact profile IDs, so a player who re-enrolled later (and so has a new profile ID) is untouched. Accepted limit: if the whole host is lost, deletions made after the last **successful** off-machine copy of the marker log can be lost along with other data from that period. Normally that is under an hour, but longer if uploads have been failing, so the age of the last successful copy is monitored with the backups. Deleting a profile that holds a gym ends that deployment exactly as an exclusion does: the defender is removed, unpaid hours are forfeited (D23), and battles in progress against it are aborted. Nothing is ever credited to a later profile. **Retention exceptions:** moderation audit entries about the player and any **active** restriction (pause, exclusion, share ban) are kept, keyed by `(guild_id, user_id)` rather than by profile, so they also apply to a re-enrolled profile. A **raid participation record** (server, user, spawn) is also kept, but only until that spawn expires (D60). The privacy text says so, and the delete-then-re-enroll case is a required test. Backups are pruned by **age alone**: anything older than 28 days is deleted locally and off-machine, whether or not newer uploads succeed. A failed prune raises an alert and is retried, so deleted data leaves all backups within 28 days, or as soon as the off-machine store is reachable again. The privacy text states this. |
| D29 | **Check-in common item (D12):** one roll, weights out of 100: **Great Ball ×1: 34** (35 before the owner decision 2026-11-12), **Razz Berry ×1: 30**, **Poké Ball ×2: 20**, **Pinap Berry ×1: 15**, **Vitamin ×1: 1** (owner decision 2026-11-12). It never grants rare items. Like passive finds, a pack that doesn't fit in a full bag becomes 10 Stardust. The guaranteed Poké Ball is granted **first**, then the random pack is checked against the space left. Each converts to 10 Stardust on its own if it doesn't fit. A check-in always succeeds and always restarts the 60-minute timer. |
| D30 | **Companion restrictions (D14):** the current companion cannot defend a gym, be sent for research, or be selected as a gym attacker. A Pokémon deployed to a gym cannot be made the companion. A player with no companion still earns steps; only companion Candy pauses. |
| D31 | **Moderation tools (D17):** see the list below. |
| D32 | **Gym defender weakening (D24):** the defender's battle HP is `ceil(canonical_HP × (2.0 − 0.1 × h))`, where `h` is the number of full hours since deployment (0–7). That is 2.0× when placed and 1.3× in its last hour; at 8 hours it goes home. The value is frozen when a battle starts. Stored CP, level, IVs and HP never change. Feeding Razz Berries (D62b) raises it back toward 2.0×. |
| D33 | **One step per word (D18).** A word is a Unicode word segment ([UAX #29](https://www.unicode.org/reports/tr29/)) with at least 2 letters or digits, counted after removing URLs, mentions, emoji, code blocks and quoted lines. A message needs at least **4** eligible words, and at most **20** count. The same word, ignoring case, counts at most **3** times per message. **Order:** filter words, apply the repetition cap, check the 4-word minimum, then apply the 20-word message cap, cooldown and rate caps. Example: "hello hello hello hello" leaves 3 eligible words after the cap, so the message is rejected. The duplicate-message window, 15-second cooldown, 30-steps-per-minute cap and every D20 number stay the same: an average English word is about 5 characters, so one word replaces the old 5-character step. |
| D34 | **Starter choice (D16).** On their first `/walker` in a server, the player picks one starter from the base forms of every main-series generation's starter trio: Generations 1–9, 27 species. They get exactly one starter per server profile. The starter's species and evolution family count as part of the launch roster. |
| D35 | **Release split:** see the table below. |
| D36 | **CP only, no visible levels.** Players see Combat Power, never a Pokémon level. Level stays an internal value (`level_x2`) because CP, power-up cost and catch difficulty are calculated from it. The power-up screen shows CP before → after and the cost. The details view shows CP, HP and the IV appraisal, but no level. |
| D37 | **Full roster.** Every main-series species in the pinned PokéAPI snapshot can be caught, including species Pokémon GO has not released. Each species' default form and its **regional forms** (Alolan, Galarian, Hisuian, Paldean) are separate encounters. **Legendary and Mythical** Pokémon can be caught as very rare walking encounters. **No special battle mechanics or transformations:** no Mega Evolution, Primal Reversion, Dynamax/Gigantamax, Z-Moves, Terastallization or other battle-only forms and moves. These forms are never encounters, items or gym options. Other cosmetic forms (Unown letters, Vivillon patterns and similar) use the default form for now. One exception: Ditto transforms (D66). |

#### D35: Release split

Each release must be playable on its own in a single server. A row only depends on earlier rows.

| Release | Contents |
|---|---|
| **v1: walking loop** | Enrollment, onboarding with starter choice and starter kit; item-to-Stardust conversion (D61); `/walker-account privacy`, `opt-out`, `delete-data`; server channel config; word steps and anti-farming; 3-encounter queue and ❗; `/walker` reveal and catch (balls, berries, Master Ball confirmation, flee); CP and IV appraisal (level hidden, D36); paged storage view (250 slots, D44); send for research; Candy and Stardust; power-up; passive finds; `/checkin`; walking companion; Pokédex; type-themed routes, number set by the planner (D45); shiny and Shiny Lure; hotlinked sprites on encounter, catch, companion, storage-detail, Pokédex and share screens (D48–D49); moderation tools except `gym-recall` and `/walker-admin raids`; owner `/admin`; backups and the systemd service. |
| **v1.1: depth** | Evolution (Candy plus the D55 evolution items, with the Stardust purchase); Star Piece; storage and bag expansion; route unlocks. |
| **v2: gyms** | Per-server gyms and admin commands; the gym-only survivor roll, World Legendary Ticket, `/raid` and `/walker-admin raids` (D60); auto-simulated battles with text results and hotlinked sprites (D49); 8-hour tenure with hourly weakening; hourly gym income; `/walker-mod gym-recall`. |
| **Later** | Peer visits; a dowsing presentation for finds; interactive battle turns; raid *battles* (fighting a boss before catching; D60's catch-only `/raid` is v2); trading; Candy XL; events and featured routes. |

Why this split: v1 is the smallest version that has a reason to come back (catching, the
companion, the Pokédex) plus a place to spend resources (power-up). Its screens hotlink sprites,
so it needs no image rendering (no version renders images, D49). Gyms come later because they
need a stable roster, stats and moves, and the most transaction design.

#### D31: Moderation tools

All moderation commands are guild-only and reply ephemerally. They sit under `/walker-mod`
(default visibility Moderate Members), except the two Manage Server actions, which sit under
`/walker-admin` (default visibility Manage Server) so that Discord does not hide them from
anyone allowed to use them. `/walker` itself has no subcommands; account controls use
`/walker-account privacy`, `opt-out` and `delete-data`, because a Discord command with
subcommands cannot also be run bare. Every
command that **changes** something requires a reason and writes a moderation audit entry. The
read-only `status` and `log` need no reason and are not audited. The handler rechecks permissions on every use. Moderators never see message content.

| Command | Permission | Effect |
|---|---|---|
| `/walker-mod status member` | Moderate Members | Show a member's game summary in this server: enrolled/paused/excluded state, steps credited in the last hour and in total, steps discarded by anti-farming in the last hour, queue size, catches, and recent moderation actions. |
| `/walker-mod pause member duration? reason` | Moderate Members | Stop the member earning steps, finds, check-ins and companion Candy in this server, indefinitely or for 1 h / 24 h / 7 d. They can still open `/walker` and resolve queued encounters. `/walker` shows them that earning is paused and until when. |
| `/walker-mod resume member reason` | Moderate Members | Lift a pause early. |
| `/walker-mod exclude member reason` | Moderate Members | Block the member from every bot feature in this server. Their data is kept, and any gym defender is sent home; its unpaid hours are forfeited (D23). They can still use `/walker-account privacy` and `/walker-account delete-data`. |
| `/walker-mod include member reason` | Moderate Members | Reverse an exclusion. |
| `/walker-mod share-ban member reason` / `share-unban` | Moderate Members | Remove or restore the member's Share buttons in this server. |
| `/walker-mod gym-recall gym reason` | Moderate Members | Send a gym's defender home. Income for full hours already held is still paid. |
| `/walker-admin reset member reason` | **Manage Server** | Delete the member's profile in this server, after a confirmation that names the member and what is lost. It cannot be undone; it uses the same deletion markers as D28, so a restore cannot bring the profile back. |
| `/walker-admin raids on\|off reason` | **Manage Server** | Allow or block World Legendary spawns (D60) in this server, and pick the channel for the spawn announcement. Off by default until a channel is set. |
| `/walker-admin sharing on\|off reason` | **Manage Server** | Turn the Share feature on or off for the whole server. |
| `/walker-mod log member?` | Moderate Members | Show the last 25 moderation actions in this server, optionally for one member. |

Moderation cannot grant or edit items, Pokémon, Candy or Stardust. The audit records actor,
target, action, reason and time. It is deleted with the server's data, and a target's
`delete-data` does not remove moderation entries about them.

### Full-roster rules (D38–D41, approved by the owner 2026-11-04)

- **D38: Encounter model for the full roster (D37):** two routes with six slots each cannot hold
  over 1,000 species. Instead, each route has **type weights**; for example, a forest route
  favours Grass, Bug and Poison. The roll is over **encounter identities**: each species' default form, each regional form,
  and each D52 separate-encounter form, each with its **own** types, base stats and tier
  (Alolan Vulpix is Ice, ordinary Vulpix is Fire). An encounter first rolls a rarity tier,
  then picks an identity of that tier in proportion to its **route weight**: the higher of
  the route's weights for that identity's one or two types. Identities with weight 0 on that route are not eligible. The
  Legendary/Mythical tier ignores route types and picks uniformly among all of them. Proposed tiers, derived
  automatically from PokéAPI data. **Amended by D46 (wild final-stage restriction) and D50 (tier chances):**

  | Tier | Rule | Chance per encounter |
  |---|---|---|
  | Common | Base stage or single-stage species, base-stat total < 400 | 60% |
  | Uncommon | Middle stage with total < 500, or base/single-stage with total 400–499 | 30% |
  | Rare | Any non-final stage, or single-stage species, with total ≥ 500 | 3% |
  | Evolved | Final stage of a family with 2 or more members | 6% |
  | Legendary/Mythical | PokéAPI `is_legendary` or `is_mythical` | 1%, ignoring route types |

  A single-stage species is one that neither evolves nor evolves from anything; its total
  decides its tier. The tier sets the catch class: BCR 0.50, 0.30 and 0.15, 0.15 for Evolved,
  and **0.05** for Legendary/Mythical, which never flee after a failed throw (D47). Shiny odds
  stay 1/256 for every tier.
- **D39: GO-style stats for the full roster (D37):** calculate GO base stats for every species with
  the documented conversion, and label them as the bot's values. Every `round` in the
  conversion rounds halves **up** (`floor(x + 0.5)`), never to even. Fixture: Attack 5,
  Special Attack 35, Speed 50 gives `round(2×(7×35+5)/8) = round(62.5) = 63`, then
  `round(63 × 0.95) = round(59.85) = 60`. Apply no GO-specific
  exceptions: for species GO hasn't released there is nothing to match, and for released ones
  exact GO parity was never required.
- **D40: Candy and evolution for the full roster (v1.1):** Candy families come from PokéAPI
  evolution chains. Every evolution costs Candy by stage depth, not by member count. In a family whose
  longest chain has one evolution step, every evolution costs **50**; this includes Eevee's
  eight branches. In a two-step family, depth 0→1 costs **25** and depth 1→2 costs **100**;
  Applin→Flapple costs 25 and Dipplin→Hydrapple costs 100. *(Wording clarified 2026-11-04;
  the rule is unchanged.)* Evolution items follow D55. Every other condition (trade, friendship, time, location,
  move) becomes Candy-only, so every evolution is achievable. **Exception (D54): gender
  conditions are kept**, because a Pokémon keeps its gender (D53) when it evolves. For
  example, only female Combee become Vespiquen.
- **D40a: Catch rewards for the full roster.** Catch Candy and Stardust follow evolution
  depth in the species graph: depth 0 (including single-stage species) gives **3 Candy +
  100 Stardust**, depth 1 gives **5 + 300**, and depth 2 gives **10 + 500**.
  Legendary/Mythical species give **10 + 500**. The content import assigns this for every
  identity and checks that none is missing.
- **D40b: Gym start quota (v2).** The researched "5 battle starts per player per UTC day" is
  retired under D9. The cooldown after each completed battle is the only start limit: **5
  minutes** (10 before the owner decision 2026-11-12, D62).
- **D41: Legendary/Mythical rules (D37):** by default they cannot defend gyms but can attack, following GO; a server can allow them to defend (D63). They
  can be the companion, and they are protected from bulk research send like shinies.
### Starter and language (D42–D43, approved by the owner 2026-11-04)

- **D42: Starter stats (D34):** hidden level 10, each IV rolled 10–15, never shiny, gender rolled at creation
  from the species' `gender_rate` (as in D53), and favorited by default so it is protected from research send. It becomes the player's
  companion automatically and can be swapped at any time.
- **D43: English only.** Bot text, commands and step counting target English. Under the default
  UAX #29 rules each Chinese/Japanese ideograph is a one-character segment, which D33's
  two-character minimum rejects, and a run of Thai text is one word. That is accepted for now. Supporting other languages is a future
  requirements change.

### Storage, routes and scarcity (D44–D47, approved by the owner 2026-11-04)

- **D44: Storage size.** Pokémon storage starts at **250** (was 100). The 250-unit bag is
  unchanged. Expansion purchases stay in v1.1.
- **D45: More routes in v1.** v1 ships more than 2 type-themed routes. The planner sets the
  count and each route's type weights, based on the number of species, their types and
  their environments: PokéAPI `habitat` where present (it only covers early generations),
  otherwise types. Every non-legendary **encounter identity** (D38: default, regional and D52 forms) must be eligible on at least one v1 route; the content build checks this.
  Route unlocks stay in v1.1.
- **D46: Wild final-stage restriction.** Final evolutions of multi-member families appear
  only in the Evolved tier (D38; 6% after D50), so evolving stays the main way to get them.
- **D47: Scarcity is intended.** Legendaries and Mythicals are meant to drain balls: a 0.05
  catch class, no flee, and they hold a queue slot until caught or run from. Walking finds
  plus `/checkin` deliberately do **not** fully cover a top-pace player's ball use. Gym
  income (D13, D23) is the intended extra source. The economy simulation should confirm a
  shortfall that holding a gym closes; it should not remove the shortfall.

### Forms research decisions (D50–D58, approved by the owner 2026-11-04)

From the [forms research review](../../research/synthesis.md#7-review-of-the-pokéapi-forms-research-pr-6),
based on [pokeapi-forms.md](../../research/data-visuals/pokeapi-forms.md).

- **D50: Tier chances and empty tiers.** Common 60%, Uncommon 30%, Rare 3%, Evolved 6%,
  Legendary/Mythical 1% (see the D38 table). Across the whole roster each tier is then strictly rarer per **encounter identity**. A species with a regional form has two identities, so it is correspondingly more common. That is a baseline
  target; route filtering and redistribution may change the order on a single route, and that
  is acceptable.
  If a route has no eligible identity in the rolled tier, that tier's chance is spread
  proportionally over the route's other non-empty **non-legendary** tiers. Legendary/Mythical
  always stays at exactly 1%.
- **D51: Content source pin.** Content builds from PokéAPI commit
  `e5b79b2e15d7c50735a945936afd4cd1cfd94eae`, using the research's filter and
  named-exception list. Updating the pin is a reviewed content change. The roster baseline is
  1,082 identities before D52 additions.
- **D52: Non-regional forms with different stats.**
  - *Default form only:* Deoxys, Dialga/Palkia/Giratina Origin, Tornadus/Thundurus/Landorus/
    Enamorus Therian, Kyurem, Necrozma and Calyrex fusions, Hoopa, Shaymin, Zygarde 10%,
    Arceus and Silvally types, Ogerpon masks, Eternal Flower Floette, Partner Pikachu/Eevee,
    Rotom appliances, Roaming Gimmighoul, and Minior (Meteor only, no cores).
  - *Separate encounters:* Wormadam cloaks, Oricorio styles, Pumpkaboo and Gourgeist sizes,
    Bloodmoon Ursaluna.
  - *Evolution branches* chosen when evolving: Lycanroc forms, Urshifu styles.
  - There is no form-change mechanic.
- **D53: Gender.** Gender is rolled when an encounter is queued, from PokéAPI `gender_rate`,
  and frozen. It picks the female sprite where `has_gender_differences`, and the variety for
  Indeedee, Basculegion and Oinkologne. For those three, the encounter identity is the
  species: its tier and route weight come from the default (male) variety, and the
  gender rolled afterwards picks which variety is created. **Exception:** for these three,
  gender is rolled **50/50** whatever PokéAPI's `gender_rate` says. The pinned data gives
  Oinkologne `gender_rate = 0`, which would make its female variety unreachable. The content
  build checks that both varieties of all three are reachable. Genderless species have none.
- **D54: Evolution routing.** Evolution uses the form-aware routes; for example, only Galarian
  Linoone evolves to Obstagoon. Tiers use the species graph. Forms that matter only for
  evolution (White-striped Basculin, Own Tempo Rockruff, Burmy cloaks) use the default
  appearance; the player chooses the branch target when evolving, and a Burmy's gender
  decides Mothim or Wormadam. Gender conditions are the one kept exception to D40's
  condition stripping.
- **D55: Evolution items (amends D40 and the earlier 7-item list).** The item set is every
  main-series evolution item that a retained route uses in the pinned data: elemental stones,
  King's Rock, Metal Coat, Dragon Scale, Up-Grade and so on. There is no Sinnoh or Unova
  Stone. Item drops and the 500-Stardust purchase cover exactly this set.
- **D56: Shedinja** is catch-only, as a wild Evolved-tier encounter. Nincada evolves only to
  Ninjask.
- **D57: Ultra Beasts and Paradox Pokémon** follow PokéAPI's flags. Ultra Beasts and the
  ordinary Paradox Pokémon have neither flag, so they use the normal tiers and D41 does not
  apply to them. **Koraidon and Miraidon** are Paradox Pokémon but flagged Legendary in
  PokéAPI, so they are Legendary: 1% tier, BCR 0.05, D41, and the D59 Paradox duo group.
- **D58: Eternamax** is excluded as a battle-only transformation (D37), despite its PokéAPI
  flag. Arceus's legacy "unknown" type form is excluded.

### Pokédex milestones (D59, owner request 2026-11-04; reward contents set by the reviewer)

- **D59: One-time Pokédex milestone rewards (v1, with D15).** Each milestone pays once per
  server profile, as soon as its condition is met. Milestones count **caught** species (D15).
  Pokédex entries are never removed, so a milestone can never be lost. Rewards go to a
  **reward inbox** on `/walker`, and **Claim** moves whatever fits. Ordinary items wait for
  bag space and rare items for an empty rare pocket, so a milestone reward is never converted
  or lost. Percentages use the species count of the installed content (1,025 at the D51 pin);
  a milestone already earned stays earned if that count changes.

  Reward bundles, set by difficulty. All items exist in v1. The economy simulation checks
  their size before launch.

  | Bundle | Contents |
  |---|---|
  | Bronze | 10 Great Balls, 5 Razz Berries, 500 Stardust |
  | Silver | 10 Ultra Balls, 3 Golden Razz Berries, 2 Rare Candy, 2,000 Stardust |
  | Gold | 20 Ultra Balls, 5 Golden Razz Berries, 5 Silver Pinap Berries, 5 Rare Candy, 5,000 Stardust, 1 Shiny Lure |
  | Platinum | 30 Ultra Balls, 10 Golden Razz Berries, 10 Rare Candy, 15,000 Stardust, 1 Master Ball |
  | Diamond | 50 Ultra Balls, 20 Golden Razz Berries, 25 Rare Candy, 50,000 Stardust, 1 Master Ball, 1 Shiny Lure |

  | Milestone | Condition | Bundle | Why this tier |
  |---|---|---|---|
  | Pokédex 5% / 10% | 52 / 103 species caught | Bronze / Bronze | Common and Uncommon catches alone |
  | Pokédex 25% | 257 | Silver | Needs most route types |
  | Pokédex 50% | 513 | Gold | Needs Rare and Evolved species, or evolution (v1.1) |
  | Pokédex 75% / 90% | 769 / 923 | Platinum / Platinum | Nearly every non-legendary species |
  | Pokédex 100% | 1,025 | Diamond | Every Legendary and Mythical |
  | Starter trio, ×9 | The three base starters of one generation (Kanto 1/4/7, Johto 152/155/158, Hoenn 252/255/258, Sinnoh 387/390/393, Unova 495/498/501, Kalos 650/653/656, Alola 722/725/728, Galar 810/813/816, Paldea 906/909/912) | Bronze each | Common-tier species; the chosen starter already counts |
  | All 27 starters | Every trio above | Gold | Spread across many route types |
  | Region complete, ×9 | Every species of one generation, Legendaries and Mythicals included | Platinum each | Includes that region's Legendaries |
  | First Legendary / first Mythical | Any one caught | Silver / Silver | 1% tier, then the 0.05 catch class |
  | Legendary group, ×19 | Birds 144/145/146; Beasts 243/244/245; Tower duo 249/250; Regis 377/378/379/486/894/895; Eon duo 380/381; Weather trio 382/383/384; Lake trio 480/481/482; Creation trio 483/484/487; Swords of Justice 638/639/640; Forces of Nature 641/642/645/905; Tao trio 643/644/646; Aura trio 716/717/718; Guardian deities 785–788; Light trio 791/792/800; Hero duo 888/889; Calyrex and steeds 896/897/898; Treasures of Ruin 1001–1004; Paradox duo 1007/1008; Loyal Three 1014/1015/1016 | Platinum each | Several specific Legendaries |
  | Mythical set, ×5 | All Mythicals of one generation that has two or more: Gen 3 385/386; Gen 4 489–493; Gen 5 494/647/648/649; Gen 6 719/720/721; Gen 7 801/802/807/808/809 | Platinum each | Several specific Mythicals |
  | All Legendaries / all Mythicals | All 71 / all 23 | Diamond / Diamond | The full rare pool |
  | Ultra Beast first catch, ×11 | First catch of each: 793 Nihilego, 794 Buzzwole, 795 Pheromosa, 796 Xurkitree, 797 Celesteela, 798 Kartana, 799 Guzzlord, 803 Poipole, 804 Naganadel, 805 Stakataka, 806 Blacephalon | Silver each | Owner exception: Ultra Beasts aren't Legendary in PokéAPI (D57) |

  Regional forms count toward their species (D15), so Galarian birds complete the Birds group.

  **Evolution-line milestones (owner request 2026-11-04).** Catching every species of an
  evolution family pays a one-time **25 Candy of that family + 1 Ultra Ball + 250 Stardust per
  species in the line** (500 for a two-species line, 750 for three, 2,250 for Eevee's nine). A family
  qualifies when it has two or more species joined by at least one real evolution; in the
  D51 pin that is **340 families covering 824 species**. Single-species families do not
  qualify. Neither does Phione/Manaphy, which share a chain ID but have no evolution between
  them (D54). Species gained by evolving count, because evolving marks the result as caught
  (D15). Four lines contain Legendary or Mythical species and also pay a difficulty bundle:

  | Line | Species | Extra bundle | Why |
  |---|---|---|---|
  | Type: Null line | 772, 773 | Gold | One specific Legendary catch, then evolve |
  | Kubfu line | 891, 892 | Gold | Same |
  | Meltan line (Mythical) | 808, 809 | Gold | Same, for a Mythical |
  | Cosmog line | 789, 790, 791, 792 | Platinum | Both Solgaleo and Lunala branches: two Cosmog, or two lucky catches |
  | Poipole line (Ultra Beast) | 803, 804 | Silver | Owner exception: Ultra Beasts aren't Legendary in PokéAPI (D57), but their line still earns a bundle |

  The content build derives the list from the pinned families (D54) and fails if a
  qualifying family has no milestone.

  **Required acceptance case for awarding:** a catch completes a milestone, the process restarts
  after the award commits, and completion checking runs again. Exactly one award must exist,
  keyed by (profile, milestone), and its earned record and inbox contents commit together.

  **Required acceptance case for the inbox:** a Gold reward is claimed while the Shiny Lure
  pocket is full, so Stardust and items are credited and the Lure stays in the inbox. Then
  the player clicks Claim twice at once, and the process restarts after commit but before
  the reply. Credited plus remaining quantities must always equal the original reward, and
  no currency is ever paid twice.

### Gym survivor reward and World Legendaries (D60, owner request 2026-11-04; weights and catch details set by the reviewer)

- **D60: Survivor roll (v2).** A defender that completes its full 8-hour tenure (D24)
  **without being defeated** earns its owner one extra **survivor roll** when it goes home,
  in addition to the hourly items (D23). Every survivor roll also pays a flat **500 Stardust**,
  whatever the item outcome. Recall, moderator recall, exclusion or a lost battle
  forfeits it. The roll uses a **gym-only table** that never appears in passive finds or
  check-ins. Weights out of 10,000:

  | Outcome | Weight | Chance |
  |---|---:|---:|
  | 5 Ultra Balls (weight reduced by owner decisions 2026-11-12) | 1,600 | 16% |
  | 3 Golden Razz Berries | 2,000 | 20% |
  | 3 Silver Pinap Berries | 1,500 | 15% |
  | 5 Rare Candy | 1,500 | 15% |
  | 2 Star Pieces | 1,000 | 10% |
  | Shiny Lure | 800 | 8% |
  | Master Ball | 600 | 6% |
  | Companion Mirror (owner decision 2026-11-12) | 500 | 5% |
  | Bottlecap (owner decision 2026-11-12) | 400 | 4% |
  | **World Legendary Ticket** | 100 | 1% |

  Rewards land in the D59 reward inbox, so a full bag or rare pocket never converts or loses
  them.

- **World Legendary Ticket.** A rare item, at most 1 held; a second waits in the inbox. Using
  it from `/walker` (with a confirmation) spawns a **World Legendary** in that server.
  - The spawn is one random **Legendary** encounter identity (Mythicals excluded), chosen
    uniformly and ignoring routes.
  - It lasts **60 minutes** from the spawn, measured in UTC and kept across restarts.
  - Only one World Legendary can be active per server. The ticket is consumed only when the
    spawn is committed, and never comes back; if raids are off, no channel is set, the bot lacks permission to post
    there, or one is already active, it is refused and kept.
  - The bot posts **one public embed** with the Pokémon's picture (D48 sprite rules) in the
    admin-chosen raid channel, naming the species and the despawn time. This is a deliberate
    exception to D2: no pings and no DMs (D4). Delivery is **at most once**. Every send attempt for a spawn reuses one Discord
    `nonce` with `enforce_nonce`, and the bot retries only within Discord's short nonce
    window. Once any attempt might have reached Discord (a timeout or a crash), the bot never
    posts again for that spawn. A missing announcement is accepted over a duplicate. **A
    committed spawn is never refunded or cancelled.** The permission check before spending
    is the only guard. Members can still find the spawn
    with `/raid`. Required acceptance case: crash after Discord accepts the post but before its
    ID is saved, then restart. There must be no second post and no refund.
- **`/raid`** works only while a World Legendary is active in the server; otherwise it
  explains that none is active. Any enrolled, non-excluded member can join once per spawn. Running
    `/raid` again during the same spawn reopens that player's saved encounter; it never
    creates or rerolls another. Participation is keyed by (server, user, spawn), not by
    profile, and survives `delete-data` until the spawn expires (D28). Required acceptance
    case: join → delete data → re-enroll → `/raid` gives no new encounter.
  - Joining gives the player a **private encounter** of the spawn's exact identity, species
    and form; Galarian Articuno stays Galarian. It is outside the
    3-encounter queue (D5) and has its own level, IVs, gender and shiny roll (1/256; a Shiny
    Lure active at join time applies, as for any encounter generated while it is active).
  - It uses the normal catch flow with the Legendary catch class (BCR 0.05, never flees,
    D38/D47).
  - When the spawn expires, unfinished raid encounters disappear; balls already thrown stay
    spent. A catch counts for the Pokédex and every D59 milestone.
- **Required acceptance case (expiry):** with an injected clock, open a raid catch panel before
  expiry, advance past expiry while cleanup is still pending, then press Throw. The throw is
  rejected and spends nothing. A catch committed before expiry survives cleanup.
- **Required acceptance case:** interrupt a survivor return after the roll is saved but before
  it finishes, then retry. There must be one saved roll, one 500-Stardust award and one
  completed return; the return and its payout commit together.

### Converting items to Stardust (D61, owner request 2026-11-04; values set by the reviewer)

- **D61: Item conversion (v1).** From the `/walker` bag, a player picks an item and a
  quantity. The bot previews the total, and a confirmation converts the items to Stardust in
  one transaction. Conversion can't be undone. Rare items need a second confirmation that
  names them. The rates sit deliberately below what the items are worth, so conversion
  frees bag space and doesn't become an income source:

  | Item | Stardust per unit |
  |---|---:|
  | Poké Ball | 2 |
  | Great Ball | 5 |
  | Ultra Ball | 10 |
  | Razz Berry, Pinap Berry | 5 |
  | Golden Razz Berry, Silver Pinap Berry | 25 |
  | Rare Candy | 20 |
  | Star Piece (v1.1) | 50 |
  | Evolution item (v1.1; sells for 500) | 100 |
  | Master Ball, Shiny Lure | 500, the same as the duplicate rule |
  | Vitamin (owner decision 2026-11-12; sells for 5,000) | 500 |
  | Bottlecap (owner decision 2026-11-12) | 2,500 |
  | World Legendary Ticket (v2) | Can't be converted |

  For scale: a bag of 30 Poké Balls converts to 60 Stardust, while an ordinary catch pays
  100–500. Items waiting in the reward inbox can't be converted until claimed. Required
  acceptance case: confirm the same conversion of 5 of 20 Poké Balls twice, including a
  restart after commit but before the reply. The result must be exactly 15 balls and +10
  Stardust, using the action-receipt rule.

### Bottlecap, Vitamin and ball trade-up (owner decision 2026-11-12)

The owner requested: "Create a gym survivor item called Bottlecap which increases the lowest
IV to max on a pokemon, and if the pokemon is already maxed on all 3, don't allow the item to
be used on the pokemon. Make sure it updates the Stars. Create a more common item called
Vitamin which increases the lowest IV by one, and add it as a rare item to the pool of gym
hourly rewards and a 1% chance in the /checkin pool. Allow users to buy Vitamins at the cost
of 5000 each." and "Also implement a trade-up system for pokeballs, 2 pokeballs for 1 great
ball, 2 great balls for 1 ultra ball in the bag." The approved design:

- **Bottlecap and Vitamin** are ordinary stackable Bag items. They come from the survivor roll
  (Bottlecap, D60), the hourly gym income (Vitamin, D23), check-ins (Vitamin, D29) and a Bag
  purchase of **5,000 Stardust** per Vitamin. They convert at 2,500 and 500 Stardust (D61).
- Used from a Pokémon's details on one owned Pokémon, they change its **lowest IV** (ties go
  to Attack, then Defense, then Stamina): a Bottlecap sets it to 15, a Vitamin adds 1. Both
  are refused, spending nothing, when all three IVs are 15, and for a gym defender. A private
  preview shows the CP and Appraisal stars before and after, never the IVs or the hidden
  level (D36). Each use spends exactly one item once, even on a double press or restart, and
  changes the Pokémon's revision, so a pending trade offer of it is refused.
- **Trade up** in the Bag turns 2 Poké Balls into 1 Great Ball, or 2 Great Balls into 1
  Ultra Ball, for a chosen quantity after a preview, in one transaction. Master Balls are never
  traded up.

### One attacker and berry feeding at gyms (D62, owner decision 2026-11-12)

The owner requested: "The three pokemon party from pokemon go is unfair as there is only one
defending pokemon in gyms in our system. Thus, limit it to 1 pokemon to attack and put a 5
minute cooldown on gym challenges. Also, allow gym defenders to feed berries to heal their
defending pokemon once every 10 minutes, restoring .5x to a max of 2x hp." The owner then
chose that feeding heals only the hourly weakening (battles still leave no lasting damage)
and that only Razz Berries can be fed. The approved design:

- **D62a: One attacker.** A gym challenge uses exactly one attacking Pokémon (`party_max: 1`).
  The 5-minute cooldown after each completed battle is D40b.
- **D62b: Feeding.** The holder of a gym may feed its defender **one Razz Berry** at most once
  every **10 minutes** per deployment. Each feed raises the defender's battle-HP factor by
  **0.5×**, never above the **2.0×** it starts with; the extra is lost. It only offsets D32's
  hourly weakening, which keeps applying afterwards: the factor is
  `min(2.0, 2.0 − 0.1 × h + heal)`, where `heal` (0–0.7) is the stored feed total. A feed is
  refused, spending nothing, when the factor is already 2.0×, during the 10-minute wait, or
  with no Razz Berry. Each feed spends exactly one berry once, even on a double press.

### Legendary and Mythical gym defenders setting (D63, owner decision 2026-11-12)

The owner requested: "Create a moderation setting that enables/disables legendary/mythic/etc. in
gyms. Have it so they're not allowed by default but can be allowed." The approved design:

- **D63: Per-server setting.** Members with Manage Server use
  `/walker-admin gyms legendary on|off reason` (audited like other gym admin commands).
  It starts **off**, which keeps D41: Legendary and Mythical Pokémon (the same group the
  Companion Mirror and research protection treat as rare) cannot be deployed as defenders or
  chosen to claim a gym after a win. **On** allows both. Attacking is always allowed.
- Turning it off does not remove a Legendary or Mythical defender already in a gym; it stays
  until its tenure ends or it is recalled, defeated or sent home by a moderator.
- `/walker-admin gyms list` shows the current setting.

### Shiny Charm (D64, owner decision 2026-11-13)

The owner requested: "Include as a bonus permanent and toggleable item, the Shiny Charm.
Permanently 4x the shiny odds for every encounter. This stacks on top of the shiny lure", and
"this is a unique one of a kind reward only for completing the pokedex". The approved design:

- **D64: Shiny Charm.** Earning the 100% Pokédex milestone (D59) also gives the Shiny Charm,
  on top of the Diamond bundle. Nothing else gives it. It is not a bag item: it takes no bag
  space and cannot be converted, traded, lost or earned twice.
- While on, every wild, Companion Mirror and World Legendary encounter generated afterwards
  rolls shiny at 4× the base odds. It multiplies with an active Shiny Lure (16× together).
  The starter stays never shiny (D42). Encounters already queued keep their roll.
- It starts **on**. The owner can switch it off and on again at any time from the Bag.

- **Legendary pacing versus D59.** Under D38/D50 one *identity* in the Legendary/Mythical tier appears in about
  1 in 9,700 encounters (1% split over 97 identities). A species with two identities, such as
  each legendary bird with its Galarian form, appears about 1 in 4,850. Seeing all three birds
  takes about 8,900 encounters on average, and a single-identity trio about 17,800, before
  catch time. That is thousands of active hours. The group and "all" milestones are
  effectively out of reach unless the owner adds a way to target Legendaries, for example a
  per-server **featured Legendary group** that receives most of the 1% tier for a set
  period. Owner decision; the economy simulation should report the expected times.

- **Send to research from the catch screen** ([synthesis §5](../../research/synthesis.md#5-scope-additions-worth-considering)):
  the owner requested it, but it is not yet a decision, including whether an automatic
  duplicate-send setting exists. It is out of plan scope until decided.

The first `PLAN.md` rows are, in order: the content import and the chat-rate
measurement (independent of each other), then the economy simulation, which uses both the
imported tier sizes and the measured chat rates ([synthesis §4](../../research/synthesis.md#4-gaps-further-research-and-work-recommended),
items 1–3). Application work follows them.

### Highest CP sort (D65, owner request 2026-11-14)

The owner requested: "implement a sort by highest CP in all places where you can access your
pokemon storage? Like in the gym, the storage, arena, etc."

- **D65: Highest CP sort.** Storage, the gym defender and attacker pickers and the Arena team
  picker cycle one sort button through Newest first, Favorites first and Highest CP. The trade
  offer and research pickers switch between Newest first and Highest CP, since favorites can't
  be traded or sent. Highest CP puts the strongest Pokémon first; ties keep newest first. The
  chosen order survives paging, picking and Back.

### Ditto Transform (D66, owner request 2026-11-14)

The owner requested: "Can you make an exception for Ditto? Have it so it transforms in to the
enemy, copying their type, attack, and defense, but keeping the hp", and "the moment it appears
in combat it's immediately transformed into the enemy? Kind of like the imposter ability in
game". This is the only exception to D37's no-transformations rule.

- **D66: Ditto Transform.** In gym and Arena battles, Ditto becomes a copy of the Pokémon it is
  facing the moment it enters, at no cost in time. It takes its opponent's types, attack,
  defense and move types (so it also gets STAB on them), and keeps its own HP and name.
- As a defender or Arena enemy it copies each new attacker as that attacker comes in. Energy and
  any move in progress carry over.
- It copies the opponent's stats for that fight, including X-Attack/X-Defense boosts, as in the
  games. Its own X-item boosts are replaced by what it copies. Two Dittos copy each other's
  original stats.
- The battle log shows "Ditto transforms into …". The battle engine version becomes 2. Saved
  battles keep the version they were fought with, and Arena runs started before this change
  transform too.

### Owner cooldown resets (D67, owner request 2026-11-14)

The owner requested: "for specifically the admin server and only the admin server, create
commands that can reset either an individual user's cooldown with forms for each cooldown in
the game right now, or a global reset for all players in the server with the same forms", and
chose that the commands take a server ID and cover the player cooldowns plus force-raid.

- **D67: Cooldown resets.** `/admin cooldown-user` and `/admin cooldown-server` exist only in
  the admin server and only for configured owners, like the other `/admin` commands. Both take
  a server ID; `cooldown-user` also takes a user ID.
- Each has a pick list: All, Check-in, Gym battle, Razz Berry feeding, Arena new run, Daily
  trade, Trade invite ping. `cooldown-server` adds Force-raid, which is per server, not per
  player.
- A reset makes that action available now; it does not refund or replay anything. Feeding
  resets the player's current gym defenders. Resetting the Arena cooldown during a live run
  lets the player start a new run as soon as that run ends.
- Step spam limits (15 seconds between counted messages, 30 words a minute) are not cooldowns
  and are not included.
- Every reset is written to that server's moderation audit log with the owner's ID.

### Lowest CP in research (D68, owner request 2026-11-15)

The owner requested: "make a sort by lowest CP when mass sending pokemon to research but only
for that menu".

- **D68: Lowest CP in research.** The Send for research picker's sort button cycles Newest
  first → Highest CP → Lowest CP → Newest first. Lowest CP puts the weakest Pokémon first;
  equal CP keeps newest first. No other picker gets Lowest CP.
- Each research row now shows its CP, so the order can be seen.

### Fight until hurt checks the leader (D69, owner request 2026-11-15)

The owner requested: "for the arena auto-fight until hurt, make it so it only tracks the head
of the party, so if you have 2 pokemon at 1hp but a full hp at the head, that allows you to
autofight."

- **D69: Leader-only stop.** Fight until hurt checks only the Pokémon first in line, after
  Auto-order has sorted the party when it is on. The chain refuses to start, or stops after a
  fight, only when that leader is below the stop threshold; a leader revived at 1 HP counts
  as below. Hurt or 1 HP members further back no longer stop it, though they still fight if
  the leader faints. Ticket and defeat stops are unchanged.

### Choose the IV for Bottlecaps and Vitamins (D70, owner request 2026-11-16)

The owner requested: "amend the vitamin and regular bottlecap, make it so when using it, you
can choose which IV to use it on. In the UI for using them, have three meters showing how
close the IVs are to empty or full. If possible, can it be color coded? Red for 5 and below,
Yellow for up to 10, and Green up to 15." and "have the whole bar be the color based on the
IV/15".

- **D70: IV picker with meters.** The Bottlecap and Vitamin preview shows Attack, Defense
  and Stamina meters of 15 squares, one per IV point. Filled squares share one colour set by
  that IV: red at 0-5, yellow at 6-10, green at 11-15; the rest are black. Attack, Defense
  and Stamina buttons pick the IV; a maxed IV's button is disabled. The lowest IV is picked
  when the preview opens (ties go Attack, Defense, Stamina), so the old one-click flow still
  works. This replaces the earlier rule that the preview never shows IVs. Golden Bottlecap
  and Shiny Patch are unchanged.

### Form changes and fusion (D71, D72, owner request 2026-11-17)

The owner requested: "For Arceus, Silvally, Rotom, Ogerpon, Necrozma, Zygarde, and Deoxys, have
a new menu specific to them. After catching them, when checking them in the storage, you can
change their forms. However, for the pokemon that change stats when form changing, have them
change at the cost of stardust, with the equivalent of 10 stardust per cp increased, and no
cost in switching to a form that costs less cp." and "for fusion pokemon, add a separate menu
for fusing on only the pokemon that can fuse, which lets them select from viable pokemon in
the storage for fusion". Owner choices: all forms, including Zygarde Complete and Ultra
Necrozma; Necrozma, Kyurem and Calyrex fuse; the partner is held and returned on unfuse;
fusing costs the same; Ultra Necrozma needs a fused Necrozma.

- **D71: Change form.** Amends D37 and D52 for these species only. Pokémon details for Deoxys
  (Normal, Attack, Defense, Speed), Rotom (base and five appliances), Arceus (18 types),
  Zygarde (50%, 10%, Complete), Silvally (18 types) and Ogerpon (Teal, Wellspring,
  Hearthflame, Cornerstone masks) show Change form. Owner follow-up the same day ("what about
  meloetta, shaymin, and other similar form/alt changes? Like the gen 5 weather trio") adds
  Meloetta (Aria, Pirouette), Shaymin (Land, Sky), Tornadus, Thundurus, Landorus and Enamorus
  (Incarnate, Therian), Giratina, Dialga and Palkia (Origin) and Hoopa (Confined, Unbound).
  A final check the owner asked for ("ignore ability-switch, make one more conclusive check")
  adds Zacian and Zamazenta (Crowned) and lets Oricorio switch freely between its four
  catchable styles. Still excluded: ability-driven forms (Castform, Cherrim, Darmanitan Zen,
  Aegislash, Wishiwashi, Mimikyu, Minior and similar), Mega/Primal/Gigantamax (D37), Totem
  duplicates, fixed variants (Eternal Floette, Pikachu caps and costumes, Roaming Gimmighoul),
  evolution branches (Lycanroc, Urshifu, Alcremie) and forms that differ only in looks. A fused Necrozma switches between its
  fused form and Ultra Necrozma. The new form keeps the Pokémon's level, IVs, shiny, gender
  and everything else. Gaining CP costs 10 Stardust per CP gained; the same or lower CP is
  free. The alternate forms are never wild encounters, raid bosses or Arena enemies.
- **D72: Fusion.** Necrozma fuses with Solgaleo (Dusk Mane) or Lunala (Dawn Wings), Kyurem
  with Reshiram (White) or Zekrom (Black), Calyrex with Glastrier (Ice Rider) or Spectrier
  (Shadow Rider). Fuse lists eligible partners from storage: owned, not deployed, not the
  companion and not in a live Arena team. The partner leaves storage and is held, unchanged,
  inside the fused Pokémon; Unfuse returns it and the default form, free, if storage has room.
  Fusing costs like D71. A fused Pokémon cannot be traded; Legendary protection already keeps
  it from research. Deleting the profile deletes the held partner with it.

### Cosmetic looks and the Eternal tier (D73, owner request 2026-11-17)

The owner requested: "run a search loop for cosmetic form changes until you can't find
anymore, make sure there are matching sprites you can link to. Make it so cosmetic forms like
the pikachu versions, you can't switch to them until you catch one, then any other version of
the same pokemon can be converted into that cosmetic version." Owner choices: wild looks are
mostly default; switching is free; ignore the Let's Go starters; Eternal Floette gets its own
Eternal tier, rolled like one Legendary; trades unlock looks too.

- **D73: Looks.** A look is a form with exactly its default's stats and types: 119 of them
  (Unown letters, Vivillon patterns, Pikachu caps and costumes, Furfrou trims, Floette and
  Flabébé colours, Minior meteors, seasons, and others). Every one has a normal and a shiny
  sprite in the pinned sprite commit; Scatterbug/Spewpa patterns and Koraidon/Miraidon modes
  have none and are left out, as are ability-tied forms, gender forms, Mothim cloaks and the
  Let's Go starters. A look changes only the name and sprite: stats, types, tier, evolution
  and the Pokédex use the base form. A wild Pokémon with looks wears one 10% of the time,
  chosen evenly. Catching or receiving a Pokémon in a look unlocks it for that profile;
  Change look then switches any Pokémon of that form to the default or an unlocked look, free.
  Evolving keeps a look when the evolution has the same one (Flabébé to Florges colours).
- **D73: Eternal tier.** Eternal Floette is its own encounter in the new Eternal tier. It
  rolls in the Legendary/Mythical pool, so it is as rare as one Legendary, uses Legendary
  catch rate, flee chance and rewards, is protected from research like one, and counts as a
  special (boss) Arena enemy.

### Data cleanup (D74, owner request 2026-11-17)

The owner asked: "Finished encounters do not need to last more than a day, much less a month.
Find an appropriate clean up clock for them. Same with throw records. Same with gym battle
logs. Same with finished arena runs." They approved giving freed space back to the disk,
cleaning up old releases, the sweep index, a running lifetime steps counter with chat-message
records deleted after 24 hours, and deleting throw, Run and auto-research receipts with their
encounter and gym battle receipts after 2 days.

- **D74: Cleanup clocks.** Once a minute, in batches of 1,000 (Arena: 100 runs), the sweep
  deletes: a finished encounter and its throws an hour after its result once it is closed,
  or 24 hours after a fled/ran result or an already stored/sent catch that was never closed
  (a catch waiting for storage stays until handled; a raid encounter waits until its raid has
  ended); the throw, Run and auto-research receipts of those encounters, and leftover ones
  whose encounter is already gone; chat step records after 24 hours; the internal
  `gym_battles` copy after 1 hour and battle receipts (the battle log players see) after 2
  days; every Arena run except each profile's latest, with its fight, item and heal receipts.
  Ledger lines go with their receipts. Stored Pokémon keep everything but the link to the
  encounter; a ❗ reaction row is detached, not deleted, and still removed on the next
  `/walker`. Other receipts, finds, moderation audit and world spawns are not touched.
- **D74: Lifetime counters.** `profiles.steps_total_c` (route unlocks, mod "Steps total") and
  `profiles.catch_total` (mod "Catches") keep lifetime totals after their records are
  pruned. The research auto-send reads a partial index instead of scanning every encounter.
- **D74: Space reclaim.** New databases use incremental auto-vacuum; an upgrade deploy runs
  `python -m pokewalker migrate` with the bot stopped, which applies migrations and converts
  the file once with VACUUM when enough disk is free (otherwise it warns and the next deploy
  retries). The sweep then returns up to 1,000 free pages a minute; the WAL is capped at 64 MiB
  after checkpoints.
- **D74: Releases.** A deploy keeps the new release, the previous one and the newest other
  complete one, and deletes other old builds from `/opt/pokewalker/releases`.
- Visible changes: the privacy text, and an unclosed result older than a day no longer
  reappears. No game screen text changes. The stated clocks hold once the backlog drains
  (about 17 hours per million encounters at 1,000 a minute).

### Alternate forms as EX-Raid bosses (D75, owner request 2026-11-17)

The owner reported: "the ex-raid command doesn't have the alt-forms of pokemon included".
Owner choices: form changes only (no fusion forms, which would be caught fused with no partner
to return) and cosmetic looks too.

- **D75: Raid bosses.** The EX-Raid boss picker offers every catchable identity, every D71 form
  change except the fusion species' forms (Necrozma, Kyurem, Calyrex), and every D73 look.
  A form-change boss is caught in that form; a look boss is caught wearing the look, which
  unlocks it for the player like any catch. Encounters now record the form they were rolled
  in, so forms that share a Pokémon number (Arceus and Silvally types) are caught correctly.

### Missing female sprites (D76, owner request 2026-11-17)

The owner approved fixing 11 female sprite links that a full HEAD check of the pinned sprites
commit found missing (404): female and shiny female for Alolan Rattata, Alolan Raticate, Alolan
Raichu, Paldean Wooper and the male Basculegion record, and shiny female for the male
Oinkologne record. A second check that included the D53 gender-variety records found 6 more:
female and shiny female for the female Indeedee, Basculegion and Oinkologne records (17 total).

- **D76: Female sprite fallback.** The content build records these confirmed-missing images
  as null. A female Pokémon whose female image is null shows the non-female sprite of the
  same shiny state. This amends D48/D53 for gender only: a missing shiny or form image still
  shows no picture and is never replaced.

### Share from the catch result (D77, owner request 2026-11-18)

The owner reported: "there isn't a share button anymore after catching a pokemon to show that
you've caught a pokemon", and chose to bring it back.

- **D77: Share after a catch.** This restores D19's "Share this catch" and replaces the
  2026-11-06 Q22 rule that put Share only in Storage. When a catch result is open and storage
  has room, it shows **Share** next to Done and Send for research, if the server allows
  sharing and the player is not share-banned. Share stores the Pokémon exactly like Done, then
  posts the public "caught" embed; all D27 limits still apply, and a refused share stores
  nothing. The result stays open without Share, so Done (or Send for research) still closes
  it. A full-storage result shows no Share: the player sends or upgrades first.

### Gym berry feeding setting (D78, owner request 2026-11-26)

The owner asked for a server admin command that turns gym berry feeding on or off, with
feeding off for every newly added server and existing servers kept as they are.

- **D78: Per-server feeding setting.** Members with Manage Server use
  `/walker-admin gyms feeding on|off reason` (audited like other gym admin commands). A server
  added from now on starts with feeding **off**; servers that existed before this change keep
  feeding **on** until an admin turns it off. While it is off, the holder's gym view shows no
  **Feed Razz Berry** button and a feed press (for example from an older view) is refused with
  "Gym feeding is turned off in this server." and spends nothing. Feed already done stays:
  turning it off does not undo a defender's healed battle HP. D62b is otherwise unchanged.
- `/walker-admin gyms list` shows the current setting.

## Platform constraints

- Reading message text needs the privileged Message Content intent. Discord reviews
  intent access once the app reaches **10,000 unique users** across its servers
  (changed June 2026). App verification to grow past 100 servers is a separate
  process. See [intents research](../../research/discord-intents-permissions.md).
- Removing the bot's **own** ❗ reaction does not need Manage Messages.
- The opt-in share (D19) and the World Legendary announcement (D60) are the only features that post messages: it needs `EMBED_LINKS` plus `SEND_MESSAGES` (normal channels) or `SEND_MESSAGES_IN_THREADS` (threads).
- Any Catch/Run handler has to stop double-click races, and only the encounter's
  owner may act on it.

## Delivery workflow (owner intent)

1. Codex Pro messages research the open topics into `docs/research/`. Claude then
   reviews that research summary.
2. Plan loop: Claude writes the first `PLAN.md` (`feature-pipeline:plan`). Codex
   runs the audit/review → revise rounds. Claude does a final check before drive.
3. `feature-pipeline:drive`: Codex implements.
4. Post-drive loop: Claude reviews the diff against the plan, and Codex fixes. The
   reviewer is never the model that wrote the code. Claude writes subtle concurrency
   fixes itself.

Stopping rule for each loop: stop when a round finds no high- or medium-severity
issues, with a cap of about 3 rounds. If issues persist after that, send the plan
back to Claude instead of running more rounds.
