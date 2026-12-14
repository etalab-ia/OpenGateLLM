-- KEYS     the queue order, the queue expiry
-- ARGV     request id, lifetime of the place in ms
-- The arrival time is written only once (NX): a request that renews its place keeps it.

local function now_in_milliseconds()
    local time = redis.call("TIME")
    return time[1] * 1000 + math.floor(time[2] / 1000)
end

local queue_order_key, queue_expiry_key = KEYS[1], KEYS[2]
local request_id, place_lifetime_ms = ARGV[1], tonumber(ARGV[2])
local now_ms = now_in_milliseconds()

redis.call("ZADD", queue_order_key, "NX", now_ms, request_id)
redis.call("ZADD", queue_expiry_key, now_ms + place_lifetime_ms, request_id)
