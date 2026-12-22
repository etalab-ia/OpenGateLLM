-- The queue is ordered by priority, then by arrival. The score of a place is written only once (NX): a request that renews
-- its place keeps it.

local function now_in_milliseconds()
    local time = redis.call("TIME")
    return time[1] * 1000 + math.floor(time[2] / 1000)
end

local queue_key, queue_expiry_key = KEYS[1], KEYS[2]
local request_id, priority_score, place_lifetime_ms = ARGV[1], tonumber(ARGV[2]), tonumber(ARGV[3])
local now_ms = now_in_milliseconds()

redis.call("ZADD", queue_key, "NX", priority_score + now_ms, request_id)
redis.call("ZADD", queue_expiry_key, now_ms + place_lifetime_ms, request_id)
