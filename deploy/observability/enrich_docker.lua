function extract_service(tag, timestamp, record)
    local svc = record["com.docker.compose.service"]
    if not svc or svc == "" then
        local name = record["container_name"] or tag or "unknown"
        name = name:gsub("^dsb%.", ""):gsub("^/", ""):gsub("^socialnetwork%-", ""):gsub("%-%d+$", "")
        svc = name
    end
    record["service"] = svc
    record["com.docker.compose.service"] = nil
    return 1, timestamp, record
end
