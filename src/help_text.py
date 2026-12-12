from version_manager import VERSION

HELP = f'''FORGE v{VERSION} — команды и примеры

ВЫПОЛНЕНИЕ
  При планировании и ревью доступны unzip -l и unzip -t для файлов .zip.
  FORGE переносит ошибочно созданные в runs/ отчёты исполнителя после сверки с журналом текущего запуска.
  min_gap              Интервал между стартами вызовов в одном запуске движка
  stepDelaySeconds     Пауза между этапами, по умолчанию 0 секунд
  При потере контекста Forge передаёт индекс прогресса. Пропущенный раздел
  PROJECT_RULES в готовом отчёте исправляет роль с ограниченной записью.

ЗАДАЧИ
  forge permissions    Проверить разрешения исполнителя
  forge resume ID --unattended  Без интерактивных диалогов
  <текст>              Создать задачу, спланировать и запросить утверждение
  /new <текст>         Создать новую задачу явно
  /file <путь>         Прочитать задачу из файла (пути с пробелами в кавычках)
  /plan-only <текст>   Составить и проверить план без реализации
                       Этапы группируются по проверяемому результату
  /tasks               Список задач проекта
  /sessions            ID задач FORGE и пути по всем зарегистрированным проектам
  /recover [ID]        Восстановить проверенный план без модели
  /resume [ID]         Без ID — продолжить единственную незавершённую задачу
                       или выбрать одну из нескольких
  /plan [ID]           Показать план и этапы
  /status [ID]         Статус выполнения
  forge status [ID] --watch  Наблюдение каждые 5 секунд (Ctrl+C — выход)
  /report [ID]         Итоговый отчёт (после завершения)

QUALITY GATES
  forge quality discover | configure | refresh | preview | init | list | add | edit | remove | run | status
  forge quality --help

ДИАГНОСТИКА
  /doctor [ID]         Окружение; с ID — проверка плана и OpenCode
  forge stats [ID] --anonymous  Обезличенные метрики JSON без команд и путей
  /stats [ID]          Метрики попыток в JSON
  /logs [ID]           Последние 40 строк последнего лога
  /diff                Git status и статистика diff относительно HEAD
  /models [ID]         Модели OpenCode или диагностика моделей задачи
  /quota               Текущий режим квоты
  /config              Путь к действующему конфигу
  /rules               Обнаруженные инструкции
  /agents              Обнаруженные определения агентов
  /skills              Обнаруженные skills
  /workspace           Рабочая директория и Git status
  /verbose             Переключить подробный вывод
  /help                Эта справка
  /exit                Выйти

ЗАПУСК ИЗ ТЕРМИНАЛА
  forge                         Интерактивный режим
  forge /path/project           Открыть проект
  forge -C /path/project --prompt "Fix build"
  forge --file task.md          Задача из файла
  forge --plan-only --task "Fix build"
  forge --continue              Последняя изменённая задача
  forge resume                  Продолжить одну задачу или выбрать из списка с шагом и датой
  forge --resume                То же действие
  forge sessions                Все зарегистрированные сессии FORGE
  forge -C /path/project sessions --register   Добавить существующий проект в список
  forge recover ID             Восстановить план без модели
  forge resume ID --once        Один этап реализации
  forge feedback [ID] "текст"    Замечание к коду из второго терминала. Без ID — единственная задача или выбор из списка
                                В списке видны шаг и дата изменения PROGRESS.md
  forge --quiet | --verbose | --no-color   Режимы вывода (по отдельности)
  forge --yes --task "..."      Без интерактивного утверждения; осторожно
  forge doctor                  Проверка окружения без задачи

Во время работы приглашение Forge занято. Из другого терминала доступны
forge status и forge feedback. Ctrl+C прерывает запуск, /resume продолжает.
План и рабочая ветка требуют подтверждения (кроме --yes).
Независимое ревью проверяет использование нового кода, совместимость и тесты.
Новые ветки/worktree автоматически не создаются. Артефакты: .forge/<ID>/.
При старте шага FORGE обновляет заголовок терминала без звука и баннера.
Уведомления показывают проект и ID задачи. На macOS с terminal-notifier
в PATH клик открывает папку задачи в Finder.
'''
HELP += '\nforge versions | forge upgrade /path/to/release | forge rollback [version]\n'
