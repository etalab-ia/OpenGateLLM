-- KEYS     the provider's sorted set, the queue order, the queue expiry, then the sorted set of each provider of the queue
-- ARGV     request id, limit (-1 when the limit is not enforced), lifetime of the reservation in ms, then the limit of each
--          provider of the queue, at the same position as its key
-- Returns  1 when the place is reserved, 0 when the provider is full or the requests ahead take every free place.

local FIRST_QUEUED_PROVIDER = 4

local function now_in_milliseconds()
    local time = redis.call("TIME")
    return time[1] * 1000 + math.floor(time[2] / 1000)
end

local function remove_expired(key, now_ms)
    redis.call("ZREMRANGEBYSCORE", key, "-inf", now_ms)
end

-- the order set is scored by arrival, so its abandoned entries are found through the expiry set
local function remove_abandoned_places(queue_order_key, queue_expiry_key, now_ms)
    for _, abandoned_request_id in ipairs(redis.call("ZRANGEBYSCORE", queue_expiry_key, "-inf", now_ms)) do
        redis.call("ZREM", queue_order_key, abandoned_request_id)
    end
    remove_expired(queue_expiry_key, now_ms)
end

local function count_requests_ahead(queue_order_key, request_id)
    return redis.call("ZRANK", queue_order_key, request_id) or redis.call("ZCARD", queue_order_key)
end

local function count_free_places_of_queued_providers(now_ms)
    local free_places = 0
    for index = FIRST_QUEUED_PROVIDER, #KEYS do
        remove_expired(KEYS[index], now_ms)
        free_places = free_places + math.max(0, tonumber(ARGV[index]) - redis.call("ZCARD", KEYS[index]))
    end
    return free_places
end

local function requests_ahead_take_every_free_place(queue_order_key, queue_expiry_key, request_id, now_ms)
    remove_abandoned_places(queue_order_key, queue_expiry_key, now_ms)
    local ahead = count_requests_ahead(queue_order_key, request_id)
    return ahead > 0 and ahead >= count_free_places_of_queued_providers(now_ms)
end

local function is_full(provider_key, limit)
    return redis.call("ZCARD", provider_key) >= limit
end

local function reserve(provider_key, queue_order_key, queue_expiry_key, request_id, expires_at_ms)
    redis.call("ZADD", provider_key, expires_at_ms, request_id)
    redis.call("ZREM", queue_order_key, request_id)
    redis.call("ZREM", queue_expiry_key, request_id)
end

local provider_key, queue_order_key, queue_expiry_key = KEYS[1], KEYS[2], KEYS[3]
local request_id, reservation_lifetime_ms = ARGV[1], tonumber(ARGV[3])
local limit = tonumber(ARGV[2])
local is_limited = limit >= 0
local now_ms = now_in_milliseconds()

if is_limited and requests_ahead_take_every_free_place(queue_order_key, queue_expiry_key, request_id, now_ms) then
    return 0
end

remove_expired(provider_key, now_ms)
if is_limited and is_full(provider_key, limit) then
    return 0
end

reserve(provider_key, queue_order_key, queue_expiry_key, request_id, now_ms + reservation_lifetime_ms)
return 1
