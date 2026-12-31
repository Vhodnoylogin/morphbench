    {
      "dateZone": "Europe/Moscow",
      "goals": [
        {
          "id": "MB-001",
          "goal": "Запускать MorphBench с установленным Python и сохранить совместимость с Launcher v3.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.14.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": "2026-12-30",
          "evidence": "https://github.com/Vhodnoylogin/morphbench/releases/tag/v0.14.0"
        },
        {
          "id": "MB-002",
          "goal": "Передать исходные проекты Outfit Studio, сборку — BodySlide. Сохранить проверку и точечную правку NIF и TRI.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.14.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": "2026-12-30",
          "evidence": "https://github.com/Vhodnoylogin/morphbench/blob/v0.14.0/development/docs/application/CHANGELOG.ru.md#0140"
        },
        {
          "id": "MB-003",
          "goal": "Зафиксировать эталонные результаты и ошибки 0.14.0 для CLI, HTTP, SDK v1, интерфейса и файлов.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "evidence": "9ed18c2, 3bc172f — 6 NIF, 3 TRIP, 26 команд, 37 HTTP-проверок, 40 методов SDK v1, 8 пар режим/вкладка и 124 настройки. Эталон 0.14.0 — 1315 успешных тестов, 1 пропуск (WinError 1314), 0 ошибок.",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": "2026-12-31"
        },
        {
          "id": "MB-004",
          "evidence": "1ffaf77 — Unicode, 6 NIF и 4 XP32, 293506 весов. Через тестовые MO2 SE и VR процесс 36423cf21ac2… с USVFS прочитал XP32 d922d4a63096… из Data. Все 543 узла совпали с физическим файлом, порядок плагинов стабилен, профили восстановлены. Без запуска игры.",
          "goal": "Реализовать общее ядро C++ для сцены и NIF с поддержкой Unicode и VFS MO2.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": "2026-12-31"
        },
        {
          "id": "MB-005",
          "goal": "Перенести на C++ морфы тела и лица, сравнение моделей и правку TRI с сохранением малых смещений и UV.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "evidence": "82a44d8, bdbc647 — XYZ HIMBO, CBBE, 3BA и полные FRTRI003 головы оборотня. 88 сравнений слоёв с 0.14.0, 798 + 36 полей с побайтным восстановлением файлов. 1997046 — совпали координаты, рёбра, растяжение и зазоры на швах во всех 88 случаях. Частичные морфы проверены на синтетическом примере. Модуль C++, интеграция с приложением в MB-007.",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": "2026-12-31"
        },
        {
          "id": "MB-006",
          "evidence": "bc8521e, C++ x64 a81fa8ecb594… — ядро и команды. 9 HKX, правки 18 NIF, прямые капсулы и списки. 702 сравнения CBPC, 1066 рамок FSMP и 4+1 условных привязок CLAW. Экспорт и чтение XML/TXT, 1691 поле реальных файлов. На двух скелетах PPB восстановлена цепочка безымянных предков по блокам. Покрытие ограничено проверенными типами геометрии и явными generic-constraint. Интеграция интерфейса и игровые проверки учтены отдельно.",
          "goal": "Перенести на C++ правки скелета NIF, чтение HKX, расчёты и экспорт для Havok, CBPC и FSMP.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": "2026-12-31"
        },
        {
          "id": "MB-007",
          "evidence": "Частично. b9bb6ab — единый exe для scene, rig, tri, edit-nif и edit-tri. Проверены SHA исходника, запрет перезаписи и обратимость правки CBBE. 354e32a — HTML и данные шести моделей, 20cda58 — PNG с проверкой на HIMBO, CBBE и 3BA. loopback_check.py проверяет HTTP, каталог, изолированный предпросмотр и выбор модели. 97f2ef7 — 543 матрицы XP32 в каждой редакции и размещение слотов. window --check проверяет запуск, остановку и повторное использование порта. 4fb9d88 — в браузере HIMBO, 18 капсул XP32 VR и выбор COM с учётом соседнего HKX. 7107a28 — возврат правок в NIF через HTTP. Сверены 20 записей ограничений FSMP и 88 записей контактов CBPC по 7 файлам. 8d15b54 — HKX для FSMP в предпросмотре, 123 совпавших кости и 543 матрицы на SE с явным HKX и VR с соседним. Проверены привязки к узлам NIF на двух моделях CLAW. Полная совместимость вкладок и рабочих операций пока не проверена.",
          "goal": "Подключить CLI, HTTP, интерфейс, окна, слоты и экспорт PNG и HTML к единому ядру C++.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-008",
          "evidence": "Частично. 40d20de — ZIP и манифесты SDK v1. Во встроенном браузере EYS 0.4.0 завершил 30 дней симуляции на паре HIMBO, VRIF 1.2.0 получил 543 матрицы и загрузил 4 слота, CLAW dev.17 открыл матрицу. Отпечатки полей сверены на 6 NIF. 9e95928 — установка ZIP, отключение, обновление и два перезапуска через HTTP. Клиент CLI проверен на 1596 полях и функциях binding/geometry из EYS для трёх пар. Остаются экспорт и проверка полных внешних сценариев.",
          "goal": "Сохранить SDK v1 и интеграции EYS, CLAW и VRIF, обеспечить переход внешних сценариев с Python API.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-009",
          "goal": "Полностью перенести MorphBench на C++. Проверить запуск, обновление и откат без Python на Windows x64.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-010",
          "goal": "Сравнить производительность, потребление памяти и размер архива C++ с версией 0.14.0.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-011",
          "goal": "Проверить архив кандидата в SE через MO2 и Skyrim Autotest. Сверить VFS, экспорт, движение и контакты.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0"],
          "completedOn": ""
        },
        {
          "id": "MB-012",
          "goal": "Проверить архив кандидата в VR через MO2 и Skyrim Autotest. Сверить VFS, экспорт, движение и контакты.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-013",
          "goal": "Перенести поддержку PPB 3 на C++ и сверить размеры, положение и движение изменённых капсул NPC в VR.",
          "evidence": "848ab62 — export-ppb, 14 скелетов, 12 групп, 1601 капсула. Строки координат и радиусов совпали с экспортом 0.14.0. Проверен исходный NIF в локальных координатах тела. Редактор настроек и игровая проверка остаются открыты.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-014",
          "goal": "Подготовить MorphBench к Opt In в Nexus Mods Donation Points. Сверить права и условия распространения всех компонентов и материалов страницы, устранить пробелы в разрешениях, атрибуции и поставке исходников. Зафиксировать результат для точных архивов Nexus отдельно от включения участия владельцем.",
          "createdOn": "2026-12-31",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": "",
          "evidence": "development/docs/nexus-opt-in.ru.md — предварительная проверка трёх архивов 0.14.0. Сверка окончательной поставки 0.15.0 и текущей страницы открыта."
        }
      ]
    }
