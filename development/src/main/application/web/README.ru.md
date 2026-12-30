# Ресурсы страницы

[English](README.md)

Разметка хранится в `page.html`, стили в `style.css`. Публичная точка входа для
авторов плагинов — `addon-sdk.js`. Скрипты приложения находятся рядом со своими
[модулями](../morphbench/README.ru.md). В `morphbench/gui/assets.py` таблица `SOURCES`
сопоставляет маршрут `/web/js/<имя>.js` с конкретным файлом. Она задаёт порядок
`PageAssets.SCRIPTS` и для сервера, и для сохранённого HTML. Обычные скрипты работают
с `file://`. Странице не нужны внешние запросы и шрифты.
Сервер собирает те же исходники в `/web/viewer.js` и `/web/viewer.css` при каждом запросе.

Данные готовит `gui/web.py`. Методы `gui/bench.js` повторяют методы фасада,
`gui/app.js` направляет действия через `App.invoke`. Функции `rnd`, `Palette.hsvToRgb`
и `vertexNormals` в `common/core.js` должны давать те же результаты, что и округление
Python, `colorsys.hsv_to_rgb` и `common.model.vertex_normals`. Для PNG используется Pillow,
для интерактивного просмотра WebGL2.
