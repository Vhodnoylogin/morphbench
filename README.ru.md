# Morphbench

Верстак для Windows: меши Skyrim NIF/TRI, морфы, шары охвата и капсулы столкновений
скелета. В версии 0.10.0 можно искать морфы по нескольким частям имени и листать результаты.
В develop раздел **Физика** объединяет **Havok**, **CBPC** и **FSMP**. Сравните все три слоя
на одном скелете в исходной позе и [сохраните настройки](development/docs/application/docs/workspace.ru.md)
в общей рабочей области JSON. Встроенной вкладки Body Slots нет.

[English](README.md) · [Руководство](development/docs/application/README.ru.md) ·
[Установка](development/docs/application/docs/install-layout.ru.md) · [Первый запуск](development/docs/application/docs/quickstart.ru.md)

Это основной репозиторий исходников — [Vhodnoylogin/morphbench](https://github.com/Vhodnoylogin/morphbench).
Исходники выпущенных версий находятся в `main`; активная ветка разработки — `develop`.

| Путь | Назначение |
|---|---|
| [development/src/main/application/](development/src/main/application/) | Python, браузерный интерфейс, переводы и ресурсы |
| [Модули MorphBench](development/src/main/application/morphbench/README.ru.md) | Общие функции, морфы, Havok, CBPC, FSMP, плагины и интерфейс |
| [development/src/main/launcher/](development/src/main/launcher/) | нативный хост и точка входа Python |
| [development/src/test/](development/src/test/README.ru.md) | автоматические проверки, повторно используемые фикстуры и инструкции игровых тестов |
| `target/` | игнорируемые деревья сборки, сгенерированные значки, пакеты и отчёты |
| `development/tools/release-build/` | сценарии сборки и упаковки |
| [Архитектура](architecture/), [контракты](development/docs/design.md) | граф, модели и ограничения реализации |
| [development/docs/](development/docs/) | документация и [правила поставки](development/docs/application/docs/building.ru.md) |
| [Исследование API и интерфейса](development/docs/research.ru.md) | шесть направлений, замеры и проверенные варианты изменений |

Из корня рабочей копии, с Python 3.12 и указанными в документации зависимостями:

```text
python development/src/main/application/mb.py --help
python development/src/test/run.py
python development/tools/release-build/release.py --list
```

Необязательный лаунчер Windows собирается командой `development\tools\release-build\build.cmd`;
результат остаётся в `target/launcher/`. См. [сборку и правила выпуска](development/docs/application/docs/building.ru.md).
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
