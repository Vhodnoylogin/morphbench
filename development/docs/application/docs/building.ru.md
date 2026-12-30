# Сборка и выпуск Morphbench

Собирайте приложение с закреплённым Launcher v4. VRIF Player Slots поставляется отдельным плагином.
Сохраняйте неизменными перечни выпущенных Runtime. В пользовательский архив
не входят тестовые меши и скелеты. Проверку браузера и пакета описывайте отдельно.

Выполняйте команды из корня репозитория. Рабочий код находится в `development/src/main/application/`,
тесты и примеры в `development/src/test/`. Результаты сборки направляйте
в игнорируемый `target/` или отдельную папку.

## Ветки и выпуски

Создайте `develop` от основной ветки `main`. Для каждой независимой задачи
создавайте отдельную ветку `dev/<feature_name>` от `develop`.
К выпуску создайте от `develop` временную ветку `release_<version>` и влейте
в неё все готовые изменения этого выпуска. Остальные задачи оставьте в их ветках.

По завершении проверенных этапов отправляйте рабочие ветки и ветку выпуска
на сервер. После каждого слияния убедитесь, что все изменения рабочей ветки
вошли в ветку выпуска. Затем сразу удалите рабочую ветку локально и на сервере,
если она была опубликована.

Соберите и проверьте общий кандидат в ветке выпуска. Для каждого исправления
создайте новую ветку `dev/<change_name>` от текущей вершины ветки выпуска.
Проверьте исправление, влейте его обратно, проверьте слияние и удалите рабочую
ветку. Соберите и проверьте кандидат заново.

До слияния с `main` и обновления `develop` дождитесь проверки кандидата владельцем
и его прямого разрешения на выпуск, если владелец заранее не разрешил выпуски
без отдельного согласования. После выпуска синхронизируйте `develop` с `main`.
Убедитесь, что обе ветки содержат все коммиты выпуска, и удалите
`release_<version>` локально и на сервере, если ветка была опубликована.
Сохраните тег выпуска и историю.

## Нативный хост и совместимость

Для новой установки проверяйте Launcher v4. Для обновления проверяйте Application
поверх официального Launcher v3. [Инструкция](updating.ru.md) описывает сохранение настроек.

`development/tools/release-build/build.cmd` без параметров собирает локальный EXE
для разработки штатным компилятором .NET Framework. Для релизного EXE см. ниже.
Launcher v4 (4.0.0.0) запускает комплектный Python и диспетчер `launcher/mb.py`.
Для запуска исходников нужны `python/` и `vendor/`, диспетчер рядом с EXE и абсолютный
`MORPHBENCH_APP` на `development/src/main/application`. [Протокол 1](launcher-protocol.ru.md)
сохраняет адаптеры прежних выпусков.

`runtime-lock.json` закрепляет комплект для сборки. При запуске приложение проверяет
свой список ABI и протокол, а также целостность файлов установленного Runtime.
Старые приложения схемы 1 требуют точного ID и хеша.

## Повторное использование закреплённого пакета

Скачайте точный архив из `development/tools/release-build/runtime-lock.json`, проверьте SHA256 и распакуйте
`root/Morphbench/launcher`. Учтённые файлы не меняйте. Упаковка:

```text
python development/tools/release-build/release.py --package runtime --runtime-from <распакованный-launcher> --runtime-version 4 --out <результат>
python development/tools/release-build/release.py --package application --runtime <распакованный-launcher>/runtime-manifest.json --version <версия> --out <результат>
```

Сборщик сравнивает ID, contentHash и Python с закреплением исходников. Оба архива имеют
`root/Morphbench/`. Общие shim/переводы принадлежат App. Application не содержит нативных
бинарников, проверяет API/ABI. Для прежних плоских установок есть `--layout flat`;
обычный выпуск структурированный. Менять структуру обновлением поверх запрещено.

## Пакеты GitHub

Компилятор встраивает манифест Windows побайтно. При сборке XML получает
окончания строк LF. Упаковщик использует LF для текстовых файлов приложения
и сохраняет CRLF в лицензии и общих файлах запуска для совместимости с ZIP
лаунчера. Перед упаковкой исходники по-прежнему сверяются с указанным коммитом.
Сторонние зависимости, исполняемые файлы и готовые архивы сохраняются без изменений.

Тег выпуска указывает на проверенный коммит приложения. В именах архивов
используйте версию из манифеста приложения. Для новой установки предназначен
`morphbench-<version>-win64.7z`, для обновления — `morphbench-application-<version>.zip`.

К каждому выпуску приложения на GitHub прикладывайте исходный ZIP лаунчера,
даже если его версия не изменилась. При раздельной установке используйте
приложение вместе с исходным лаунчером. Пользователям совместимого лаунчера
достаточно обновить приложение.

