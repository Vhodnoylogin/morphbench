# Morphbench

Верстак для Windows: меши Skyrim NIF/TRI, морфы, шары охвата и капсулы столкновений
скелета. В версии 0.9.0 доступны Морфы, Коллайдеры, Физика, автоматизация CLI/HTTP и браузерные
плагины. Ищите меши по имени или пути слева, управляйте плагинами в отдельном меню.
Физика редактирует настройки FSMP/CBPC и показывает заданные пределы FSMP,
сферы и капсулы CBPC на загруженном скелете в исходной позе. Встроенной вкладки Body Slots нет.

[English](README.md) · [Руководство](application/src/README.ru.md) ·
[Установка](application/src/docs/install-layout.ru.md) · [Первый запуск](application/src/docs/quickstart.ru.md)

Это основной репозиторий исходников — [Vhodnoylogin/morphbench](https://github.com/Vhodnoylogin/morphbench).
Исходники выпущенных версий находятся в `main`; активная ветка разработки — `develop`.

| Путь | Назначение |
|---|---|
| [application/src/](application/src/) | Python, браузерный интерфейс, переводы и документация |
| [launcher/src/](launcher/src/) | нативный хост и точка входа Python |
| [application/tests/](application/tests/README.ru.md) | автоматические проверки, повторно используемые фикстуры и инструкции игровых тестов |
| `target/` | игнорируемые деревья сборки, сгенерированные значки, пакеты и отчёты |
| `release-build/` | сценарии сборки и упаковки |
| [CLAUDE.md](CLAUDE.md), [AGENTS.md](AGENTS.md) | инструкции участникам и ассистентам |

Из корня рабочей копии, с Python 3.12 и указанными в документации зависимостями:

```text
python application/src/mb.py --help
python application/tests/run.py
python release-build/release.py --list
```

Необязательный лаунчер Windows собирается командой `release-build\build.cmd`;
результат остаётся в `target/launcher/`. См. [сборку и правила выпуска](application/src/docs/building.ru.md).
Структура исходников не меняет установленные пакеты: они сохраняют
`root/Morphbench/{launcher,app,plugins}` и документированные точки входа.

Готовые выпуски находятся среди [файлов GitHub Releases](https://github.com/Vhodnoylogin/morphbench/releases)
и [файлов Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/194795).
На GitHub доступны [опубликованные сборки Application](https://github.com/Vhodnoylogin/morphbench/releases)
и отдельный [релиз Launcher v3](https://github.com/Vhodnoylogin/morphbench/releases/tag/launcher-v3).
Для локальной сборки используйте предоставленный вместе с ней ZIP Application.
Для первой установки скачайте оба пакета. Если Launcher v3 уже установлен, достаточно
обновить Application. На Nexus обе части тоже остаются отдельными загрузками.
Необязательный `morphbench-nifly-corresponding-source.zip` содержит соответствующие
DLL исходники C/C++ сторонней зависимости Nifly/PyNifly. Для установки он не нужен.
В этом репозитории самих сторонних исходников нет — только закрепления и рецепт сборки.
Нативный хост запускает комплектный Python; окно запуска и сервер принадлежат Application.
Адаптеры Launcher v1/v2 сохранены. Перед установкой v3 сначала обновите Application.
Лицензия Morphbench — [GNU GPL v3](LICENSE); разработка ведётся с помощью
[Codex (OpenAI)](https://github.com/codex).
