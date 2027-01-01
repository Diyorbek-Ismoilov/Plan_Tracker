# Plan Tracker

An AI tutor and plan maker built with Django. It uses Google Gemini (free tier)
or the Claude API, and the YouTube Data API for video lessons.

## What it does

- Makes a day-by-day plan for any subject, or reviews your own plan
- Tracks progress with a streak, a chart and a growing plant
- Plays one matching YouTube lesson for each task
- Gives each day a short story with flashcards (with a file for Anki)
- Checks your own explanation of the day's words, then gives practice tasks
- Has an AI tutor chat
- Works in 35 languages

## Run it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a file named `.env` in the project folder:

```
GEMINI_API_KEY=
ANTHROPIC_API_KEY=
YOUTUBE_API_KEY=
DJANGO_SECRET_KEY=
DJANGO_DEBUG=true
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_TIME_ZONE=UTC
```

Then run:

```bash
python manage.py migrate
python manage.py runserver
```

Restart the server after changing `.env`.

## Settings

- `DJANGO_SECRET_KEY` (required): any long random text. This makes one:
  `python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"`
- `GEMINI_API_KEY`: from https://aistudio.google.com/apikey. On the free tier,
  Google may use what you type to improve its products.
- `ANTHROPIC_API_KEY`: from https://platform.claude.com/settings/keys. If set,
  it is used instead of Gemini.
- `YOUTUBE_API_KEY` (optional): a Google Cloud key for "YouTube Data API v3".
  Without it, tasks link to a YouTube search.
- `AI_LIMIT_PER_HOUR` (optional): AI requests allowed per visitor, 25 if not set.
- `DJANGO_DEBUG`: `true` only on your own computer. Use `false` on a live server.
- `DJANGO_TIME_ZONE`: for example `Asia/Seoul`, so that streaks change day at
  your midnight.

Never commit `.env`. Git is set to ignore it.

## Where things are

- `planner/subjects.py`: the subjects on the first page
- `planner/models.py`: plans, tasks, progress and streak
- `planner/ai.py`: every AI call and prompt
- `planner/youtube.py`: picking lesson videos and favourite channels
- `planner/languages.py`: the language menu and translations
- `planner/views.py`: the setup steps, dashboard and plan page
- `planner/templates/`, `planner/static/`: pages, dark theme, JavaScript

## Tests

```bash
python manage.py test
```

The tests replace the AI with fixed answers, so they need no key and cost nothing.
