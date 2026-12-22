-- Returns 1 when the place is reserved, 0 when the provider is full or the requests ahead take every free place.

-- from this position on, KEYS holds the key of each limited provider of the router
local FIRST_LIMITED_PROVIDER_INDEX = 4

local function now_in_milliseconds()
    local time = redis.call("TIME")
    return time[1] * 1000 + math.floor(time[2] / 1000)
end

local function remove_expired(key, now_ms)
    redis.call("ZREMRANGEBYSCORE", key, "-inf", now_ms)
end

-- the queue is scored by priority and arrival, so its abandoned places are found through their expiry
local function remove_abandoned_places(queue_key, queue_expiry_key, now_ms)
    for _, abandoned_request_id in ipairs(redis.call("ZRANGEBYSCORE", queue_expiry_key, "-inf", now_ms)) do
        redis.call("ZREM", queue_key, abandoned_request_id)
    end
    remove_expired(queue_expiry_key, now_ms)
end

-- a request outside the queue has ahead the places scored up to the one it would get by joining now
local function count_requests_ahead(queue_key, request_id, score_if_joining_now)
    return redis.call("ZRANK", queue_key, request_id) or redis.call("ZCOUNT", queue_key, "-inf", score_if_joining_now)
end

-- ARGV has one more value than KEYS before the providers: the limit of a provider is one position after its key
local function count_free_places_of_limited_providers(now_ms)
    local free_places = 0
    for index = FIRST_LIMITED_PROVIDER_INDEX, #KEYS do
        local provider_key, provider_limit = KEYS[index], tonumber(ARGV[index + 1])
        remove_expired(provider_key, now_ms)
        free_places = free_places + math.max(0, provider_limit - redis.call("ZCARD", provider_key))
    end
    return free_places
end

local function requests_ahead_fill_all_providers(queue_key, queue_expiry_key, request_id, priority_score, now_ms)
    remove_abandoned_places(queue_key, queue_expiry_key, now_ms)
    local ahead = count_requests_ahead(queue_key, request_id, priority_score + now_ms)
    return ahead > 0 and ahead >= count_free_places_of_limited_providers(now_ms)
end

local function is_full(provider_key, limit)
    return redis.call("ZCARD", provider_key) >= limit
end

local function reserve(provider_key, queue_key, queue_expiry_key, request_id, expires_at_ms)
    redis.call("ZADD", provider_key, expires_at_ms, request_id)
    redis.call("ZREM", queue_key, request_id)
    redis.call("ZREM", queue_expiry_key, request_id)
end

local provider_key, queue_key, queue_expiry_key = KEYS[1], KEYS[2], KEYS[3]
local request_id = ARGV[1]
local priority_score = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local reservation_lifetime_ms = tonumber(ARGV[4])
local is_limited = limit >= 0 -- -1 when the limit is not enforced
local now_ms = now_in_milliseconds()

if is_limited and requests_ahead_fill_all_providers(queue_key, queue_expiry_key, request_id, priority_score, now_ms) then
    return 0
end

remove_expired(provider_key, now_ms)
if is_limited and is_full(provider_key, limit) then
    return 0
end

reserve(provider_key, queue_key, queue_expiry_key, request_id, now_ms + reservation_lifetime_ms)
return 1
