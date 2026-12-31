--!nonstrict
-- Bar widget. Click: the panel. Right click: the app.

local pictures = require("./lib/pictures.luau")

barWidget.setGlyph("photo")
barWidget.setTooltip(noctalia.tr("bar.tooltip"))

function onClick()
  noctalia.togglePanel("0rz0rz0rz/image-viewer:main")
end

function onRightClick()
  pictures.open()
end
