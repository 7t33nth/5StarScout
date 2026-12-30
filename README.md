# 5StarScout

У кого из молодых футболистов вырастет цена на Transfermarkt за два года? Я проверил, помогает ли это угадать индивидуальная статистика игрока.

**[Открыть сайт](https://7t33nth.github.io/5StarScout/)**

<p align="center"><em><a href="https://7t33nth.github.io/5StarScout/#list">Список кандидатов</a> сезона 2025/26.</em></p>

<p align="center"><a href="https://7t33nth.github.io/5StarScout/#list"><img src="docs/img/site-list.gif" width="720" alt="Первый экран сайта и список кандидатов"></a></p>

Помогает, но немного. На двух сезонах, которых модель раньше не видела, ранговая корреляция (1 значит, что порядок в прогнозе совпал с настоящим, 0 значит, что он случайный) выросла с 0,24 и 0,23 у простой модели до 0,32. Это слабая связь, и по отдельным игрокам модель часто ошибается. [Можно ли этому верить](https://7t33nth.github.io/5StarScout/#trust)

<p align="center"><a href="https://7t33nth.github.io/5StarScout/#trust"><img src="docs/img/site-exam.gif" width="720" alt="Экзамен на двух сезонах: у простой модели 0,24 и 0,23, у полной 0,32 и 0,32"></a></p>

<p align="center"><em><a href="https://7t33nth.github.io/5StarScout/#map">Карта кандидатов</a>: кого модель выбрала и что из этого вышло.</em></p>

<p align="center"><a href="https://7t33nth.github.io/5StarScout/#map"><img src="docs/img/site-map.gif" width="720" alt="Карта кандидатов: прогнозы и экзамен"></a></p>

<p align="center"><em><a href="https://7t33nth.github.io/5StarScout/#list">Карточка игрока</a>: статистика, удары и зоны на поле.</em></p>

<p align="center"><a href="https://7t33nth.github.io/5StarScout/#list"><img src="docs/img/site-card.gif" width="720" alt="Карточка игрока: статистика, удары и зоны на поле"></a></p>

## Почему связь слабая

Это моё объяснение, по отдельности я эти причины не проверял. В футболе много случайного: за два года многое решают травмы, переходы и тренеры, а заранее этого почти не видно. Травм, менталитета игрока и того, насколько он подходит стилю команды, в моих данных нет. Статистика игрока — лишь часть успеха и ничего не гарантирует, поэтому часть роста цены по этим данным предсказать нельзя.

## Запуск

Нужны Python 3.11+ и git.

```
pip install -r requirements.txt
python download_data.py
python -m pytest
```

Правила проверки записаны заранее в [протоколе](docs/RESEARCH_PROTOCOL.md). Данные: FBref, Transfermarkt, PitchAPI, Kaggle, [StatsBomb Open Data](https://github.com/statsbomb/open-data); фото игроков на сайте с Wikimedia Commons. Проект учебный.
