--!nonstrict
-- Finds the pictures to show and opens them in the app.

local M = {}

-- What Noctalia itself can draw.
local SHOWN = { jpg = true, jpeg = true, png = true, webp = true, avif = true, gif = true, bmp = true, svg = true, jxl = true }

function M.recent()
  local base = noctalia.getenv("XDG_DATA_HOME")
  if not base or base == "" then base = noctalia.expandPath("~/.local/share") end
  local text = noctalia.readFile(base .. "/noctalia-viewer/recent.json")
  local stored = text and noctalia.json.decode(text)
  local found = {}
  if type(stored) == "table" and type(stored.pictures) == "table" then
    for _, entry in ipairs(stored.pictures) do
      if type(entry) == "table" and type(entry.path) == "string" and type(entry.preview) == "string"
        and noctalia.fileExists(entry.path) and noctalia.fileExists(entry.preview) then
        table.insert(found, { path = entry.path, preview = entry.preview })
      end
    end
  end
  return found
end

-- Numbers compare by value, like in the app: 2.jpg before 10.jpg.
local function sortKey(name)
  return (string.gsub(string.lower(name), "%d+", function(digits)
    return string.rep("0", math.max(0, 12 - #digits)) .. digits
  end))
end

-- nil: no folder is set
function M.wallpapers()
  local folder = noctalia.wallpaperDirectory()
  if type(folder) ~= "string" or folder == "" then return nil end
  folder = string.gsub(noctalia.expandPath(folder), "/+$", "")
  local found = {}
  for _, name in ipairs(noctalia.listDir(folder) or {}) do
    local extension = string.lower(string.match(name, "%.(%w+)$") or "")
    if SHOWN[extension] and string.sub(name, 1, 1) ~= "." then
      table.insert(found, { path = folder .. "/" .. name, preview = folder .. "/" .. name, key = sortKey(name) })
    end
  end
  table.sort(found, function(a, b)
    if a.key ~= b.key then return a.key < b.key end
    return a.path < b.path
  end)
  return found
end

local function command()
  local text = noctalia.getConfig("command")
  if type(text) ~= "string" or text == "" then text = "noctalia-viewer" end
  return noctalia.expandPath(text)
end

function M.installed()
  local name = command()
  if string.find(name, "/", 1, true) then return noctalia.fileExists(name) end
  return noctalia.commandExists(name)
end

-- Without the app, a picture opens in the default one.
-- setsid: the app stays open when Noctalia restarts, and is none of the few commands a plugin may run at a time.
function M.open(path)
  local installed = M.installed()
  if not installed and not path then return end
  local arguments = { "setsid", "-f", installed and command() or "xdg-open" }
  if path then table.insert(arguments, path) end
  noctalia.runAsync(arguments)
end

return M