Для v4 используйте `morphbench-launcher-v4-win64.zip` с хешем из `runtime-lock.json`.
Для проверки прежнего способа обновления сохранён [архив v3](https://github.com/Vhodnoylogin/morphbench/releases/tag/launcher-v3).

Сохраните исходные URL и хеши в `runtime-lock.json`. В корне репозитория
задайте абсолютные пути к проверенному ZIP приложения в `$app`, к закреплённому
ZIP лаунчера в `$launcher` и к пустому каталогу сборки в `$stage`. Объедините
пакеты и извлеките полученный ZIP в новую папку.

```powershell
python development/tools/release-build/release.py --package combined --application-from "$app" --runtime-from "$launcher" --out "$stage"
if ($LASTEXITCODE -ne 0) { throw 'Ошибка объединения пакетов' }
```

В папке с извлечённым каталогом `root` прочитайте версию из манифеста.
Для 7z используйте новый путь, чтобы сохранить прежние архивы.

```powershell
$version = (Get-Content -Raw -LiteralPath root/Morphbench/application-manifest.json | ConvertFrom-Json).version
$archive = "../morphbench-$version-win64.7z"
if (Test-Path -LiteralPath $archive) { throw 'Архив уже существует' }
7z a -t7z -mx=9 -mtc=off -mta=off -mtm=off "$archive" root
if ($LASTEXITCODE -ne 0) { throw 'Ошибка создания 7z' }
7z t "$archive"
if ($LASTEXITCODE -ne 0) { throw 'Ошибка проверки 7z' }
```

Извлеките 7z отдельно и сравните пути и SHA-256 каждого файла с исходным
деревом. Поместите проверенный 7z и `morphbench-nifly-corresponding-source.zip`
в каталог выпуска. В корне репозитория задайте `$app` как путь к проверенному
ZIP приложения, `$launcher` как путь к архиву из `runtime-lock.json`, а `$out`
как каталог выпуска. Используйте оригинальный ZIP, даже если в старом имени
файла есть слово «runtime». При переупаковке хеш может измениться.

```powershell
$assets = @(python development/tools/release-build/release.py --package github --application-from "$app" --runtime-from "$launcher" --out "$out")
if ($LASTEXITCODE -ne 0 -or $assets.Count -ne 5) { throw 'Неполный комплект для GitHub' }
```

Команда проверяет оба пакета, закреплённые хеши лаунчера и исходников Nifly,
а также сигнатуру 7z. Она добавляет два ZIP и `SHA256SUMS.txt`, затем выводит
пять путей для загрузки. Флаг `--list` позволяет получить список без записи.
Приложите к выпуску на GitHub только эти пять файлов и после загрузки сверьте
их хеши. На Nexus сохраняйте две отдельные загрузки. Если лаунчер остался
прежним, обновите только приложение.

## Создание нового Runtime

Смена EXE, интерпретатора или нативной библиотеки требует нового ID. Для повторения сборки
v4 откройте коммит `sourceCommit` из `runtime-lock.json` перед фиксацией этого ID.
Текущая ветка допускает повторное использование проверенного ZIP и отклоняет попытку
создать новый комплект с уже занятым номером.

Команды выполняются из корня репозитория в PowerShell. Укажите новую пустую папку `$work`,
путь `$csc` к Roslyn из Visual Studio 2026 и `$iconPython` к Python с Pillow 13.
В `$archives` поместите три файла из `artifact` в `development/tools/release-build/dependencies.json`.
Без `--dependencies-from` сборщик загрузит их с закреплённых адресов. В обоих случаях
SHA-256 проверяется до распаковки. Для Nifly нужны Git, MSVC 14.51.36231 x64 и Windows SDK 10.0.26100.0.

```powershell
$tools = "development/tools/release-build"
$native = Join-Path $work "native"
$seed = Join-Path $work "seed"
$pack = Join-Path $work "packages"
$tag = "0.14.0"
$rev = git rev-parse HEAD
$env:MORPHBENCH_LANG = "en"
python -IB "$tools/build-nifly.py" --out "$native"
if ($LASTEXITCODE) { throw "Nifly build failed" }
python -IB -m zipfile -e "$native/morphbench-nifly-corresponding-source.zip" "$work/source"
if ($LASTEXITCODE) { throw "Source extraction failed" }
$pyn = "$work/source/PyNifly/io_scene_nifly"
Copy-Item -LiteralPath "$native/NiflyDLL.dll" -Destination "$pyn/NiflyDLL.dll"
& "$tools/build.cmd" "$csc" "$iconPython"
if ($LASTEXITCODE) { throw "Host build failed" }
python -IB "$tools/release.py" --package full --stage-only --pynifly "$pyn" --dependencies-from "$archives" --version $tag --out "$seed" --source-commit $rev
if ($LASTEXITCODE) { throw "Native staging failed" }
python -IB "$tools/release.py" --package runtime --new-runtime --runtime-version 4 --runtime-from "$seed/morphbench-$tag" --out "$pack" --source-commit $rev
if ($LASTEXITCODE) { throw "Packaging failed" }
```

Используйте Python-модули из соответствующего архива исходников. Он сохраняет исходные
байты независимо от преобразования переводов строк в рабочей копии Git. Для автономной
проверки распакуйте его в чистый каталог, выполните там `python -IB build-nifly.py --out .`
и сравните хеш DLL. Перед выпуском проверьте точные ZIP и их установку. Затем закрепите
новые SHA-256, URL, коммиты и ID в `runtime-lock.json`, добавив прошлый ID в `priorIds`.
ZIP с исходниками Nifly размещайте рядом с соответствующим Launcher на GitHub.

## Только рабочие файлы в пользовательских архивах

| Компонент | Исходники и API | Назначение |
| --- | --- | --- |
| CPython 3.15.3 | [Embeddable Windows x64](https://www.python.org/downloads/release/python-3153/) | `python/python.exe` запускает `launcher/mb.py`. Для прежнего Launcher v3 остаётся Python 3.12. |
| NumPy 2.6.0 | [Windows wheel](https://pypi.org/project/numpy/2.6.0/) | Геометрия, скиннинг и анализ контактов. Пакет включает OpenBLAS. |
| Pillow 13.0.0 | [Windows wheel](https://pypi.org/project/pillow/13.0.0/) | `PIL.Image` для экспорта PNG и `PIL.ImageDraw` для значка EXE. |
| PyNifly V30.4.0 | [Python and native wrapper](https://github.com/BadDogSkyrim/PyNifly/tree/17b9b88ae788944b032c497a8113b7666865f79f), [Nifly](https://github.com/BadDogSkyrim/nifly/tree/8b43aaa022c4dec8edd0985630cb101ea9785d92) | `pyn.pynifly.NifFile` читает NIF, `pyn.havok_packfile` открывает HKX, `tri/trifile.py` — лицевые TRI. Разреженные TRIP читает само приложение для сохранения малых смещений. |
| BodySlide + Outfit Studio 6.2.0 | [Upstream CLI](https://github.com/ousnius/BodySlide-and-Outfit-Studio/releases/tag/v6.2.0) | Отдельные программы. Outfit Studio создаёт проекты по сценарию XML. BodySlide собирает NIF и TRI с [выбранным пресетом](fields.ru.md). |
| Skyrim Autotest | [SDK and test runner](https://github.com/Vhodnoylogin/skyrim-autotest) | Внешние игровые проверки. Драйвер SteamVR, наблюдатели и тестовые меши в поставку не входят. |

Сохраняйте лицензии, SBOM, исполняемые модули, нужный байткод стандартной библиотеки и
вызываемые приложением модули. После фильтрации `runtime_archives.py` обновляет списки
файлов wheel и сверяет разделы `python/` и `vendor/`. Отдельно проверяются EXE и DLL.
Тестовые данные, компиляторы и проекты BodySlide остаются вне пользовательских архивов.
Лицензии и исходники нативной части поставляются с обоими закреплёнными деревьями.
См. [GNU FAQ](https://www.gnu.org/licenses/gpl-faq.en.html#SourceAndBinaryOnDifferentSites).

## Проверка и публикация

Выполните `python development/src/test/run.py`. Нативные проверки компилируют минимальный C#-хост:
аргументы/рабочая директория/окружение, фиксированный Python, ошибки запуска, ожидание
и коды выхода без показа окон. Проверки Python-сеанса и скрытого Win32-окна охватывают
владение сервером, гонки закрытия, смерть/повторное использование PID и элементы управления.
Проверьте собранную установку
встроенным Python: импорты, CLI/HTTP, окно, NIF/TRI/PNG, адаптеры прежних v1/v2, переход
на v4 после обновления App, повторные обновления и сохранность настроек/плагинов.
Проверьте Морфы и все три вкладки Физики. Загрузите скелет, TXT CBPC и XML FSMP,
измените геометрию и проверьте все восемь сочетаний видимости. Сравните расположение точек
после поворота камеры. Скачайте и откройте заново каждый файл, затем восстановите общий
JSON на исходном скелете и сравните правки, вес и флажки. Встроенной вкладки Body Slots нет.
Редактор и статическая геометрия не подтверждают поведение провайдера в игре. Перед публикацией
зафиксируйте хеши окончательных архивов и соответствующие коммиты. Фактическая работа MO2/usvfs проверяется отдельно;
синтетический поиск её не доказывает.

Публикуйте исходники в `main`, архивы — в GitHub/Nexus; историю сохраняйте. В Nexus имя
файла описательное, версия — отдельным полем. Application — Primary, Launcher — другой
Main, Root Builder необязателен. Загрузка, карантин и снятие карантина — отдельные факты.
Новый нативный архив может попасть в карантин. Обычные изменения App остаются вне
замороженного пакета, чтобы не перезаливать неизменные EXE и зависимости.

## Происхождение пакетов

Связывайте публикации Application и Launcher взаимными ссылками. Для неизменённого Launcher
указывайте точную ревизию его сборки. Сохраняйте файлы, на которые ссылаются закреплённые
версии зависимостей и заявки модерации, а также исходные тексты публикаций владельца.
Внешние плагины остаются в собственных репозиториях. Для общих зависимостей закрепляйте
версию и проверяйте права распространения. Для двоичных исходных ресурсов указывайте
источник, лицензию и назначение. Личные настройки, токены и игровые сохранения держите вне Git.
