--!nonstrict
-- The panel: recent pictures and the wallpaper folder. A click opens the picture in Noctalia Viewer.

local pictures = require("./lib/pictures.luau")

local COLUMNS, ROWS, TILE, GAP = 4, 3, 91, 8
local PAGE = COLUMNS * ROWS

local tab, page = "recent", 1
local lists = {}
local found = true  -- the app
local render

local function radius(value)
  local scale = tonumber(noctalia.getSetting("shell.corner_radius_scale")) or 1
  return value * math.max(0, math.min(2, scale))
end

local function load()
  found = pictures.installed()
  lists = { recent = pictures.recent(), wallpapers = pictures.wallpapers() }
end

local function show(name)
  tab, page = name, 1
  render()
end

local function open(path)
  pictures.open(path)
  noctalia.togglePanel("0rz0rz0rz/noctalia-viewer:main")
end

local function iconButton(key, glyph, tooltip, enabled, onClick)
  return ui.button({ key = key, glyph = glyph, tooltip = noctalia.tr(tooltip), variant = "ghost", controlSize = "sm",
                     enabled = enabled, onClick = onClick })
end

local function tabButton(name)
  return ui.button({ key = "tab:" .. name, text = noctalia.tr("panel." .. name), controlSize = "sm", flexGrow = 1,
                     variant = tab == name and "primary" or "outline", onClick = function() show(name) end })
end

local function note(key, text)
  return ui.column({ key = key, padding = 14, radius = radius(12), fill = "surface_container" }, {
    ui.label({ text = noctalia.tr(text), color = "on_surface_variant", fontSize = 13 }),
  })
end

local function grid(list)
  local rows = {}
  local first = (page - 1) * PAGE
  for row = 1, ROWS do
    local tiles = {}
    for column = 1, COLUMNS do
      local entry = list[first + (row - 1) * COLUMNS + column]
      if entry then
        table.insert(tiles, ui.image({ key = "picture:" .. entry.path, path = entry.preview, width = TILE, height = TILE, fit = "cover",
                                       radius = radius(8), tooltip = string.match(entry.path, "[^/]+$"),
                                       onClick = function() open(entry.path) end }))
      end
    end
    if #tiles > 0 then table.insert(rows, ui.row({ key = "row:" .. row, gap = GAP }, tiles)) end
  end
  return ui.column({ key = "grid", gap = GAP }, rows)
end

render = function()
  local list = lists[tab]
  local children = {
    ui.row({ key = "header", gap = 8, align = "center" }, {
      ui.label({ text = noctalia.tr("panel.title"), fontSize = 18, fontWeight = "bold", flexGrow = 1 }),
      iconButton("open", "external-link", "panel.open", found, function() open(nil) end),
      iconButton("settings", "settings", "panel.settings", true, function() noctalia.openSettings() end),
    }),
    ui.row({ key = "tabs", gap = 8 }, { tabButton("recent"), tabButton("wallpapers") }),
  }
  if not found then table.insert(children, note("missing", "panel.missing")) end
  if not list then
    table.insert(children, note("empty", "panel.no_folder"))
  elseif #list == 0 then
    table.insert(children, note("empty", tab == "recent" and "panel.no_recent" or "panel.no_wallpapers"))
  else
    local pages = math.ceil(#list / PAGE)
    page = math.max(1, math.min(page, pages))
    table.insert(children, grid(list))
    if pages > 1 then
      table.insert(children, ui.row({ key = "pages", gap = 8, align = "center", justify = "center" }, {
        iconButton("previous", "chevron-left", "panel.previous", page > 1, function() page = page - 1 render() end),
        ui.label({ text = noctalia.tr("panel.page", { page = page, pages = pages }), fontSize = 12, color = "on_surface_variant" }),
        iconButton("next", "chevron-right", "panel.next", page < pages, function() page = page + 1 render() end),
      }))
    end
  end
  panel.render(ui.column({ gap = 12 }, children))
end

function onOpen()
  load()
  if #lists.recent == 0 and lists.wallpapers and #lists.wallpapers > 0 then tab = "wallpapers" end
  render()
end
