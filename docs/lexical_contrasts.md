# Lexical contrasts / Лексические контрасты

## EN

The `lexical_contrasts` experiment compares how often words and word pairs occur in two groups of
individual comments. It reads CSV files directly, without running the baseline pipeline or building
hourly documents. It does not need network access or model downloads at run time.

## Run the experiment

Run `python -B -m src.webapp.app` from the project root and open `http://127.0.0.1:8765/`.
Choose **Experiments -> Lexical contrasts** and select a mode:

- `platforms`: A is Telegram and B is YouTube;
- `places`: choose one platform (`source`) and two different places (`place_a` and `place_b`).
    A and B follow the order you choose.

The experiment reads `config.sample-local.yaml` if it exists, or `config.yaml` otherwise.
The local file is not committed. For example, if the `data` directory is next to the repository:

```yaml
input_path: ../data/telegram_comments_12.25.csv
input_paths:
  - {path: ../data/telegram_comments_12.25.csv, source: telegram}
  - {path: ../data/youtube_comments_12.25.csv, source: youtube}
chunk_size: 20000
```

To compare platforms from the command line:

```powershell
python -m src.agents.cli run-experiment --id lexical_contrasts
```

To compare two places from PowerShell:

```powershell
python -c "from src.agents.experiment_registry import run_experiment; print(run_experiment('lexical_contrasts', params=dict(mode='places', source='telegram', place_a='Bangkok', place_b='Phuket')))"
```

## How comments are selected

1. The experiment reads the relevant CSV files in chunks and cleans the comments. It replaces URLs
    with `|` before checking text length or looking for place names. It drops records with a
    missing comment, an unparseable date or text shorter than `min_text_length` after cleaning;

2. In `platforms` mode, the source determines the group. In `places` mode, the experiment looks for
    explicit names and aliases from the place dictionary, ignoring case. Comments that mention both
    places or neither are excluded. Mentioning a place does not establish that the author lives there;

3. Each group has a separate reservoir of up to `sample_size` comments. The first `k` eligible
    comments fill a reservoir of size `k`. After that, the `i`th eligible comment replaces a random
    entry with probability `k/i`. At the end, every eligible comment in that group has the same
    chance of inclusion. If a group has at most `k` comments, all are kept.

The experiment scans all relevant rows even if the config sets `max_rows`. To reproduce the sample,
keep the same input data, record order, settings and `random_state`. No ranking is produced if
either sample has fewer than 20 comments.

## How terms are counted and ranked

- After sampling, the experiment masks remaining contacts. In `places` mode, it excludes the
    selected place names and aliases from the terms it counts. It lowercases the text,
    treats `ё` as `е`, and extracts tokens of at least two letters from the Russian or English
    alphabets. With `lemmatize=true`, it reduces Russian words to their dictionary forms.
    English words are not lemmatized;

- It skips stop words and counts adjacent word pairs only when the two words are separated by
    whitespace alone. A word or pair counts once per comment, even if it appears several times;

- A term must occur in at least `min_df` comments across both samples. For counts `a` and `b`
    in samples of size `N_A` and `N_B`, the shares are `a/N_A` and `b/N_B`. The difference `Δ`
    is A minus B in percentage points. For example, `60/100` versus `30/200` gives `+45`
    percentage points;

- To rank terms, the experiment adds 0.5 to each cell of the presence/absence table: `x = a + 0.5`,
    `y = N_A - a + 0.5`, `u = b + 0.5`, `v = N_B - b + 0.5`. The score is
    `ln(x * v / (y * u)) / sqrt(1 / x + 1 / y + 1 / u + 1 / v)`. Terms with equal shares, a zero
    score or a score whose sign disagrees with `Δ` are skipped. The experiment keeps up to `top_n`
    terms per side, ranked by absolute score.

## Read the results

Check the run in **Runs**, then select it in **Results**. A positive `Δ` means the term occurs in a
larger share of comments in A; a negative value favors B. The bar length shows the size of the
difference. The score orders terms; it is not a significance test. Differences in language,
collection periods, duplicates and repeated comments by the same author can affect the comparison.
The shares describe the sampled comments, not users.

Select a term to see up to three excerpts per group. Record numbers start at 1 within each source
and are assigned before cleaning; they are not physical CSV line numbers.
Files are written to `data/output/lexical_contrasts/<run_id>/`:

- `terms.csv`: term counts, shares, differences and scores;
- `report.md`: a summary and ranking, or a note explaining why there is no ranking.
    Set the language with `report_language` (`ru` or `en`);
- `summary.json`: settings, selection counts, terms and excerpts. Do not publish this file:
    personal information may remain in excerpts even after contact masking.


---
## RU

Эксперимент `lexical_contrasts` сравнивает, как часто слова и пары слов встречаются в двух группах
комментариев. Он читает CSV напрямую, без запуска базового пайплайна и объединения комментариев в
часовые документы. Для запуска не нужен доступ к сети или скачивание моделей.

## Как запустить эксперимент

Из корня репозитория запустите `python -B -m src.webapp.app` и откройте `http://127.0.0.1:8765/`.
В разделе экспериментов выберите «Лексические контрасты» и укажите режим:

