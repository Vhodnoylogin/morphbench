# Установка MorphBench для Windows

Скачайте архив `.7z` для x64 со [страницы выпусков](https://github.com/Vhodnoylogin/morphbench/releases/latest).
Распакуйте `root/Morphbench` в доступный для записи каталог программ вне `Data`.
При ручной установке папку `Morphbench` можно перенести целиком. Выполните из неё
обе команды с одним и тем же 64-разрядным CPython 3.12–3.15.

```powershell
python -c "import sys; print(sys.executable)"
python app/mb.py
```

Вторая команда откроет локальную страницу в браузере. Если выбранному Python нужны
NumPy или Pillow, один раз выполните `python -m pip install --target packages -r requirements.txt`
и повторите запуск. При смене ветки Python создайте `packages` заново в пустом каталоге.
PyNifly и NiflyDLL входят в 7z. Установка Blender необязательна.

## Mod Organizer 2

1. Добавьте программу в MO2. В поле **Binary** укажите полный путь, выведенный первой командой.
2. В поле **Start in** укажите каталог `Morphbench`, например `D:\Tools\Morphbench`.
3. В поле **Arguments** укажите `"D:\Tools\Morphbench\app\mb.py" serve`, подставив свой путь.
4. Остановите прежний сервер, выберите профиль и запустите программу из MO2.
   Проверьте путь к `Data` и найдите файл одного из активных модов. Для диагностики
   замените `serve` на `env --json` в той же записи MO2 и посмотрите вывод консоли.

Для внешней установки достаточно запуска через MO2. При использовании
[Root Builder](https://www.nexusmods.com/skyrimspecialedition/mods/31720) сохраните в моде
структуру `root/Morphbench`. Укажите в аргументах и рабочей папке пути после развёртывания.
Перед очисткой перенесите настройки и плагины из развёрнутой папки в постоянный каталог мода.

## Дополнительные программы для исходных проектов

Для просмотра, правки готового TRI, скелета NIF и коллайдеров достаточно MorphBench с его библиотеками.
Чтобы работать с проектами, установите [BodySlide and Outfit Studio 6.2.0 для Skyrim SE](https://www.nexusmods.com/skyrimspecialedition/mods/201) отдельно.
В [источниках полей](fields.ru.md) добавьте папку `CalienteTools/BodySlide` с оригинальными файлами и каталогом `res`.

| Операция | Что запускает MorphBench |
|---|---|
| Открыть проект или сравнить уже собранные файлы | Ничего дополнительно |
| Собрать проект по пресету без изменения полей | BodySlide |
| Выгрузить проект с изменёнными полями в ZIP | Outfit Studio |
| Собрать и проверить проект с изменёнными полями | Outfit Studio, затем BodySlide |

## Совместимость с Launcher v3

Если вы уже используете Launcher v3, сохраните прежний EXE и [обновите приложение](updating.ru.md).
Для новой установки с v3 распакуйте в одно место сначала исходный ZIP Launcher v3, затем ZIP
приложения. При установке через Root Builder отдельными модами включите оба и дайте
приложению больший приоритет. Запускайте `launcher\morphbench.exe` или используйте
`.\launcher\python\python.exe .\launcher\mb.py serve`. В этом варианте свой Python и библиотека
чтения NIF уже есть. Храните файлы v3 вместе.

В 7z каталог `launcher` содержит только скрипт совместимости и его переводы.
Установленный Python запускает `app/mb.py` напрямую. Плагины браузера находятся в `plugins`,
настройки в `app/morphbench.json`. Для перехода с Launcher v1/v2 или старой плоской
установки см. [обновление и перенос](updating.ru.md).

## Python API

Используйте тот же Python, что и для запуска приложения. При старте CLI каталог локальных
пакетов добавляется автоматически. Для внешнего скрипта добавьте его в путь поиска до первого
импорта. В `home` укажите свою папку установки.

```python
from pathlib import Path
import sys

home = Path(r"D:\Tools\Morphbench")
sys.path[:0] = [str(home / "app"), str(home / "packages")]
from morphbench import MorphBench

bench = MorphBench()
```
