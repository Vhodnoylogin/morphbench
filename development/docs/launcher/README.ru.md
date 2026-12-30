# Совместимость с необязательным Launcher v3

English version — [README.md](README.md).

Приложение запускается установленным интерпретатором командой `python app/mb.py`.
Для доступа к виртуальной файловой системе укажите этот Python в MO2.
Launcher v3 позволяет по-прежнему запускать приложение со своим Python.
Окно, настройки, поиск папок, диагностика и сервер реализованы в коде Application.

| Файл | Ответственность |
|---|---|
| `morphbench.cs` | фиксированный запуск интерпретатора/shim и чистое экранирование аргументов Windows |
| `mb.py` | принадлежащие Application shim, поиск установки и адаптеры совместимости |
| `morphbench.manifest` | встраиваемый манифест Windows |
| `development/tools/release-build/build.cmd`, `development/tools/release-build/make-icon.py` | рецепты для разработчика; результат в `target/launcher/` |

Установка сохраняет `root/Morphbench/{launcher,app,plugins}`. Необязательный Root Builder
поддерживает размещение через MO2; вручную извлеките Morphbench из root.
См. [установку](../application/docs/install-layout.ru.md).

## Фиксированная нативная граница

Единственные нативные точки привязки — `python/python.exe` и `mb.py` рядом с EXE.
Хост открывает их через файловую систему, не использует оболочку/консоль/каналы вывода
и передаёт исходные аргументы, рабочую директорию и окружение в shim. C# не
интерпретирует параметры App, настройки, PATH, реестр, JSON и HTTP.

`morphbench/gui/launcher.py` владеет чистыми функциями политики и LauncherSession,
использующим WebServer/ServerLink. `morphbench/gui/launcher_window.py` владеет Win32-окном
стандартной библиотеки и последовательным исполнителем/наблюдением за родителем.
Закрытие останавливает только свой сервер в том же процессе.
См. [протокол и переход](../application/docs/launcher-protocol.ru.md).

Выпущенные v1–v3 сохраняются без изменений. Сборщик сверяет исходный архив
Launcher v3 с `runtime-lock.json` и добавляет его отдельным файлом.

## Сборка и работа с исходниками

Из checkout запустите `development/tools/release-build/build.cmd`: команда собирает только хост/иконку
в игнорируемый target/launcher/, не скачивает и не выбирает Python. Для запуска EXE
с исходниками разместите рядом python/ и vendor/ закреплённого Runtime, скопируйте
development/src/main/launcher/mb.py рядом с EXE и задайте MORPHBENCH_APP равным абсолютному `<checkout>/development/src/main/application`.
Один EXE без комплектного интерпретатора не запускается намеренно. Не изменяйте для
разработки установленный/опубликованный Runtime.

См. [руководство по сборке](../application/docs/building.ru.md).
