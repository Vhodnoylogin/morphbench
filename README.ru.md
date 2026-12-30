# MorphBench

Откройте меш Skyrim SE или VR, примените морфы TRI и настройте физику на той же модели.
Проверьте, где капсула кисти пересекает кожу после изменения формы руки
и как расположен сустав в эталонной позе анимации.

[English](README.md) · [Скачать для Windows x64](https://github.com/Vhodnoylogin/morphbench/releases/latest) · [Первый запуск](development/docs/application/docs/quickstart.ru.md) · [SDK плагинов](development/docs/application/docs/addons.ru.md)

## Установка и обновление

**Первая установка.** Извлеките `root/Morphbench` из архива `.7z` для Windows x64 в
доступный для записи каталог вне `Data`. В папке `Morphbench` выполните
`python app/mb.py` с установленным на ПК 64-разрядным CPython 3.12–3.15.
Если нужны NumPy или Pillow, установите их в эту папку командой
`python -m pip install --target packages -r requirements.txt` и повторите запуск.
[Запуск через MO2](development/docs/application/docs/install-layout.ru.md) даёт
доступ к файлам активных модов.

**Обновление.** Используйте ZIP приложения и входящий в него скрипт обновления,
чтобы сохранить настройки и плагины. В [установках с Launcher v3](development/docs/application/docs/updating.ru.md)
можно продолжать пользоваться прежним лаунчером.

## Работа с моделями

- **Морфы.** Откройте NIF и соответствующий TRI, сочетайте значения ползунков
  и смотрите, как меняется форма меша.
- **[Поля морфов](development/docs/application/docs/fields.ru.md).** Сравнивайте обе модели и меняйте отдельные смещения в копии TRI.
  Для исходных проектов используйте интеграцию с Outfit Studio и BodySlide.
- **Физика.** Переключайтесь между **Havok**, **CBPC** и **FSMP**. Включайте
  любые сочетания слоёв на одном скелете. [Сохраните рабочую область в JSON](development/docs/application/docs/workspace.ru.md)
  или экспортируйте по отдельности скелет NIF, TXT для CBPC и XML для FSMP.
- **Капсулы NPC.** В панели Havok можно [изменить капсулы Precision Physic Bodies](development/docs/application/docs/ppb.ru.md),
  проверить выбор настройки для NPC, сравнить исходный NIF с расчётом
  и изучить замеры движения из Skyrim VR.
- **Эталонная поза FSMP.** Используйте подходящий скелет HKX для расчёта рамок
  суставов. Модель на экране сохраняет позу NIF. Если HKX находится в BSA,
  [выберите извлечённую копию](development/docs/application/docs/workspace.ru.md#эталонная-поза-fsmp).
- **Плагины.** Получайте матрицы скелета и выбранные вершины, рисуйте ориентиры,
  связывайте камеры предпросмотров и сохраняйте PNG. Список доступных методов
  SDK можно узнать через `host.info.capabilities`.

MorphBench показывает геометрию и ограничения из файлов. Движение и контакты зависят
от игры и её физических плагинов. За один шаг симуляции пружина может выйти за
заданный предел. В [отчётах по SE и VR](development/src/test/game/README.md)
указаны проверенные модели, результаты замеров и границы каждого сравнения.

[Руководство](development/docs/application/README.ru.md) · [История изменений](development/docs/application/CHANGELOG.ru.md)

## Исходный код и проверки

| Путь | Назначение |
|---|---|
| [Цели](goals.md) · [План переноса на C++](development/docs/native-application.ru.md) | `targetVersion` — версия MorphBench, `targetGameVersions` — версии Skyrim. Даты постановки (`createdOn`) и завершения (`completedOn`) записываются в формате ГГГГ-ММ-ДД. У открытых целей `completedOn` пустое. |
| [development/src/main/application/](development/src/main/application/) | Python, браузерный интерфейс, переводы и ресурсы |
| [Модули MorphBench](development/src/main/application/morphbench/README.ru.md) | Общие функции, морфы, Havok, CBPC, FSMP, плагины и интерфейс |
| [development/src/main/launcher/](development/src/main/launcher/) | необязательный Launcher v3 и код совместимости |
| [development/src/test/](development/src/test/README.ru.md) | автоматические проверки, повторно используемые фикстуры и инструкции игровых тестов |
| `target/` | игнорируемые деревья сборки, сгенерированные значки, пакеты и отчёты |
| `development/tools/release-build/` | сценарии сборки и упаковки |
| [Архитектура](architecture/), [контракты](development/docs/design.md) | граф, модели и ограничения реализации |
| [development/docs/](development/docs/) | документация и [правила поставки](development/docs/application/docs/building.ru.md) |
| [Исследование API и интерфейса](development/docs/research.ru.md) | шесть направлений, замеры и проверенные варианты изменений |

Установите Python 3.12 и [зависимости сборки](development/docs/application/docs/building.ru.md).
Выполните из корня репозитория

```powershell
python development/src/main/application/mb.py --help
python development/src/test/run.py
python development/tools/release-build/release.py --list
```

Игровые проверки запускаются отдельно через Skyrim Autotest. Дополнительная сборка
Launcher выполняется через `development/tools/release-build/build.cmd` в `target/launcher/`.
[Порядок разработки и выпуска](development/docs/application/docs/building.ru.md#ветки-и-выпуски).

[Релизы GitHub](https://github.com/Vhodnoylogin/morphbench/releases) · [Файлы Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/194795)

Лицензия MorphBench — [GNU GPL v3](LICENSE). В разработке участвовал [Codex (OpenAI)](https://github.com/codex).
