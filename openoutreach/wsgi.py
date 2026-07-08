"""WSGI entrypoint for serving the Django app (admin + external API) under a
production server such as gunicorn. Used by the Render web service; the daemon
(``manage.py rundaemon``) runs alongside it against the same SQLite disk.
"""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "openoutreach.settings")

application = get_wsgi_application()