- `platforms`: группа A содержит комментарии из Telegram, группа B из YouTube;
- `places`: выберите одну платформу (`source`) и два разных места (`place_a` и `place_b`).
    Группы A и B соответствуют порядку выбранных мест.

Эксперимент читает `config.sample-local.yaml`, а если этого файла нет, использует `config.yaml`.
Локальный файл не добавляют в репозиторий. Например, если каталог `data` находится рядом с
репозиторием:

```yaml
input_path: ../data/telegram_comments_12.25.csv
input_paths:
  - {path: ../data/telegram_comments_12.25.csv, source: telegram}
  - {path: ../data/youtube_comments_12.25.csv, source: youtube}
chunk_size: 20000
```

Сравнение платформ из командной строки:

```powershell
python -m src.agents.cli run-experiment --id lexical_contrasts
```

Сравнение двух мест в PowerShell:

```powershell
python -c "from src.agents.experiment_registry import run_experiment; print(run_experiment('lexical_contrasts', params=dict(mode='places', source='telegram', place_a='Bangkok', place_b='Phuket')))"
```

## Как формируется выборка

1. Эксперимент читает нужные CSV частями и очищает текст. Он заменяет ссылки символом `|` до
    проверки длины и поиска названий мест. Он пропускает записи без комментария, с датой,
    которую не удалось разобрать, или с текстом короче `min_text_length` после очистки;

2. В режиме `platforms` группу определяет источник. В режиме `places` эксперимент ищет в тексте
    названия и варианты написания из словаря топонимов, без учета регистра. Комментарии с
    упоминанием обоих мест или без упоминаний не попадают ни в одну группу.
    Упоминание места не говорит о том, где живет автор;

3. Для каждой группы отдельно формируется резервуарная выборка размером до `sample_size`. Первые
    `k` подходящих комментариев заполняют резервуар на `k` мест. Каждый следующий подходящий
    комментарий с порядковым номером `i` с вероятностью `k/i` заменяет случайную запись в
    резервуаре. В конце прохода у каждого подходящего комментария внутри группы одинаковый шанс
    попасть в выборку. Если таких комментариев не больше `k` эксперимент сохраняет их все.

Эксперимент читает все строки нужных CSV, даже если в конфигурации задан `max_rows`. Чтобы
повторить выборку, сохраните исходные данные, порядок записей, настройки и `random_state`.
Если хотя бы в одной выборке меньше 20 комментариев, эксперимент не строит рейтинг.

## Как считаются и ранжируются термины

- После отбора эксперимент маскирует оставшиеся контакты. В режиме `places` он исключает из
    подсчета названия выбранных мест и их варианты. Текст приводится к нижнему регистру, `ё`
    заменяется на `е`. Для подсчета выделяются последовательности из двух и более букв русского или
    английского алфавита. При `lemmatize=true` русские слова приводятся к словарной форме.
    Английские слова не лемматизируются;

- Стоп-слова пропускаются. Пара считается, если между ее словами только пробельные символы. Повтор
    слова или пары в одном комментарии не увеличивает частоту;

- В рейтинг могут войти термины, которые встречаются не менее чем в `min_df` комментариях по обеим
    выборкам суммарно. Если термин встретился в `a` и `b` комментариях при размерах выборок
    `N_A` и `N_B`, его доли равны `a/N_A` и `b/N_B`. Разность `Δ` показывает, на сколько процентных
    пунктов доля в A отличается от доли в B. Например, для `60/100` и `30/200` получаем `+45` п.п.;

- Для ранжирования к каждой ячейке таблицы «есть термин / нет термина» добавляется 0.5:
    `x = a + 0.5`, `y = N_A - a + 0.5`, `u = b + 0.5`, `v = N_B - b + 0.5`. Оценка равна
    `ln(x * v / (y * u)) / sqrt(1 / x + 1 / y + 1 / u + 1 / v)`. Термин исключается, если доли
    равны, оценка равна нулю или знак оценки расходится со знаком `Δ`. Для каждой стороны рейтинг
    показывает до `top_n` терминов с наибольшим модулем оценки.

## Как читать результаты

Проверьте, что запуск завершился в **Runs**, затем откройте его в **Results**. Положительное `Δ`
означает, что термин встречается в большей доле комментариев группы A, отрицательное указывает на
группу B. Длина полосы показывает величину разницы. Оценка задает порядок строк и не заменяет тест
значимости. На сравнение могут влиять языки, периоды сбора, дубли и повторные комментарии одного
автора. Доли описывают комментарии в выборке, а не пользователей.

Выберите термин, чтобы посмотреть до трех фрагментов с каждой стороны. Записи нумеруются с 1 внутри
источника до очистки. Этот номер может не совпадать с физической строкой CSV.
Файлы сохраняются в `data/output/lexical_contrasts/<run_id>/`:

- `terms.csv`: число комментариев с каждым термином, доли, разности и оценки;
- `report.md`: сводка и рейтинг либо пояснение, почему рейтинга нет.
    Язык задает `report_language` (`ru` или `en`);
- `summary.json`: параметры, числа записей на разных этапах отбора, термины и примеры.
    Не публикуйте этот файл: после маскирования контактов во фрагментах могут остаться
    персональные сведения.
