release: python manage.py migrate --noinput && python manage.py collectstatic --noinput
web: gunicorn docseva.wsgi:application --bind 0.0.0.0:$PORT --workers ${GUNICORN_WORKERS:-3} --timeout ${GUNICORN_TIMEOUT:-60} --access-logfile - --error-logfile - --log-level info
