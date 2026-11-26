-- D78 (owner request 2026-11-26): servers choose whether holders may feed gym defenders.
-- New servers start off; every server row present now keeps feeding on.
ALTER TABLE guilds ADD COLUMN gym_feeding INTEGER NOT NULL DEFAULT 0
    CHECK(gym_feeding IN (0,1));
UPDATE guilds SET gym_feeding=1;
