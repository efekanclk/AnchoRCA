local cache = {}

local function lookup_container(cid)
    if cache[cid] then
        return cache[cid]
    end

    local meta = {
        container = cid:sub(1, 12),
        service = cid:sub(1, 12),
        project = "unknown",
    }

    local cfg_path = "/var/lib/docker/containers/" .. cid .. "/config.v2.json"
    local f = io.open(cfg_path, "r")
    if f then
        local content = f:read("*a")
        f:close()
        if content then
            local name = content:match('"Name"%s*:%s*"/?([^"]+)"')
            local service = content:match('"com%.docker%.compose%.service"%s*:%s*"([^"]+)"')
            local project = content:match('"com%.docker%.compose%.project"%s*:%s*"([^"]+)"')
            if name then
                meta.container = name
                meta.service = name
            end
            if service then
                meta.service = service
            end
            if project then
                meta.project = project
            end
        end
    end

    cache[cid] = meta
    return meta
end

function enrich_docker(tag, timestamp, record)
    local filepath = record["filepath"]
    if filepath then
        local cid = filepath:match("/var/lib/docker/containers/([^/]+)/")
        if cid then
            local meta = lookup_container(cid)
            record["container"] = meta.container
            record["service"] = meta.service
            record["project"] = meta.project
        end
        record["filepath"] = nil
    end

    if not record["service"] then
        record["service"] = "unknown"
    end
    if not record["project"] then
        record["project"] = "unknown"
    end
    if not record["container"] then
        record["container"] = "unknown"
    end

    return 1, timestamp, record
end
