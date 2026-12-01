-- Call before loading Zinc Hub; set your deployed API origin first.
local API = "https://YOUR-DOMAIN.up.railway.app"
local HttpService = game:GetService("HttpService")
local function validateKey(key)
    local send = request or http_request or (syn and syn.request)
    if not send then return false, "HTTP unavailable" end
    local ok, result = pcall(send, {
        Url = API .. "/api/validate", Method = "POST",
        Headers = {["Content-Type"] = "application/json"},
        Body = HttpService:JSONEncode({key = key}),
    })
    if not ok or result.StatusCode ~= 200 then return false, "Key service unavailable" end
    local parsed, body = pcall(HttpService.JSONDecode, HttpService, result.Body)
    if not parsed or type(body) ~= "table" or body.valid ~= true then
        return false, "Invalid or expired key"
    end
    return true, body.expiresAt
end
return validateKey
