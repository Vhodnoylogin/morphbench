# Сборка и выпуск MorphBench

Начните с чистой рабочей копии на Windows x64. Соберите Application и архив 7z
для установленного CPython. Исходный Launcher v3 доступен отдельно для совместимости.
VRIF Player Slots, тестовые модели, игровые наблюдатели и сторонние редакторы
остаются за пределами этих пакетов.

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

## Входные файлы и сборка

Нужны CPython 3.12–3.15 x64, Git, 7-Zip в PATH и Visual Studio с MSBuild и средствами
разработки C++ x64. Точные версии компилятора и Windows SDK, коммиты обёртки и библиотеки,
а также хеш DLL записаны в `development/tools/release-build/dependencies.json`.
Сборщик находит MSBuild через `vswhere` или принимает путь в `--msbuild`.
`build-nifly.py` получает исходники PyNifly и nifly, формирует архив исходников
и собирает NiflyDLL x64 со статической средой выполнения. Упаковщик сверяет архив и DLL.
В `requirements.txt` перечислены хеши готовых пакетов NumPy и Pillow для поддерживаемых
версий Python. Интерпретатор и эти пакеты в приложение не входят.

Возьмите чистый рабочий каталог. Поместите в его подкаталог `legacy`
[оригинальный ZIP Launcher v3 и соответствующий архив исходников Nifly](https://github.com/Vhodnoylogin/morphbench/releases/tag/v0.13.0).
В `runtime-lock.json` указаны адреса, хеши, коммит и идентификатор среды.
Храните прежние и новые исходники раздельно. Выполняйте шаги из корня репозитория,
останавливаясь при ошибке.

```powershell
$tools = "development/tools/release-build"
$work = Join-Path $PWD "target/installed-python"
$tag = "0.14.0"
$rev = git rev-parse HEAD
$native = Join-Path $work "native"
$out = Join-Path $work "assets"
$legacy = Join-Path $work "legacy"
$app = Join-Path $work "application/morphbench-application-$tag.zip"
$launcher = Join-Path $legacy "morphbench-launcher-v3-win64.zip"

python -IB "$tools/build-nifly.py" --out "$native"
python -IB "$tools/release.py" --version $tag --source-commit $rev --out "$work/application"
python -IB "$tools/release.py" --package windows --application-from "$app" --pynifly "$native" --out "$out"
Copy-Item -LiteralPath "$legacy/morphbench-nifly-corresponding-source.zip" -Destination "$out"
python -IB "$tools/release.py" --package github --application-from "$app" --runtime-from "$launcher" --pynifly "$native" --out "$out"
Get-Content -LiteralPath "$out/SHA256SUMS.txt"
```

## Проверка и публикация

`--package github` готовит локальные файлы и сверяет 7z с повторной сборкой.
В результате получаются 7z, ZIP обновления Application, исходный ZIP v3,
два ZIP с исходниками и `SHA256SUMS.txt`. Исходники новой DLL лежат в
`morphbench-pynifly-30.4.0-source.zip`. Архив `morphbench-nifly-corresponding-source.zip`
относится к v3. Команда `development/tools/release-build/build.cmd` дополнительно
собирает хост совместимости в `target/launcher` для тестирования. В поставку
всегда включайте закреплённый ZIP v3.

- Запустите `python development/src/test/run.py` с установленными NumPy и Pillow.
  Для сравнительных тестов обеспечьте обнаружение полных исходников PyNifly,
  включая `tri/tripfile.py`. В 7z для Windows TRIP читает сам MorphBench.
- Распакуйте точный 7z и проверьте установленный интерпретатор, CLI, браузер, API,
  PNG, NIF/TRI, пути MO2 и подключаемые инструменты исходных проектов.
  Проверьте чистую установку и [обновление](updating.ru.md) прежней установки
  с Launcher v3. Убедитесь в сохранности лаунчера, настроек и плагинов.
- Проверьте три панели физики и все восемь сочетаний слоёв. Откройте выгруженные
  NIF, CBPC TXT, FSMP XML и рабочий JSON с тем же скелетом. Сравните правки,
  вес и видимость. Результаты наблюдений в игре и MO2 фиксируйте отдельно.
- Запишите коммит и хеши архивов. Публикуйте только одобренные и проверенные
  материалы с исходниками. Сохраняйте прежние выпуски, уведомления о лицензиях,
  сведения о зависимостях и решения модерации. Исключите из поставки секреты,
  локальные настройки и игровые сохранения.
