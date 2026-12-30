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
          "evidence": "9ed18c2 — эталон shapes для шести NIF, ошибка без входа и хеши XYZ трёх TRIP.",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-004",
          "goal": "Реализовать общее ядро C++ для сцены и NIF с поддержкой Unicode и VFS MO2.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-005",
          "goal": "Перенести на C++ морфы тела и лица, сравнение моделей и правку TRI с сохранением малых смещений и UV.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "evidence": "82a44d8 — C++ чтение XYZ. Индексы и float32 побитно совпали с 0.14.0 для HIMBO, CBBE и 3BA. Проверены усечения и малые смещения.",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-006",
          "goal": "Перенести на C++ правки скелета NIF, чтение HKX, расчёты и экспорт для Havok, CBPC и FSMP.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-007",
          "goal": "Подключить CLI, HTTP, интерфейс, окна, слоты и экспорт PNG и HTML к единому ядру C++.",
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim SE 1.7.104.0", "Skyrim VR 1.4.15.0"],
          "completedOn": ""
        },
        {
          "id": "MB-008",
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
          "createdOn": "2026-12-30",
          "targetVersion": "0.15.0",
          "targetGameVersions": ["Skyrim VR 1.4.15.0"],
          "completedOn": ""
        }
      ]
    }
