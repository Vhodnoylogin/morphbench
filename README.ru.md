# MorphBench 0.11.0

Откройте меш Skyrim, примените морфы TRI и настройте физику на одном скелете.
Можно сравнить кисть с капсулой коллизии, проверить рамку сустава по эталонной
позе анимации и сохранить рабочую область для автора плагина.

[English](README.md) · [Скачать для Windows x64](https://github.com/Vhodnoylogin/morphbench/releases/download/v0.11.0/morphbench-0.11.0-win64.7z) · [Первый запуск](development/docs/application/docs/quickstart.ru.md) · [SDK плагинов](development/docs/application/docs/addons.ru.md)

## Установка и обновление

**Первая установка.** Распакуйте 7z, скопируйте папку `Morphbench` из `root`
в доступное для записи место и запустите `Morphbench/launcher/morphbench.exe`.
В архив входят Launcher v3, Python и библиотеки. Для доступа к виртуальной папке Data
запускайте утилиту через MO2. [Настройка MO2 и Root Builder](development/docs/application/docs/install-layout.ru.md)

**Обновление.** Скачайте [ZIP приложения](https://github.com/Vhodnoylogin/morphbench/releases/download/v0.11.0/morphbench-application-0.11.0.zip).
При переходе с 0.9.x, 0.10.0, RC1 или RC2 запустите программу обновления
**из распакованного нового ZIP**, указав ей папку установленной версии.
В старых версиях проверка путей отклоняет новые подкаталоги.
[Обновление с сохранением настроек и плагинов](development/docs/application/docs/updating.ru.md)

## Что изменилось

- Вкладка **Physics** объединяет **Havok**, **CBPC** и **FSMP**. Выберите инструмент
  и включите любое сочетание трёх слоёв. Можно [сохранить и открыть рабочую область](development/docs/application/docs/workspace.ru.md)
  или выгрузить NIF, TXT и XML по отдельности.
- Для расчёта рамок **FSMP** можно подключить соответствующий скелету HKX.
  Модель сохраняет исходную позу NIF. В проверке сустава пальца в VR максимальная
  ошибка сократилась с 0,523 до 0,0017 игровой единицы. Редактор показывает исходную
  геометрию и заданные пределы. При движении пружина может выходить за них.
  Если игра читает HKX из BSA, [выберите извлечённую копию](development/docs/application/docs/workspace.ru.md#эталонная-поза-fsmp).
- **SDK v1** позволяет проверить ревизию сцены, получить матрицы всего скелета,
  показать сферы, связать камеры и сохранить PNG. Один запрос возвращает выбранные
  вершины нескольких форм и предпросмотров. Список доступных методов передаёт
  `host.info.capabilities`. Прежние поштучные вызовы сохранены.
- При поиске морфа больше не создаётся каждый раз список всех имён.
  Для определения видимости форм используется индекс по имени.

[Измерения SE и VR](development/src/test/game/fixtures/hand-physics/qualification-0.11.0.md) · [Руководство](development/docs/application/README.ru.md) · [История изменений](development/docs/application/CHANGELOG.ru.md)

## Исходный код и проверки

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

Установите Python 3.12 и [зависимости сборки](development/docs/application/docs/building.ru.md).
Выполните из корня репозитория

```powershell
python development/src/main/application/mb.py --help
python development/src/test/run.py
python development/tools/release-build/release.py --list
```

Игровые проверки запускаются отдельно через Skyrim Autotest. Дополнительная сборка
Launcher выполняется через `development/tools/release-build/build.cmd` в `target/launcher/`.
Для каждой разработки от `develop` создаётся ветка `dev/<feature>`.
Готовые изменения вливаются в `release_<version>`. После проверок ветка релиза
вливается в `main`, затем с ней синхронизируется `develop`.

[Релизы GitHub](https://github.com/Vhodnoylogin/morphbench/releases) · [Launcher v3 и соответствующие исходники Nifly](https://github.com/Vhodnoylogin/morphbench/releases/tag/launcher-v3) · [Файлы Nexus](https://www.nexusmods.com/skyrimspecialedition/mods/194795)

Лицензия MorphBench — [GNU GPL v3](LICENSE). В разработке участвовал [Codex (OpenAI)](https://github.com/codex).
