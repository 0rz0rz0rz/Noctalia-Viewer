--!nonstrict
-- Bar widget. Click: the panel. Right click: the app, or the panel if it is not installed.

local pictures = require("./lib/pictures.luau")

barWidget.setGlyph("photo")
barWidget.setTooltip(noctalia.tr("bar.tooltip"))
local PANEL = "0rz0rz0rz/noctalia-viewer:main"

function onClick()
  noctalia.togglePanel(PANEL)
end

function onRightClick()
  if pictures.installed() then pictures.open() else noctalia.togglePanel(PANEL) end
end
